"""Speaker diarization (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-6.1. Local mode only.

``diarize(audio_path, num_speakers)`` returns who spoke when, as time-ordered ``SpeakerTurn``s
labelled "Speaker 1", "Speaker 2", … in order of first appearance (FR-17). ``num_speakers`` is
the meeting's speaker-count hint; ``None`` lets the model decide.

- ``stub``: fixed turns that match the stub transcript in transcribe.py; no file read.
- ``local``: pyannote.audio on CPU (``.[local]`` extra). The model is gated: ``HF_TOKEN`` must be
  set and its Hugging Face account must have accepted the model's licence. Works with pyannote
  3.x and 4.x (their login argument and output object differ). pyannote 4.x usage telemetry
  (otel.pyannote.ai) is switched off before loading: local mode makes no outside calls (NFR-05).
  Model files still come from the Hugging Face cache, so set HF_HUB_OFFLINE=1 once downloaded.
- ``cloud``: not available — cloud mode has no speaker labels (FR-18) and skips this stage.

The output holds times and labels only, so the job may checkpoint it (CONTRACTS §2.7).
"""

import inspect
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.pipeline.types import SpeakerTurn

DIARIZATION_MODEL = "pyannote/speaker-diarization-3.1"

# (start_ms, end_ms) of the stub turns: the same boundaries as transcribe.STUB_SCRIPT, so stub
# runs show alternating speakers. Labels rotate over the speaker-count hint (default 2).
STUB_TURNS: tuple[tuple[int, int], ...] = (
    (0, 4_000),
    (4_000, 9_500),
    (9_500, 15_000),
    (15_000, 21_000),
)
STUB_DEFAULT_SPEAKERS = 2


def diarize(audio_path: Path, num_speakers: int | None) -> list[SpeakerTurn]:
    """Speaker turns of a recording, labelled "Speaker 1", "Speaker 2", …"""
    if num_speakers is not None and num_speakers < 1:
        raise ValueError(f"num_speakers must be at least 1, got {num_speakers}")

    settings = get_settings()
    if settings.inference_mode == "stub":
        return _diarize_stub(num_speakers)
    if settings.inference_mode == "cloud":
        raise RuntimeError("diarization runs only in local mode (cloud mode has no speakers)")

    audio_path = Path(audio_path)
    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)
    token = settings.hf_token.get_secret_value().strip()
    if not token:
        raise RuntimeError("local diarization needs HF_TOKEN in the settings")

    pipeline = _load_pipeline(DIARIZATION_MODEL, token)
    options = {} if num_speakers is None else {"num_speakers": num_speakers}
    output = pipeline(str(audio_path), **options)
    return _turns_from_annotation(_annotation_of(output))


# --------------------------------------------------------------------------- stub


def _diarize_stub(num_speakers: int | None) -> list[SpeakerTurn]:
    n = num_speakers or STUB_DEFAULT_SPEAKERS
    return [
        SpeakerTurn(start_ms=start, end_ms=end, label=f"Speaker {i % n + 1}")
        for i, (start, end) in enumerate(STUB_TURNS)
    ]


# --------------------------------------------------------------------------- local


@lru_cache(maxsize=1)
def _load_pipeline(model: str, token: str) -> Any:
    """Load the pyannote pipeline once per worker process (it takes several seconds)."""
    try:
        from pyannote.audio import Pipeline
    except ImportError as exc:
        raise RuntimeError(
            'local diarization needs pyannote.audio: pip install -e ".[local]"'
        ) from exc

    _disable_pyannote_telemetry()

    # pyannote 4.x takes ``token=``, 3.x ``use_auth_token=``: pick by signature, so a TypeError
    # raised inside pyannote is never mistaken for a version difference.
    params = inspect.signature(Pipeline.from_pretrained).parameters
    login = "use_auth_token" if "use_auth_token" in params and "token" not in params else "token"
    try:
        pipeline = Pipeline.from_pretrained(model, **{login: token})
    except (OSError, ValueError) as exc:  # e.g. not in the cache while HF_HUB_OFFLINE=1
        raise RuntimeError(
            f"could not load {model}. If it is not downloaded yet, run once with internet "
            "access (HF_HUB_OFFLINE unset), with HF_TOKEN set and the model licences accepted."
        ) from exc
    if pipeline is None:  # 3.x returns None instead of raising when access is refused
        raise RuntimeError(
            f"could not load {model}: check HF_TOKEN and accept the model licence "
            f"on huggingface.co/{model}"
        )
    return pipeline


def _disable_pyannote_telemetry() -> None:
    """NFR-05: pyannote 4.x reports usage to otel.pyannote.ai by default. Switch it off, check."""
    try:
        from pyannote.audio.telemetry import set_telemetry_metrics
    except ImportError:
        return  # pyannote 3.x has no telemetry
    set_telemetry_metrics(False)
    try:
        from pyannote.audio.telemetry.metrics import is_metrics_enabled
    except ImportError:
        return
    if is_metrics_enabled():
        raise RuntimeError("pyannote telemetry could not be switched off (NFR-05): not running")


def _annotation_of(output: Any) -> Any:
    """pyannote 4.x wraps the result; 3.x returns the Annotation itself."""
    for name in ("exclusive_speaker_diarization", "speaker_diarization"):
        annotation = getattr(output, name, None)
        if annotation is not None:
            return annotation
    return output


def _turns_from_annotation(annotation: Any) -> list[SpeakerTurn]:
    """Seconds → ms, drop empty turns, sort by time, relabel by first appearance."""
    raw: list[tuple[int, int, str]] = []
    for segment, _track, label in annotation.itertracks(yield_label=True):
        start = round(float(segment.start) * 1000)
        end = round(float(segment.end) * 1000)
        if end > start:
            raw.append((start, end, str(label)))
    raw.sort(key=lambda t: (t[0], t[1]))

    names: dict[str, str] = {}
    for _start, _end, label in raw:
        names.setdefault(label, f"Speaker {len(names) + 1}")
    return [SpeakerTurn(start_ms=s, end_ms=e, label=names[label]) for s, e, label in raw]
