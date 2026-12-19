"""WBS-12.4: the Jira export re-reads each item under a row lock on PostgreSQL.

`export_meeting_action_items` (WBS-10.2) creates the Jira issue first and only then marks the item
exported. The review page can edit the item in between (PATCH /api/items/{id}, WBS-9.1, which
locks the row with SELECT … FOR UPDATE and sets an edited approved item back to pending). The
export therefore reads the row again with FOR UPDATE and marks it exported only if it is still the
approved text that was sent to Jira. FR-27, FR-28, FR-35, FR-36.

Jira is replaced by a fake; the "other user" is an UPDATE that bypasses the session's objects.
"""

from collections.abc import Iterator
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import ActionItem
from app.schemas.jira import JiraConfig
from app.services import export_service
from tests.auth_helpers import make_meeting, make_user, use_test_secret


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


def _cfg() -> JiraConfig:
    return JiraConfig(
        site_url="https://example-team.atlassian.net",
        account_email="jira-export@example.com",
        api_token="secret-jira-token",
        project_key="EPI",
        issue_type="Task",
    )


async def _approved_item(db: AsyncSession) -> ActionItem:
    meeting = await make_meeting(db, await make_user(db))
    item = ActionItem(
        meeting_id=meeting.id, title="Update the API docs", description="List the new routes.",
        state="approved",
    )
    db.add(item)
    await db.flush()
    return item


def _fake_jira(
    monkeypatch: pytest.MonkeyPatch, db: AsyncSession, *, edit: dict[str, Any] | None = None
) -> None:
    """Jira returns EPI-9; with ``edit``, another user's PATCH lands during the Jira call."""

    async def _run(func: Any, *args: Any, **kwargs: Any) -> str:
        if edit is not None:
            await db.execute(
                update(ActionItem)
                .where(ActionItem.export_ref == kwargs["export_ref"])
                .values(**edit)
                .execution_options(synchronize_session=False)
            )
        return "EPI-9"

    monkeypatch.setattr(export_service, "run_in_threadpool", _run)


async def _row(db: AsyncSession, item_id: UUID) -> Any:
    return (
        await db.execute(
            select(
                ActionItem.state, ActionItem.title, ActionItem.jira_issue_key,
                ActionItem.export_ref,
            ).where(ActionItem.id == item_id)
        )
    ).one()


async def test_unchanged_item_is_locked_and_marked_exported(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = await _approved_item(db)
    _fake_jira(monkeypatch, db)
    statements: list[str] = []
    connection = (await db.connection()).sync_connection
    assert connection is not None

    def _record(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement)

    event.listen(connection, "before_cursor_execute", _record)
    try:
        [result] = await export_service.export_meeting_action_items(db, item.meeting_id, _cfg())
    finally:
        event.remove(connection, "before_cursor_execute", _record)

    assert result.status == "created"
    assert result.jira_issue_key == "EPI-9"
    assert any("FOR UPDATE" in s and "action_items" in s for s in statements)
    row = await _row(db, item.id)
    assert (row.state, row.jira_issue_key) == ("exported", "EPI-9")


async def test_edit_during_the_jira_call_is_kept_and_item_not_exported(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = await _approved_item(db)
    old_ref = item.export_ref
    _fake_jira(monkeypatch, db, edit={"title": "Update the API and CLI docs", "state": "pending"})

    [result] = await export_service.export_meeting_action_items(db, item.meeting_id, _cfg())

    assert result.status == "failed"
    assert result.error is not None and "EPI-9" in result.error
    row = await _row(db, item.id)
    assert row.state == "pending"
    assert row.title == "Update the API and CLI docs"
    assert row.jira_issue_key is None
    assert row.export_ref != old_ref


async def test_edit_and_approve_during_the_jira_call_is_not_exported(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = await _approved_item(db)
    _fake_jira(monkeypatch, db, edit={"description": "List the new routes and errors."})

    [result] = await export_service.export_meeting_action_items(db, item.meeting_id, _cfg())

    assert result.status == "failed"
    row = await _row(db, item.id)
    assert (row.state, row.jira_issue_key) == ("approved", None)
