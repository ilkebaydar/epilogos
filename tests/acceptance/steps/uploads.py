"""Steps for 02_recording_upload.feature and the delete scenarios of
10_meeting_access_and_data_lifecycle.feature (FR-07–FR-10, FR-42, FR-43, NFR-20).

Requests go through the real upload and delete endpoints and PostgreSQL. Two things are replaced:
- ``probe`` (FFmpeg): it reports the duration the scenario names, the format from the file name
  and the real size of the stored file.
- ``kick_worker`` (Celery): it only counts that the worker was told.

Sizes are scaled 1 : 1024 so no scenario writes hundreds of megabytes: the size limit is read as
``MAX_UPLOAD_MB`` kilobytes and a file "of 300 MB" holds 300 KiB. The comparison between file and
limit is unchanged; only the number in the rejection message is the scaled one.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, then, when
from sqlalchemy import func, select

from app.api import meetings
from app.core.config import get_settings
from app.db.models import (
    ActionItem,
    Decision,
    Job,
    MediaFile,
    Meeting,
    TranscriptSegment,
)
from app.pipeline.types import MediaInfo
from app.services.uploads import UploadLimits

SCALE = 1024  # 1 MB in a scenario is 1 KiB on disk


@dataclass
class Media:
    """What the replaced ``probe`` reports, and how often the worker was told."""

    duration_s: float = 20 * 60.0
    kicks: int = 0


@pytest.fixture
def media(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Media:
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    get_settings.cache_clear()
    state = Media()

    def fake_probe(path: Path) -> MediaInfo:
        path = Path(path)
        return MediaInfo(
            format=path.suffix.lstrip("."), duration_s=state.duration_s,
            size_bytes=path.stat().st_size,
        )

    def fake_kick() -> None:
        state.kicks += 1

    def scaled_limits(cls, settings) -> UploadLimits:
        return cls(
            max_bytes=settings.max_upload_mb * 1024 * 1024 // SCALE,
            max_duration_s=settings.max_duration_min * 60,
        )

    monkeypatch.setattr(meetings, "probe", fake_probe)
    monkeypatch.setattr(meetings, "kick_worker", fake_kick)
    monkeypatch.setattr(UploadLimits, "from_settings", classmethod(scaled_limits))
    yield state
    get_settings.cache_clear()


def _upload(ctx: dict, db_client, run, media: Media, *, filename: str, size_mb: float,
            minutes: float = 20, title: str | None = "Sprint 12 planning") -> None:
    media.duration_s = minutes * 60
    content = b"\0" * int(size_mb * 1024 * 1024 // SCALE)
    data = {} if title is None else {"title": title}
    files = {"file": (filename, content, "application/octet-stream")}
    ctx["response"] = run(
        db_client.post("/api/meetings", data=data, files=files, headers=ctx["headers"])
    )


async def _add_recording(db, meeting: Meeting, job_status: str = "completed") -> Path:
    """A stored original recording and a finished job, as the pipeline leaves them."""
    folder = Path(get_settings().media_dir) / str(meeting.id)
    folder.mkdir(parents=True)
    original = folder / "original.mp4"
    original.write_bytes(b"recording")
    (folder / "audio.wav").write_bytes(b"extracted audio")
    db.add(Job(meeting_id=meeting.id, status=job_status))
    db.add_all([
        MediaFile(meeting_id=meeting.id, kind="original", storage_path=str(original),
                  format="mp4", size_bytes=9, duration_s=60.0),
        MediaFile(meeting_id=meeting.id, kind="extracted_audio",
                  storage_path=str(folder / "audio.wav"), format="wav", size_bytes=15),
    ])
    await db.flush()
    return folder


async def _count(db, model, meeting_id) -> int:
    return await db.scalar(select(func.count()).select_from(model).where(
        model.meeting_id == meeting_id))


# --- Given ----------------------------------------------------------------------------------


@given("a logged-in Member")
def logged_in_member(ctx: dict, make_user, auth_headers, run, media: Media) -> None:
    ctx["user"] = run(make_user("Member"))
    ctx["headers"] = auth_headers(ctx["user"])


@given(parsers.parse('a meeting owned by Member "{owner}" and shared with Member "{other}"'))
def shared_meeting_with_recording(ctx: dict, db, make_user, make_meeting, run, media: Media,
                                  owner: str, other: str) -> None:
    users = {owner: run(make_user("Member")), other: run(make_user("Member"))}
    ctx["users"] = users
    ctx["meeting"] = run(make_meeting(users[owner], shared_with=[users[other]]))
    ctx["folder"] = run(_add_recording(db, ctx["meeting"]))


@given("a completed meeting with a transcript, items and a recording")
def completed_meeting(ctx: dict, db, make_user, make_meeting, run, media: Media,
                      fake_jira) -> None:
    ctx["owner"] = run(make_user("Member"))
    meeting = ctx["meeting"] = run(make_meeting(ctx["owner"]))
    ctx["folder"] = run(_add_recording(db, meeting))
    fake_jira.add_issue("EPI-7")
    db.add_all([
        TranscriptSegment(meeting_id=meeting.id, seq=0, start_ms=0, end_ms=4000,
                          masked_text="We ship the export on Friday."),
        ActionItem(meeting_id=meeting.id, title="Ship the export", state="exported",
                   jira_issue_key="EPI-7"),
        ActionItem(meeting_id=meeting.id, title="Write the release note"),
        Decision(meeting_id=meeting.id, statement="The export ships on Friday."),
    ])
    run(db.flush())


# --- When -----------------------------------------------------------------------------------


@when(parsers.parse(
    'the Member uploads a {minutes:d}-minute {fmt} file of {size:d} MB with the title "{title}"'
))
def upload_valid(ctx: dict, db_client, run, media: Media, minutes: int, fmt: str, size: int,
                 title: str) -> None:
    _upload(ctx, db_client, run, media, filename=f"planning.{fmt.lower()}", size_mb=size,
            minutes=minutes, title=title)


@when("the Member uploads a valid MP4 file without a title")
def upload_without_title(ctx: dict, db_client, run, media: Media) -> None:
    _upload(ctx, db_client, run, media, filename="planning.mp4", size_mb=10, title=None)


@when(parsers.re(r"the Member uploads (?P<file>a PDF file|a [\d.]+ GB \w+ file|a \d+-minute \w+ file)$"))
def upload_invalid(ctx: dict, db_client, run, media: Media, file: str) -> None:
    if file == "a PDF file":
        _upload(ctx, db_client, run, media, filename="notes.pdf", size_mb=1)
    elif m := re.fullmatch(r"a ([\d.]+) GB (\w+) file", file):
        _upload(ctx, db_client, run, media, filename=f"long.{m[2].lower()}",
                size_mb=float(m[1]) * 1024)
    elif m := re.fullmatch(r"a (\d+)-minute (\w+) file", file):
        _upload(ctx, db_client, run, media, filename=f"long.{m[2].lower()}", size_mb=10,
                minutes=int(m[1]))


@when(parsers.parse('"{name}" tries to delete the recording'))
def other_deletes_recording(ctx: dict, db_client, auth_headers, run, name: str) -> None:
    url = f"/api/meetings/{ctx['meeting'].id}/recording"
    ctx["response"] = run(db_client.delete(url, headers=auth_headers(ctx["users"][name])))


@when("the owner deletes the meeting")
def owner_deletes_meeting(ctx: dict, db_client, auth_headers, run) -> None:
    url = f"/api/meetings/{ctx['meeting'].id}"
    ctx["response"] = run(db_client.delete(url, headers=auth_headers(ctx["owner"])))


# --- Then -----------------------------------------------------------------------------------


@then("the system creates a meeting linked to the file and to the Member")
def meeting_created(ctx: dict, db, run) -> None:
    assert ctx["response"].status_code == 201, ctx["response"].text
    meeting = run(db.get(Meeting, ctx["response"].json()["id"]))
    assert meeting.owner_id == ctx["user"].id
    assert meeting.title == "Sprint 12 planning"
    stored = run(db.scalar(select(MediaFile).where(MediaFile.meeting_id == meeting.id)))
    assert stored.kind == "original" and Path(stored.storage_path).is_file()
    ctx["meeting"] = meeting


@then("a processing job is started for it")
def job_started(ctx: dict, db, run, media: Media) -> None:
    job = run(db.scalar(select(Job).where(Job.meeting_id == ctx["meeting"].id)))
    assert job.status == "queued"
    assert media.kicks == 1


@then("the upload is rejected")
def upload_rejected(ctx: dict) -> None:
    assert 400 <= ctx["response"].status_code < 500, ctx["response"].text
    media_dir = Path(get_settings().media_dir)
    assert not media_dir.exists() or not any(p.is_file() for p in media_dir.rglob("*"))


@then("the message names the missing title")
def names_title(ctx: dict) -> None:
    assert "title" in ctx["response"].json()["detail"].lower()


@then(parsers.parse('the message names the rule "{rule}"'))
def names_rule(ctx: dict, rule: str) -> None:
    assert f"{rule} rule" in ctx["response"].json()["detail"].lower()


@then("the deletion is refused")
def deletion_refused(ctx: dict) -> None:
    assert ctx["response"].status_code == 403, ctx["response"].text


@then("the recording remains")
def recording_remains(ctx: dict, db, run) -> None:
    assert run(_count(db, MediaFile, ctx["meeting"].id)) == 2
    assert (ctx["folder"] / "original.mp4").is_file()


@then("the recording, transcript, items and decisions are removed")
def meeting_data_removed(ctx: dict, db, run) -> None:
    assert ctx["response"].status_code == 204, ctx["response"].text
    meeting_id = ctx["meeting"].id
    assert run(db.get(Meeting, meeting_id, populate_existing=True)) is None
    for model in (MediaFile, TranscriptSegment, ActionItem, Decision, Job):
        assert run(_count(db, model, meeting_id)) == 0, model.__name__
    assert not ctx["folder"].exists()


@then("the Jira issues that were already created are not changed")
def jira_untouched(fake_jira) -> None:
    assert fake_jira.requests == 0
    assert "EPI-7" in fake_jira.issues
