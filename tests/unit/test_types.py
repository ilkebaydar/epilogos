"""WBS-4.1: pipeline data types match docs/CONTRACTS.md §2.1."""

from pathlib import Path

from app.pipeline.types import (
    AudioChunk,
    MediaInfo,
    RawSegment,
    SpeakerTurn,
    TimedSegment,
    WordTime,
)


def test_audio_chunk_fields_and_path_coercion() -> None:
    chunk = AudioChunk(path="work/chunk_000.wav", offset_ms=600_000)
    assert chunk.path == Path("work/chunk_000.wav")
    assert chunk.offset_ms == 600_000


def test_audio_chunk_json_round_trip_for_checkpoints() -> None:
    # The preprocessing checkpoint stores the audio paths as JSON (CONTRACTS §2.7).
    chunk = AudioChunk(path=Path("work") / "audio.wav", offset_ms=0)
    restored = AudioChunk.model_validate(chunk.model_dump(mode="json"))
    assert restored == chunk


def test_raw_segment_speaker_defaults_to_none() -> None:
    # Cloud mode has no speaker labels (FR-18).
    seg = RawSegment(start_ms=0, end_ms=1500, text="hello")
    assert seg.speaker is None
    labelled = RawSegment(start_ms=0, end_ms=1500, text="hello", speaker="Speaker 1")
    assert labelled.speaker == "Speaker 1"


def test_media_info_fields() -> None:
    info = MediaInfo(format="mp4", duration_s=12.5, size_bytes=1024)
    assert (info.format, info.duration_s, info.size_bytes) == ("mp4", 12.5, 1024)


def test_speaker_turn_fields() -> None:
    turn = SpeakerTurn(start_ms=100, end_ms=900, label="Speaker 2")
    assert (turn.start_ms, turn.end_ms, turn.label) == (100, 900, "Speaker 2")


def test_field_names_match_contract() -> None:
    assert list(AudioChunk.model_fields) == ["path", "offset_ms"]
    assert list(RawSegment.model_fields) == ["start_ms", "end_ms", "text", "speaker"]
    assert list(MediaInfo.model_fields) == ["format", "duration_s", "size_bytes"]
    assert list(SpeakerTurn.model_fields) == ["start_ms", "end_ms", "label"]


def test_word_times_hold_no_text_and_are_never_stored() -> None:
    # Checkpoints are made with model_dump() after masking: nothing unmasked may slip in (FR-45).
    segment = TimedSegment(
        start_ms=0, end_ms=900, text="secret", words=[WordTime(start_ms=0, end_ms=900, end_char=6)]
    )
    assert "words" not in segment.model_dump()
    assert "words" not in segment.model_dump_json()
    assert set(WordTime.model_fields) == {"start_ms", "end_ms", "end_char"}
