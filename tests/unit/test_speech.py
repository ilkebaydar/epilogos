"""WBS-5.1: finding speech and cutting long gaps without it (issue 51). No network."""

import random
import wave
from array import array
from pathlib import Path

import pytest

from app.pipeline import speech
from app.pipeline.speech import CutAudio, cut_gaps, speech_regions

RATE = speech.SAMPLE_RATE
WINDOW = speech.WINDOW_SAMPLES
PAD = speech.PAD_S * RATE
# Real speech from a public meeting; source and licence are in the .txt file beside it.
SPEECH_PCM = Path(__file__).parent / "data" / "ami_speech_16k.pcm"


def _windows(seconds: float) -> int:
    return round(seconds * RATE / WINDOW)


def _probs(*parts: tuple[float, float]) -> list[float]:
    """(seconds, speech probability) parts → one probability per window."""
    return [p for seconds, p in parts for _ in range(_windows(seconds))]


def _write(path: Path, samples: array) -> Path:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return path


def test_a_long_gap_in_the_middle_is_cut_with_padding_on_both_sides() -> None:
    probs = _probs((16, 0.9), (32, 0.01), (16, 0.9))
    total = len(probs) * WINDOW
    first, second = speech_regions(probs, total)
    assert first == (0, 16 * RATE + PAD)
    assert second == (48 * RATE - PAD, total)


def test_a_short_pause_is_not_cut() -> None:
    probs = _probs((16, 0.9), (speech.MIN_GAP_S - 0.5, 0.01), (16, 0.9))
    assert speech_regions(probs, len(probs) * WINDOW) == [(0, len(probs) * WINDOW)]


def test_gaps_at_the_start_and_the_end_are_cut() -> None:
    probs = _probs((32, 0.01), (16, 0.9), (32, 0.01))
    expected = [(32 * RATE - PAD, 48 * RATE + PAD)]
    assert speech_regions(probs, len(probs) * WINDOW) == expected


def test_no_speech_gives_no_regions() -> None:
    assert speech_regions(_probs((32, 0.05)), 32 * RATE) == []
    assert speech_regions([], 0) == []


def test_times_are_mapped_back_to_the_recording() -> None:
    # Kept: 0-10 s and 40-50 s, so the sent audio is 20 s long.
    cut = CutAudio(samples=array("h"), regions=[(0, 10 * RATE), (40 * RATE, 50 * RATE)])
    assert cut.original_ms(2_000, 5_000) == (2_000, 5_000)
    assert cut.original_ms(12_000, 15_000) == (42_000, 45_000)
    assert cut.original_ms(6_000, 10_000) == (6_000, 10_000)  # ends exactly at the cut
    assert cut.original_ms(10_000, 14_000) == (40_000, 44_000)  # starts exactly at the cut
    assert cut.original_ms(5_000, 15_000) == (5_000, 45_000)  # words on both sides
    assert cut.original_ms(18_000, 23_000) == (48_000, 50_000)  # Whisper ran past the end


def test_a_segment_that_only_touches_the_padding_does_not_stretch_over_the_gap() -> None:
    cut = CutAudio(samples=array("h"), regions=[(0, 10 * RATE), (40 * RATE, 50 * RATE)])
    inside_pad = round(speech.PAD_S * 1000) - 200
    assert cut.original_ms(10_000 - inside_pad, 14_000) == (40_000, 44_000)
    assert cut.original_ms(6_000, 10_000 + inside_pad) == (6_000, 10_000)


def test_cut_gaps_keeps_only_the_speech(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    samples = array("h", [100] * (16 * RATE) + [5] * (32 * RATE) + [200] * (16 * RATE))
    path = _write(tmp_path / "a.wav", samples)
    monkeypatch.setattr(
        speech, "_speech_probs", lambda _s: _probs((16, 0.9), (32, 0.01), (16, 0.9))
    )
    cut = cut_gaps(path)
    assert cut is not None
    assert len(cut.samples) == 32 * RATE + 2 * PAD
    assert cut.samples.count(100) == cut.samples.count(200) == 16 * RATE
    assert cut.original_ms(0, 1_000) == (0, 1_000)


def test_cut_gaps_leaves_a_file_it_cannot_read_alone(tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    path.write_bytes(b"RIFF-not-a-wav")
    assert cut_gaps(path) is None


def test_cut_gaps_leaves_a_wav_that_ends_in_the_middle_of_a_sample_alone(tmp_path: Path) -> None:
    path = _write(tmp_path / "a.wav", array("h", [0] * RATE))
    path.write_bytes(path.read_bytes()[:-1])
    assert cut_gaps(path) is None


def test_the_real_model_finds_speech_between_two_silences(tmp_path: Path) -> None:
    # Without this test a detector that never hears anything would pass all the others, and every
    # cloud transcript would be empty. 20 s of silence: the speech is not in the first batch.
    spoken = array("h", SPEECH_PCM.read_bytes())
    silence = array("h", [0]) * (20 * RATE)
    cut = cut_gaps(_write(tmp_path / "a.wav", silence + spoken + silence))
    assert cut is not None
    assert len(cut.regions) == 1
    start, end = cut.regions[0]
    assert start == pytest.approx(len(silence) - PAD, abs=RATE // 2)
    assert end == pytest.approx(len(silence) + len(spoken) + PAD, abs=RATE // 2)


@pytest.mark.parametrize("amplitude", [0, 60, 1_500])
def test_the_real_model_finds_no_speech_in_silence_or_noise(tmp_path: Path, amplitude: int) -> None:
    rng = random.Random(1)
    noise = array("h", [rng.randint(-amplitude, amplitude) for _ in range(20 * RATE)])
    cut = cut_gaps(_write(tmp_path / "a.wav", noise))
    assert cut is not None
    assert cut.regions == []
