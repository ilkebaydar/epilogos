"""WBS-3.2: the processing chain on PostgreSQL (CONTRACTS §2.7).

FR-10–FR-13, FR-45; AC-09 (attempts), AC-10 (failed stage), AC-53 and AC-54 (resume).
Stages are fakes here; ``run_job`` takes the stage runners as an argument.
"""

from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Checkpoint, Job, Meeting, Role, User
from app.workers.stages import STAGES
from app.workers.tasks import (
    STUB_RUNNERS,
    StageContext,
    StageResult,
    drain_queue,
    run_job,
    start_worker,
)


async def _job(
    db: AsyncSession,
    *,
    mode: str = "stub",
    status: str = "queued",
    stage_attempts: dict[str, int] | None = None,
    checkpoints: dict[str, Any] | None = None,
) -> Job:
    role_id = (await db.execute(select(Role.id).where(Role.name == "Member"))).scalar_one()
    owner = User(email=f"{uuid4().hex[:10]}@example.com", password_hash="x", role_id=role_id)
    db.add(owner)
    await db.flush()
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode=mode)
    db.add(meeting)
    await db.flush()
    job = Job(meeting_id=meeting.id, status=status, stage_attempts=stage_attempts or {})
    db.add(job)
    await db.flush()
    for stage, output in (checkpoints or {}).items():
        db.add(Checkpoint(job_id=job.id, stage=stage, output=output))
    await db.flush()
    return job


