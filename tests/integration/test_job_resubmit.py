"""WBS-3.2: `POST /api/meetings/{id}/job/resubmit` on PostgreSQL (FR-14, AC-10; CONTRACTS §2.6–§2.8).

`kick_worker` (Celery) is replaced: these tests check the endpoint, not the broker.
"""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import jobs
from app.core.config import get_settings
from app.db.models import Checkpoint, Job, MediaFile, Meeting, User
from app.workers.tasks import run_job
from tests.auth_helpers import bearer, make_meeting, make_user, use_test_secret

FAILED_ATTEMPTS = {"preprocessing": 1, "transcribing": 4}


class Kicks:
    def __init__(self) -> None:
        self.count = 0
        self.error: Exception | None = None


@pytest.fixture(autouse=True)
def kicks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Kicks]:
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path))
    use_test_secret(monkeypatch)
    state = Kicks()

    def fake_kick() -> None:
        state.count += 1
        if state.error is not None:
            raise state.error

    monkeypatch.setattr(jobs, "kick_worker", fake_kick)
    yield state
    get_settings.cache_clear()


async def _job(
    db: AsyncSession,
    owner: User,
    status: str = "failed",
    *,
    shared_with: list[User] = (),
    recording: bool = True,
    file_on_disk: bool = True,
    checkpoints: tuple[str, ...] = ("preprocessing",),
) -> tuple[Meeting, Job]:
    """`recording`: the `media_files` row exists; `file_on_disk`: so does the file it names."""
    meeting = await make_meeting(db, owner, shared_with=shared_with)
    failed = status == "failed"
    job = Job(
        meeting_id=meeting.id,
        status=status,
        failed_stage="transcribing" if failed else None,
        stage_attempts=FAILED_ATTEMPTS if failed else {},
        error_message="transcribing failed after 4 attempts (TimeoutError)." if failed else None,
    )
    db.add(job)
    await db.flush()
    if recording:
        path = Path(get_settings().media_dir) / str(meeting.id) / "original.mp4"
        if file_on_disk:
            path.parent.mkdir(parents=True)
            path.write_bytes(b"recording")
        db.add(
            MediaFile(
                meeting_id=meeting.id,
                kind="original",
                storage_path=str(path),
                format="mp4",
                size_bytes=1000,
                duration_s=60.0,
            )
        )
    db.add_all(Checkpoint(job_id=job.id, stage=s, output={"stub": True}) for s in checkpoints)
    await db.flush()
    return meeting, job


async def _resubmit(client: AsyncClient, meeting: Meeting, user: User):
    return await client.post(f"/api/meetings/{meeting.id}/job/resubmit", headers=bearer(user))


async def test_a_failed_job_is_queued_again_without_a_new_upload_ac10(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner)

    response = await _resubmit(db_client, meeting, owner)

    assert response.status_code == 202
    body = response.json()
    assert body.pop("updated_at")
    assert body == {
        "status": "queued",
        "failed_stage": None,
        "stage_attempts": {},
        "queue_position": 1,
        "error_message": None,
        "checkpoints": ["preprocessing"],
        "stages": ["preprocessing", "transcribing", "diarizing", "masking", "extracting"],
    }
    await db.refresh(job)
    assert (job.status, job.failed_stage, job.error_message) == ("queued", None, None)
    assert job.stage_attempts == {}
    files = select(func.count()).where(MediaFile.meeting_id == meeting.id)
    assert await db.scalar(files) == 1
    assert kicks.count == 1


async def test_a_resubmitted_job_goes_behind_the_jobs_already_waiting(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner)
    _, waiting = await _job(db, owner, "queued")
    assert job.queue_seq < waiting.queue_seq

    response = await _resubmit(db_client, meeting, owner)

    assert response.json()["queue_position"] == 2
    await db.refresh(job)
    assert job.queue_seq > waiting.queue_seq


async def test_a_resubmitted_job_gets_four_new_attempts_and_can_complete(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner)
    assert (await _resubmit(db_client, meeting, owner)).status_code == 202

    assert await run_job(db, job.id) == "completed"
    assert job.stage_attempts["transcribing"] == 1
    assert "preprocessing" not in job.stage_attempts  # resumed after its checkpoint (FR-45)


@pytest.mark.parametrize("status", ["queued", "transcribing", "completed"])
async def test_only_a_failed_job_can_be_resubmitted(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks, status: str
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner, status)
    seq = job.queue_seq

    assert (await _resubmit(db_client, meeting, owner)).status_code == 409
    await db.refresh(job)
    assert (job.status, job.queue_seq) == (status, seq)
    assert kicks.count == 0


