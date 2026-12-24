"""Jira connection, test, user search and export.

Owner: İlke (WBS-10.1/10.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/jira/connection")` serves `/api/jira/connection`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

Crypto (WBS-1.3), auth/access helpers (WBS-1.2) and models (WBS-1.1) are Abdul's and merged.
The module-level model names (``_JiraConnectionModel`` …) and the in-memory stores below are
test seams: unit tests set the models to ``None`` to run the endpoints without PostgreSQL.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_meeting_for_user, require_role
from app.core.crypto import CryptoConfigError, DecryptionError
from app.core.crypto import decrypt as decrypt_token
from app.core.crypto import encrypt as encrypt_token
from app.db.models import JiraConnection as _JiraConnectionModel
from app.db.models import Meeting as _MeetingModel
from app.schemas.jira import (
    JiraConfig,
    JiraConnectionIn,
    JiraConnectionOut,
    JiraExportResponse,
    JiraTestResult,
    JiraUser,
)
from app.services import export_service, jira_client
from app.services.jira_client import JiraClientError

_MISSING_KEY_DETAIL = (
    "The server cannot encrypt or decrypt the Jira token: JIRA_ENCRYPTION_KEY is missing or "
    "invalid. Set it in the server environment and restart."
)


@dataclass
class StubActionItemRecord:
    """In-memory stand-in matching ``action_items`` columns from CONTRACTS §1."""

    id: UUID
    meeting_id: UUID
    title: str
    description: str
    priority: str = "Medium"
    assignee_name: str | None = None
    jira_account_id: str | None = None
    parent_issue_key: str | None = None
    state: str = "pending"
    export_ref: UUID | None = None
    jira_issue_key: str | None = None


@dataclass
class StubMeetingRecord:
    """In-memory stand-in matching ``meetings`` + shares for export tests."""

    id: UUID
    owner_id: UUID
    shared_user_ids: set[UUID]
    items: list[StubActionItemRecord]


_STUB_MEETINGS: dict[UUID, StubMeetingRecord] = {}


def reset_stub_export_store() -> None:
    """Clear the in-memory meetings/items stub (used by unit tests)."""
    _STUB_MEETINGS.clear()


def seed_stub_meeting_for_export(
    *,
    meeting_id: UUID,
    owner_id: UUID,
    items: list[StubActionItemRecord],
    shared_user_ids: set[UUID] | None = None,
) -> None:
    """Seed an in-memory meeting with action items for unit tests."""
    _STUB_MEETINGS[meeting_id] = StubMeetingRecord(
        id=meeting_id,
        owner_id=owner_id,
        shared_user_ids=set(shared_user_ids or ()),
        items=items,
    )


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
    try:
        plain_token = decrypt_token(row.api_token_encrypted)
    except CryptoConfigError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=_MISSING_KEY_DETAIL
        ) from None
    except DecryptionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc)
            or "Stored Jira token could not be decrypted; an Admin must re-enter the Jira token.",
        ) from None

    return JiraConfig(
        site_url=row.site_url,
        account_email=row.account_email,
        api_token=plain_token,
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
        try:
            encrypted = encrypt_token(payload.api_token)
        except CryptoConfigError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=_MISSING_KEY_DETAIL
            ) from None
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


@router.post("/meetings/{meeting_id}/export", response_model=JiraExportResponse)
async def export_meeting_to_jira(
    meeting_id: UUID,
    user: Annotated[Any, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JiraExportResponse:
    """Export all approved action items of ``meeting_id`` to Jira Cloud inline (FR-31–FR-36)."""
    meeting = await get_meeting_for_user(db, meeting_id, user, write=True)
    row = await _load_connection(db)
    if row is None or not row.api_token_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Jira connection is not configured",
        )

    cfg = _to_jira_config(row)
    stub_items = getattr(meeting, "items", None) if _MeetingModel is None else None
    results = await export_service.export_meeting_action_items(
        db,
        meeting.id,
        cfg,
        items=stub_items,
    )
    return JiraExportResponse(results=results)