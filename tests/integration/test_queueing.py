"""WBS-3.2: processing order, queue position and worker-start handling (CONTRACTS §2.7).

FR-10, FR-13, FR-45, FR-46; AC-08 (queue positions), AC-55 and AC-56 (interrupted jobs).
"""

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job, Meeting, Role, User
from app.workers.queueing import next_job, queue_position, recover_interrupted


async def _job(
    db: AsyncSession, status: str = "queued", stage_attempts: dict[str, int] | None = None
) -> Job:
    """A job on a new meeting. Each flush draws the next `queue_seq`, so call order = FIFO order."""
    role_id = (await db.execute(select(Role.id).where(Role.name == "Member"))).scalar_one()
    owner = User(email=f"{uuid4().hex[:10]}@example.com", password_hash="x", role_id=role_id)
    db.add(owner)
    await db.flush()
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode="stub")
    db.add(meeting)
    await db.flush()
    job = Job(meeting_id=meeting.id, status=status, stage_attempts=stage_attempts or {})
    db.add(job)
    await db.flush()
    return job


# --- next_job (FR-10, FR-46) ----------------------------------------------------------------


async def test_next_job_is_none_when_nothing_waits(db: AsyncSession) -> None:
    await _job(db, "completed")
    await _job(db, "failed")
    assert await next_job(db) is None


async def test_next_job_takes_queued_jobs_in_upload_order(db: AsyncSession) -> None:
    first = await _job(db)
    await _job(db)
    assert (await next_job(db)).id == first.id


async def test_next_job_takes_an_interrupted_job_before_older_queued_jobs(
    db: AsyncSession,
) -> None:
    await _job(db)
    interrupted = await _job(db, "masking", {"preprocessing": 1, "transcribing": 1, "masking": 1})
    assert (await next_job(db)).id == interrupted.id


async def test_next_job_orders_interrupted_jobs_by_queue_seq(db: AsyncSession) -> None:
    older = await _job(db, "transcribing", {"preprocessing": 1, "transcribing": 1})
    await _job(db, "preprocessing", {"preprocessing": 1})
    assert (await next_job(db)).id == older.id


# --- queue_position (AC-08) -----------------------------------------------------------------


async def test_one_job_processing_and_two_uploads_give_positions_1_and_2_ac08(
    db: AsyncSession,
) -> None:
    processing = await _job(db, "transcribing", {"preprocessing": 1, "transcribing": 1})
    second = await _job(db)
    third = await _job(db)
    assert await queue_position(db, processing) is None  # not waiting: being processed
    assert await queue_position(db, second) == 1
    assert await queue_position(db, third) == 2


async def test_queue_position_ignores_finished_jobs(db: AsyncSession) -> None:
    await _job(db, "completed")
    await _job(db, "failed")
    waiting = await _job(db)
    assert await queue_position(db, waiting) == 1


async def test_finished_jobs_have_no_queue_position(db: AsyncSession) -> None:
    assert await queue_position(db, await _job(db, "completed")) is None
    assert await queue_position(db, await _job(db, "failed")) is None


async def test_a_resubmitted_job_goes_to_the_back_of_the_queue(db: AsyncSession) -> None:
    from app.db.models.job import JOB_QUEUE_SEQ

    resubmitted = await _job(db, "failed")
    waiting = await _job(db)
    resubmitted.status = "queued"
    resubmitted.queue_seq = await db.scalar(JOB_QUEUE_SEQ.next_value())
    await db.flush()
    assert await queue_position(db, waiting) == 1
    assert await queue_position(db, resubmitted) == 2


# --- recover_interrupted: worker start (FR-45, AC-55, AC-56) --------------------------------


async def test_an_interrupted_job_with_attempts_left_is_resumed(db: AsyncSession) -> None:
    job = await _job(db, "transcribing", {"preprocessing": 1, "transcribing": 2})
    assert await recover_interrupted(db) == [job.id]
    await db.refresh(job)
    assert job.status == "transcribing"
    assert job.failed_stage is None


async def test_an_interrupted_fourth_attempt_fails_the_job(db: AsyncSession) -> None:
    job = await _job(db, "masking", {"preprocessing": 1, "transcribing": 1, "masking": 4})
    assert await recover_interrupted(db) == []
    await db.refresh(job)
    assert job.status == "failed"
    assert job.failed_stage == "masking"
    assert job.error_message


async def test_worker_start_leaves_queued_and_finished_jobs_alone(db: AsyncSession) -> None:
    jobs = [await _job(db), await _job(db, "completed"), await _job(db, "failed")]
    assert await recover_interrupted(db) == []
    for job in jobs:
        await db.refresh(job)
    assert [j.status for j in jobs] == ["queued", "completed", "failed"]


async def test_worker_start_returns_resumed_jobs_in_processing_order(db: AsyncSession) -> None:
    older = await _job(db, "extracting", {"extracting": 1})
    newer = await _job(db, "preprocessing", {"preprocessing": 3})
    assert await recover_interrupted(db) == [older.id, newer.id]
