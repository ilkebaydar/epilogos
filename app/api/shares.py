"""Meeting sharing (FR-41).

Owner: Abdul (WBS-1.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{meeting_id}/shares")` serves `/api/meetings/{meeting_id}/shares`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

Only the owner or an Admin sees and changes who a meeting is shared with. Users the meeting is
shared with read it (with their own role's rights, FR-05) but get 403 here; anybody else gets
404, as for every meeting they cannot see (FR-44).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_meeting_for_user, require_owner_or_admin
from app.db.models import Meeting, MeetingShare, User
from app.schemas.auth import ShareIn, ShareOut

router = APIRouter(tags=["shares"])

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def _managed_meeting(db: AsyncSession, meeting_id: UUID, user: User) -> Meeting:
    meeting = await get_meeting_for_user(db, meeting_id, user)
    require_owner_or_admin(meeting, user)
    return meeting


@router.get("/meetings/{meeting_id}/shares", response_model=list[ShareOut])
async def list_shares(meeting_id: UUID, user: CurrentUser, db: Db) -> list[ShareOut]:
    await _managed_meeting(db, meeting_id, user)
    users = (
        await db.execute(
            select(User)
            .join(MeetingShare, MeetingShare.user_id == User.id)
            .where(MeetingShare.meeting_id == meeting_id)
            .order_by(User.email)
        )
    ).scalars()
    return [ShareOut.from_user(u) for u in users]


@router.post(
    "/meetings/{meeting_id}/shares", status_code=status.HTTP_201_CREATED, response_model=ShareOut
)
async def add_share(meeting_id: UUID, payload: ShareIn, user: CurrentUser, db: Db) -> ShareOut:
    meeting = await _managed_meeting(db, meeting_id, user)
    target = (
        await db.execute(select(User).where(User.email == payload.email))
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered user has this e-mail address",
        )
    if target.id == meeting.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="The owner already has access"
        )
    if await db.get(MeetingShare, (meeting_id, target.id)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The meeting is already shared with them"
        )
    db.add(MeetingShare(meeting_id=meeting_id, user_id=target.id))
    await db.commit()
    return ShareOut.from_user(target)


@router.delete("/meetings/{meeting_id}/shares/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_share(meeting_id: UUID, user_id: UUID, user: CurrentUser, db: Db) -> Response:
    await _managed_meeting(db, meeting_id, user)
    share = await db.get(MeetingShare, (meeting_id, user_id))
    if share is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="The meeting is not shared with them"
        )
    await db.delete(share)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
