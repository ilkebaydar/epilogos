"""Job status and queue position (Yunus, WBS-3.3); re-submit (Enes, WBS-3.2).

Owner: Yunus + Enes. Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{meeting_id}/job")` serves `/api/meetings/{meeting_id}/job`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

Status (FR-11, AC-07, AC-08): anyone who can open the meeting (Viewers too) reads its job: status,
attempts per stage, failed stage and error, the saved checkpoints, and the queue position, which
comes from `queue_position(db, job)` in `app/workers/queueing.py` and is not computed here.

Re-submit (FR-14, AC-10): any Admin or Member who can open the meeting may re-submit its `failed`
job. The job goes to the back of the queue with four new attempts per stage and continues after
its last checkpoint. Without the recording (deleted, FR-42, or lost with a temporary disk) that is
only possible when the masked transcript is already saved; otherwise the answer asks for a new
upload.
"""

import logging
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_meeting_for_user
from app.core.config import get_settings
from app.db.models import JOB_QUEUE_SEQ, Checkpoint, Job, MediaFile, MediaKind, Meeting, User
from app.schemas.jobs import JobStatusOut
from app.workers.celery_app import kick_worker
from app.workers.queueing import QUEUED, queue_position
from app.workers.stages import STAGES, stages_for_mode

router = APIRouter(tags=["jobs"])
logger = logging.getLogger(__name__)


async def _saved_stages(db: AsyncSession, job_id: UUID) -> list[str]:
    """Stages with a saved checkpoint. `transcribing` and `diarizing` leave an empty row, because
    unmasked text is never saved (FR-45); those do not count."""
    rows = await db.execute(
        select(Checkpoint.stage, Checkpoint.output).where(Checkpoint.job_id == job_id)
    )
    saved = {stage for stage, output in rows if output is not None}
    return [stage for stage in STAGES if stage in saved]


def _job_stages(meeting: Meeting) -> list[str]:
    """The stages this meeting's job runs: cloud mode diarizes only with the remote service."""
    remote = get_settings().remote_diarization
    return stages_for_mode(meeting.inference_mode, remote_diarization=remote)


async def _require_recording(db: AsyncSession, meeting_id: UUID) -> None:
    """409 unless the original recording is still there: its row and the file on the disk."""
    path = await db.scalar(
        select(MediaFile.storage_path).where(
            MediaFile.meeting_id == meeting_id, MediaFile.kind == MediaKind.ORIGINAL
        )
    )
    if path is None:
        reason = "The recording was deleted"
    elif not await run_in_threadpool(Path(path).is_file):
        reason = "The recording is no longer on the server"
    else:
        return
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"{reason}, so this job cannot run again. Upload it as a new meeting.",
    )


@router.get("/meetings/{meeting_id}/job", response_model=JobStatusOut)
async def get_job_status(
    meeting_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobStatusOut:
    meeting = await get_meeting_for_user(db, meeting_id, user)
    job = await db.scalar(select(Job).where(Job.meeting_id == meeting_id))
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This meeting has no processing job.")
    return JobStatusOut.from_job(
        job,
        queue_position=await queue_position(db, job),
        checkpoint_stages=await _saved_stages(db, job.id),
        stages=_job_stages(meeting),
    )


@router.post(
    "/meetings/{meeting_id}/job/resubmit",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=JobStatusOut,
)
async def resubmit_job(
    meeting_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobStatusOut:
    meeting = await get_meeting_for_user(db, meeting_id, user, write=True)
    # Locked, so of two clicks at the same time only the first one finds a failed job.
    job = await db.scalar(select(Job).where(Job.meeting_id == meeting_id).with_for_update())
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This meeting has no processing job.")
    if job.status != "failed":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a failed job can be re-submitted; this one is {job.status}.",
        )
    checkpoints = await _saved_stages(db, job.id)
    if "masking" not in checkpoints:
        await _require_recording(db, meeting_id)

    job.status = QUEUED
    job.failed_stage = None
    job.error_message = None
    job.stage_attempts = {}
    job.queue_seq = await db.scalar(JOB_QUEUE_SEQ.next_value())
    await db.flush()
    await db.refresh(job)
    answer = JobStatusOut(
        status=job.status,
        failed_stage=job.failed_stage,
        stage_attempts=job.stage_attempts,
        queue_position=await queue_position(db, job),
        error_message=job.error_message,
        updated_at=job.updated_at,
        checkpoints=checkpoints,
        stages=_job_stages(meeting),
    )
    await db.commit()

    try:
        # send_task blocks: run it off the event loop, so a slow broker never stalls requests.
        await run_in_threadpool(kick_worker)
    except Exception:  # noqa: BLE001 - the job is saved; the worker takes it at its next start
        logger.warning("Could not notify the worker; job %s stays queued.", job.id)
    return answer
