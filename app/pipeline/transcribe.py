"""Speech-to-text (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-5.1.

``transcribe(chunks)`` returns the segments of all chunks in time order, with each chunk's
``offset_ms`` already added (FR-16). The mode comes from ``INFERENCE_MODE``:

- ``stub``: a fixed script per chunk; no files read, no network (CI, unit tests).
- ``cloud``: OpenAI-compatible ``POST {INFERENCE_API_BASE}/audio/transcriptions`` (Groq Whisper
  large-v3) with ``response_format=verbose_json`` for segment timestamps. HTTP 429, 5xx and
  connection errors are retried with exponential backoff (``Retry-After`` honoured); a 429 that
  asks to wait longer than MAX_BACKOFF_S is a used-up quota and fails at once, as do other
  errors, and the job's own stage retries (FR-13) take over. Sent with ``httpx`` directly:
  the endpoint is one multipart POST, and the backoff stays in our hands.
- ``local``: faster-whisper on CPU, int8, size from ``LOCAL_WHISPER_MODEL`` (``.[local]`` extra).

Both real modes ask for English (assumption A-01: meetings are mainly in English).
Speakers are never set here: cloud mode has none (FR-18); local mode adds them in align.py.
Never log transcript text or the API key (AGENTS.md §3).
"""

import time
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.pipeline.types import AudioChunk, RawSegment

STT_LANGUAGE = "en"  # A-01

# --- cloud
MAX_ATTEMPTS = 5  # per chunk: first try + 4 retries
BACKOFF_BASE_S = 2.0  # 2, 4, 8, 16 s …
MAX_BACKOFF_S = 60.0
REQUEST_TIMEOUT_S = 300.0  # uploading and transcribing a ~19 MB chunk
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_sleep: Callable[[float], None] = time.sleep  # replaced in tests

# --- local
LOCAL_BEAM_SIZE = 5

# --- stub: (start_ms, end_ms, text) relative to the chunk start. The fake e-mail address lets
# CI runs show masking (FR-20) without real personal data.
STUB_SCRIPT: tuple[tuple[int, int, str], ...] = (
    (0, 4_000, "Good morning everyone, let's start the sprint review."),
    (4_000, 9_500, "Ali will fix the login bug on the payment page by Friday."),
    (9_500, 15_000, "Please send the release notes to alice@example.com after the meeting."),
    (15_000, 21_000, "We decided to move the demo to next Tuesday."),
)


def transcribe(chunks: list[AudioChunk]) -> list[RawSegment]:
    """Transcribe audio chunks into time-ordered segments with offsets applied."""
    settings = get_settings()
    if settings.inference_mode == "stub":
        segments = _transcribe_stub(chunks)
    elif settings.inference_mode == "cloud":
        segments = _transcribe_cloud(chunks, settings)
    else:
        segments = _transcribe_local(chunks, settings)
    return sorted(segments, key=lambda s: (s.start_ms, s.end_ms))


# --------------------------------------------------------------------------- stub


def _transcribe_stub(chunks: list[AudioChunk]) -> list[RawSegment]:
    return [
        RawSegment(start_ms=chunk.offset_ms + start, end_ms=chunk.offset_ms + end, text=text)
        for chunk in chunks
        for start, end, text in STUB_SCRIPT
    ]


# --------------------------------------------------------------------------- cloud


def _transcribe_cloud(chunks: list[AudioChunk], settings: Settings) -> list[RawSegment]:
    base = settings.inference_api_base.strip().rstrip("/")
    api_key = settings.inference_api_key.get_secret_value().strip()
    model = settings.stt_model.strip()
    missing = [
        name
        for name, value in (
            ("INFERENCE_API_BASE", base),
            ("INFERENCE_API_KEY", api_key),
            ("STT_MODEL", model),
        )
        if not value
    ]
    if missing:
        raise RuntimeError(f"cloud transcription needs {', '.join(missing)} in the settings")

    url = f"{base}/audio/transcriptions"
    segments: list[RawSegment] = []
    with httpx.Client(
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=10.0),
    ) as client:
        for chunk in chunks:
            data = _post_chunk(client, url, model, chunk.path)
            segments.extend(_segments_from_verbose_json(data, chunk.offset_ms))
    return segments


