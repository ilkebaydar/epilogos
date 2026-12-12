"""Jira connection, test, user search and export.

Owner: İlke (WBS-10.1/10.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/jira/connection")` serves `/api/jira/connection`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

Until Abdul merges `app/core/crypto.py` (WBS-1.3), `app/api/deps.py` auth helpers (WBS-1.2), and
`app/db/models/` (`JiraConnection`, WBS-1.1), this module imports them inside ``try/except
ImportError`` and falls back to contract-compliant stubs so WBS-10.1 works without editing
teammates' files.
"""

import base64
import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.core.config import get_settings
from app.schemas.jira import (
    JiraConfig,
    JiraConnectionIn,
    JiraConnectionOut,
    JiraTestResult,
    JiraUser,
)
from app.services import jira_client
from app.services.jira_client import JiraClientError

# --- Contract fallback 1: app/core/crypto.py (Abdul, WBS-1.3)
try:
    from app.core.crypto import decrypt as decrypt_token
    from app.core.crypto import encrypt as encrypt_token
except ImportError:  # pragma: no cover - fallback until WBS-1.3 lands

    def _fernet() -> Fernet:
        settings = get_settings()
        raw_key = settings.jira_encryption_key.get_secret_value().strip()
        if not raw_key:
            if settings.app_env == "production":
                raise ValueError("JIRA_ENCRYPTION_KEY must be set in production")
            seed = settings.secret_key.get_secret_value().encode("utf-8") or b"epilogos-dev-jira"
            derived = base64.urlsafe_b64encode(hashlib.sha256(seed).digest())
            return Fernet(derived)
        return Fernet(raw_key.encode("utf-8"))

    def encrypt_token(plain: str) -> bytes:
        return _fernet().encrypt(plain.encode("utf-8"))

    def decrypt_token(token: bytes) -> str:
        return _fernet().decrypt(token).decode("utf-8")


# --- Contract fallback 2: app/api/deps.py auth dependencies (Abdul, WBS-1.2)
try:
    from app.api.deps import get_current_user, require_role
except ImportError:  # pragma: no cover - fallback until WBS-1.2 lands

    @dataclass
    class _StubUser:
        id: UUID
        email: str
        role: str

    def _extract_bearer_or_cookie(request: Request) -> str | None:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            if token:
                return token
        cookie_token = request.cookies.get("access_token")
        return cookie_token.strip() if cookie_token else None

    async def get_current_user(request: Request) -> Any:
        token = _extract_bearer_or_cookie(request)
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
        secret = get_settings().secret_key.get_secret_value().strip()
        if not secret:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
        try:
            payload = jwt.decode(token, secret, algorithms=["HS256"])
            user_id = UUID(str(payload["sub"]))
            role = str(payload.get("role", "Member"))
            email = str(payload.get("email", ""))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
            ) from exc
        return _StubUser(id=user_id, email=email, role=role)

    def _user_role_name(user: Any) -> str:
        role = getattr(user, "role", "")
        if hasattr(role, "name"):
            return str(role.name)
        return str(role)

    def require_role(*roles: str) -> Callable[..., Any]:
        allowed = set(roles)

        async def _dependency(user: Annotated[Any, Depends(get_current_user)]) -> Any:
            if _user_role_name(user) not in allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Insufficient permissions",
                )
            return user

        return _dependency


# --- Contract fallback 3: app/db/models/ JiraConnection (Abdul, WBS-1.1)
try:
    from app.db.models import JiraConnection as _JiraConnectionModel  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - fallback until WBS-1.1 lands
    _JiraConnectionModel = None


@dataclass
class StubJiraConnectionRecord:
    """In-memory stand-in matching ``jira_connection`` columns from CONTRACTS §1."""

    id: UUID
    site_url: str
    account_email: str
    api_token_encrypted: bytes
    project_key: str
    issue_type: str = "Task"
    last_test_result: str | None = None
    last_tested_at: datetime | None = None


_STUB_CONNECTION: StubJiraConnectionRecord | None = None


def reset_stub_connection_store() -> None:
    """Clear the in-memory Jira connection stub (used by unit tests)."""
    global _STUB_CONNECTION
    _STUB_CONNECTION = None


def get_stub_connection_record() -> StubJiraConnectionRecord | None:
    """Return the in-memory Jira connection stub for inspection in unit tests."""
    return _STUB_CONNECTION


async def _load_connection(db: AsyncSession) -> Any | None:
    if _JiraConnectionModel is not None:
        result = await db.execute(select(_JiraConnectionModel).limit(1))
        return result.scalar_one_or_none()
    return _STUB_CONNECTION


