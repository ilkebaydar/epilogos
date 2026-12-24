"""WBS-3.4: the pure parts of the real stage runners (CONTRACTS §2.7), no database.

The checkpoint helpers decide what is stored, so they are where FR-45 ("never unmasked text in a
checkpoint") is enforced. The runners themselves are tested on PostgreSQL in
tests/integration/test_pipeline_runners.py.
"""

import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from app.pipeline.types import AudioChunk, RawSegment, SpeakerTurn
from app.schemas.extraction import ActionItemDraft, DecisionDraft, ExtractionResult
from app.workers import runners, tasks
from app.workers.stages import STAGES

EMAIL = "alice@example.com"


def test_there_is_a_real_runner_for_every_stage() -> None:
    assert set(runners.PIPELINE_RUNNERS) == set(STAGES)
    assert all(runners.PIPELINE_RUNNERS[s] is not tasks.STUB_RUNNERS[s] for s in STAGES)


# --- preprocessing checkpoint: audio paths only ----------------------------------------------


def test_the_audio_checkpoint_holds_paths_and_offsets_only(tmp_path: Path) -> None:
    audio = tmp_path / "audio.wav"
    chunks = [
        AudioChunk(path=tmp_path / "chunk_000.wav", offset_ms=0),
        AudioChunk(path=tmp_path / "chunk_001.wav", offset_ms=600_000),
    ]

    saved = runners.audio_checkpoint(audio, chunks)

    assert saved == {
        "audio": str(audio),
        "chunks": [
            {"path": str(tmp_path / "chunk_000.wav"), "offset_ms": 0},
            {"path": str(tmp_path / "chunk_001.wav"), "offset_ms": 600_000},
        ],
    }
    json.dumps(saved)  # stored as JSONB


def test_chunks_come_back_from_the_audio_checkpoint(tmp_path: Path) -> None:
    chunks = [AudioChunk(path=tmp_path / "audio.wav", offset_ms=0)]
    saved = runners.audio_checkpoint(tmp_path / "audio.wav", chunks)

    assert runners.chunks_from_checkpoint(saved) == chunks
    assert runners.audio_from_checkpoint(saved) == tmp_path / "audio.wav"


@pytest.mark.parametrize(
    "saved",
    [None, {}, {"stub": True}, {"audio": "a.wav"}, {"audio": "a.wav", "chunks": []}],
)
def test_an_unusable_audio_checkpoint_is_an_error(saved: object) -> None:
    with pytest.raises(RuntimeError):
        runners.chunks_from_checkpoint(saved)


@pytest.mark.parametrize("audio", [None, "", "  ", 5])
def test_an_audio_checkpoint_without_an_audio_path_is_an_error(audio: object) -> None:
    saved = {"audio": audio, "chunks": [{"path": "a.wav", "offset_ms": 0}]}

    with pytest.raises(RuntimeError):
        runners.audio_from_checkpoint(saved)


# --- diarizing checkpoint: times and labels only ---------------------------------------------


def test_the_speaker_turn_checkpoint_holds_times_and_labels_only() -> None:
    turns = [SpeakerTurn(start_ms=0, end_ms=4_000, label="Speaker 1")]

    assert runners.turns_checkpoint(turns) == {
        "turns": [{"start_ms": 0, "end_ms": 4_000, "label": "Speaker 1"}]
    }


# --- masking ---------------------------------------------------------------------------------


def _segment(text: str, start: int = 0, end: int = 1_000, speaker: str | None = None) -> RawSegment:
    return RawSegment(start_ms=start, end_ms=end, text=text, speaker=speaker)


def test_masking_masks_every_segment_and_keeps_times_and_speakers() -> None:
    raw = [
        _segment(f"Send it to {EMAIL}.", 0, 1_000, "Speaker 1"),
        _segment("my password is hunter2", 1_000, 2_000, "Speaker 2"),
    ]

    masked, counts = runners.mask_segments(raw)

    assert [s.text for s in masked] == [
        "Send it to [e-mail masked].",
        "my password is [password masked]",
    ]
    assert [(s.start_ms, s.end_ms, s.speaker) for s in masked] == [
        (0, 1_000, "Speaker 1"),
        (1_000, 2_000, "Speaker 2"),
    ]
    assert counts == {"email": 1, "api_key": 0, "token": 0, "password": 1}


def test_a_secret_split_over_two_segments_is_masked_in_its_own_segment() -> None:
    raw = [
        _segment("The password is", 0, 1_000, "Speaker 1"),
        _segment("hunter2", 1_800, 2_400, "Speaker 2"),
        _segment("Okay, next topic.", 2_500, 4_000, "Speaker 1"),
    ]

    masked, counts = runners.mask_segments(raw)

    assert [s.text for s in masked] == [
        "The password is", "[password masked]", "Okay, next topic.",
    ]
    assert [(s.start_ms, s.end_ms, s.speaker) for s in masked] == [
        (s.start_ms, s.end_ms, s.speaker) for s in raw
    ]
    assert counts == {"email": 0, "api_key": 0, "token": 0, "password": 1}
    assert raw[1].text == "hunter2"  # the input is not changed


