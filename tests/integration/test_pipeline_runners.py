"""WBS-3.4: the real stages in the processing chain, on PostgreSQL (CONTRACTS §2.7).

FR-10–FR-21, FR-45; AC-12 (speakers), AC-53 and AC-54 (resume), AC-09/AC-10 (4 attempts).
Stub inference mode: transcription, diarization and extraction give their deterministic stub
output. FFmpeg is replaced by a fake that writes a small WAV (CI has no FFmpeg); one test runs
the real FFmpeg when it is installed.
"""

import json
import logging
import shutil
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import (
    ActionItem,
    Checkpoint,
    Decision,
    Job,
    MediaFile,
    Meeting,
    Role,
    User,
)
from app.db.models.transcript import Speaker, TranscriptSegment
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.types import AudioChunk, RawSegment, SpeakerTurn
from app.schemas.extraction import ActionItemDraft, DecisionDraft, ExtractionResult
from app.services import llm_client
from app.workers import runners, tasks
from app.workers.runners import PIPELINE_RUNNERS
from app.workers.tasks import StageContext, run_job
from tests.auth_helpers import bearer, use_test_secret

EMAIL = "alice@example.com"  # in the stub transcript (transcribe.STUB_SCRIPT)
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _write_wav(path: Path, seconds: float = 1.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16_000)
        out.writeframes(b"\x00\x00" * int(16_000 * seconds))


@pytest.fixture(autouse=True)
def stub_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, inference_mode="stub")
    for module in (tr, dz, llm_client):
        monkeypatch.setattr(module, "get_settings", lambda: settings)


