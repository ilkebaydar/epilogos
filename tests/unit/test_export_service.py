"""WBS-10.2: unit tests for app/services/export_service.py."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.schemas.jira import ExportItemResult, JiraConfig
from app.services import export_service
from app.services.jira_client import JiraClientError


@dataclass
class _StubActionItem:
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


class _FakeSession:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


def _cfg() -> JiraConfig:
    return JiraConfig(
        site_url="https://example-team.atlassian.net",
        account_email="jira-export@example.com",
        api_token="secret-jira-token",
        project_key="EPI",
        issue_type="Task",
    )


async def test_export_only_approved_items_and_records_keys_fr31_fr34_ac23(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    approved_1 = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Update CI pipeline",
        description="Run ruff and pytest in GitHub Actions.",
        priority="High",
        jira_account_id="acc-furkan",
        state="approved",
        export_ref=uuid4(),
    )
    approved_2 = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Add sub-task for DB migration",
        description="Write Alembic migration.",
        priority="Low",
        parent_issue_key="EPI-12",
        state="approved",
        export_ref=uuid4(),
    )
    pending = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Pending item",
        description="Should not export.",
        state="pending",
        export_ref=uuid4(),
    )
    rejected = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Rejected item",
        description="Should not export.",
        state="rejected",
        export_ref=uuid4(),
    )

    calls: list[dict[str, Any]] = []
    counter = iter(["EPI-101", "EPI-102"])

    def _fake_create(cfg: JiraConfig, **kwargs: Any) -> str:
        calls.append(kwargs)
        return next(counter)

    monkeypatch.setattr(export_service.jira_client, "create_issue", _fake_create)

    db = _FakeSession()
    results = await export_service.export_meeting_action_items(
        db=db,  # type: ignore[arg-type]
        meeting_id=meeting_id,
        cfg=_cfg(),
        items=[approved_1, pending, rejected, approved_2],
    )

    assert len(calls) == 2
    assert calls[0]["summary"] == "Update CI pipeline"
    assert calls[0]["priority"] == "High"
    assert calls[0]["assignee_account_id"] == "acc-furkan"
    assert calls[0]["parent_key"] is None
    assert calls[1]["parent_key"] == "EPI-12"
    assert calls[1]["assignee_account_id"] is None

    assert results == [
        ExportItemResult(
            item_id=approved_1.id,
            status="created",
            jira_issue_key="EPI-101",
            error=None,
        ),
        ExportItemResult(
            item_id=approved_2.id,
            status="created",
            jira_issue_key="EPI-102",
            error=None,
        ),
    ]
    assert approved_1.state == "exported"
    assert approved_1.jira_issue_key == "EPI-101"
    assert approved_2.state == "exported"
    assert approved_2.jira_issue_key == "EPI-102"
    assert pending.state == "pending"
    assert pending.jira_issue_key is None
    assert rejected.state == "rejected"
    assert db.commits >= 2


async def test_reexport_skips_already_exported_items_without_duplicates_fr35_ac25(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    already_1 = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Already done 1",
        description="Desc 1",
        state="exported",
        export_ref=uuid4(),
        jira_issue_key="EPI-50",
    )
    already_2 = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Already done 2",
        description="Desc 2",
        state="exported",
        export_ref=uuid4(),
        jira_issue_key="EPI-51",
    )

    def _fail_if_called(*args: Any, **kwargs: Any) -> str:
        raise AssertionError("create_issue must not be called for already exported items")

    monkeypatch.setattr(export_service.jira_client, "create_issue", _fail_if_called)

    db = _FakeSession()
    results = await export_service.export_meeting_action_items(
        db=db,  # type: ignore[arg-type]
        meeting_id=meeting_id,
        cfg=_cfg(),
        items=[already_1, already_2],
    )

    assert results == [
        ExportItemResult(
            item_id=already_1.id,
            status="already_exported",
            jira_issue_key="EPI-50",
            error=None,
        ),
        ExportItemResult(
            item_id=already_2.id,
            status="already_exported",
            jira_issue_key="EPI-51",
            error=None,
        ),
    ]


async def test_export_reports_partial_failures_and_keeps_failed_items_approved_fr36_ac26(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    failing = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Failing item",
        description="Will fail in Jira.",
        state="approved",
        export_ref=uuid4(),
    )
    succeeding = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Succeeding item",
        description="Will succeed in Jira.",
        state="approved",
        export_ref=uuid4(),
    )

    def _partial_create(cfg: JiraConfig, *, summary: str, **kwargs: Any) -> str:
        if summary == "Failing item":
            raise JiraClientError("Jira returned HTTP 503 after retries")
        return "EPI-200"

    monkeypatch.setattr(export_service.jira_client, "create_issue", _partial_create)

    db = _FakeSession()
    results = await export_service.export_meeting_action_items(
        db=db,  # type: ignore[arg-type]
        meeting_id=meeting_id,
        cfg=_cfg(),
        items=[failing, succeeding],
    )

    assert results[0].item_id == failing.id
    assert results[0].status == "failed"
    assert results[0].jira_issue_key is None
    assert results[0].error is not None and "503" in results[0].error

    assert results[1] == ExportItemResult(
        item_id=succeeding.id,
        status="created",
        jira_issue_key="EPI-200",
        error=None,
    )
    assert failing.state == "approved"
    assert failing.jira_issue_key is None
    assert succeeding.state == "exported"
    assert succeeding.jira_issue_key == "EPI-200"


async def test_export_generates_export_ref_and_masks_text_before_jira_fr21(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    item = _StubActionItem(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Contact alice@example.com",
        description="Rotate key sk-secret1234567890",
        state="approved",
        export_ref=None,
    )

    captured: dict[str, Any] = {}

    def _capture_create(cfg: JiraConfig, **kwargs: Any) -> str:
        captured.update(kwargs)
        return "EPI-300"

    monkeypatch.setattr(export_service.jira_client, "create_issue", _capture_create)

    db = _FakeSession()
    await export_service.export_meeting_action_items(
        db=db,  # type: ignore[arg-type]
        meeting_id=meeting_id,
        cfg=_cfg(),
        items=[item],
    )

    assert isinstance(item.export_ref, UUID)
    assert captured["export_ref"] == item.export_ref
    assert "alice@example.com" not in captured["summary"]
    assert "[e-mail masked]" in captured["summary"]
    assert "sk-secret1234567890" not in captured["description"]
    assert "[API key masked]" in captured["description"]


async def test_unexpected_jira_error_is_reported_per_item_and_export_continues_fr36(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    broken = _StubActionItem(
        id=uuid4(), meeting_id=meeting_id, title="Broken", description="d", state="approved",
        export_ref=uuid4(),
    )
    fine = _StubActionItem(
        id=uuid4(), meeting_id=meeting_id, title="Fine", description="d", state="approved",
        export_ref=uuid4(),
    )

    def _create_issue(cfg: JiraConfig, *, summary: str, **kwargs: Any) -> str:
        if summary == "Broken":
            raise RuntimeError("secret-jira-token leaked in an unexpected error")
        return "EPI-50"

    monkeypatch.setattr(export_service.jira_client, "create_issue", _create_issue)

    results = await export_service.export_meeting_action_items(
        _FakeSession(), meeting_id, _cfg(), items=[broken, fine]  # type: ignore[arg-type]
    )

    by_id = {r.item_id: r for r in results}
    assert by_id[broken.id].status == "failed"
    assert by_id[broken.id].error is not None
    assert "secret-jira-token" not in by_id[broken.id].error
    assert broken.state == "approved"
    assert by_id[fine.id] == ExportItemResult(
        item_id=fine.id, status="created", jira_issue_key="EPI-50", error=None
    )


# --- an item changed while its Jira issue was being created (FR-27, FR-28) -------------------
# Items loaded from the database are read again under a row lock before they are marked
# exported. The review page (PATCH /api/items/{id}, WBS-9.1) locks the same row, so an edit that
# lands during the Jira call is seen here and is never overwritten by "exported".


def _approved(meeting_id: UUID, title: str = "Update CI pipeline") -> _StubActionItem:
    return _StubActionItem(
        id=uuid4(), meeting_id=meeting_id, title=title, description="Run ruff.",
        state="approved", export_ref=uuid4(),
    )


def _export_from_db(
    monkeypatch: pytest.MonkeyPatch,
    items: list[_StubActionItem],
    current: Any,
    *,
    key: str = "EPI-7",
) -> list[UUID]:
    """Export ``items`` as if loaded from the DB; the locked re-read returns ``current(item)``."""
    reloaded: list[UUID] = []

    async def _load(db: Any, meeting_id: UUID) -> list[Any]:
        return list(items)

    async def _reload(db: Any, item: Any) -> Any:
        reloaded.append(item.id)
        return current(item)

    monkeypatch.setattr(export_service, "_load_meeting_items", _load)
    monkeypatch.setattr(export_service, "_reload_for_update", _reload)
    monkeypatch.setattr(export_service.jira_client, "create_issue", lambda cfg, **kw: key)
    return reloaded


async def test_unchanged_item_is_reread_under_lock_and_marked_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _approved(uuid4())
    reloaded = _export_from_db(monkeypatch, [item], lambda i: i)

    results = await export_service.export_meeting_action_items(
        _FakeSession(), item.meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert reloaded == [item.id]
    assert results == [
        ExportItemResult(item_id=item.id, status="created", jira_issue_key="EPI-7", error=None)
    ]
    assert item.state == "exported"
    assert item.jira_issue_key == "EPI-7"


async def test_item_set_back_to_pending_during_export_is_not_marked_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _approved(uuid4())
    old_ref = item.export_ref

    def _edited(i: _StubActionItem) -> _StubActionItem:
        i.title, i.state = "Update CI pipeline and docs", "pending"  # PATCH by another user
        return i

    _export_from_db(monkeypatch, [item], _edited)
    db = _FakeSession()

    [result] = await export_service.export_meeting_action_items(
        db, item.meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert result.status == "failed"
    assert result.jira_issue_key is None
    assert result.error is not None
    assert "changed during the export" in result.error
    assert "EPI-7" in result.error  # the issue with the old text, for the user to delete
    assert "Update CI pipeline" not in result.error  # no item text in the error
    assert item.state == "pending"
    assert item.jira_issue_key is None
    # A new export_ref: exporting the edited item later creates a new issue with the new text
    # instead of finding the old issue by its idempotency label (FR-35).
    assert item.export_ref != old_ref
    assert db.commits >= 1


async def test_item_edited_and_approved_again_during_export_is_not_marked_exported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _approved(uuid4())
    old_ref = item.export_ref

    def _edited_and_approved(i: _StubActionItem) -> _StubActionItem:
        i.description = "Run ruff and pytest."  # still approved, but not the text sent to Jira
        return i

    _export_from_db(monkeypatch, [item], _edited_and_approved)

    [result] = await export_service.export_meeting_action_items(
        _FakeSession(), item.meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert result.status == "failed"
    assert item.state == "approved"
    assert item.jira_issue_key is None
    assert item.export_ref != old_ref


async def test_item_deleted_during_export_is_reported_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _approved(uuid4())
    _export_from_db(monkeypatch, [item], lambda i: None)

    [result] = await export_service.export_meeting_action_items(
        _FakeSession(), item.meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert result.status == "failed"
    assert result.error is not None and "EPI-7" in result.error


async def test_item_exported_by_a_parallel_export_keeps_its_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    item = _approved(uuid4())

    def _exported_elsewhere(i: _StubActionItem) -> _StubActionItem:
        i.state, i.jira_issue_key = "exported", "EPI-7"  # same export_ref → same issue (FR-35)
        return i

    _export_from_db(monkeypatch, [item], _exported_elsewhere)

    [result] = await export_service.export_meeting_action_items(
        _FakeSession(), item.meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert result == ExportItemResult(
        item_id=item.id, status="already_exported", jira_issue_key="EPI-7", error=None
    )
    assert item.state == "exported"


async def test_one_changed_item_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meeting_id = uuid4()
    changed, fine = _approved(meeting_id, "Changed"), _approved(meeting_id, "Fine")

    def _current(i: _StubActionItem) -> _StubActionItem:
        if i is changed:
            i.state = "pending"
        return i

    _export_from_db(monkeypatch, [changed, fine], _current)

    results = await export_service.export_meeting_action_items(
        _FakeSession(), meeting_id, _cfg()  # type: ignore[arg-type]
    )

    assert [r.status for r in results] == ["failed", "created"]
    assert fine.state == "exported"
