"""Steps for 03_background_processing_and_progress.feature (FR-11–FR-14, FR-45, FR-46, NFR-13).

The worker is driven through its real functions on PostgreSQL: ``run_job`` (one job),
``drain_queue`` (the queue in order) and ``start_worker`` (what happens when the worker starts).
Only the stage runners are replaced, the same way ``run_job`` accepts them:

- a failing stage raises an ``Exception`` (an attempt that fails);
- a stopping worker raises ``WorkerStopped``, a ``BaseException`` that ``run_job`` does not catch,
  so the job is left in its running status, exactly as after a crash.

A "restart" is ``start_worker`` followed by ``drain_queue``, as the worker's start signal and its
``process_next`` task do.
"""

from pathlib import Path
from typing import Any

from pytest_bdd import given, parsers, then, when
from sqlalchemy import func, select

from app.db.models import Checkpoint, Job, MediaFile, Meeting, TranscriptSegment
from app.workers.queueing import queue_position
from app.workers.stages import STAGES
from app.workers.tasks import StageContext, StageResult, drain_queue, run_job, start_worker
from tests.acceptance.steps.uploads import Media, _upload

UNMASKED = "raw transcript: call me on +90 555 123 45 67"
MAX_RESTARTS = 10


class WorkerStopped(BaseException):
    """The worker process ends in the middle of a stage."""


