"""Review lists and actions for action items and decisions.

Owner: Yunus (WBS-9.1). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/items/{item_id}")` serves `/api/items/{item_id}`.
Contract: docs/CONTRACTS.md §2.6, §2.8. The UI is Abdul's review tab (WBS-9.2, `review.js`).

- Lists (FR-25): `GET /meetings/{id}/items` and `/decisions` for anyone who can open the meeting,
  ordered by id so the page keeps its order between reloads. Decisions have no actions: they are
  never approved or exported (FR-28).
- Actions (FR-26, FR-27): Admins and Members who can open the meeting; Viewers get 403 (FR-05).
  An item the user may not open answers the same 404 as a missing one (FR-44). An `exported` item
  is final (409, AC-51). Approve and reject work from any other state, so a mis-click can be
  undone. An edit that changes an `approved` item sets it back to `pending` (AC-52).
- Edits are masked before they are saved (FR-21): title, description and assignee name go through
  `mask_text`. Jira account ids and issue keys are checked against their format instead.
- A new assignee name sent without a Jira user drops the old Jira user, so the export cannot
  assign the issue to the previous person.
- Each action locks the item row after the access check, so two requests for one item are applied
  one after the other, and nobody who cannot open the meeting can hold the lock.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_meeting_for_user
from app.db.models import ActionItem, Decision, ItemState, User
from app.pipeline.masking import mask_text
from app.schemas.items import ActionItemOut, ActionItemUpdate, DecisionOut

router = APIRouter(tags=["items"])

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

ITEM_NOT_FOUND = "Item not found"
EXPORTED_IS_FINAL = "An exported item cannot be changed."
MASKED_FIELDS = ("title", "description", "assignee_name")
ASSIGNEE_NAME_MAX = 255  # action_items.assignee_name is VARCHAR(255); masking can make text longer


@router.get("/meetings/{meeting_id}/items", response_model=list[ActionItemOut])
async def list_items(meeting_id: UUID, user: CurrentUser, db: Db) -> list[ActionItemOut]:
    await get_meeting_for_user(db, meeting_id, user)
    rows = await db.scalars(
        select(ActionItem).where(ActionItem.meeting_id == meeting_id).order_by(ActionItem.id)
    )
    return [ActionItemOut.model_validate(item) for item in rows]


@router.get("/meetings/{meeting_id}/decisions", response_model=list[DecisionOut])
async def list_decisions(meeting_id: UUID, user: CurrentUser, db: Db) -> list[DecisionOut]:
    await get_meeting_for_user(db, meeting_id, user)
    rows = await db.scalars(
        select(Decision).where(Decision.meeting_id == meeting_id).order_by(Decision.id)
    )
    return [DecisionOut.model_validate(decision) for decision in rows]


async def _item_to_change(db: AsyncSession, item_id: UUID, user: User) -> ActionItem:
    """The item, locked, if the user may change it; 404 / 403 / 409 otherwise."""
    meeting_id = await db.scalar(select(ActionItem.meeting_id).where(ActionItem.id == item_id))
    if meeting_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, ITEM_NOT_FOUND)
    try:
        await get_meeting_for_user(db, meeting_id, user, write=True)
    except HTTPException as error:
        if error.status_code == status.HTTP_404_NOT_FOUND:  # same answer as a missing item
            raise HTTPException(status.HTTP_404_NOT_FOUND, ITEM_NOT_FOUND) from None
        raise
    item = await db.scalar(select(ActionItem).where(ActionItem.id == item_id).with_for_update())
    if item is None:  # deleted in the meantime
        raise HTTPException(status.HTTP_404_NOT_FOUND, ITEM_NOT_FOUND)
    if item.state == ItemState.EXPORTED:
        raise HTTPException(status.HTTP_409_CONFLICT, EXPORTED_IS_FINAL)
    return item


async def _saved(db: AsyncSession, item: ActionItem) -> ActionItemOut:
    await db.flush()
    answer = ActionItemOut.model_validate(item)
    await db.commit()
    return answer


@router.patch("/items/{item_id}", response_model=ActionItemOut)
async def update_item(
    item_id: UUID, body: ActionItemUpdate, user: CurrentUser, db: Db
) -> ActionItemOut:
    item = await _item_to_change(db, item_id, user)
    changes = body.changes()
    for name in MASKED_FIELDS:
        if changes.get(name) is not None:
            changes[name] = mask_text(changes[name]).text
    if len(changes.get("assignee_name") or "") > ASSIGNEE_NAME_MAX:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The assignee name is longer than {ASSIGNEE_NAME_MAX} characters after masking.",
        )
    if "jira_account_id" not in changes and changes.get("assignee_name", item.assignee_name) != (
        item.assignee_name
    ):
        changes["jira_account_id"] = None  # the old Jira user belonged to the old name
    changed = False
    for name, value in changes.items():
        if getattr(item, name) != value:
            setattr(item, name, value)
            changed = True
    if changed and item.state == ItemState.APPROVED:
        item.state = ItemState.PENDING.value
    return await _saved(db, item)


@router.post("/items/{item_id}/approve", response_model=ActionItemOut)
async def approve_item(item_id: UUID, user: CurrentUser, db: Db) -> ActionItemOut:
    item = await _item_to_change(db, item_id, user)
    item.state = ItemState.APPROVED.value
    return await _saved(db, item)


@router.post("/items/{item_id}/reject", response_model=ActionItemOut)
async def reject_item(item_id: UUID, user: CurrentUser, db: Db) -> ActionItemOut:
    item = await _item_to_change(db, item_id, user)
    item.state = ItemState.REJECTED.value
    return await _saved(db, item)
