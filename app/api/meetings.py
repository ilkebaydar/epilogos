"""Meetings: upload and delete (Enes, WBS-2.1); list and detail (Yunus, WBS-3.3).

Owner: Enes + Yunus. Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings")` serves `/api/meetings`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

Upload (FR-07–FR-10): Admins and Members only. The title and the file name are checked before
anything is stored; the file is streamed to `MEDIA_DIR/<meeting id>/original.<fmt>` and stops at
the size limit; then Furkan's `probe` checks format and duration. Every rejection names its rule
(AC-06, AC-49) and leaves nothing behind. Then the meeting, its media file and a `queued` job are
created, and the worker is told (`kick_worker`, a `process_next` message). If the broker cannot be reached the upload still
succeeds: the job waits in the database and the worker takes it at its next start.

List and detail (FR-37, FR-44, NFR-18): the list holds the meetings the user owns or that are
shared with them; an Admin sees all of them. The detail goes through `get_meeting_for_user`, so a
meeting the user may not open answers the same 404 as one that does not exist. Both return the
same `MeetingOut`, newest upload first in the list; `has_recording` means the original file is
still stored (FR-42 deletes it).

Delete (FR-42, FR-43, NFR-20): owner or Admin (`get_meeting_for_user` + `require_owner_or_admin`).
The rows are removed first, then the files on disk, so a failed commit never loses files that
the database still points to. Neither the recording nor the meeting can be deleted while its job is
waiting or running (409): the worker still reads and writes those files.
"""

import logging
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import Row, Select, delete, exists, func, or_, select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    MEETING_NOT_FOUND,
    get_current_user,
    get_db,
    get_meeting_for_user,
    require_owner_or_admin,
    require_role,
    role_name,
)
from app.core.config import get_settings
from app.db.models import (
    ActionItem,
    Decision,
    Job,
    JobStatus,
    MediaFile,
    MediaKind,
    Meeting,
    MeetingShare,
    RoleName,
    User,
)
from app.pipeline.preprocess import probe
from app.schemas.meetings import MeetingOut
from app.services.uploads import (
    UploadLimits,
    UploadRejected,
    check_extension,
    check_title,
    media_path,
    probe_and_check,
    remove_media_files,
    resolve_meeting_date,
    save_upload,
)
from app.workers.celery_app import celery_app

router = APIRouter(tags=["meetings"])
logger = logging.getLogger(__name__)

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
Uploader = Annotated[User, Depends(require_role(RoleName.ADMIN, RoleName.MEMBER))]

FINISHED_JOB = ("completed", "failed")
PROCESS_NEXT_TASK = "app.workers.tasks.process_next"  # WBS-3.2: drains the queue in order


def kick_worker() -> None:
    """Tell the worker a job waits. Sent by task name, so the API does not import the worker
    code; the order still comes from the database (`queue_seq`), not from this message."""
    celery_app.send_task(PROCESS_NEXT_TASK)


def _meeting_folder(meeting_id: UUID) -> Path:
    return Path(get_settings().media_dir) / str(meeting_id)


def _remove_meeting_files(meeting_id: UUID, paths: list[Path]) -> None:
    """NFR-20: the stored files, and the meeting's folder with anything the pipeline left there.
    What cannot be removed is logged (by `remove_media_files` and here), not hidden."""
    remove_media_files(paths)
    folder = _meeting_folder(meeting_id)
    shutil.rmtree(folder, ignore_errors=True)
    if folder.exists():
        logger.error("Could not remove all files in %s", folder)


async def _ensure_job_finished(db: AsyncSession, meeting_id: UUID, message: str) -> None:
    """409 while the worker may still read or write the meeting's files. The job row is locked
    until commit, so the worker cannot pick the job up between this check and the delete."""
    job_status = await db.scalar(
        select(Job.status).where(Job.meeting_id == meeting_id).with_for_update()
    )
    if job_status is not None and job_status not in FINISHED_JOB:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


@router.post("/meetings", status_code=status.HTTP_201_CREATED, response_model=MeetingOut)
async def upload_meeting(
    user: Uploader,
    db: Db,
    file: Annotated[UploadFile, File()],
    title: Annotated[str | None, Form()] = None,
    meeting_date: Annotated[date | None, Form()] = None,
    speaker_count_hint: Annotated[int | None, Form(ge=1, le=20)] = None,
) -> MeetingOut:
    settings = get_settings()
    limits = UploadLimits.from_settings(settings)
    meeting_id = uuid4()
    try:
        clean_title = check_title(title)
        fmt = check_extension(file.filename)
        dest = media_path(Path(settings.media_dir), meeting_id, fmt)
        try:
            size = await save_upload(file, dest, max_bytes=limits.max_bytes)
            info = await run_in_threadpool(probe_and_check, dest, limits, probe=probe)
        except BaseException:
            _remove_meeting_files(meeting_id, [dest])
            raise
    except UploadRejected as rejected:
        raise HTTPException(status_code=rejected.status_code, detail=rejected.message) from None

    uploaded_at = datetime.now(UTC)
    meeting = Meeting(
        id=meeting_id,
        owner_id=user.id,
        title=clean_title,
        uploaded_at=uploaded_at,
        meeting_date=resolve_meeting_date(meeting_date, uploaded_at),
        speaker_count_hint=speaker_count_hint,
        inference_mode=settings.inference_mode,
    )
    job = Job(meeting_id=meeting_id)
    db.add(meeting)
    db.add(
        MediaFile(
            meeting_id=meeting_id,
            kind="original",
            storage_path=str(dest),
            format=info.format,
            size_bytes=size,
            duration_s=info.duration_s,
        )
    )
    db.add(job)
    try:
        await db.commit()
    except (IntegrityError, DataError):
        # Refused by PostgreSQL, so nothing was saved: the file has no row and can go. Any other
        # error (a lost connection, a cancelled request) may come after a COMMIT that succeeded;
        # then the file is kept, because a saved job would need it.
        _remove_meeting_files(meeting_id, [dest])
        raise

    try:
        # send_task blocks: run it off the event loop, so a slow broker never stalls requests.
        await run_in_threadpool(kick_worker)
    except Exception:  # noqa: BLE001 - the job is saved; the worker takes it at its next start
        logger.warning("Could not notify the worker; job %s stays queued.", job.id)

    return MeetingOut(
        id=meeting.id,
        title=meeting.title,
        meeting_date=meeting.meeting_date,
        uploaded_at=meeting.uploaded_at,
        owner_email=user.email,
        inference_mode=meeting.inference_mode,
        job_status=job.status,
        has_recording=True,
        action_item_count=0,
        decision_count=0,
    )


