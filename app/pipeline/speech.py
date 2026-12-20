"""Find speech and cut long gaps without it, before cloud transcription. Owner: Furkan, WBS-5.1.

Whisper invents text where nobody speaks ("Thank you." over background noise) and can move the
next real sentence into the gap. Its own scores do not show this reliably, so the gaps are not
sent at all; ``CutAudio.original_ms`` maps the returned times back. Local mode does the same
with faster-whisper's ``vad_filter``.

The detector is Silero VAD v6 (MIT, https://github.com/snakers4/silero-vad): the 1.2 MB file in
``assets/`` is the one faster-whisper ships. It runs on the CPU with onnxruntime, no network.
"""

import wave
from array import array
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

SAMPLE_RATE = 16_000  # what preprocess.py writes and the detector expects
WINDOW_SAMPLES = 512  # one speech probability per 32 ms
_CONTEXT_SAMPLES = 64  # end of the previous window, which the model also wants
_BATCH_WINDOWS = 500  # 16 s at a time keeps memory low

# Careful on purpose: losing a quietly spoken word is worse than sending a little noise. The
# detector's usual threshold is 0.5, and only gaps of MIN_GAP_S or more are cut, keeping PAD_S
# on each side.
SPEECH_PROB_FROM = 0.35
MIN_GAP_S = 4
PAD_S = 1

Region = tuple[int, int]  # start and end sample


@dataclass(frozen=True)
class CutAudio:
    """What is left of a chunk: its samples and where they were in the chunk."""

    samples: "array[int]"
    regions: list[Region]  # empty: nobody speaks

    def original_ms(self, start_ms: int, end_ms: int) -> tuple[int, int]:
        """Times in the cut audio → times in the chunk.

        A segment that reaches over a cut only by the padding has no words there, so it is not
        stretched over the gap.
        """
        kept: list[tuple[int, int, int]] = []  # start and end in the cut audio, shift to add
        position = 0
        for first, last in self.regions:
            length = _ms(last - first)
            kept.append((position, position + length, _ms(first) - position))
            position += length
        start, end = min(start_ms, position), min(end_ms, position)
        a = next((i for i, (_, to, _) in enumerate(kept) if start < to), len(kept) - 1)
        b = next((i for i, (_, to, _) in enumerate(kept) if end <= to), len(kept) - 1)
        if a < b and kept[a][1] - start <= PAD_S * 1000:
            a += 1
            start = kept[a][0]
        if a < b and end - kept[b][0] <= PAD_S * 1000:
            b -= 1
            end = kept[b][1]
        start += kept[a][2]
        return start, max(start, end + kept[b][2])


def cut_gaps(path: Path) -> CutAudio | None:
    """The chunk without its long speechless gaps; ``None`` if it is not a whole 16 kHz mono WAV."""
    samples = _read(path)
    if samples is None:
        return None
    regions = speech_regions(_speech_probs(samples), len(samples))
    kept = array("h")
    for start, end in regions:
        kept.extend(samples[start:end])
    return CutAudio(samples=kept, regions=regions)


def write_wav(path: Path, samples: "array[int]") -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SAMPLE_RATE)
        out.writeframes(samples.tobytes())


def speech_regions(probs: list[float], total: int) -> list[Region]:
    """Join speech windows less than MIN_GAP_S apart and pad them; the rest is cut."""
    regions: list[Region] = []
    for index, prob in enumerate(probs):
        if prob < SPEECH_PROB_FROM:
            continue
        start, end = index * WINDOW_SAMPLES, (index + 1) * WINDOW_SAMPLES
        if regions and start - regions[-1][1] < MIN_GAP_S * SAMPLE_RATE:
            regions[-1] = (regions[-1][0], end)
        else:
            regions.append((start, end))
    pad = PAD_S * SAMPLE_RATE
    return [(max(0, start - pad), min(total, end + pad)) for start, end in regions]


def _ms(samples: int) -> int:
    return round(samples * 1000 / SAMPLE_RATE)


def _read(path: Path) -> "array[int] | None":
    try:
        with wave.open(str(path), "rb") as audio:
            if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (
                SAMPLE_RATE,
                1,
                2,
            ):
                return None
            return array("h", audio.readframes(audio.getnframes()))
    except (wave.Error, EOFError, ValueError):  # ValueError: it ends in the middle of a sample
        return None


def _speech_probs(samples: "array[int]") -> list[float]:
    """Silero VAD's speech probability for each window; the last one is filled up with zeros."""
    import numpy as np

    session = _detector()
    audio = np.frombuffer(samples, dtype=np.int16)
    h = c = np.zeros((1, 1, 128), dtype=np.float32)
    context = np.zeros(_CONTEXT_SAMPLES, dtype=np.float32)
    probs: list[float] = []
    step = _BATCH_WINDOWS * WINDOW_SAMPLES
    for at in range(0, len(audio), step):
        part = audio[at : at + step].astype(np.float32) / 32768
        part = np.pad(part, (0, -len(part) % WINDOW_SAMPLES)).reshape(-1, WINDOW_SAMPLES)
        before = np.vstack([context, part[:-1, -_CONTEXT_SAMPLES:]])
        context = part[-1, -_CONTEXT_SAMPLES:]
        out, h, c = session.run(None, {"input": np.hstack([before, part]), "h": h, "c": c})
        probs.extend(out.ravel().tolist())
    return probs


@lru_cache(maxsize=1)
def _detector() -> Any:
    """Load the model once per worker process; imported here so other modes do not need it."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.inter_op_num_threads = options.intra_op_num_threads = 1
    options.enable_cpu_mem_arena = False
    model = Path(__file__).parent / "assets" / "silero_vad_v6.onnx"
    return onnxruntime.InferenceSession(
        str(model), sess_options=options, providers=["CPUExecutionProvider"]
    )