class Stages:
    """Fake stage runners: record (job id, stage), fail or stop on demand."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, str]] = []
        self.failing: set[str] = set()
        self.stopping: set[str] = set()
        self.stopping_job: Any = None  # only this job stops the worker

    def runners(self) -> dict:
        return {stage: self._runner(stage) for stage in STAGES}

    def _runner(self, stage: str):
        async def run(ctx: StageContext) -> StageResult:
            self.calls.append((ctx.job.id, stage))
            if stage in self.stopping and ctx.job.id == self.stopping_job:
                raise WorkerStopped
            if stage in self.failing:
                raise RuntimeError(UNMASKED)  # the message must not reach the job
            if stage == "transcribing":  # unmasked text: carried in memory only
                return StageResult(checkpoint=None, carry=UNMASKED)
            return StageResult(checkpoint={"stage": stage}, carry=f"{stage}-out")

        return run

    def of(self, job: Job) -> list[str]:
        return [stage for job_id, stage in self.calls if job_id == job.id]


def _stages(ctx: dict) -> Stages:
    return ctx.setdefault("stages", Stages())


async def _job(db, owner, *, status: str = "queued", attempts: dict | None = None,
               checkpoints: dict | None = None, recording: Path | None = None) -> Job:
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode="stub")
    db.add(meeting)
    await db.flush()
    job = Job(meeting_id=meeting.id, status=status, stage_attempts=attempts or {})
    db.add(job)
    if recording:
        recording.write_bytes(b"x")
        db.add(MediaFile(meeting_id=meeting.id, kind="original", storage_path=str(recording),
                         format="mp4", size_bytes=1))
    await db.flush()
    for stage, output in (checkpoints or {}).items():
        db.add(Checkpoint(job_id=job.id, stage=stage, output=output))
    # Committed (a savepoint in tests), so a restart's rollback keeps the set-up, like a real
    # database keeps rows written before the worker stopped.
    await db.commit()
    return job


def _owner(ctx: dict, make_user, run):
    if "owner" not in ctx:
        ctx["owner"] = run(make_user("Member"))
    return ctx["owner"]


def _interrupted(ctx: dict, db, make_user, run, stage: str, saved: list[str]) -> Job:
    """A job that was in ``stage`` when the worker stopped; ``saved`` stages have checkpoints."""
    before = STAGES[: STAGES.index(stage)]
    attempts = {s: 1 for s in (*before, stage)}
    checkpoints = {s: (None if s == "transcribing" else {"stage": s}) for s in saved}
    return run(_job(db, _owner(ctx, make_user, run), status=stage, attempts=attempts,
                    checkpoints=checkpoints))


async def _restart(db, stages: Stages) -> None:
    await db.rollback()  # the stopped process's open work is gone
    await start_worker(db)
    await drain_queue(db, runners=stages.runners())


async def _restart_until_drained(db, stages: Stages) -> None:
    for _ in range(MAX_RESTARTS):
        try:
            await _restart(db, stages)
            return
        except WorkerStopped:
            continue
    raise AssertionError(f"the queue was not drained after {MAX_RESTARTS} restarts")


async def _refresh(db, *jobs: Job) -> None:
    for job in jobs:
        await db.refresh(job)


# --- Given ----------------------------------------------------------------------------------


@given("one job is being processed")
def job_in_progress(ctx: dict, db, make_user, run) -> None:
    ctx["running"] = _interrupted(ctx, db, make_user, run, "transcribing", ["preprocessing"])


@given("the transcription stage fails on every attempt")
def transcription_fails(ctx: dict, db, make_user, run) -> None:
    _stages(ctx).failing.add("transcribing")
    ctx["job"] = run(_job(db, _owner(ctx, make_user, run)))


@given(parsers.parse('a job in status "{status}"'))
def job_in_status(ctx: dict, db, make_user, run, tmp_path: Path, status: str) -> None:
    ctx["job"] = run(_job(
        db, _owner(ctx, make_user, run), status=status, recording=tmp_path / "original.mp4",
        attempts={"preprocessing": 1, "transcribing": 4},
        checkpoints={"preprocessing": {"stage": "preprocessing"}},
    ))
    ctx["job"].failed_stage = "transcribing"
    ctx["job"].error_message = "transcribing failed after 4 attempts (RuntimeError)."
    run(db.commit())


@given("a job whose masked transcript has been saved")
def masked_transcript_saved(ctx: dict) -> None:
    ctx["saved"] = ["preprocessing", "transcribing", "diarizing", "masking"]


@given(parsers.parse('the processing worker stopped while the job was "{stage}"'))
def stopped_during_saved_job(ctx: dict, db, make_user, run, stage: str) -> None:
    ctx["job"] = _interrupted(ctx, db, make_user, run, stage, ctx["saved"])


@given(parsers.parse('the processing worker stopped while a job was "{stage}"'))
def stopped_during(ctx: dict, db, make_user, run, stage: str) -> None:
    ctx["job"] = _interrupted(ctx, db, make_user, run, stage, ["preprocessing", "transcribing"])


@given(parsers.parse('two jobs are "queued" at positions 1 and 2'))
def two_queued(ctx: dict, db, make_user, run) -> None:
    owner = _owner(ctx, make_user, run)
    ctx["queued"] = [run(_job(db, owner)), run(_job(db, owner))]
    assert [run(queue_position(db, j)) for j in ctx["queued"]] == [1, 2]


@given(parsers.parse('the processing worker stopped while a third job was "{stage}"'))
def stopped_third(ctx: dict, db, make_user, run, stage: str) -> None:
    ctx["job"] = _interrupted(ctx, db, make_user, run, stage, ["preprocessing"])


@given(parsers.parse('the processing worker stops on every attempt of a job\'s "{stage}" stage'))
def stops_every_attempt(ctx: dict, db, make_user, run, stage: str) -> None:
    _stages(ctx).stopping.add(stage)
    ctx["job"] = run(_job(db, _owner(ctx, make_user, run)))
    _stages(ctx).stopping_job = ctx["job"].id


@given(parsers.parse('another job is "queued"'))
def another_queued(ctx: dict, db, make_user, run) -> None:
    ctx["other"] = run(_job(db, _owner(ctx, make_user, run)))


# --- When -----------------------------------------------------------------------------------


@when("a Member uploads two more valid recordings")
def upload_two(ctx: dict, db, db_client, make_user, auth_headers, run, media: Media) -> None:
    member = run(make_user("Member"))
    ctx["headers"] = auth_headers(member)
    ids = []
    for _ in range(2):
        _upload(ctx, db_client, run, media, filename="planning.mp4", size_mb=10)
        assert ctx["response"].status_code == 201, ctx["response"].text
        ids.append(ctx["response"].json()["id"])
    ctx["new"] = [run(db.scalar(select(Job).where(Job.meeting_id == i))) for i in ids]


@when("the job is processed")
def process(ctx: dict, db, run) -> None:
    run(run_job(db, ctx["job"].id, runners=_stages(ctx).runners()))


@when("a Member re-submits the job")
def resubmit(ctx: dict, db_client, auth_headers, run) -> None:
    url = f"/api/meetings/{ctx['job'].meeting_id}/job/resubmit"
    ctx["response"] = run(db_client.post(url, headers=auth_headers(ctx["owner"])))


@when("the processing worker is restarted")
def restart(ctx: dict, db, run) -> None:
    run(_restart(db, _stages(ctx)))


@when("the processing worker is restarted after each stop")
def restart_after_each_stop(ctx: dict, db, run) -> None:
    stages = _stages(ctx)
    try:  # the first run, before any restart
        run(drain_queue(db, runners=stages.runners()))
    except WorkerStopped:
        run(_restart_until_drained(db, stages))


# --- Then -----------------------------------------------------------------------------------


@then(parsers.parse('both new jobs are "queued" with queue positions 1 and 2'))
def new_jobs_queued(ctx: dict, db, run) -> None:
    assert [j.status for j in ctx["new"]] == ["queued", "queued"]
    assert [run(queue_position(db, j)) for j in ctx["new"]] == [1, 2]


@then(parsers.parse('all three jobs end as "{status}"'))
def all_three_end(ctx: dict, db, run, status: str) -> None:
    run(drain_queue(db, runners=_stages(ctx).runners()))
    jobs = [ctx["running"], *ctx["new"]]
    run(_refresh(db, *jobs))
    assert [j.status for j in jobs] == [status] * 3
    first_ids = list(dict.fromkeys(job_id for job_id, _ in _stages(ctx).calls))
    assert first_ids == [j.id for j in jobs]


@then(parsers.parse("the stage is attempted at most {more:d} more times"))
def attempted_at_most(ctx: dict, more: int) -> None:
    assert _stages(ctx).of(ctx["job"]).count("transcribing") == 1 + more


@then(parsers.re(r'the job becomes "(?P<status>[^"]+)"$'))
def job_becomes(ctx: dict, db, run, status: str) -> None:
    run(_refresh(db, ctx["job"]))
    assert ctx["job"].status == status


@then(parsers.parse('the error message names the "{stage}" stage'))
def error_names_stage(ctx: dict, stage: str) -> None:
    assert stage in ctx["job"].error_message
    assert ctx["job"].failed_stage == stage
    assert UNMASKED not in ctx["job"].error_message


@then(parsers.parse('the job is "{status}" again without a new upload'))
def queued_again(ctx: dict, db, run, status: str) -> None:
    assert ctx["response"].status_code == 202, ctx["response"].text
    assert ctx["response"].json()["status"] == status
    run(_refresh(db, ctx["job"]))
    assert ctx["job"].status == status
    meetings = select(func.count()).select_from(Meeting).where(
        Meeting.owner_id == ctx["owner"].id)
    assert run(db.scalar(meetings)) == 1
    files = select(func.count()).select_from(MediaFile).where(
        MediaFile.meeting_id == ctx["job"].meeting_id)
    assert run(db.scalar(files)) == 1


@then(parsers.parse('the job continues with the "{stage}" stage'))
def continues_with(ctx: dict, stage: str) -> None:
    assert _stages(ctx).of(ctx["job"])[0] == stage


@then("audio extraction, transcription and masking are not run again")
def earlier_stages_not_rerun(ctx: dict) -> None:
    ran = _stages(ctx).of(ctx["job"])
    assert not {"preprocessing", "transcribing", "masking"} & set(ran)


@then(parsers.parse('the job ends as "{status}"'))
def job_ends(ctx: dict, db, run, status: str) -> None:
    run(_refresh(db, ctx["job"]))
    assert ctx["job"].status == status


@then("audio extraction is not run again")
def extraction_not_rerun(ctx: dict) -> None:
    assert "preprocessing" not in _stages(ctx).of(ctx["job"])


@then("transcription is run again")
def transcription_rerun(ctx: dict) -> None:
    assert _stages(ctx).of(ctx["job"])[0] == "transcribing"


@then("no unmasked transcript text is saved at any point")
def no_unmasked_text(ctx: dict, db, run) -> None:
    outputs = run(db.scalars(select(Checkpoint.output).where(
        Checkpoint.job_id == ctx["job"].id))).all()
    assert all(UNMASKED not in str(o) for o in outputs)
    raw = run(db.scalar(select(Checkpoint.output).where(
        Checkpoint.job_id == ctx["job"].id, Checkpoint.stage == "transcribing")))
    assert raw is None
    segments = run(db.scalars(select(TranscriptSegment.masked_text).where(
        TranscriptSegment.meeting_id == ctx["job"].meeting_id))).all()
    assert all(UNMASKED not in s for s in segments)


@then("the interrupted job is continued first")
def interrupted_first(ctx: dict) -> None:
    assert _stages(ctx).calls[0][0] == ctx["job"].id


@then("the two queued jobs are processed after it in their order")
def queued_after(ctx: dict, db, run) -> None:
    order = list(dict.fromkeys(job_id for job_id, _ in _stages(ctx).calls))
    assert order == [ctx["job"].id, *(j.id for j in ctx["queued"])]
    run(_refresh(db, *ctx["queued"]))
    assert [j.status for j in ctx["queued"]] == ["completed", "completed"]


@then(parsers.parse('the "{stage}" stage is attempted at most {more:d} more times'))
def stage_attempted_at_most(ctx: dict, stage: str, more: int) -> None:
    assert _stages(ctx).of(ctx["job"]).count(stage) == 1 + more


@then(parsers.parse('the job becomes "{status}" with an error message that names the "{stage}" stage'))
def job_failed_naming(ctx: dict, db, run, status: str, stage: str) -> None:
    run(_refresh(db, ctx["job"]))
    assert ctx["job"].status == status
    assert stage in ctx["job"].error_message


@then("the queued job is processed after it")
def other_after(ctx: dict, db, run) -> None:
    calls = _stages(ctx).calls
    last_of_job = max(i for i, (job_id, _) in enumerate(calls) if job_id == ctx["job"].id)
    first_of_other = min(i for i, (job_id, _) in enumerate(calls) if job_id == ctx["other"].id)
    assert last_of_job < first_of_other
    run(_refresh(db, ctx["other"]))
    assert ctx["other"].status == "completed"