async def _upsert_connection(
    db: AsyncSession,
    *,
    payload: JiraConnectionIn,
    encrypted_token: bytes,
) -> Any:
    global _STUB_CONNECTION
    if _JiraConnectionModel is not None:
        row = await _load_connection(db)
        if row is None:
            row = _JiraConnectionModel(
                id=uuid4(),
                site_url=payload.site_url,
                account_email=payload.account_email,
                api_token_encrypted=encrypted_token,
                project_key=payload.project_key,
                issue_type=payload.issue_type,
                last_test_result=None,
                last_tested_at=None,
            )
            db.add(row)
        else:
            row.site_url = payload.site_url
            row.account_email = payload.account_email
            row.api_token_encrypted = encrypted_token
            row.project_key = payload.project_key
            row.issue_type = payload.issue_type
            row.last_test_result = None
            row.last_tested_at = None
        await db.commit()
        await db.refresh(row)
        return row

    row_id = _STUB_CONNECTION.id if _STUB_CONNECTION is not None else uuid4()
    _STUB_CONNECTION = StubJiraConnectionRecord(
        id=row_id,
        site_url=payload.site_url,
        account_email=payload.account_email,
        api_token_encrypted=encrypted_token,
        project_key=payload.project_key,
        issue_type=payload.issue_type,
        last_test_result=None,
        last_tested_at=None,
    )
    return _STUB_CONNECTION


async def _record_test_outcome(
    db: AsyncSession,
    row: Any,
    result: JiraTestResult,
) -> None:
    status_text = "ok" if result.ok else result.message
    tested_at = datetime.now(UTC)
    row.last_test_result = status_text
    row.last_tested_at = tested_at
    if _JiraConnectionModel is not None:
        await db.commit()


def _to_connection_out(row: Any | None) -> JiraConnectionOut:
    if row is None:
        return JiraConnectionOut(
            site_url="",
            account_email="",
            project_key="",
            issue_type="Task",
            has_token=False,
            last_test_result=None,
            last_tested_at=None,
        )
    return JiraConnectionOut(
        site_url=row.site_url,
        account_email=row.account_email,
        project_key=row.project_key,
        issue_type=row.issue_type,
        has_token=bool(row.api_token_encrypted),
        last_test_result=row.last_test_result,
        last_tested_at=row.last_tested_at,
    )


def _to_jira_config(row: Any) -> JiraConfig:
    return JiraConfig(
        site_url=row.site_url,
        account_email=row.account_email,
        api_token=decrypt_token(row.api_token_encrypted),
        project_key=row.project_key,
        issue_type=row.issue_type,
    )


_require_admin = require_role("Admin")
_require_editor = require_role("Admin", "Member")

router = APIRouter(tags=["jira"])


@router.get("/jira/connection", response_model=JiraConnectionOut)
async def get_jira_connection(
    _admin: Annotated[Any, Depends(_require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JiraConnectionOut:
    """Return the saved Jira connection configuration without ever exposing the token."""
    row = await _load_connection(db)
    return _to_connection_out(row)


@router.put("/jira/connection", response_model=JiraConnectionOut)
async def save_jira_connection(
    payload: JiraConnectionIn,
    _admin: Annotated[Any, Depends(_require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JiraConnectionOut:
    """Create or update the single Jira connection row, encrypting any supplied API token."""
    existing = await _load_connection(db)
    if payload.api_token is not None:
        encrypted = encrypt_token(payload.api_token)
    elif existing is not None and existing.api_token_encrypted:
        encrypted = existing.api_token_encrypted
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="API token is required when creating a Jira connection",
        )

    saved = await _upsert_connection(db, payload=payload, encrypted_token=encrypted)
    return _to_connection_out(saved)


@router.post("/jira/connection/test", response_model=JiraTestResult)
async def test_jira_connection(
    _admin: Annotated[Any, Depends(_require_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JiraTestResult:
    """Test the saved Jira connection against Jira Cloud REST v3 and record the outcome."""
    row = await _load_connection(db)
    if row is None or not row.api_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Jira connection is not configured",
        )

    cfg = _to_jira_config(row)
    result = await run_in_threadpool(jira_client.test_connection, cfg)
    await _record_test_outcome(db, row, result)
    return result


@router.get("/jira/users", response_model=list[JiraUser])
async def search_jira_users(
    _user: Annotated[Any, Depends(_require_editor)],
    db: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str, Query()] = "",
) -> list[JiraUser]:
    """Search assignable Jira project users by name/e-mail query."""
    row = await _load_connection(db)
    if row is None or not row.api_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Jira connection is not configured",
        )

    cfg = _to_jira_config(row)
    try:
        return await run_in_threadpool(jira_client.search_users, cfg, q)
    except JiraClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
