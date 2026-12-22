"""Data types passed between pipeline stages (docs/CONTRACTS.md §2.1). Owner: Furkan, WBS-4.1.

Plain data, no behaviour: changing a field needs a team decision and a CONTRACTS.md update.
"""

from pathlib import Path

from pydantic import BaseModel, Field


class AudioChunk(BaseModel):
    path: Path
    offset_ms: int  # start of this chunk in the original recording


class RawSegment(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None  # "Speaker 1" … in local mode, None in cloud mode


class WordTime(BaseModel):
    """When one word of a segment was spoken, and where it ends in the segment's text."""

    start_ms: int
    end_ms: int
    end_char: int


class TimedSegment(RawSegment):
    """A segment from faster-whisper with its word times, used only between transcribe.py and
    align.py. They hold no text and are left out of every dump, so they never reach a checkpoint."""

    words: list[WordTime] = Field(exclude=True, repr=False)


class MediaInfo(BaseModel):
    format: str  # "mp4" | "mkv" | "wav"
    duration_s: float
    size_bytes: int


class SpeakerTurn(BaseModel):
    start_ms: int
    end_ms: int
    label: str  # "Speaker 1", "Speaker 2", …
