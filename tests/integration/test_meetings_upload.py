"""WBS-2.1: upload and delete endpoints on PostgreSQL (CONTRACTS §2.6, §2.8).

FR-07–FR-10, FR-42, FR-43, NFR-20; AC-05, AC-06, AC-34–AC-36, AC-49.
`probe` (FFmpeg) and `kick_worker` (Celery) are replaced: this checks the endpoints, not them.
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import meetings
from app.core.config import get_settings
from app.db.models import Job, MediaFile, Meeting, User
from app.pipeline.types import MediaInfo
from tests.auth_helpers import bearer, make_user, use_test_secret

CONTENT = b"fake mp4 bytes " * 100


class Calls:
    def __init__(self) -> None:
        self.probed: list[Path] = []
        self.kicks = 0
        self.duration_s = 20 * 60.0
        self.fmt = "mp4"
        self.probe_error: Exception | None = None
        self.kick_error: Exception | None = None


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Calls]:
    use_test_secret(monkeypatch)
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    get_settings.cache_clear()
    state = Calls()

    def fake_probe(path: Path) -> MediaInfo:
        state.probed.append(Path(path))
        if state.probe_error is not None:
            raise state.probe_error
        return MediaInfo(
            format=state.fmt, duration_s=state.duration_s, size_bytes=Path(path).stat().st_size
        )

    def fake_kick() -> None:
        state.kicks += 1
        if state.kick_error is not None:
            raise state.kick_error

    monkeypatch.setattr(meetings, "probe", fake_probe)
    monkeypatch.setattr(meetings, "kick_worker", fake_kick)
    yield state
    get_settings.cache_clear()


def _media_dir() -> Path:
    return Path(get_settings().media_dir)


def _stored_files() -> list[Path]:
    root = _media_dir()
    return sorted(p for p in root.rglob("*") if p.is_file()) if root.exists() else []


async def _upload(
    client: httpx.AsyncClient,
    user: User,
    *,
    filename: str = "planning.mp4",
    content: bytes = CONTENT,
    title: str | None = "Sprint 12 planning",
    extra: dict[str, str] | None = None,
) -> httpx.Response:
    data = {} if title is None else {"title": title}
    data.update(extra or {})
    return await client.post(
        "/api/meetings",
        headers=bearer(user),
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )


async def _meeting_rows(db: AsyncSession) -> int:
    return len((await db.execute(select(Meeting.id))).scalars().all())


# --- POST /api/meetings (FR-07–FR-10) --------------------------------------------------------


async def test_a_member_uploads_a_recording_ac05(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(db_client, member)

    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Sprint 12 planning"
    assert body["owner_email"] == member.email
    assert body["job_status"] == "queued"
    assert body["has_recording"] is True
    assert body["inference_mode"] == "stub"
    assert (body["action_item_count"], body["decision_count"]) == (0, 0)
    assert body["meeting_date"] == datetime.now(UTC).date().isoformat()  # empty date → upload date

    meeting_id = UUID(body["id"])
    meeting = await db.get(Meeting, meeting_id)
    assert meeting is not None and meeting.owner_id == member.id
    media = (await db.execute(select(MediaFile).where(MediaFile.meeting_id == meeting_id))).scalar_one()
    assert (media.kind, media.format, media.size_bytes, media.duration_s) == (
        "original", "mp4", len(CONTENT), 1200.0
    )
    stored = Path(media.storage_path)
    assert stored == _media_dir() / str(meeting_id) / "original.mp4"
    assert stored.read_bytes() == CONTENT
    job = (await db.execute(select(Job).where(Job.meeting_id == meeting_id))).scalar_one()
    assert job.status == "queued" and job.queue_seq > 0
    assert calls.kicks == 1  # the worker is told that a job waits (FR-10)


async def test_meeting_date_and_speaker_hint_are_stored(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(
        db_client, member, extra={"meeting_date": "2026-12-01", "speaker_count_hint": "4"}
    )
    assert response.status_code == 201
    meeting = await db.get(Meeting, UUID(response.json()["id"]))
    assert (meeting.meeting_date, meeting.speaker_count_hint) == (date(2026, 12, 1), 4)


async def test_the_title_is_trimmed(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(db_client, member, title="  Weekly sync  ")
    assert response.json()["title"] == "Weekly sync"


@pytest.mark.parametrize("title", [None, "", "   "])
async def test_an_upload_without_a_title_is_rejected_ac49(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, title: str | None
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(db_client, member, title=title)
    assert response.status_code == 422
    assert "title" in response.json()["detail"]
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []


async def test_another_format_is_rejected_by_name_ac06(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(db_client, member, filename="minutes.pdf")
    assert response.status_code == 415
    assert "format rule" in response.json()["detail"]
    assert calls.probed == []  # rejected before anything is stored
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []


async def test_an_unreadable_recording_is_a_format_rejection(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    calls.probe_error = ValueError("invalid media format")
    response = await _upload(db_client, member)
    assert response.status_code == 415
    assert "format rule" in response.json()["detail"]
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []  # the stored copy is removed again


async def test_a_too_large_file_is_rejected_while_streaming_ac06(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    get_settings.cache_clear()
    member = await make_user(db, "Member")
    response = await _upload(db_client, member, content=b"x" * (1024 * 1024 + 1))
    assert response.status_code == 413
    assert "file size rule" in response.json()["detail"]
    assert calls.probed == []
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []


async def test_a_too_long_recording_is_rejected_ac06(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    calls.duration_s = 95 * 60.0
    response = await _upload(db_client, member, filename="retro.wav")
    assert response.status_code == 422
    assert "duration rule" in response.json()["detail"]
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []


async def test_a_viewer_cannot_upload_fr07(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    viewer = await make_user(db, "Viewer")
    response = await _upload(db_client, viewer)
    assert response.status_code == 403
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []


async def test_upload_needs_a_login(db_client: httpx.AsyncClient, calls: Calls) -> None:
    response = await db_client.post(
        "/api/meetings", files={"file": ("a.mp4", CONTENT)}, data={"title": "x"}
    )
    assert response.status_code == 401


async def test_the_upload_succeeds_when_the_worker_cannot_be_told(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    """The job is in the database; the worker takes it at its next start or kick."""
    member = await make_user(db, "Member")
    calls.kick_error = ConnectionError("broker down")
    response = await _upload(db_client, member)
    assert response.status_code == 201
    assert response.json()["job_status"] == "queued"


# --- DELETE /api/meetings/{id}/recording (FR-42, NFR-20) --------------------------------------


async def _completed_meeting(
    db: AsyncSession, client: httpx.AsyncClient, owner: User
) -> tuple[UUID, list[Path]]:
    """An uploaded meeting whose job finished, with an extracted audio file next to it."""
    meeting_id = UUID((await _upload(client, owner)).json()["id"])
    job = (await db.execute(select(Job).where(Job.meeting_id == meeting_id))).scalar_one()
    job.status = "completed"
    audio = _media_dir() / str(meeting_id) / "audio.wav"
    audio.write_bytes(b"wav")
    db.add(
        MediaFile(
            meeting_id=meeting_id, kind="extracted_audio", storage_path=str(audio),
            format="wav", size_bytes=3,
        )
    )
    await db.flush()
    return meeting_id, _stored_files()


async def test_the_owner_deletes_the_recording_and_keeps_the_meeting_ac34(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner = await make_user(db, "Member")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    assert len(files) == 2

    response = await db_client.delete(f"/api/meetings/{meeting_id}/recording", headers=bearer(owner))

    assert response.status_code == 204
    assert all(not f.exists() for f in files)  # really removed from disk (NFR-20)
    assert not (_media_dir() / str(meeting_id)).exists()
    rows = await db.execute(select(MediaFile).where(MediaFile.meeting_id == meeting_id))
    assert rows.scalars().all() == []
    assert await db.get(Meeting, meeting_id) is not None  # transcript, items, Jira keys stay


async def test_a_user_it_is_shared_with_cannot_delete_the_recording_ac35(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner, other = await make_user(db, "Member"), await make_user(db, "Member")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    await db_client.post(
        f"/api/meetings/{meeting_id}/shares", headers=bearer(owner), json={"email": other.email}
    )
    response = await db_client.delete(f"/api/meetings/{meeting_id}/recording", headers=bearer(other))
    assert response.status_code == 403
    assert all(f.exists() for f in files)


async def test_a_stranger_gets_404_and_an_admin_may_delete_the_recording(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner, stranger = await make_user(db, "Member"), await make_user(db, "Member")
    admin = await make_user(db, "Admin")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    path = f"/api/meetings/{meeting_id}/recording"
    assert (await db_client.delete(path, headers=bearer(stranger))).status_code == 404
    assert all(f.exists() for f in files)
    assert (await db_client.delete(path, headers=bearer(admin))).status_code == 204
    assert all(not f.exists() for f in files)


@pytest.mark.parametrize("status", ["queued", "transcribing"])
async def test_the_recording_cannot_be_deleted_while_it_is_processed(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, status: str
) -> None:
    owner = await make_user(db, "Member")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    job = (await db.execute(select(Job).where(Job.meeting_id == meeting_id))).scalar_one()
    job.status = status
    await db.flush()
    response = await db_client.delete(f"/api/meetings/{meeting_id}/recording", headers=bearer(owner))
    assert response.status_code == 409
    assert all(f.exists() for f in files)


async def test_deleting_a_recording_twice_gives_404(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner = await make_user(db, "Member")
    meeting_id, _ = await _completed_meeting(db, db_client, owner)
    path = f"/api/meetings/{meeting_id}/recording"
    assert (await db_client.delete(path, headers=bearer(owner))).status_code == 204
    assert (await db_client.delete(path, headers=bearer(owner))).status_code == 404


# --- DELETE /api/meetings/{id} (FR-43, NFR-20) ------------------------------------------------


async def test_the_owner_deletes_the_meeting_and_its_files_ac36(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner = await make_user(db, "Member")
    meeting_id, files = await _completed_meeting(db, db_client, owner)

    response = await db_client.delete(f"/api/meetings/{meeting_id}", headers=bearer(owner))

    assert response.status_code == 204
    db.expunge_all()
    assert await db.get(Meeting, meeting_id) is None
    jobs = await db.execute(select(Job).where(Job.meeting_id == meeting_id))
    assert jobs.scalars().all() == []  # cascade (FR-43)
    media = await db.execute(select(MediaFile).where(MediaFile.meeting_id == meeting_id))
    assert media.scalars().all() == []  # cascade (FR-43)
    assert all(not f.exists() for f in files)
    assert not (_media_dir() / str(meeting_id)).exists()


async def test_only_the_owner_or_an_admin_deletes_a_meeting(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    owner, shared, stranger = [await make_user(db, "Member") for _ in range(3)]
    admin = await make_user(db, "Admin")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    await db_client.post(
        f"/api/meetings/{meeting_id}/shares", headers=bearer(owner), json={"email": shared.email}
    )
    path = f"/api/meetings/{meeting_id}"
    assert (await db_client.delete(path, headers=bearer(shared))).status_code == 403
    assert (await db_client.delete(path, headers=bearer(stranger))).status_code == 404
    assert all(f.exists() for f in files)
    assert (await db_client.delete(path, headers=bearer(admin))).status_code == 204
    assert all(not f.exists() for f in files)


# --- review of PR #26 (Abdul) -----------------------------------------------------------------


@pytest.mark.parametrize("status", ["queued", "transcribing"])
async def test_the_meeting_cannot_be_deleted_while_it_is_processed(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, status: str
) -> None:
    """The worker would recreate the folder and write files no row points to (NFR-20)."""
    owner = await make_user(db, "Member")
    meeting_id, files = await _completed_meeting(db, db_client, owner)
    job = (await db.execute(select(Job).where(Job.meeting_id == meeting_id))).scalar_one()
    job.status = status
    await db.flush()

    response = await db_client.delete(f"/api/meetings/{meeting_id}", headers=bearer(owner))

    assert response.status_code == 409
    assert "processed" in response.json()["detail"]
    assert await db.get(Meeting, meeting_id) is not None
    assert all(f.exists() for f in files)


async def test_a_title_over_255_characters_is_rejected_and_nothing_is_stored(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    response = await _upload(db_client, member, title="x" * 300)
    assert response.status_code == 422
    assert "255" in response.json()["detail"]
    assert await _meeting_rows(db) == 0
    assert _stored_files() == []
    assert calls.probed == []


async def test_the_worker_is_told_outside_the_event_loop(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """send_task is blocking; on the event loop a hanging Redis would stall every request."""
    import threading

    threads: list[threading.Thread] = []
    monkeypatch.setattr(meetings, "kick_worker", lambda: threads.append(threading.current_thread()))
    member = await make_user(db, "Member")

    assert (await _upload(db_client, member)).status_code == 201

    assert len(threads) == 1
    assert threads[0] is not threading.main_thread()


async def test_a_recording_without_audio_is_rejected_with_its_own_message(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls
) -> None:
    member = await make_user(db, "Member")
    calls.probe_error = ValueError("the recording has no audio track")
    response = await _upload(db_client, member)
    assert response.status_code == 422
    assert "no audio" in response.json()["detail"]
    assert _stored_files() == []


async def test_files_are_kept_when_the_commit_outcome_is_unknown(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dropped connection after COMMIT may have saved the meeting: its file must stay."""
    member = await make_user(db, "Member")

    async def lost_connection() -> None:
        raise ConnectionResetError("connection lost during COMMIT")

    monkeypatch.setattr(db, "commit", lost_connection)
    with pytest.raises(ConnectionResetError):
        await _upload(db_client, member)
    assert len(_stored_files()) == 1


async def test_files_are_removed_when_the_commit_is_refused(
    db: AsyncSession, db_client: httpx.AsyncClient, calls: Calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.exc import DataError

    member = await make_user(db, "Member")

    async def refused() -> None:
        raise DataError("INSERT", {}, Exception("value too long"))

    monkeypatch.setattr(db, "commit", refused)
    with pytest.raises(DataError):
        await _upload(db_client, member)
    assert _stored_files() == []
