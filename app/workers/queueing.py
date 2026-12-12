"""Processing order and queue position, in one place (Enes, WBS-3.2; CONTRACTS §2.7).

- ``next_job(db)``: the job the worker takes next. Interrupted jobs first, then ``queued`` jobs,
  each group by ``queue_seq`` (FR-10, FR-46).
- ``queue_position(db, job)``: 1-based place of a ``queued`` job; 1 = taken next (AC-08). The job
  being processed is not counted. None if the job is not waiting.
- ``recover_interrupted(db)``: run once when the worker starts. A job still in a running stage was
  interrupted; that attempt counts (FR-45). After a 4th attempt the job fails with
  ``failed_stage``, otherwise it is resumed (AC-55, AC-56).

The rules themselves live in ``stages.py``; this module applies them to the ``jobs`` table.
Callers commit: these functions only flush.

Note on ``queue_position``: while the worker is down, interrupted jobs also wait ahead of the
queue but are not counted, because a running status cannot tell "interrupted" from "being
processed". Positions are exact again once the worker has started.
"""

import uuid

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Job
from app.workers.stages import MAX_ATTEMPTS, RUNNING_STATUSES, on_worker_start

QUEUED = "queued"


async def next_job(db: AsyncSession) -> Job | None:
    """The next job to process, locked so a second worker would skip it."""
    interrupted_first = case((Job.status.in_(RUNNING_STATUSES), 0), else_=1)
    query = (
        select(Job)
        .where(Job.status.in_((*RUNNING_STATUSES, QUEUED)))
        .order_by(interrupted_first, Job.queue_seq)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    return (await db.execute(query)).scalar_one_or_none()


async def queue_position(db: AsyncSession, job: Job) -> int | None:
    """1-based position among waiting (``queued``) jobs; None if ``job`` is not waiting."""
    if job.status != QUEUED:
        return None
    ahead_or_same = select(func.count()).where(
        Job.status == QUEUED, Job.queue_seq <= job.queue_seq
    )
    return int(await db.scalar(ahead_or_same))


async def recover_interrupted(db: AsyncSession) -> list[uuid.UUID]:
    """Fail interrupted jobs that used their last attempt; return the ids of the others, in the
    order they will be processed."""
    query = (
        select(Job)
        .where(Job.status.in_(RUNNING_STATUSES))
        .order_by(Job.queue_seq)
        .with_for_update()
    )
    resumed: list[uuid.UUID] = []
    for job in (await db.execute(query)).scalars():
        if on_worker_start(job.status, job.stage_attempts) == "failed":
            job.failed_stage = job.status
            job.error_message = (
                f"Interrupted during {job.status} on attempt {MAX_ATTEMPTS} of {MAX_ATTEMPTS}."
            )
            job.status = "failed"
        else:
            resumed.append(job.id)
    await db.flush()
    return resumed
