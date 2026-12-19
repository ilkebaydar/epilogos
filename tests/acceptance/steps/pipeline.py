"""Steps for 04_transcript_and_speakers.feature and AC-14 (WBS-3.4; FR-15–FR-20).

A real job runs end to end: an MP4 made with FFmpeg is uploaded through the upload endpoint
(the real ``probe``), and the worker drains the queue with the real stages
(``runners.PIPELINE_RUNNERS``). Preprocessing runs FFmpeg; transcription and diarization use
their stub backends (``INFERENCE_MODE=stub``): a fixed script whose times match the stub
speaker turns. AC-14 adds an e-mail address and an API key to that script.

"Local mode" and "cloud mode" are the meeting's ``inference_mode``, which decides whether the
diarizing stage runs (FR-17, FR-18). The models behind the stages stay stubs: these scenarios
check the chain and what it stores, not the models (NFR-14 is measured by the benchmark).
"""

import shutil
import subprocess
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, then, when
from sqlalchemy import select

from app.api import meetings
from app.core.config import get_settings
from app.db.models import Checkpoint, Job, Meeting, TranscriptSegment
from app.pipeline import transcribe
from app.workers.runners import PIPELINE_RUNNERS
from app.workers.tasks import drain_queue
from tests.auth_helpers import bearer

FFMPEG = shutil.which("ffmpeg")
RECORDING_SECONDS = 22  # the stub script runs to 21 s
SECRET_EMAIL = "ali@example.com"
SECRET_API_KEY = "sk-live4f9a8b7c6d5e4f3a2b1c0d9e"


@pytest.fixture
def recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A short MP4 with a video and an audio track, and an empty media folder."""
    if FFMPEG is None:
        pytest.skip("ffmpeg is not installed: the preprocessing stage cannot run")
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    get_settings.cache_clear()
    monkeypatch.setattr(meetings, "kick_worker", lambda: None)  # the steps drain the queue
    path = tmp_path / "sprint-review.mp4"
    subprocess.run(
        [FFMPEG, "-nostdin", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={RECORDING_SECONDS}",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={RECORDING_SECONDS}",
         "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(path)],
        check=True, capture_output=True, timeout=60,
    )
    yield path
    get_settings.cache_clear()


def _upload(ctx: dict, db_client, run, path: Path, *, speakers: int | None = None) -> None:
    data = {"title": "Sprint review"}
    if speakers is not None:
        data["speaker_count_hint"] = str(speakers)
    with path.open("rb") as file:
        response = run(db_client.post(
            "/api/meetings", data=data, files={"file": (path.name, file, "video/mp4")},
            headers=bearer(ctx["owner"]),
        ))
    assert response.status_code == 201, response.text
    ctx["meeting_id"] = response.json()["id"]


def _owner(ctx: dict, make_user, run):
    if "owner" not in ctx:
        ctx["owner"] = run(make_user("Member"))
    return ctx["owner"]


def _complete(ctx: dict, db, run) -> None:
    """Set the meeting's mode if the scenario named one, then let the worker drain the queue."""
    meeting = run(db.get(Meeting, ctx["meeting_id"]))
    if "mode" in ctx:
        meeting.inference_mode = ctx["mode"]
        run(db.commit())
    run(drain_queue(db, runners=PIPELINE_RUNNERS))
    job = run(db.scalar(select(Job).where(Job.meeting_id == meeting.id)))
    run(db.refresh(job))
    assert job.status == "completed", (job.status, job.error_message)


def _segments(ctx: dict, db_client, run, meeting_id=None) -> list[dict]:
    path = f"/api/meetings/{meeting_id or ctx['meeting_id']}/transcript"
    response = run(db_client.get(path, headers=bearer(ctx["owner"])))
    assert response.status_code == 200, response.text
    return response.json()


# --- Given ----------------------------------------------------------------------------------


@given("a job for an MP4 recording")
def job_for_mp4(ctx: dict, make_user, db_client, run, recording: Path) -> None:
    _owner(ctx, make_user, run)
    _upload(ctx, db_client, run, recording)


@given(parsers.parse("the system runs in {mode} mode"))
def system_mode(ctx: dict, mode: str) -> None:
    ctx["mode"] = mode


@given("a recording with two speakers")
def two_speakers(ctx: dict, make_user, db_client, run, recording: Path) -> None:
    _owner(ctx, make_user, run)
    _upload(ctx, db_client, run, recording, speakers=2)


