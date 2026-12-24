"""Accounts and tokens: register, login, refresh, logout, me.

Owner: Abdul (WBS-1.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/auth/login")` serves `/api/auth/login`.
Contract: docs/CONTRACTS.md §2.6, §2.8. FR-01, FR-02, FR-06, NFR-01, NFR-17.

Login and refresh return ``TokenOut`` and also set the httpOnly cookies the pages rely on:
``access_token`` (path /) and ``refresh_token`` (path /api/auth only, so it is never sent to other
endpoints). Both are SameSite=Lax, and Secure when APP_ENV=production. Logout clears both.
Tokens are stateless: logout removes them from the browser; a copied token stays valid until it
expires (30 min access, 7 days refresh).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import get_settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.models import Role, RoleName, User
from app.schemas.auth import LoginIn, RefreshIn, RegisterIn, TokenOut, UserOut

router = APIRouter(tags=["auth"])

REFRESH_COOKIE_PATH = "/api/auth"
INVALID_LOGIN = "Invalid e-mail or password"


def _cookie_options() -> dict[str, object]:
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": get_settings().app_env == "production",
    }


def _issue_tokens(response: Response, user: User) -> TokenOut:
    settings = get_settings()
    tokens = TokenOut(
        access_token=create_access_token(user.id), refresh_token=create_refresh_token(user.id)
    )
    response.set_cookie(
        "access_token",
        tokens.access_token,
        max_age=settings.access_token_minutes * 60,
        path="/",
        **_cookie_options(),
    )
    response.set_cookie(
        "refresh_token",
        tokens.refresh_token,
        max_age=settings.refresh_token_days * 24 * 3600,
        path=REFRESH_COOKIE_PATH,
        **_cookie_options(),
    )
    return tokens


def _invalid_login() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=INVALID_LOGIN,
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/auth/register", status_code=status.HTTP_201_CREATED, response_model=UserOut)
async def register(payload: RegisterIn, db: Annotated[AsyncSession, Depends(get_db)]) -> UserOut:
    """Create an account. New users are always Members (FR-01); Admins come from create_admin."""
    if await db.scalar(select(User.id).where(User.email == payload.email)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this e-mail address already exists",
        )
    member = (await db.execute(select(Role).where(Role.name == RoleName.MEMBER))).scalar_one()
    # bcrypt takes ~0.2 s: run it in the thread pool so other requests are not blocked (NFR-06).
    password_hash = await run_in_threadpool(hash_password, payload.password)
    user = User(email=payload.email, password_hash=password_hash, role=member)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:  # registered at the same moment by another request
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this e-mail address already exists",
        ) from None
    await db.refresh(user)
    return UserOut.from_user(user)


@router.post("/auth/login", response_model=TokenOut)
async def login(
    payload: LoginIn, response: Response, db: Annotated[AsyncSession, Depends(get_db)]
) -> TokenOut:
    user = (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none()
    if user is None:
        # Same time as a wrong password; in the thread pool like every bcrypt call (NFR-06).
        await run_in_threadpool(verify_password, payload.password, DUMMY_PASSWORD_HASH)
        raise _invalid_login()
    if not await run_in_threadpool(verify_password, payload.password, user.password_hash):
        raise _invalid_login()
    return _issue_tokens(response, user)


@router.post("/auth/refresh", response_model=TokenOut)
async def refresh(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: RefreshIn | None = None,
) -> TokenOut:
    """New tokens from the ``refresh_token`` cookie or body ``{"refresh_token": "..."}``."""
    token = (payload.refresh_token if payload else None) or request.cookies.get("refresh_token")
    if not token:
        raise _invalid_login()
    try:
        user_id = decode_token(token, expected_type="refresh")
    except TokenError:
        raise _invalid_login() from None
    user = await db.get(User, user_id)
    if user is None:
        raise _invalid_login()
    return _issue_tokens(response, user)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> Response:
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie("access_token", path="/", **_cookie_options())
    response.delete_cookie("refresh_token", path=REFRESH_COOKIE_PATH, **_cookie_options())
    return response


@router.get("/auth/me", response_model=UserOut)
async def me(user: Annotated[User, Depends(get_current_user)]) -> UserOut:
    return UserOut.from_user(user)
