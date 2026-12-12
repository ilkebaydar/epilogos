"""Request dependencies (CONTRACTS §2.5).

``get_db`` is Yunus's (WBS-3.1). The auth helpers below are Abdul's (WBS-1.2):

- ``get_current_user``: the user of a valid access token from the ``Authorization: Bearer``
  header or the ``access_token`` cookie; otherwise 401. The user and role are loaded from the
  database on every request, so role changes and deleted accounts apply immediately.
- ``require_role(*roles)``: a dependency that answers 403 unless the user has one of ``roles``.
- ``get_meeting_for_user``: **every endpoint that touches meeting data must use it (NFR-18).**
  Owner, a user it is shared with, or an Admin get the meeting; anybody else gets the same 404
  as for a meeting that does not exist (FR-44: no way to probe ids). ``write=True`` also answers
  403 to Viewers who can see the meeting (FR-05).
- ``require_owner_or_admin``: 403 unless the user owns the meeting or is an Admin (FR-41-FR-43).
"""

from collections.abc import AsyncIterator, Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import TokenError, decode_token
from app.db.models import Meeting, MeetingShare, RoleName, User
from app.db.session import get_sessionmaker

MEETING_NOT_FOUND = "Meeting not found"


async def get_db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


def role_name(user: Any) -> str:
    """``user.role.name``; also accepts a plain string role (test doubles in other modules)."""
    return str(getattr(user.role, "name", user.role))


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _access_token(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if header is not None:  # an explicit header wins over the cookie, even when it is invalid
        scheme, _, token = header.partition(" ")
        return token.strip() if scheme.lower() == "bearer" and token.strip() else None
    return request.cookies.get("access_token")


async def get_current_user(request: Request, db: Annotated[AsyncSession, Depends(get_db)]) -> User:
    token = _access_token(request)
    if not token:
        raise _unauthorized()
    try:
        user_id = decode_token(token, expected_type="access")
    except TokenError:
        raise _unauthorized() from None
    user = await db.get(User, user_id)
    if user is None:  # deleted since the token was issued
        raise _unauthorized()
    return user


def require_role(*roles: str) -> Callable[..., Coroutine[Any, Any, User]]:
    allowed = {RoleName(r).value for r in roles}

    async def _check(user: Annotated[User, Depends(get_current_user)]) -> User:
        if role_name(user) not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Your role does not allow this"
            )
        return user

    return _check


async def get_meeting_for_user(
    db: AsyncSession, meeting_id: UUID, user: User, *, write: bool = False
) -> Meeting:
    meeting = await db.get(Meeting, meeting_id)
    if meeting is None or not await _can_read(db, meeting, user):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEETING_NOT_FOUND)
    if write and role_name(user) == RoleName.VIEWER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Viewers cannot change meetings"
        )
    return meeting


async def _can_read(db: AsyncSession, meeting: Meeting, user: User) -> bool:
    if role_name(user) == RoleName.ADMIN or meeting.owner_id == user.id:
        return True
    share = await db.scalar(
        select(MeetingShare.user_id).where(
            MeetingShare.meeting_id == meeting.id, MeetingShare.user_id == user.id
        )
    )
    return share is not None


def require_owner_or_admin(meeting: Meeting, user: User) -> None:
    if meeting.owner_id != user.id and role_name(user) != RoleName.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner or an Admin can do this",
        )