def _post_chunk(client: httpx.Client, url: str, model: str, path: Path) -> dict[str, Any]:
    form = {
        "model": model,
        "response_format": "verbose_json",
        "timestamp_granularities[]": "segment",
        "temperature": "0",
        "language": STT_LANGUAGE,
    }
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with Path(path).open("rb") as audio:
                response = client.post(
                    url, data=form, files={"file": (Path(path).name, audio, "audio/wav")}
                )
        except httpx.TransportError as exc:
            if attempt == MAX_ATTEMPTS:
                raise RuntimeError(
                    f"STT request failed after {attempt} attempts: {type(exc).__name__}"
                ) from exc
            _sleep(_backoff_seconds(attempt, None))
            continue

        status = response.status_code
        if status == 200:
            try:
                data = response.json()
            except ValueError as exc:
                raise RuntimeError("STT response was not valid JSON") from exc
            if not isinstance(data, dict):
                raise RuntimeError("STT returned an unexpected response (not a JSON object)")
            return data
        retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
        if status == 429 and retry_after is not None and retry_after > MAX_BACKOFF_S:
            raise RuntimeError(
                f"STT rate limit or quota exceeded: the provider asks to wait {retry_after:.0f} s"
            )
        if status in _RETRY_STATUS and attempt < MAX_ATTEMPTS:
            _sleep(_backoff_seconds(attempt, retry_after))
            continue
        tries = f" after {attempt} attempts" if attempt > 1 else ""
        raise RuntimeError(f"STT request failed with HTTP {status}{tries}: {_error_text(response)}")
    raise AssertionError("unreachable")  # pragma: no cover


def _retry_after_seconds(header: str | None) -> float | None:
    """``Retry-After`` in seconds; ``None`` if absent or an HTTP date (we use our own schedule)."""
    if header is None:
        return None
    try:
        return max(float(header), 0.0)
    except ValueError:
        return None


def _backoff_seconds(attempt: int, retry_after: float | None) -> float:
    if retry_after is not None:
        return min(retry_after, MAX_BACKOFF_S)
    return min(BACKOFF_BASE_S * 2 ** (attempt - 1), MAX_BACKOFF_S)


def _error_text(response: httpx.Response) -> str:
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.reason_phrase
    return str(message)[:200]


def _segments_from_verbose_json(data: dict[str, Any], offset_ms: int) -> list[RawSegment]:
    segments = (
        _segment(offset_ms, item.get("start"), item.get("end"), item.get("text"))
        for item in data.get("segments") or []
    )
    return [s for s in segments if s is not None]


def _segment(offset_ms: int, start_s: Any, end_s: Any, text: Any) -> RawSegment | None:
    """Chunk-relative seconds → recording-relative ms; ``None`` for an empty segment."""
    text = str(text or "").strip()
    if not text:
        return None
    if start_s is None or end_s is None:
        raise RuntimeError("STT returned a segment without start/end timestamps")
    start = offset_ms + round(float(start_s) * 1000)
    end = max(start, offset_ms + round(float(end_s) * 1000))
    return RawSegment(start_ms=start, end_ms=end, text=text)


# --------------------------------------------------------------------------- local


@lru_cache(maxsize=1)
def _local_model(size: str) -> Any:
    """Load faster-whisper once per worker process (loading takes seconds)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            'local transcription needs faster-whisper: pip install -e ".[local]"'
        ) from exc
    try:
        return WhisperModel(size, device="cpu", compute_type="int8")
    except (OSError, ValueError) as exc:  # e.g. not in the cache while HF_HUB_OFFLINE=1
        raise RuntimeError(
            f"faster-whisper model {size!r} could not be loaded. If it is not downloaded yet, "
            "run once with internet access (HF_HUB_OFFLINE unset) to download it."
        ) from exc


def _transcribe_local(chunks: list[AudioChunk], settings: Settings) -> list[RawSegment]:
    model = _local_model(settings.local_whisper_model)
    segments: list[RawSegment] = []
    for chunk in chunks:
        # vad_filter skips long silences, where Whisper tends to invent text.
        items, _info = model.transcribe(
            str(chunk.path), language=STT_LANGUAGE, beam_size=LOCAL_BEAM_SIZE, vad_filter=True
        )
        for item in items:
            segment = _segment(chunk.offset_ms, item.start, item.end, item.text)
            if segment is not None:
                segments.append(segment)
    return segments
