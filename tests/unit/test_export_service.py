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
