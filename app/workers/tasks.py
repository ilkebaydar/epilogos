"""The processing chain (Enes, WBS-3.2; CONTRACTS §2.7).

``process_job(job_id)`` is the Celery task. It runs ``run_job`` in a fresh event loop with
``worker_session()``. ``run_job`` applies the rules of ``stages.py`` to one job:

- stages in order for the meeting's inference mode; ``jobs.status`` is set (and committed) before
  each stage, so the progress page and the worker-start check see it (FR-11, FR-45);
- each attempt is counted in ``stage_attempts``; a failed stage is retried until its 4th attempt,
  then the job is ``failed`` with ``failed_stage`` (FR-13, AC-09, AC-10);
- after each stage its checkpoint is saved; the runner decides what goes in it and must never put
  unmasked text there (FR-45). On resume the chain starts after the last resume point (AC-53,
  AC-54).

Dispatching (FR-10, FR-46): the order lives in the database, not in the Celery queue. When the
worker starts it runs ``start_worker`` (interrupted jobs, AC-55, AC-56) and sends
``process_next``, which runs ``drain_queue``: take ``next_job`` and run it, until nothing waits.
After an upload the API calls ``kick_worker()``. Extra ``process_next`` messages are harmless:
the worker runs one task at a time and a drain with nothing waiting does nothing.

Stage runners: ``async def run(ctx: StageContext) -> StageResult``. The Celery entry points
pass the real stages (``runners.PIPELINE_RUNNERS``, WBS-3.4); ``run_job`` and ``drain_queue``
called without ``runners`` keep using ``STUB_RUNNERS`` (``DEFAULT_RUNNERS``).
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from celery.signals import worker_ready
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Checkpoint, Job, Meeting
from app.db.session import worker_session
from app.workers.celery_app import PROCESS_NEXT_TASK, celery_app
from app.workers.errors import failure_message, log_failed_attempt
from app.workers.queueing import next_job, recover_interrupted
from app.workers.stages import (
    MAX_ATTEMPTS,
    STAGES,
    after_failure,
    resume_stage,
    stages_for_mode,
    start_attempt,
)

FINISHED = ("completed", "failed")


@dataclass
class StageContext:
    """What a stage runner gets. ``carried``: in-memory results of stages run in this call
    (may hold unmasked text, never stored). ``checkpoints``: saved stage outputs."""

    db: AsyncSession
    job: Job
    meeting: Meeting
    carried: dict[str, Any] = field(default_factory=dict)
    checkpoints: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StageResult:
    """``checkpoint``: saved in ``checkpoints.output`` (no unmasked text). ``carry``: passed on
    in memory to the later stages."""

    checkpoint: Any = None
    carry: Any = None


Runner = Callable[[StageContext], Awaitable[StageResult]]


def _stub(stage: str) -> Runner:
    async def run(ctx: StageContext) -> StageResult:
        if stage == "transcribing":  # raw text: never in a checkpoint
            return StageResult(checkpoint=None, carry=[])
        return StageResult(checkpoint={"stub": True}, carry=[])

    return run


STUB_RUNNERS: dict[str, Runner] = {stage: _stub(stage) for stage in STAGES}
DEFAULT_RUNNERS: Mapping[str, Runner] = STUB_RUNNERS


async def _saved_checkpoints(db: AsyncSession, job_id: uuid.UUID) -> dict[str, Any]:
    rows = await db.execute(
        select(Checkpoint.stage, Checkpoint.output).where(Checkpoint.job_id == job_id)
    )
    return {stage: output for stage, output in rows.all()}


async def _save_checkpoint(db: AsyncSession, job_id: uuid.UUID, stage: str, output: Any) -> None:
    query = insert(Checkpoint).values(id=uuid.uuid4(), job_id=job_id, stage=stage, output=output)
    query = query.on_conflict_do_update(
        index_elements=[Checkpoint.job_id, Checkpoint.stage], set_={"output": output}
    )
    await db.execute(query)


async def run_job(
    db: AsyncSession, job_id: uuid.UUID, *, runners: Mapping[str, Runner] | None = None
) -> str:
    """Run (or resume) one job to ``completed`` or ``failed``; return its final status."""
    runners = runners or DEFAULT_RUNNERS
    job = await db.get(Job, job_id)
    if job is None:
        raise LookupError(f"job {job_id} not found")
    if job.status in FINISHED:
        return job.status
    meeting = (await db.execute(select(Meeting).where(Meeting.id == job.meeting_id))).scalar_one()

    # WBS-12.4: cloud mode runs diarizing when the speakers come from DIARIZATION_URL.
    stages = stages_for_mode(
        meeting.inference_mode, remote_diarization=get_settings().remote_diarization
    )
    checkpoints = await _saved_checkpoints(db, job.id)
    first = resume_stage(checkpoints, stages)
    ctx = StageContext(db=db, job=job, meeting=meeting, checkpoints=checkpoints)

    for stage in stages[stages.index(first):] if first != "completed" else []:
        while True:
            job.stage_attempts = start_attempt(job.stage_attempts, stage)
            job.status = stage
            await db.commit()
            try:
                result = await runners[stage](ctx)
            except Exception as exc:  # noqa: BLE001 - any stage error counts as a failed attempt
                await db.rollback()
                await db.refresh(job)
                retry = after_failure(job.stage_attempts, stage) == "retry"
                # The detail goes to the worker log (masked); the job keeps only the type.
                log_failed_attempt(
                    job.id, stage, exc, attempt=job.stage_attempts[stage], final=not retry
                )
                if retry:
                    continue
                job.status = "failed"
                job.failed_stage = stage
                job.error_message = failure_message(stage, exc, attempts=MAX_ATTEMPTS)
                await db.commit()
                return job.status
            await _save_checkpoint(db, job.id, stage, result.checkpoint)
            ctx.checkpoints[stage] = result.checkpoint
            ctx.carried[stage] = result.carry
            break

    job.status = "completed"
    await db.commit()
    return job.status


async def drain_queue(
    db: AsyncSession, *, runners: Mapping[str, Runner] | None = None
) -> list[uuid.UUID]:
    """Run waiting jobs one by one in processing order until none is left; return their ids."""
    done: list[uuid.UUID] = []
    while (job := await next_job(db)) is not None:
        await run_job(db, job.id, runners=runners)
        done.append(job.id)
    return done


async def start_worker(db: AsyncSession) -> list[uuid.UUID]:
    """Worker start: fail interrupted jobs that used their last attempt, keep the others for
    ``drain_queue`` (which takes them first). Returns the ids that will be resumed."""
    resumed = await recover_interrupted(db)
    await db.commit()
    return resumed


def pipeline_runners() -> Mapping[str, Runner]:
    """The real stages (Yunus, WBS-3.4). Imported here because ``runners`` imports this module."""
    from app.workers.runners import PIPELINE_RUNNERS

    return PIPELINE_RUNNERS


async def _process(job_id: uuid.UUID) -> str:
    async with worker_session() as db:
        return await run_job(db, job_id, runners=pipeline_runners())


@celery_app.task(name="app.workers.tasks.process_job")
def process_job(job_id: str) -> str:
    """Celery entry point: sync, so it runs the async chain in its own event loop."""
    return asyncio.run(_process(uuid.UUID(job_id)))


async def _drain() -> list[uuid.UUID]:
    async with worker_session() as db:
        return await drain_queue(db, runners=pipeline_runners())


async def _recover() -> list[uuid.UUID]:
    async with worker_session() as db:
        return await start_worker(db)


@celery_app.task(name=PROCESS_NEXT_TASK)
def process_next() -> list[str]:
    """Celery entry point: run every waiting job in order."""
    return [str(job_id) for job_id in asyncio.run(_drain())]


@worker_ready.connect
def on_worker_ready(**_signal: Any) -> None:
    """Interrupted jobs first (FR-45, FR-46), then everything that waits."""
    asyncio.run(_recover())
    process_next.delay()
