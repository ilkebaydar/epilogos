"""Inline Jira export service (CONTRACTS §2.6, §2.8, WBS-10.2).

Exports ``approved`` action items of a meeting to Jira Cloud, persisting ``jira_issue_key`` and
setting ``state = "exported"`` per item. Uses ``mask_text`` before sending text to Jira (FR-21).

No row lock is held while Jira is called (a call can take several seconds with retries), so the
review page may edit an item meanwhile; an edit sets an approved item back to pending (FR-27).
After the call the row is read again with ``SELECT … FOR UPDATE``, the lock the review endpoints
take too, and it is marked exported only if it is still the approved text that was sent (WBS-12.4).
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
_CHANGED_ERROR = (
    "The item was changed during the export, so it was not marked exported. Jira issue {key} "
    "has the earlier text: delete it in Jira, then export the item again once it is approved."
)
_DELETED_ERROR = (
    "The item was deleted during the export. Jira issue {key} was created for it: delete it in "
    "Jira if it is not needed."
)

# The fields sent to Jira: if one of them changed during the call, the issue is out of date.
_SENT_FIELDS = ("title", "description", "priority", "jira_account_id", "parent_issue_key")


async def export_meeting_action_items(
    db: AsyncSession,
    meeting_id: UUID,
    cfg: JiraConfig,
    *,
    items: Sequence[Any] | None = None,
) -> list[ExportItemResult]:
    """Export approved action items for ``meeting_id`` inline and return per-item results.

    ``items`` is the in-memory test seam of ``app/api/jira.py``; items loaded from the database
    are re-read under a row lock before they are marked exported.
    """
    from_db = items is None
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

        sent = _sent_values(item)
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

        if from_db:
            outcome = await _recheck_under_lock(db, item, sent, issue_key)
            if outcome is not None:
                results.append(outcome)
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


def _sent_values(item: Any) -> tuple[Any, ...]:
    return tuple(getattr(item, name, None) for name in _SENT_FIELDS)


async def _recheck_under_lock(
    db: AsyncSession, item: Any, sent: tuple[Any, ...], issue_key: str
) -> ExportItemResult | None:
    """Lock the item's row and check it is still what was sent; None means "mark it exported".

    The lock is held until the commit that follows, so an edit cannot slip in between this check
    and ``state = "exported"``.
    """
    current = await _reload_for_update(db, item)
    if current is None:
        await _commit_if_supported(db)
        return _failed(item.id, _DELETED_ERROR.format(key=issue_key))
    if current.state == "exported":
        # Another export of the same item finished first; the same export_ref finds the same
        # issue in Jira (FR-35), so its key is the one to report.
        await _commit_if_supported(db)
        return ExportItemResult(
            item_id=current.id,
            status="already_exported",
            jira_issue_key=current.jira_issue_key,
            error=None,
        )
    if current.state != "approved" or _sent_values(current) != sent:
        # The issue in Jira has the old text. A new export_ref makes the next export create a
        # new issue for the new text instead of finding this one by its label.
        current.export_ref = uuid4()
        await _commit_if_supported(db)
        logger.info("Jira export: an item changed during the export and was not marked exported")
        return _failed(current.id, _CHANGED_ERROR.format(key=issue_key))
    return None


async def _reload_for_update(db: AsyncSession, item: Any) -> Any | None:
    """Read the item's current row with ``FOR UPDATE``, refreshing the loaded object."""
    result = await db.execute(
        select(_ActionItemModel)
        .where(_ActionItemModel.id == item.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def _load_meeting_items(db: AsyncSession, meeting_id: UUID) -> list[Any]:
    result = await db.execute(
        select(_ActionItemModel).where(_ActionItemModel.meeting_id == meeting_id)
    )
    return list(result.scalars().all())


async def _commit_if_supported(db: AsyncSession) -> None:
    commit = getattr(db, "commit", None)
    if commit is not None:
        await commit()