class FakeFFmpeg:
    """Stands in for ``preprocess.extract_audio``: writes audio.wav (and two chunks for cloud)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __call__(
        self, media_path: Path, work_dir: Path, *, chunk_for_cloud: bool
    ) -> list[AudioChunk]:
        assert Path(media_path).is_file()
        self.calls.append(
            {
                "media": Path(media_path),
                "work_dir": Path(work_dir),
                "chunk_for_cloud": chunk_for_cloud,
            }
        )
        audio = Path(work_dir) / "audio.wav"
        _write_wav(audio)
        if not chunk_for_cloud:
            return [AudioChunk(path=audio, offset_ms=0)]
        chunks = [Path(work_dir) / "chunk_000.wav", Path(work_dir) / "chunk_001.wav"]
        for chunk in chunks:
            _write_wav(chunk, 0.5)
        return [AudioChunk(path=chunks[0], offset_ms=0), AudioChunk(path=chunks[1], offset_ms=500)]


@pytest.fixture
def ffmpeg(monkeypatch: pytest.MonkeyPatch) -> FakeFFmpeg:
    fake = FakeFFmpeg()
    monkeypatch.setattr(runners, "extract_audio", fake)
    return fake


async def _job(
    db: AsyncSession,
    tmp_path: Path,
    *,
    mode: str = "stub",
    speaker_count_hint: int | None = None,
    with_recording: bool = True,
    status: str = "queued",
    stage_attempts: dict[str, int] | None = None,
    checkpoints: dict[str, Any] | None = None,
) -> Job:
    role_id = (await db.execute(select(Role.id).where(Role.name == "Member"))).scalar_one()
    owner = User(email=f"{uuid4().hex[:10]}@example.com", password_hash="x", role_id=role_id)
    db.add(owner)
    await db.flush()
    meeting = Meeting(
        owner_id=owner.id,
        title="Sprint review",
        inference_mode=mode,
        speaker_count_hint=speaker_count_hint,
    )
    db.add(meeting)
    await db.flush()
    if with_recording:
        original = tmp_path / str(meeting.id) / "original.wav"
        _write_wav(original)
        db.add(
            MediaFile(
                meeting_id=meeting.id,
                kind="original",
                storage_path=str(original),
                format="wav",
                size_bytes=original.stat().st_size,
                duration_s=1.0,
            )
        )
    job = Job(meeting_id=meeting.id, status=status, stage_attempts=stage_attempts or {})
    db.add(job)
    await db.flush()
    for stage, output in (checkpoints or {}).items():
        db.add(Checkpoint(job_id=job.id, stage=stage, output=output))
    await db.flush()
    return job


async def _checkpoints(db: AsyncSession, job: Job) -> dict[str, Any]:
    rows = await db.execute(
        select(Checkpoint.stage, Checkpoint.output).where(Checkpoint.job_id == job.id)
    )
    return dict(rows.all())


async def _segments(db: AsyncSession, job: Job) -> list[TranscriptSegment]:
    query = select(TranscriptSegment).where(TranscriptSegment.meeting_id == job.meeting_id)
    return list((await db.execute(query.order_by(TranscriptSegment.seq))).scalars())


async def _count(db: AsyncSession, model: type, job: Job) -> int:
    query = select(func.count()).select_from(model).where(model.meeting_id == job.meeting_id)
    return (await db.execute(query)).scalar_one()


def _failing(times: int, exc: Exception, then: Callable[..., Any]) -> Callable[..., Any]:
    calls = {"n": 0}

    def run(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] <= times:
            raise exc
        return then(*args, **kwargs)

    run.calls = calls  # type: ignore[attr-defined]
    return run


# --- a full run in stub mode -----------------------------------------------------------------


async def test_a_stub_job_runs_every_real_stage_and_completes(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert job.stage_attempts == {
        s: 1 for s in ("preprocessing", "transcribing", "diarizing", "masking", "extracting")
    }
    segments = await _segments(db, job)
    assert [s.seq for s in segments] == [0, 1, 2, 3]
    assert [(s.start_ms, s.end_ms) for s in segments] == [
        (0, 4_000),
        (4_000, 9_500),
        (9_500, 15_000),
        (15_000, 21_000),
    ]
    assert await _count(db, ActionItem, job) >= 1
    assert await _count(db, Decision, job) >= 1


async def test_the_transcript_is_stored_masked_fr20_fr21(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    texts = [s.masked_text for s in await _segments(db, job)]
    assert texts[2] == "Please send the release notes to [e-mail masked] after the meeting."
    assert not any(EMAIL in t for t in texts)


async def test_no_checkpoint_holds_unmasked_text_fr45(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    saved = await _checkpoints(db, job)
    assert EMAIL not in json.dumps(saved)
    assert saved["transcribing"] is None  # raw text: nothing saved
    assert set(saved["preprocessing"]) == {"audio", "chunks"}
    assert all(set(t) == {"start_ms", "end_ms", "label"} for t in saved["diarizing"]["turns"])
    assert saved["masking"]["segments"][2]["text"].endswith("[e-mail masked] after the meeting.")
    assert saved["masking"]["mask_counts"]["email"] == 1
    assert ExtractionResult.model_validate(saved["extracting"])


async def test_speakers_are_saved_and_linked_in_local_and_stub_mode_ac12(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    speakers = (
        await db.execute(select(Speaker).where(Speaker.meeting_id == job.meeting_id))
    ).scalars()
    by_id = {s.id: s.generated_label for s in speakers}
    assert sorted(by_id.values()) == ["Speaker 1", "Speaker 2"]
    assert [by_id[s.speaker_id] for s in await _segments(db, job)] == [
        "Speaker 1",
        "Speaker 2",
        "Speaker 1",
        "Speaker 2",
    ]


async def test_diarizing_gets_the_audio_and_the_speaker_count_hint(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Path, int | None]] = []

    def fake_diarize(audio_path: Path, num_speakers: int | None) -> list[SpeakerTurn]:
        calls.append((Path(audio_path), num_speakers))
        return [SpeakerTurn(start_ms=0, end_ms=21_000, label="Speaker 1")]

    monkeypatch.setattr(runners, "diarize", fake_diarize)
    job = await _job(db, tmp_path, speaker_count_hint=3)

    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    assert calls == [(ffmpeg.calls[0]["work_dir"] / "audio.wav", 3)]


async def test_the_extracted_audio_is_recorded_beside_the_recording(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    files = {
        f.kind: f
        for f in (
            await db.execute(select(MediaFile).where(MediaFile.meeting_id == job.meeting_id))
        ).scalars()
    }
    assert set(files) == {"original", "extracted_audio"}
    audio = files["extracted_audio"]
    assert Path(audio.storage_path) == ffmpeg.calls[0]["work_dir"] / "audio.wav"
    assert Path(audio.storage_path).is_file()
    assert audio.format == "wav"
    assert audio.size_bytes == Path(audio.storage_path).stat().st_size
    # inside the meeting's folder, so deleting the recording or the meeting removes it (NFR-20)
    assert ffmpeg.calls[0]["work_dir"].parent == Path(files["original"].storage_path).parent
    assert ffmpeg.calls[0]["chunk_for_cloud"] is False


async def test_a_cloud_job_chunks_the_audio_and_has_no_speakers_fr18(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path, mode="cloud")

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert ffmpeg.calls[0]["chunk_for_cloud"] is True
    assert "diarizing" not in job.stage_attempts
    assert await _count(db, Speaker, job) == 0
    segments = await _segments(db, job)
    assert segments and all(s.speaker_id is None for s in segments)
    # the stub transcribes each chunk; the second one starts at its offset
    assert segments[-1].start_ms >= 500


# --- extraction ------------------------------------------------------------------------------


async def test_the_llm_only_gets_masked_text(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[RawSegment]] = []

    def fake_extract(segments: list[RawSegment]) -> ExtractionResult:
        seen.append(segments)
        return ExtractionResult(action_items=[], decisions=[])

    monkeypatch.setattr(runners, "extract", fake_extract)
    job = await _job(db, tmp_path)

    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    assert len(seen) == 1 and len(seen[0]) == 4
    assert not any(EMAIL in s.text for s in seen[0])
    assert seen[0][0].speaker == "Speaker 1"


async def test_extracted_items_and_decisions_are_saved_pending_and_masked(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = ExtractionResult(
        action_items=[
            ActionItemDraft(
                title="Fix the login bug",
                description="By Friday",
                priority="High",
                assignee_name="Ali",
            ),
            ActionItemDraft(title=f"Mail {EMAIL}", description="Today", assignee_name="x" * 300),
        ],
        decisions=[DecisionDraft(statement="Demo moves to Tuesday", rationale=f"ask {EMAIL}")],
    )
    monkeypatch.setattr(runners, "extract", lambda segments: result)
    job = await _job(db, tmp_path)

    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    items = list(
        (
            await db.execute(
                select(ActionItem)
                .where(ActionItem.meeting_id == job.meeting_id)
                .order_by(ActionItem.title)
            )
        ).scalars()
    )
    assert [(i.title, i.priority, i.assignee_name, i.state) for i in items] == [
        ("Fix the login bug", "High", "Ali", "pending"),
        ("Mail [e-mail masked]", "Medium", "x" * 255, "pending"),
    ]
    decision = (
        await db.execute(select(Decision).where(Decision.meeting_id == job.meeting_id))
    ).scalar_one()
    assert (decision.statement, decision.rationale) == (
        "Demo moves to Tuesday",
        "ask [e-mail masked]",
    )


# --- resume (FR-45, AC-53, AC-54) ------------------------------------------------------------


def _masked_checkpoint() -> dict[str, Any]:
    segments = [
        RawSegment(start_ms=0, end_ms=4_000, text="Ali fixes the bug.", speaker="Speaker 1")
    ]
    return runners.masking_checkpoint(
        segments, {"email": 0, "api_key": 0, "token": 0, "password": 0}
    )


async def test_a_job_stopped_during_extracting_does_not_transcribe_again_ac53(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_transcription(chunks: list[AudioChunk]) -> list[RawSegment]:
        raise AssertionError("transcription must not run again")

    seen: list[list[RawSegment]] = []

    def fake_extract(segments: list[RawSegment]) -> ExtractionResult:
        seen.append(segments)
        return ExtractionResult(
            action_items=[ActionItemDraft(title="Fix", description="Soon")], decisions=[]
        )

    monkeypatch.setattr(runners, "transcribe", no_transcription)
    monkeypatch.setattr(runners, "extract", fake_extract)
    # the recording may even be gone (FR-42): the masked transcript is enough
    job = await _job(
        db,
        tmp_path,
        with_recording=False,
        status="extracting",
        stage_attempts={
            "preprocessing": 1,
            "transcribing": 1,
            "diarizing": 1,
            "masking": 1,
            "extracting": 1,
        },
        checkpoints={
            "preprocessing": {"audio": "gone.wav", "chunks": []},
            "transcribing": None,
            "masking": _masked_checkpoint(),
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert ffmpeg.calls == []
    assert [s.text for s in seen[0]] == ["Ali fixes the bug."]
    assert job.stage_attempts["extracting"] == 2
    assert await _count(db, ActionItem, job) == 1


async def test_a_job_stopped_during_diarizing_transcribes_again_ac54(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "work" / "audio.wav"
    _write_wav(audio)
    counting = _failing(0, RuntimeError(), tr.transcribe)
    monkeypatch.setattr(runners, "transcribe", counting)
    job = await _job(
        db,
        tmp_path,
        status="diarizing",
        stage_attempts={"preprocessing": 1, "transcribing": 1, "diarizing": 1},
        checkpoints={
            "preprocessing": runners.audio_checkpoint(audio, [AudioChunk(path=audio, offset_ms=0)]),
            "transcribing": None,
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert counting.calls["n"] == 1  # type: ignore[attr-defined]
    assert ffmpeg.calls == []  # preprocessing is not repeated
    assert job.stage_attempts["transcribing"] == 2
    assert job.stage_attempts["diarizing"] == 2
    assert len(await _segments(db, job)) == 4


async def test_resuming_without_the_extracted_audio_fails_the_stage(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    missing = tmp_path / "work" / "audio.wav"
    job = await _job(
        db,
        tmp_path,
        status="transcribing",
        stage_attempts={"preprocessing": 1, "transcribing": 1},
        checkpoints={
            "preprocessing": runners.audio_checkpoint(
                missing, [AudioChunk(path=missing, offset_ms=0)]
            )
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "failed"

    assert job.failed_stage == "transcribing"
    assert job.error_message == "transcribing failed after 4 attempts (FileNotFoundError)."


# --- attempts (FR-13, AC-09, AC-10) ----------------------------------------------------------


async def test_a_stage_that_fails_three_times_completes_on_its_fourth_attempt(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    flaky = _failing(3, RuntimeError("STT request failed with HTTP 503"), tr.transcribe)
    monkeypatch.setattr(runners, "transcribe", flaky)
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert job.stage_attempts["transcribing"] == 4
    assert len(await _segments(db, job)) == 4


async def test_a_fourth_failure_fails_the_job_without_quoting_meeting_text(
    db: AsyncSession,
    tmp_path: Path,
    ffmpeg: FakeFFmpeg,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = _failing(99, RuntimeError(f"could not parse: send it to {EMAIL}"), tr.transcribe)
    monkeypatch.setattr(runners, "transcribe", broken)
    job = await _job(db, tmp_path)

    with caplog.at_level(logging.WARNING, logger="app.workers.errors"):
        assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "failed"

    assert broken.calls["n"] == 4  # type: ignore[attr-defined]
    assert job.failed_stage == "transcribing"
    assert job.stage_attempts["transcribing"] == 4
    assert job.error_message == "transcribing failed after 4 attempts (RuntimeError)."
    assert await _count(db, TranscriptSegment, job) == 0
    # The detail is in the worker log only: every failed attempt, masked, the last as an error.
    levels = [r.levelname for r in caplog.records]
    assert levels == ["WARNING", "WARNING", "WARNING", "ERROR"]
    last = caplog.records[-1].getMessage()
    assert "RuntimeError: could not parse: send it to [e-mail masked]" in last
    assert EMAIL not in caplog.text


async def test_without_the_recording_preprocessing_fails(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path, with_recording=False)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "failed"

    assert job.failed_stage == "preprocessing"
    assert job.stage_attempts == {"preprocessing": 4}
    assert job.error_message == "preprocessing failed after 4 attempts (FileNotFoundError)."
    assert ffmpeg.calls == []


# --- reruns and odd transcripts --------------------------------------------------------------


async def test_running_again_replaces_the_transcript_and_the_pending_items(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    old_speaker = Speaker(meeting_id=job.meeting_id, generated_label="Speaker 9")
    db.add(old_speaker)
    await db.flush()
    db.add_all(
        [
            TranscriptSegment(
                meeting_id=job.meeting_id,
                speaker_id=old_speaker.id,
                seq=0,
                start_ms=0,
                end_ms=1,
                masked_text="old",
            ),
            TranscriptSegment(
                meeting_id=job.meeting_id, seq=7, start_ms=0, end_ms=1, masked_text="old"
            ),
            ActionItem(meeting_id=job.meeting_id, title="old", description=""),
            Decision(meeting_id=job.meeting_id, statement="old"),
        ]
    )
    await db.flush()

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert (await _segments(db, job))[0].masked_text.startswith("Good morning")
    assert await _count(db, TranscriptSegment, job) == 4
    labels = (
        (
            await db.execute(
                select(Speaker.generated_label).where(Speaker.meeting_id == job.meeting_id)
            )
        )
        .scalars()
        .all()
    )
    assert sorted(labels) == ["Speaker 1", "Speaker 2"]
    titles = (
        (await db.execute(select(ActionItem.title).where(ActionItem.meeting_id == job.meeting_id)))
        .scalars()
        .all()
    )
    assert "old" not in titles
    statements = (
        (await db.execute(select(Decision.statement).where(Decision.meeting_id == job.meeting_id)))
        .scalars()
        .all()
    )
    assert "old" not in statements


async def test_an_empty_transcript_completes_without_items(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runners, "transcribe", lambda chunks: [])
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert await _count(db, TranscriptSegment, job) == 0
    assert await _count(db, ActionItem, job) == 0
    assert await _count(db, Decision, job) == 0


async def test_a_zero_length_segment_does_not_fail_the_job(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runners,
        "transcribe",
        lambda chunks: [RawSegment(start_ms=2_000, end_ms=2_000, text="Okay.")],
    )
    job = await _job(db, tmp_path, mode="cloud")

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert [(s.start_ms, s.end_ms) for s in await _segments(db, job)] == [(2_000, 2_001)]


# --- real FFmpeg -----------------------------------------------------------------------------


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not on PATH")
async def test_preprocessing_with_the_real_ffmpeg(db: AsyncSession, tmp_path: Path) -> None:
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    saved = (await _checkpoints(db, job))["preprocessing"]
    audio = Path(saved["audio"])
    with wave.open(str(audio), "rb") as wav:
        assert (wav.getnchannels(), wav.getframerate()) == (1, 16_000)


@pytest.mark.parametrize(
    "function", ["extract_audio", "transcribe", "diarize", "mask_segments", "extract"]
)
async def test_every_stage_can_be_retried_after_a_failed_attempt(
    db: AsyncSession,
    tmp_path: Path,
    ffmpeg: FakeFFmpeg,
    monkeypatch: pytest.MonkeyPatch,
    function: str,
) -> None:
    # A failed attempt rolls the session back, which expires the rows the chain loaded; the next
    # attempt must not read them lazily (an async session refuses that: MissingGreenlet).
    original = getattr(runners, function)
    monkeypatch.setattr(runners, function, _failing(1, RuntimeError("boom"), original))
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed", job.error_message

    assert 2 in job.stage_attempts.values()


# --- review points (WBS-3.4 review) ----------------------------------------------------------


async def test_no_transaction_is_open_while_ffmpeg_or_diarization_runs(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    # These calls can take minutes; an open transaction would sit "idle in transaction".
    seen: dict[str, bool] = {}

    def checked(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def run(*args: Any, **kwargs: Any) -> Any:
            seen[name] = db.in_transaction()
            return function(*args, **kwargs)

        return run

    monkeypatch.setattr(runners, "extract_audio", checked("extract_audio", ffmpeg))
    monkeypatch.setattr(runners, "diarize", checked("diarize", dz.diarize))
    job = await _job(db, tmp_path)

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert seen == {"extract_audio": False, "diarize": False}


async def test_masking_without_the_diarized_transcript_fails_outside_cloud_mode(
    db: AsyncSession, tmp_path: Path
) -> None:
    job = await _job(db, tmp_path)
    meeting = await db.get(Meeting, job.meeting_id)
    raw = [RawSegment(start_ms=0, end_ms=1_000, text="Hello.")]
    ctx = StageContext(db=db, job=job, meeting=meeting, carried={"transcribing": raw})

    with pytest.raises(RuntimeError):
        await PIPELINE_RUNNERS["masking"](ctx)


async def test_a_job_stopped_during_masking_transcribes_and_diarizes_again_ac54(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    audio = tmp_path / "work" / "audio.wav"
    _write_wav(audio)
    old_turns = runners.turns_checkpoint([SpeakerTurn(start_ms=0, end_ms=1, label="Speaker 9")])
    job = await _job(
        db,
        tmp_path,
        status="masking",
        stage_attempts={"preprocessing": 1, "transcribing": 1, "diarizing": 1, "masking": 1},
        checkpoints={
            "preprocessing": runners.audio_checkpoint(audio, [AudioChunk(path=audio, offset_ms=0)]),
            "transcribing": None,
            "diarizing": old_turns,
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert job.stage_attempts["transcribing"] == 2
    assert job.stage_attempts["diarizing"] == 2
    assert (await _checkpoints(db, job))["diarizing"] != old_turns
    assert len(await _segments(db, job)) == 4


async def test_a_new_run_keeps_reviewed_items_and_updates_the_extracted_audio_row(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg
) -> None:
    job = await _job(db, tmp_path)
    kept = [
        ActionItem(
            meeting_id=job.meeting_id,
            title=state,
            description="",
            state=state,
            jira_issue_key=f"EPI-{n}" if state == "exported" else None,
        )
        for n, state in enumerate(("approved", "rejected", "exported"), start=1)
    ]
    stale = MediaFile(
        meeting_id=job.meeting_id,
        kind="extracted_audio",
        storage_path=str(tmp_path / "old.wav"),
        format="wav",
        size_bytes=1,
    )
    db.add_all([*kept, stale])
    await db.flush()

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    titles = (
        (await db.execute(select(ActionItem.title).where(ActionItem.meeting_id == job.meeting_id)))
        .scalars()
        .all()
    )
    assert {"approved", "rejected", "exported"} <= set(titles)
    await db.refresh(stale)
    assert Path(stale.storage_path) == ffmpeg.calls[0]["work_dir"] / "audio.wav"
    assert stale.size_bytes == Path(stale.storage_path).stat().st_size


async def test_the_extraction_checkpoint_holds_no_unmasked_text(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    leaky = ExtractionResult(
        action_items=[ActionItemDraft(title="Mail", description=f"to {EMAIL}")],
        decisions=[DecisionDraft(statement=f"Ask {EMAIL}")],
    )
    monkeypatch.setattr(runners, "extract", lambda segments: leaky)
    job = await _job(db, tmp_path)

    await run_job(db, job.id, runners=PIPELINE_RUNNERS)

    assert EMAIL not in json.dumps((await _checkpoints(db, job))["extracting"])


# --- cloud mode with speakers from the remote service (WBS-12.4, DIARIZATION_URL) -------------

# What the cloud provider gives when the speakers come from the remote service: not merged yet
# (transcribe.py leaves that to the diarizing stage, so two people's words are never joined).
CLOUD_SEGMENTS = [
    RawSegment(start_ms=0, end_ms=800, text="Good morning"),
    RawSegment(start_ms=900, end_ms=1_500, text="everyone here"),
    RawSegment(start_ms=1_600, end_ms=2_400, text=f"Mail {EMAIL}."),
]
REMOTE_TURNS = [
    SpeakerTurn(start_ms=0, end_ms=1_550, label="SPEAKER_07"),
    SpeakerTurn(start_ms=1_550, end_ms=3_000, label="SPEAKER_02"),
]


@pytest.fixture
def remote_speakers(monkeypatch: pytest.MonkeyPatch) -> None:
    """The chain runs diarizing in cloud mode, as with DIARIZATION_URL set."""
    settings = Settings(
        _env_file=None,
        inference_mode="cloud",
        diarization_url="https://gpu.example.org",
        diarization_token="test-token",
    )
    assert settings.remote_diarization
    monkeypatch.setattr(tasks, "get_settings", lambda: settings)


def _cloud_transcript(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    calls = {"transcribe": 0, "diarize": 0}

    def fake_transcribe(chunks: list[AudioChunk]) -> list[RawSegment]:
        calls["transcribe"] += 1
        return [s.model_copy() for s in CLOUD_SEGMENTS]

    def fake_diarize(audio: Path, hint: int | None) -> list[SpeakerTurn]:
        calls["diarize"] += 1
        return list(REMOTE_TURNS)

    monkeypatch.setattr(runners, "transcribe", fake_transcribe)
    monkeypatch.setattr(runners, "diarize", fake_diarize)
    return calls


async def _owner(db: AsyncSession, job: Job) -> User:
    meeting = await db.get(Meeting, job.meeting_id)
    owner = await db.get(User, meeting.owner_id)
    assert owner is not None
    return owner


async def test_cloud_with_remote_speakers_stores_them_and_shows_them_in_the_transcript(
    db: AsyncSession,
    db_client: AsyncClient,
    tmp_path: Path,
    ffmpeg: FakeFFmpeg,
    monkeypatch: pytest.MonkeyPatch,
    remote_speakers: None,
) -> None:
    use_test_secret(monkeypatch)
    calls = _cloud_transcript(monkeypatch)
    job = await _job(db, tmp_path, mode="cloud")

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert calls == {"transcribe": 1, "diarize": 1}
    assert job.stage_attempts["diarizing"] == 1
    assert await _count(db, Speaker, job) == 2
    owner = await _owner(db, job)
    response = await db_client.get(
        f"/api/meetings/{job.meeting_id}/transcript", headers=bearer(owner)
    )
    assert response.status_code == 200
    # the two short segments of one speaker are merged after the speakers are known
    assert [(s["speaker_name"], s["masked_text"]) for s in response.json()] == [
        ("Speaker 1", "Good morning everyone here"),
        ("Speaker 2", "Mail [e-mail masked]."),
    ]


async def test_cloud_without_remote_speakers_stays_as_it_was_fr18(
    db: AsyncSession, tmp_path: Path, ffmpeg: FakeFFmpeg, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _cloud_transcript(monkeypatch)
    job = await _job(db, tmp_path, mode="cloud")

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert calls == {"transcribe": 1, "diarize": 0}
    assert "diarizing" not in job.stage_attempts
    assert await _count(db, Speaker, job) == 0
    segments = await _segments(db, job)
    # transcribe.py merges in this case; the chain hands its segments on unchanged
    assert [s.masked_text for s in segments] == [
        "Good morning",
        "everyone here",
        "Mail [e-mail masked].",
    ]
    assert all(s.speaker_id is None for s in segments)


async def test_cloud_masking_uses_the_transcript_of_this_run_without_diarizing(
    db: AsyncSession, tmp_path: Path
) -> None:
    job = await _job(db, tmp_path, mode="cloud")
    meeting = await db.get(Meeting, job.meeting_id)
    raw = [RawSegment(start_ms=0, end_ms=1_000, text="Hello.")]
    ctx = StageContext(db=db, job=job, meeting=meeting, carried={"transcribing": raw})

    result = await PIPELINE_RUNNERS["masking"](ctx)

    assert [(s.text, s.speaker) for s in result.carry] == [("Hello.", None)]


async def test_cloud_with_remote_speakers_resumes_after_a_stop_during_masking_ac54(
    db: AsyncSession,
    tmp_path: Path,
    ffmpeg: FakeFFmpeg,
    monkeypatch: pytest.MonkeyPatch,
    remote_speakers: None,
) -> None:
    calls = _cloud_transcript(monkeypatch)
    audio = tmp_path / "work" / "audio.wav"
    _write_wav(audio)
    old_turns = runners.turns_checkpoint([SpeakerTurn(start_ms=0, end_ms=1, label="Speaker 9")])
    job = await _job(
        db,
        tmp_path,
        mode="cloud",
        status="masking",
        stage_attempts={"preprocessing": 1, "transcribing": 1, "diarizing": 1, "masking": 1},
        checkpoints={
            "preprocessing": runners.audio_checkpoint(audio, [AudioChunk(path=audio, offset_ms=0)]),
            "transcribing": None,
            "diarizing": old_turns,
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert calls == {"transcribe": 1, "diarize": 1}
    assert ffmpeg.calls == []  # preprocessing is not repeated
    assert job.stage_attempts["transcribing"] == 2
    assert job.stage_attempts["diarizing"] == 2
    assert (await _checkpoints(db, job))["diarizing"] != old_turns
    segments = await _segments(db, job)
    assert [s.masked_text for s in segments] == ["Good morning everyone here", "Mail [e-mail masked]."]
    assert all(s.speaker_id is not None for s in segments)


async def test_cloud_with_remote_speakers_resumes_at_extracting_without_new_calls_ac53(
    db: AsyncSession,
    tmp_path: Path,
    ffmpeg: FakeFFmpeg,
    monkeypatch: pytest.MonkeyPatch,
    remote_speakers: None,
) -> None:
    calls = _cloud_transcript(monkeypatch)
    seen: list[list[RawSegment]] = []

    def fake_extract(segments: list[RawSegment]) -> ExtractionResult:
        seen.append(segments)
        return ExtractionResult(action_items=[], decisions=[])

    monkeypatch.setattr(runners, "extract", fake_extract)
    job = await _job(
        db,
        tmp_path,
        mode="cloud",
        with_recording=False,
        status="extracting",
        stage_attempts={
            "preprocessing": 1,
            "transcribing": 1,
            "diarizing": 1,
            "masking": 1,
            "extracting": 1,
        },
        checkpoints={
            "preprocessing": {"audio": "gone.wav", "chunks": []},
            "transcribing": None,
            "masking": _masked_checkpoint(),
        },
    )

    assert await run_job(db, job.id, runners=PIPELINE_RUNNERS) == "completed"

    assert calls == {"transcribe": 0, "diarize": 0}
    assert ffmpeg.calls == []
    assert [(s.text, s.speaker) for s in seen[0]] == [("Ali fixes the bug.", "Speaker 1")]
