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

Stage runners: ``async def run(ctx: StageContext) -> StageResult``. ``STUB_RUNNERS`` are
placeholders; Yunus replaces them with the real modules in WBS-3.4 by passing other runners or
by changing ``DEFAULT_RUNNERS``.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Checkpoint, Job, Meeting
from app.db.session import worker_session
from app.workers.celery_app import celery_app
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

    stages = stages_for_mode(meeting.inference_mode)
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
                if after_failure(job.stage_attempts, stage) == "retry":
                    continue
                job.status = "failed"
                job.failed_stage = stage
                # Only the error type: a message may quote transcript text.
                job.error_message = (
                    f"{stage} failed after {MAX_ATTEMPTS} attempts ({type(exc).__name__})."
                )
                await db.commit()
                return job.status
            await _save_checkpoint(db, job.id, stage, result.checkpoint)
            ctx.checkpoints[stage] = result.checkpoint
            ctx.carried[stage] = result.carry
            break

    job.status = "completed"
    await db.commit()
    return job.status


async def _process(job_id: uuid.UUID) -> str:
    async with worker_session() as db:
        return await run_job(db, job_id)


@celery_app.task(name="app.workers.tasks.process_job")
def process_job(job_id: str) -> str:
    """Celery entry point: sync, so it runs the async chain in its own event loop."""
    return asyncio.run(_process(uuid.UUID(job_id)))
