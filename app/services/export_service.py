"""Inline Jira export service (CONTRACTS §2.6, §2.8, WBS-10.2).

Exports ``approved`` action items of a meeting to Jira Cloud, persisting ``jira_issue_key`` and
setting ``state = "exported"`` per item. Uses ``mask_text`` before sending text to Jira (FR-21).
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

try:
    from app.pipeline.masking import mask_text  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - fallback until WBS-7.1 lands
    from dataclasses import dataclass

    @dataclass
    class _MaskResult:
        text: str
        counts: dict[str, int]

    import re as _re

    def mask_text(text: str) -> _MaskResult:
        masked, email_n = _re.subn(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[e-mail masked]", text)
        masked, key_n = _re.subn(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[API key masked]", masked)
        return _MaskResult(
            text=masked,
            counts={"email": email_n, "api_key": key_n, "token": 0, "password": 0},
        )
from app.schemas.jira import ExportItemResult, JiraConfig
from app.services import jira_client
from app.services.jira_client import JiraClientError

try:
    from app.db.models import ActionItem as _ActionItemModel  # type: ignore[attr-defined]
except ImportError:  # pragma: no cover - fallback until WBS-1.1 lands
    _ActionItemModel = None


async def export_meeting_action_items(
    db: AsyncSession,
    meeting_id: UUID,
    cfg: JiraConfig,
    *,
    items: Sequence[Any] | None = None,
) -> list[ExportItemResult]:
    """Export approved action items for ``meeting_id`` inline and return per-item results."""
    target_items = list(items) if items is not None else await _load_meeting_items(db, meeting_id)
    results: list[ExportItemResult] = []

    for item in target_items:
        if item.state == "exported":
            results.append(
                ExportItemResult(
                    item_id=item.id,
                    status="already_exported",
                    jira_issue_key=item.jira_issue_key,
                    error=None,
                )
            )
            continue

        if item.state != "approved":
            continue

        if getattr(item, "export_ref", None) is None:
            item.export_ref = uuid4()
            await _commit_if_supported(db)

        masked_summary = mask_text(item.title).text
        masked_description = mask_text(item.description).text

        try:
            issue_key = await run_in_threadpool(
                jira_client.create_issue,
                cfg,
                summary=masked_summary,
                description=masked_description,
                priority=item.priority or "Medium",
                assignee_account_id=getattr(item, "jira_account_id", None),
                parent_key=getattr(item, "parent_issue_key", None),
                export_ref=item.export_ref,
            )
        except JiraClientError as exc:
            results.append(
                ExportItemResult(
                    item_id=item.id,
                    status="failed",
                    jira_issue_key=None,
                    error=str(exc),
                )
            )
            continue

        item.jira_issue_key = issue_key
        item.state = "exported"
        await _commit_if_supported(db)
        results.append(
            ExportItemResult(
                item_id=item.id,
                status="created",
                jira_issue_key=issue_key,
                error=None,
            )
        )

    return results


async def _load_meeting_items(db: AsyncSession, meeting_id: UUID) -> list[Any]:
    if _ActionItemModel is None:
        return []
    result = await db.execute(
        select(_ActionItemModel).where(_ActionItemModel.meeting_id == meeting_id)
    )
    return list(result.scalars().all())


async def _commit_if_supported(db: AsyncSession) -> None:
    commit = getattr(db, "commit", None)
    if commit is not None:
        await commit()
