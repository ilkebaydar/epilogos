"""Inline Jira export service (CONTRACTS §2.6, §2.8, WBS-10.2).

Exports ``approved`` action items of a meeting to Jira Cloud, persisting ``jira_issue_key`` and
setting ``state = "exported"`` per item. Uses ``mask_text`` before sending text to Jira (FR-21).
"""

import logging
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ActionItem as _ActionItemModel
from app.pipeline.masking import mask_text
from app.schemas.jira import ExportItemResult, JiraConfig
from app.services import jira_client
from app.services.jira_client import JiraClientError

logger = logging.getLogger(__name__)

_UNEXPECTED_ERROR = "Unexpected error while creating the Jira issue; try the export again."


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
            results.append(_failed(item.id, str(exc)))
            continue
        except Exception as exc:  # noqa: BLE001 - reported per item, see below
            # One broken item must not hide the results of the others (FR-36). The message of an
            # unknown error may contain request data, so only its type is logged and returned.
            logger.warning("Jira export of one item failed (%s)", exc.__class__.__name__)
            results.append(_failed(item.id, _UNEXPECTED_ERROR))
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


def _failed(item_id: UUID, error: str) -> ExportItemResult:
    return ExportItemResult(item_id=item_id, status="failed", jira_issue_key=None, error=error)


async def _load_meeting_items(db: AsyncSession, meeting_id: UUID) -> list[Any]:
    result = await db.execute(
        select(_ActionItemModel).where(_ActionItemModel.meeting_id == meeting_id)
    )
    return list(result.scalars().all())


async def _commit_if_supported(db: AsyncSession) -> None:
    commit = getattr(db, "commit", None)
    if commit is not None:
        await commit()