class Recorder:
    """Fake stage runners: record (stage, job status seen) and fail on demand."""

    def __init__(self, failures: dict[str, int] | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.contexts: list[StageContext] = []
        self.failures = dict(failures or {})

    def runners(self) -> dict[str, Callable[[StageContext], Any]]:
        return {stage: self._runner(stage) for stage in STAGES}

    def _runner(self, stage: str) -> Callable[[StageContext], Any]:
        async def run(ctx: StageContext) -> StageResult:
            self.calls.append((stage, ctx.job.status))
            self.contexts.append(ctx)
            if self.failures.get(stage, 0) > 0:
                self.failures[stage] -= 1
                raise RuntimeError("raw transcript: my password is hunter2")
            text_free = None if stage == "transcribing" else {"stage": stage}
            return StageResult(checkpoint=text_free, carry=f"{stage}-out")

        return run


async def _checkpoints(db: AsyncSession, job: Job) -> dict[str, Any]:
    rows = await db.execute(select(Checkpoint).where(Checkpoint.job_id == job.id))
    return {c.stage: c.output for c in rows.scalars()}


# --- happy path (FR-10–FR-12) ---------------------------------------------------------------


async def test_a_stub_job_runs_every_stage_in_order_and_completes(db: AsyncSession) -> None:
    job = await _job(db)
    rec = Recorder()
    assert await run_job(db, job.id, runners=rec.runners()) == "completed"
    await db.refresh(job)
    assert job.status == "completed"
    # the status is set to the stage before the stage runs
    assert rec.calls == [(s, s) for s in STAGES]
    assert job.stage_attempts == {s: 1 for s in STAGES}
    assert set(await _checkpoints(db, job)) == set(STAGES)


async def test_a_cloud_job_skips_diarizing(db: AsyncSession) -> None:
    job = await _job(db, mode="cloud")
    rec = Recorder()
    await run_job(db, job.id, runners=rec.runners())
    await db.refresh(job)
    assert [s for s, _ in rec.calls] == [s for s in STAGES if s != "diarizing"]
    assert "diarizing" not in job.stage_attempts
    assert "diarizing" not in await _checkpoints(db, job)


@pytest.fixture
def remote_diarization(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Cloud mode with DIARIZATION_URL (WBS-12.4): speakers come from another computer."""
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("DIARIZATION_URL", "https://gpu.example.test")
    monkeypatch.setenv("DIARIZATION_TOKEN", "unit-test-token-not-real")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.usefixtures("remote_diarization")
async def test_a_cloud_job_with_remote_diarization_runs_diarizing(db: AsyncSession) -> None:
    job = await _job(db, mode="cloud")
    rec = Recorder()
    assert await run_job(db, job.id, runners=rec.runners()) == "completed"
    await db.refresh(job)
    assert [s for s, _ in rec.calls] == list(STAGES)
    assert job.stage_attempts["diarizing"] == 1


@pytest.mark.usefixtures("remote_diarization")
async def test_remote_diarization_leaves_local_jobs_as_they_are(db: AsyncSession) -> None:
    job = await _job(db, mode="local")
    rec = Recorder()
    await run_job(db, job.id, runners=rec.runners())
    assert [s for s, _ in rec.calls] == list(STAGES)


async def test_each_stage_gets_what_the_previous_stage_carried(db: AsyncSession) -> None:
    job = await _job(db)
    rec = Recorder()
    await run_job(db, job.id, runners=rec.runners())
    masking = rec.contexts[STAGES.index("masking")]
    assert masking.carried["transcribing"] == "transcribing-out"
    assert masking.carried["diarizing"] == "diarizing-out"


async def test_the_transcribing_checkpoint_holds_no_text_fr45(db: AsyncSession) -> None:
    job = await _job(db)
    await run_job(db, job.id, runners=Recorder().runners())
    assert (await _checkpoints(db, job))["transcribing"] is None


async def test_the_stub_runners_complete_a_job(db: AsyncSession) -> None:
    job = await _job(db)
    assert await run_job(db, job.id, runners=STUB_RUNNERS) == "completed"
    assert (await _checkpoints(db, job))["transcribing"] is None


# --- retries (FR-13, AC-09, AC-10) ----------------------------------------------------------


async def test_a_failing_stage_is_retried_and_the_job_completes(db: AsyncSession) -> None:
    job = await _job(db)
    rec = Recorder(failures={"transcribing": 2})
    assert await run_job(db, job.id, runners=rec.runners()) == "completed"
    await db.refresh(job)
    assert job.stage_attempts["transcribing"] == 3
    assert [s for s, _ in rec.calls].count("transcribing") == 3


async def test_a_fourth_failure_fails_the_job_with_its_stage_ac10(db: AsyncSession) -> None:
    job = await _job(db)
    rec = Recorder(failures={"masking": 4})
    assert await run_job(db, job.id, runners=rec.runners()) == "failed"
    await db.refresh(job)
    assert job.status == "failed"
    assert job.failed_stage == "masking"
    assert job.stage_attempts["masking"] == 4
    assert "extracting" not in [s for s, _ in rec.calls]
    assert "masking" in job.error_message
    assert "hunter2" not in job.error_message  # no transcript text in the error (FR-45)


# --- resume (FR-45, AC-53, AC-54) -----------------------------------------------------------


async def test_a_job_stopped_during_extracting_does_not_transcribe_again_ac53(
    db: AsyncSession,
) -> None:
    job = await _job(
        db,
        status="extracting",
        stage_attempts={s: 1 for s in STAGES},
        checkpoints={"preprocessing": {"audio": ["a.wav"]}, "transcribing": None,
                     "diarizing": {"turns": []}, "masking": {"segments": []}},
    )
    rec = Recorder()
    assert await run_job(db, job.id, runners=rec.runners()) == "completed"
    await db.refresh(job)
    assert [s for s, _ in rec.calls] == ["extracting"]
    assert job.stage_attempts["extracting"] == 2  # the interrupted attempt counted
    assert rec.contexts[0].checkpoints["masking"] == {"segments": []}


async def test_a_job_stopped_during_diarizing_transcribes_again_ac54(db: AsyncSession) -> None:
    job = await _job(
        db,
        status="diarizing",
        stage_attempts={"preprocessing": 1, "transcribing": 1, "diarizing": 1},
        checkpoints={"preprocessing": {"audio": ["a.wav"]}, "transcribing": None},
    )
    rec = Recorder()
    await run_job(db, job.id, runners=rec.runners())
    await db.refresh(job)
    assert [s for s, _ in rec.calls] == ["transcribing", "diarizing", "masking", "extracting"]
    assert job.stage_attempts["transcribing"] == 2
    assert job.stage_attempts["diarizing"] == 2
    assert rec.contexts[0].checkpoints["preprocessing"] == {"audio": ["a.wav"]}


async def test_a_rerun_stage_replaces_its_old_checkpoint(db: AsyncSession) -> None:
    job = await _job(
        db,
        status="diarizing",
        stage_attempts={"preprocessing": 1, "transcribing": 1, "diarizing": 1},
        checkpoints={"preprocessing": {"audio": ["a.wav"]}, "transcribing": None},
    )
    await run_job(db, job.id, runners=Recorder().runners())
    assert set(await _checkpoints(db, job)) == set(STAGES)  # unique (job_id, stage) holds


# --- finished jobs --------------------------------------------------------------------------


async def test_a_finished_job_is_left_alone(db: AsyncSession) -> None:
    for status in ("completed", "failed"):
        job = await _job(db, status=status)
        rec = Recorder()
        assert await run_job(db, job.id, runners=rec.runners()) == status
        assert rec.calls == []


# --- dispatching: the worker drains the queue in order (FR-10, FR-46) -----------------------


async def test_drain_queue_runs_waiting_jobs_in_upload_order(db: AsyncSession) -> None:
    first, second = await _job(db), await _job(db)
    done = await _job(db, status="completed")
    assert await drain_queue(db, runners=Recorder().runners()) == [first.id, second.id]
    for job in (first, second, done):
        await db.refresh(job)
        assert job.status == "completed"


async def test_drain_queue_runs_interrupted_jobs_first_fr46(db: AsyncSession) -> None:
    queued = await _job(db)
    interrupted = await _job(
        db, status="masking", stage_attempts={s: 1 for s in STAGES[:4]},
        checkpoints={"preprocessing": {"audio": []}, "transcribing": None},
    )
    assert await drain_queue(db, runners=Recorder().runners()) == [interrupted.id, queued.id]


async def test_drain_queue_with_nothing_waiting_does_nothing(db: AsyncSession) -> None:
    await _job(db, status="failed")
    rec = Recorder()
    assert await drain_queue(db, runners=rec.runners()) == []
    assert rec.calls == []


async def test_a_failed_job_does_not_stop_the_queue(db: AsyncSession) -> None:
    first, second = await _job(db), await _job(db)
    rec = Recorder(failures={"extracting": 4})  # only the first job's 4 attempts fail
    assert await drain_queue(db, runners=rec.runners()) == [first.id, second.id]
    await db.refresh(first)
    await db.refresh(second)
    assert (first.status, second.status) == ("failed", "completed")


async def test_worker_start_fails_spent_jobs_then_drains_the_rest_ac55_ac56(
    db: AsyncSession,
) -> None:
    queued = await _job(db)
    spent = await _job(db, status="transcribing",
                       stage_attempts={"preprocessing": 1, "transcribing": 4})
    resumable = await _job(db, status="preprocessing", stage_attempts={"preprocessing": 2})
    rec = Recorder()
    assert await start_worker(db) == [resumable.id]
    assert await drain_queue(db, runners=rec.runners()) == [resumable.id, queued.id]
    await db.refresh(spent)
    assert (spent.status, spent.failed_stage) == ("failed", "transcribing")
