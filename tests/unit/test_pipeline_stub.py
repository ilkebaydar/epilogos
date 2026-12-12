"""WBS-6.3: the stub pipeline stages fit together (AC-12 in stub mode).

transcribe → diarize → align, all in stub mode: every transcript segment gets a speaker label.
Lives here rather than in a stage's own tests because it needs all three stages.
"""

from pathlib import Path

import pytest

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.align import assign_speakers
from app.pipeline.types import AudioChunk


@pytest.fixture(autouse=True)
def stub(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, inference_mode="stub")
    monkeypatch.setattr(tr, "get_settings", lambda: settings)
    monkeypatch.setattr(dz, "get_settings", lambda: settings)


def test_stub_turns_match_the_stub_transcript() -> None:
    segments = tr.transcribe([AudioChunk(path=Path("audio.wav"), offset_ms=0)])

    labelled = assign_speakers(segments, dz.diarize(Path("audio.wav"), None))

    assert all(s.speaker in {"Speaker 1", "Speaker 2"} for s in labelled)
    assert len({s.speaker for s in labelled}) == 2