@given(parsers.parse('a completed meeting with segments labelled "{label}"'))
def completed_with_label(ctx: dict, db, make_user, make_meeting, db_client, run,
                         recording: Path, label: str) -> None:
    _owner(ctx, make_user, run)
    _upload(ctx, db_client, run, recording, speakers=2)
    _complete(ctx, db, run)
    before = _segments(ctx, db_client, run)
    ctx["labelled"] = [s["id"] for s in before if s["speaker_name"] == label]
    assert ctx["labelled"], f"no segment is labelled {label}"
    # Another meeting with the same label, which a rename must not touch.
    from app.db.models.transcript import Speaker

    other = ctx["other_meeting"] = run(make_meeting(ctx["owner"]))
    speaker = Speaker(meeting_id=other.id, generated_label=label)
    db.add(speaker)
    run(db.flush())
    db.add(TranscriptSegment(meeting_id=other.id, speaker_id=speaker.id, seq=0, start_ms=0,
                             end_ms=1000, masked_text="Another meeting."))
    run(db.flush())


@given(parsers.parse(
    'a recording in which a speaker says the e-mail "{email}" and an API key'
))
def recording_with_secrets(ctx: dict, make_user, db_client, run, recording: Path,
                           monkeypatch: pytest.MonkeyPatch, email: str) -> None:
    assert email == SECRET_EMAIL
    script = list(transcribe.STUB_SCRIPT)
    start, end, _ = script[2]
    script[2] = (start, end, f"Send it to {email}, the key is {SECRET_API_KEY}.")
    monkeypatch.setattr(transcribe, "STUB_SCRIPT", tuple(script))
    _owner(ctx, make_user, run)
    _upload(ctx, db_client, run, recording)


# --- When -----------------------------------------------------------------------------------


@when("the job completes")
@when("a job completes")
def job_completes(ctx: dict, db, make_user, db_client, run, request) -> None:
    if "meeting_id" not in ctx:  # AC-43 names no recording: upload one
        _owner(ctx, make_user, run)
        _upload(ctx, db_client, run, request.getfixturevalue("recording"))
    _complete(ctx, db, run)


@when(parsers.parse('a Member renames "{label}" to "{name}"'))
def rename(ctx: dict, db_client, run, label: str, name: str) -> None:
    segments = _segments(ctx, db_client, run)
    speaker_id = next(s["speaker_id"] for s in segments if s["speaker_name"] == label)
    path = f"/api/meetings/{ctx['meeting_id']}/speakers/{speaker_id}"
    response = run(db_client.patch(path, json={"display_name": name},
                                   headers=bearer(ctx["owner"])))
    assert response.status_code == 200, response.text


# --- Then -----------------------------------------------------------------------------------


@then("the transcript is a list of segments in time order")
def segments_in_order(ctx: dict, db_client, run) -> None:
    segments = ctx["segments"] = _segments(ctx, db_client, run)
    assert len(segments) == len(transcribe.STUB_SCRIPT)
    starts = [s["start_ms"] for s in segments]
    assert starts == sorted(starts)


@then("every segment has a start time, an end time and text")
def segments_complete(ctx: dict) -> None:
    for segment in ctx["segments"]:
        assert 0 <= segment["start_ms"] < segment["end_ms"]
        assert segment["masked_text"].strip()


@then(parsers.parse('every segment has a speaker label such as "{first}" or "{second}"'))
def speaker_labels(ctx: dict, db_client, run, first: str, second: str) -> None:
    labels = {s["speaker_name"] for s in _segments(ctx, db_client, run)}
    assert labels == {first, second}


@then("the transcript segments are stored without speaker labels")
def no_speaker_labels(ctx: dict, db_client, run) -> None:
    segments = _segments(ctx, db_client, run)
    assert segments
    assert all(s["speaker_id"] is None and s["speaker_name"] is None for s in segments)


@then(parsers.parse('every segment that was labelled "{label}" in this meeting shows "{name}"'))
def renamed_everywhere(ctx: dict, db_client, run, label: str, name: str) -> None:
    shown = {s["id"]: s["speaker_name"] for s in _segments(ctx, db_client, run)}
    assert all(shown[i] == name for i in ctx["labelled"])
    assert label not in shown.values()


@then("no other meeting is changed")
def other_meeting_unchanged(ctx: dict, db_client, run) -> None:
    (segment,) = _segments(ctx, db_client, run, ctx["other_meeting"].id)
    assert segment["speaker_name"] == "Speaker 1"


@then("the stored transcript contains neither the e-mail nor the API key")
def secrets_not_stored(ctx: dict, db, db_client, run) -> None:
    stored = " ".join(s["masked_text"] for s in _segments(ctx, db_client, run))
    assert "[e-mail masked]" in stored and "[API key masked]" in stored
    job = run(db.scalar(select(Job).where(Job.meeting_id == ctx["meeting_id"])))
    saved = run(db.scalars(select(Checkpoint.output).where(Checkpoint.job_id == job.id)))
    for text in (stored, str(list(saved))):
        assert SECRET_EMAIL not in text
        assert SECRET_API_KEY not in text