def test_masking_nothing_gives_zero_counts() -> None:
    assert runners.mask_segments([]) == ([], {"email": 0, "api_key": 0, "token": 0, "password": 0})


def test_the_masking_checkpoint_round_trips_and_holds_no_raw_text() -> None:
    masked, counts = runners.mask_segments([_segment(f"mail {EMAIL}", speaker="Speaker 1")])

    saved = runners.masking_checkpoint(masked, counts)

    assert EMAIL not in json.dumps(saved)
    assert saved["mask_counts"] == counts
    assert runners.segments_from_checkpoint(saved) == masked


@pytest.mark.parametrize("saved", [None, {}, {"stub": True}])
def test_an_unusable_masking_checkpoint_is_an_error(saved: object) -> None:
    with pytest.raises(RuntimeError):
        runners.segments_from_checkpoint(saved)


def test_speaker_labels_are_listed_once_in_order_of_first_appearance() -> None:
    segments = [
        _segment("a", speaker="Speaker 2"),
        _segment("b", speaker=None),
        _segment("c", speaker="Speaker 1"),
        _segment("d", speaker="Speaker 2"),
    ]

    assert runners.speaker_labels(segments) == ["Speaker 2", "Speaker 1"]


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [(0, 1_000, (0, 1_000)), (5_000, 5_000, (5_000, 5_001)), (5_000, 4_000, (5_000, 5_001))],
)
def test_segment_times_always_satisfy_start_before_end(
    start: int, end: int, expected: tuple[int, int]
) -> None:
    # transcript_segments has CHECK (start_ms < end_ms); a zero-length STT segment must not fail
    # the whole job.
    assert runners.segment_times(_segment("x", start, end)) == expected


# --- extracting --------------------------------------------------------------------------------


def test_the_extraction_checkpoint_round_trips() -> None:
    result = ExtractionResult(
        action_items=[ActionItemDraft(title="Fix login", description="by Friday", priority="High")],
        decisions=[DecisionDraft(statement="Demo moves to Tuesday")],
    )

    assert ExtractionResult.model_validate(runners.extraction_checkpoint(result)) == result


def test_every_text_field_of_the_extraction_is_masked_fr21() -> None:
    result = ExtractionResult(
        action_items=[
            ActionItemDraft(
                title=f"Mail {EMAIL}",
                description=f"to {EMAIL}",
                priority="Low",
                assignee_name=EMAIL,
            ),
            ActionItemDraft(title="Plain", description="Plain"),
        ],
        decisions=[
            DecisionDraft(statement=f"Ask {EMAIL}", rationale=f"{EMAIL} knows"),
            DecisionDraft(statement="Plain"),
        ],
    )

    masked = runners.masked_extraction(result)

    assert EMAIL not in masked.model_dump_json()
    assert masked.action_items[0].assignee_name == "[e-mail masked]"
    assert masked.action_items[0].priority == "Low"
    assert masked.action_items[1] == result.action_items[1]
    assert masked.decisions[1].rationale is None


def test_a_long_assignee_name_is_cut_to_the_column_size() -> None:
    assert runners.assignee_for_column("x" * 300) == "x" * 255
    assert runners.assignee_for_column(None) is None
    assert runners.assignee_for_column("  ") is None
    assert runners.assignee_for_column(" Ali ") == "Ali"


# --- the Celery entry points run the real stages ---------------------------------------------


@pytest.fixture
def fake_session(monkeypatch: pytest.MonkeyPatch) -> object:
    session = object()

    @asynccontextmanager
    async def worker_session():  # type: ignore[no-untyped-def]
        yield session

    monkeypatch.setattr(tasks, "worker_session", worker_session)
    return session


def test_process_job_runs_the_real_stages(
    monkeypatch: pytest.MonkeyPatch, fake_session: object
) -> None:
    seen: dict[str, object] = {}

    async def fake_run_job(db: object, job_id: uuid.UUID, *, runners: object = None) -> str:
        seen["runners"] = runners
        return "completed"

    monkeypatch.setattr(tasks, "run_job", fake_run_job)

    assert tasks.process_job.run(str(uuid.uuid4())) == "completed"
    assert seen["runners"] is runners.PIPELINE_RUNNERS


def test_process_next_runs_the_real_stages(
    monkeypatch: pytest.MonkeyPatch, fake_session: object
) -> None:
    seen: dict[str, object] = {}

    async def fake_drain(db: object, *, runners: object = None) -> list[uuid.UUID]:
        seen["runners"] = runners
        return []

    monkeypatch.setattr(tasks, "drain_queue", fake_drain)

    assert tasks.process_next.run() == []
    assert seen["runners"] is runners.PIPELINE_RUNNERS