async def _managed_meeting(db: AsyncSession, meeting_id: UUID, user: User) -> Meeting:
    meeting = await get_meeting_for_user(db, meeting_id, user)
    require_owner_or_admin(meeting, user)
    return meeting


@router.delete("/meetings/{meeting_id}/recording", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording(meeting_id: UUID, user: CurrentUser, db: Db) -> Response:
    """FR-42: remove the recording and any audio extracted from it; the meeting stays."""
    await _managed_meeting(db, meeting_id, user)
    await _ensure_job_finished(
        db, meeting_id, "The recording is still being processed; delete it after processing ends."
    )
    files = (
        (await db.execute(select(MediaFile).where(MediaFile.meeting_id == meeting_id)))
        .scalars()
        .all()
    )
    if not files:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This meeting has no recording."
        )
    paths = [Path(f.storage_path) for f in files]
    await db.execute(delete(MediaFile).where(MediaFile.meeting_id == meeting_id))
    await db.commit()
    _remove_meeting_files(meeting_id, paths)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/meetings/{meeting_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_meeting(meeting_id: UUID, user: CurrentUser, db: Db) -> Response:
    """FR-43: the meeting and everything linked to it (database cascade) and its files. Issues
    already created in Jira are not touched."""
    await _managed_meeting(db, meeting_id, user)
    await _ensure_job_finished(
        db, meeting_id, "The meeting is still being processed; delete it after processing ends."
    )
    paths = [
        Path(p)
        for p in (
            await db.execute(
                select(MediaFile.storage_path).where(MediaFile.meeting_id == meeting_id)
            )
        ).scalars()
    ]
    await db.execute(delete(Meeting).where(Meeting.id == meeting_id))
    await db.commit()
    _remove_meeting_files(meeting_id, paths)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _meeting_out_query() -> Select:
    """Meetings with what `MeetingOut` adds to the row: owner e-mail, job status, whether the
    recording is still stored, and the item and decision counts."""
    items = select(func.count(ActionItem.id)).where(ActionItem.meeting_id == Meeting.id)
    decisions = select(func.count(Decision.id)).where(Decision.meeting_id == Meeting.id)
    recording = exists().where(
        MediaFile.meeting_id == Meeting.id, MediaFile.kind == MediaKind.ORIGINAL
    )
    return (
        select(
            Meeting,
            User.email,
            Job.status,
            recording,
            items.scalar_subquery(),
            decisions.scalar_subquery(),
        )
        .join(User, User.id == Meeting.owner_id)
        .outerjoin(Job, Job.meeting_id == Meeting.id)
    )


def _meeting_out(row: Row) -> MeetingOut:
    meeting, owner_email, job_status, has_recording, item_count, decision_count = row
    return MeetingOut.from_meeting(
        meeting,
        owner_email=owner_email,
        # The upload creates the job in the same commit as the meeting. Without one nothing will
        # ever process the meeting, so it is shown as failed rather than waiting forever.
        job_status=job_status or JobStatus.FAILED,
        has_recording=has_recording,
        action_item_count=item_count,
        decision_count=decision_count,
    )


@router.get("/meetings", response_model=list[MeetingOut])
async def list_meetings(user: CurrentUser, db: Db) -> list[MeetingOut]:
    """FR-37: owned and shared meetings; an Admin sees all (AC-27, AC-30, AC-31, AC-33)."""
    query = _meeting_out_query()
    if role_name(user) != RoleName.ADMIN:
        shared = exists().where(
            MeetingShare.meeting_id == Meeting.id, MeetingShare.user_id == user.id
        )
        query = query.where(or_(Meeting.owner_id == user.id, shared))
    rows = await db.execute(query.order_by(Meeting.uploaded_at.desc(), Meeting.id))
    return [_meeting_out(row) for row in rows]


@router.get("/meetings/{meeting_id}", response_model=MeetingOut)
async def get_meeting(meeting_id: UUID, user: CurrentUser, db: Db) -> MeetingOut:
    """One meeting the user may open; otherwise 404 (FR-44, AC-30)."""
    await get_meeting_for_user(db, meeting_id, user)
    query = _meeting_out_query().where(Meeting.id == meeting_id)
    row = (await db.execute(query)).one_or_none()
    if row is None:  # deleted after the access check
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=MEETING_NOT_FOUND)
    return _meeting_out(row)