async def test_a_second_click_is_refused(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner = await make_user(db)
    meeting, _ = await _job(db, owner)
    assert (await _resubmit(db_client, meeting, owner)).status_code == 202
    assert (await _resubmit(db_client, meeting, owner)).status_code == 409
    assert kicks.count == 1


async def test_without_the_recording_a_job_that_still_needs_it_is_refused(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner, recording=False)  # deleted by the owner (FR-42)

    response = await _resubmit(db_client, meeting, owner)

    assert response.status_code == 409
    assert "recording" in response.json()["detail"]
    await db.refresh(job)
    assert job.status == "failed"
    assert kicks.count == 0


async def test_without_the_recording_a_job_with_a_masked_transcript_continues(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting, _ = await _job(
        db, owner, recording=False, checkpoints=("preprocessing", "masking")
    )
    response = await _resubmit(db_client, meeting, owner)
    assert response.status_code == 202
    assert response.json()["checkpoints"] == ["preprocessing", "masking"]


@pytest.mark.parametrize("checkpoints", [(), ("preprocessing",)])
async def test_a_job_whose_recording_is_gone_from_the_disk_asks_for_a_new_upload(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks, checkpoints: tuple[str, ...]
) -> None:
    """A temporary disk (Render) loses the files at a restart; the `media_files` row stays."""
    owner = await make_user(db)
    meeting, job = await _job(db, owner, file_on_disk=False, checkpoints=checkpoints)
    seq = job.queue_seq

    response = await _resubmit(db_client, meeting, owner)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert "no longer on the server" in detail
    assert "Upload it as a new meeting" in detail
    assert str(meeting.id) not in detail  # no server path in the answer
    await db.refresh(job)
    assert (job.status, job.queue_seq, job.stage_attempts) == ("failed", seq, FAILED_ATTEMPTS)
    assert kicks.count == 0


async def test_a_job_with_a_masked_transcript_continues_when_the_file_is_gone(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner = await make_user(db)
    meeting, _ = await _job(
        db, owner, file_on_disk=False, checkpoints=("preprocessing", "masking")
    )
    assert (await _resubmit(db_client, meeting, owner)).status_code == 202
    assert kicks.count == 1


async def test_stages_that_saved_no_output_are_not_listed_as_checkpoints(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner)
    db.add(Checkpoint(job_id=job.id, stage="transcribing", output=None))  # text is never saved
    await db.flush()
    assert (await _resubmit(db_client, meeting, owner)).json()["checkpoints"] == ["preprocessing"]


async def test_the_job_stays_queued_when_the_broker_is_down(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner = await make_user(db)
    meeting, job = await _job(db, owner)
    kicks.error = ConnectionError("redis is down")

    assert (await _resubmit(db_client, meeting, owner)).status_code == 202
    await db.refresh(job)
    assert job.status == "queued"  # the worker takes it at its next start


async def test_a_shared_member_and_an_admin_may_resubmit(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner, member, admin = await make_user(db), await make_user(db), await make_user(db, "Admin")
    for user in (member, admin):
        meeting, _ = await _job(db, owner, shared_with=[member])
        assert (await _resubmit(db_client, meeting, user)).status_code == 202


async def test_a_viewer_may_not_resubmit(
    db: AsyncSession, db_client: AsyncClient, kicks: Kicks
) -> None:
    owner, viewer = await make_user(db), await make_user(db, "Viewer")
    meeting, _ = await _job(db, owner, shared_with=[viewer])
    assert (await _resubmit(db_client, meeting, viewer)).status_code == 403
    assert kicks.count == 0


async def test_other_users_get_404_and_anonymous_requests_401(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner, stranger = await make_user(db), await make_user(db)
    meeting, _ = await _job(db, owner)
    assert (await _resubmit(db_client, meeting, stranger)).status_code == 404
    response = await db_client.post(f"/api/meetings/{meeting.id}/job/resubmit")
    assert response.status_code == 401


async def test_an_unknown_meeting_or_a_meeting_without_a_job_gives_404(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    unknown = await db_client.post(f"/api/meetings/{uuid4()}/job/resubmit", headers=bearer(owner))
    assert unknown.status_code == 404
    assert (await _resubmit(db_client, await make_meeting(db, owner), owner)).status_code == 404


async def test_the_worker_is_told_outside_the_event_loop(
    db: AsyncSession, db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """send_task is blocking; on the event loop a hanging Redis would stall every request."""
    import threading

    threads: list[threading.Thread] = []
    monkeypatch.setattr(jobs, "kick_worker", lambda: threads.append(threading.current_thread()))
    owner = await make_user(db)
    meeting, _ = await _job(db, owner)

    assert (await _resubmit(db_client, meeting, owner)).status_code == 202

    assert len(threads) == 1
    assert threads[0] is not threading.main_thread()
