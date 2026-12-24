"""Speech-to-text (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-5.1.

``transcribe(chunks)`` returns the segments of all chunks in time order, with each chunk's
``offset_ms`` already added (FR-16). The mode comes from ``INFERENCE_MODE``:

- ``stub``: a fixed script per chunk; no files read, no network (CI, unit tests).
- ``cloud``: OpenAI-compatible ``POST {INFERENCE_API_BASE}/audio/transcriptions`` (Groq Whisper
  large-v3) with ``response_format=verbose_json`` for segment timestamps. HTTP 429, 5xx and
  connection errors are retried with exponential backoff (``Retry-After`` honoured); a 429 that
  asks to wait longer than MAX_BACKOFF_S is a used-up quota and fails at once, as do other
  errors, and the job's own stage retries (FR-13) take over. Sent with ``httpx`` directly:
  the endpoint is one multipart POST, and the backoff stays in our hands. Long gaps where nobody
  speaks are cut out before sending (speech.py), because Whisper invents text there. The
  transcript is then cleaned up: text still invented over silence is dropped and runs of very
  short segments are merged. Not in local mode: speakers are assigned later there (align.py), so
  merging here could join two people's words, and ``vad_filter`` already skips the silence. For
  the same reason not when the speakers come from the remote service (``DIARIZATION_URL``): then
  ``merge_short_segments`` is called after ``assign_speakers``.
- ``cloud`` with ``REMOTE_TRANSCRIPTION``: each chunk goes to scripts/diarize_server.py on the
  computer with the GPU, over the same address and token as the speakers (diarize.py), and is
  transcribed there as in local mode. The transcript is deleted there once it arrived. If that
  computer is off, too slow or answers nonsense, a warning is logged and the cloud provider
  transcribes the rest, so ``INFERENCE_API_*`` must still be set.
- ``local``: faster-whisper, size from ``LOCAL_WHISPER_MODEL`` (``.[local]`` extra), on
  ``LOCAL_WHISPER_DEVICE``: CPU with int8 (default) or GPU with float16.

Both real modes ask for English (assumption A-01: meetings are mainly in English).
Speakers are never set here: align.py adds them, if there are any (FR-17, FR-18).
Never log transcript text or the API key (AGENTS.md §3).
"""

import hashlib
import logging
import tempfile
import time
from collections.abc import Callable
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings, get_settings
from app.pipeline.diarize import RemoteDiarizationError, run_remote_job, wav_duration_ms
from app.pipeline.speech import CutAudio, cut_gaps, write_wav
from app.pipeline.types import AudioChunk, RawSegment, TimedSegment, WordTime

logger = logging.getLogger(__name__)

STT_LANGUAGE = "en"  # A-01

# --- cloud
MAX_ATTEMPTS = 5  # per chunk: first try + 4 retries
BACKOFF_BASE_S = 2.0  # 2, 4, 8, 16 s …
MAX_BACKOFF_S = 60.0
REQUEST_TIMEOUT_S = 300.0  # uploading and transcribing a ~19 MB chunk
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
_sleep: Callable[[float], None] = time.sleep  # replaced in tests

# Long gaps without speech are never sent (speech.py). Text can still be invented in what is left,
# e.g. in a shorter pause, so a segment is dropped if any one of these three rules applies.
# 1. Whisper's own thresholds; both must be passed.
NO_SPEECH_PROB_ABOVE = 0.6
AVG_LOGPROB_BELOW = -1.0
# 2. Only a few words and Whisper is almost sure nobody spoke. On the same meetings real speech
#    scored up to 0.80 and invented phrases over silence or steady noise 0.95 or more.
ALMOST_SURE_NO_SPEECH_ABOVE = 0.9
ALMOST_SURE_BELOW_WORDS = 5
# 3. Nobody takes 10 s to say one or two words. Three words or more are kept, as they can carry
#    a task or a decision.
ALMOST_EMPTY_FROM_MS = 10_000
ALMOST_EMPTY_BELOW_WORDS = 3

# Merging runs of very short segments: "short" is under 1 s or under 3 words.
SHORT_BELOW_MS = 1_000
SHORT_BELOW_WORDS = 3
# Gaps between words of one phrase are mostly well under half a second; a longer one is usually
# a new thought or another person answering.
MERGE_MAX_PAUSE_MS = 500
# About one or two transcript lines (15-25 words), so clicking a line still seeks close to the
# words and a run without punctuation cannot grow into a paragraph.
MERGE_MAX_LENGTH_MS = 10_000
_SENTENCE_END = (".", "?", "!")

# --- cloud with REMOTE_TRANSCRIPTION
REMOTE_CHUNK_TOTAL_S = 5 * 60.0  # per chunk of 10 minutes: upload, waiting and retries together
REMOTE_MAX_SEGMENTS = 20_000

# --- local
LOCAL_BEAM_SIZE = 5
LOCAL_COMPUTE_TYPE = {"cpu": "int8", "cuda": "float16"}
# Measured with large-v3 on three AMI meetings (70 min): WER 22.9 % with the library's defaults,
# 19.7 % with these and 20.8 % with word times as well; invented words fell from 3.7 % to 0.9 %.
LOCAL_OPTIONS: dict[str, Any] = {
    # With its own earlier text as context, Whisper repeats and invents phrases.
    "condition_on_previous_text": False,
    # Skips long silences, where Whisper tends to invent text, but carefully: the library's own
    # limits also cut quiet speech.
    "vad_filter": True,
    "vad_parameters": {
        "threshold": 0.35, "min_silence_duration_ms": 2_000, "speech_pad_ms": 1_000,
    },
    "word_timestamps": True,  # align.py splits segments where the speaker changes
}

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
    return _in_time_order(segments)


def _in_time_order(segments: list[RawSegment]) -> list[RawSegment]:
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
    segments: list[RawSegment] = []
    if settings.uses_remote_transcription:
        segments, chunks = _transcribe_remote(chunks, settings)
    if chunks or not settings.uses_remote_transcription:
        segments += _ask_provider(chunks, settings)
    # All chunks together: they are cut at a fixed time, so a phrase can cross the boundary.
    segments = _in_time_order(segments)
    if settings.remote_diarization:  # who speaks is not known yet: merge after assign_speakers
        return segments
    return merge_short_segments(segments)


def _ask_provider(chunks: list[AudioChunk], settings: Settings) -> list[RawSegment]:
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
            cut = cut_gaps(chunk.path)
            if cut is None:  # not a WAV we can check: send it as it is
                data = _post_chunk(client, url, model, chunk.path)
            elif cut.regions:
                data = _post_samples(client, url, model, cut, chunk.path.parent)
            else:  # nobody speaks in this chunk, or the recording is too quiet to tell
                logger.warning(
                    "No speech found in the audio chunk starting at %d s; it was not transcribed",
                    chunk.offset_ms // 1000,
                )
                continue
            segments.extend(_segments_from_verbose_json(data, chunk.offset_ms, cut))
    return segments


def _post_samples(
    client: httpx.Client, url: str, model: str, cut: CutAudio, work_dir: Path
) -> dict[str, Any]:
    """Upload the cut audio. Its file is kept in the meeting's folder while it is needed, so that
    deleting the meeting also removes it if the worker was killed in between (NFR-20)."""
    with tempfile.TemporaryDirectory(prefix="stt-", dir=work_dir) as folder:
        path = Path(folder) / "speech.wav"
        write_wav(path, cut.samples)
        return _post_chunk(client, url, model, path)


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


def _segments_from_verbose_json(
    data: dict[str, Any], offset_ms: int, cut: CutAudio | None
) -> list[RawSegment]:
    segments: list[RawSegment] = []
    for item in data.get("segments") or []:
        # First in the time of the audio that was sent: that is what the rules are about.
        segment = _segment(0, item.get("start"), item.get("end"), item.get("text"))
        if segment is None or _scores_say_silence(item, segment) or _is_almost_empty(segment):
            continue
        start, end = segment.start_ms, segment.end_ms
        if cut is not None:
            start, end = cut.original_ms(start, end)
        segments.append(
            RawSegment(start_ms=offset_ms + start, end_ms=offset_ms + end, text=segment.text)
        )
    return segments


def _is_almost_empty(segment: RawSegment) -> bool:
    """One or two words stretched over a long time: text invented over silence."""
    return (
        segment.end_ms - segment.start_ms >= ALMOST_EMPTY_FROM_MS
        and len(segment.text.split()) < ALMOST_EMPTY_BELOW_WORDS
    )


def _scores_say_silence(item: dict[str, Any], segment: RawSegment) -> bool:
    """Whisper's scores say nobody spoke; a missing or unusable score keeps the text."""
    no_speech_prob, avg_logprob = item.get("no_speech_prob"), item.get("avg_logprob")
    if not _is_number(no_speech_prob):
        return False
    if (
        no_speech_prob > ALMOST_SURE_NO_SPEECH_ABOVE
        and len(segment.text.split()) < ALMOST_SURE_BELOW_WORDS
    ):
        return True
    return (
        _is_number(avg_logprob)
        and no_speech_prob > NO_SPEECH_PROB_ABOVE
        and avg_logprob < AVG_LOGPROB_BELOW
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def merge_short_segments(segments: list[RawSegment]) -> list[RawSegment]:
    """Join consecutive short segments of one speaker (or of no known speaker).

    Segments of different speakers are never joined and segments of normal length are never
    changed. Expects time order. Pure: the input is not changed.
    """
    merged: list[RawSegment] = []
    previous_is_short = False
    for segment in segments:
        is_short = _is_short(segment)
        if previous_is_short and is_short and _can_merge(merged[-1], segment):
            first = merged[-1]
            merged[-1] = RawSegment(
                start_ms=first.start_ms,
                end_ms=_merged_end_ms(first, segment),
                text=f"{first.text} {segment.text}",
                speaker=first.speaker,
            )
        else:
            merged.append(segment)
        previous_is_short = is_short
    return merged


def _is_short(segment: RawSegment) -> bool:
    return (
        segment.end_ms - segment.start_ms < SHORT_BELOW_MS
        or len(segment.text.split()) < SHORT_BELOW_WORDS
    )


def _can_merge(first: RawSegment, second: RawSegment) -> bool:
    return (
        first.speaker == second.speaker
        and second.start_ms - first.end_ms <= MERGE_MAX_PAUSE_MS
        and not first.text.endswith(_SENTENCE_END)
        and _merged_end_ms(first, second) - first.start_ms <= MERGE_MAX_LENGTH_MS
    )


def _merged_end_ms(first: RawSegment, second: RawSegment) -> int:
    """The later end: with overlapping times the second segment can end before the first."""
    return max(first.end_ms, second.end_ms)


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


# --------------------------------------------------------------------------- remote


def _transcribe_remote(
    chunks: list[AudioChunk], settings: Settings
) -> tuple[list[RawSegment], list[AudioChunk]]:
    """The segments from the GPU computer, and the chunks it did not transcribe.

    After the first failure it is not asked again: every chunk would wait for the same timeouts.
    """
    segments: list[RawSegment] = []
    for index, chunk in enumerate(chunks):
        try:
            segments += _transcribe_chunk_remotely(chunk, settings)
        except RemoteDiarizationError as exc:
            logger.warning(
                "Remote transcription failed, the cloud provider takes over %d of %d chunk(s): %s",
                len(chunks) - index,
                len(chunks),
                exc,
            )
            return segments, chunks[index:]
    return segments, []


def _transcribe_chunk_remotely(chunk: AudioChunk, settings: Settings) -> list[RawSegment]:
    return run_remote_job(
        settings,
        chunk.path,
        lambda: remote_transcription_id(chunk.path),
        {"kind": "transcribe"},
        lambda job: _segments_from_answer(job, chunk.offset_ms, wav_duration_ms(chunk.path)),
        total_s=REMOTE_CHUNK_TOTAL_S,
        forget=True,  # unmasked text: it must not stay there
    )


def remote_transcription_id(path: Path) -> str:
    """The same audio is the same job, so a retry does not start a second one."""
    with path.open("rb") as file:
        audio = hashlib.file_digest(file, "sha256").hexdigest()
    return hashlib.sha256(f"epilogos-transcribe-1:{audio}".encode()).hexdigest()


class _AnswerWord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: int
    end_char: int


class _AnswerSegment(BaseModel):
    """A segment as the service sends it: exact types, nothing extra."""

    model_config = ConfigDict(strict=True, extra="forbid")

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: int
    text: Annotated[str, Field(max_length=10_000)]
    words: Annotated[list[_AnswerWord], Field(max_length=10_000)] | None = None

    def usable_words(self) -> list[_AnswerWord]:
        """The word times if they fit the text, else none. The text is still good without them:
        the service may run an older version than the site."""
        words = self.words or []
        ends = [0, *(w.end_char for w in words)]
        fits = (
            all(w.start_ms <= w.end_ms for w in words)
            and all(a < b for a, b in pairwise(ends))
            and ends[-1] == len(self.text) == len(self.text.strip())
            and all(self.text[end].isspace() for end in ends[1:-1])
        )
        return words if fits else []


class _Answer(BaseModel):
    segments: Annotated[list[_AnswerSegment], Field(max_length=REMOTE_MAX_SEGMENTS)]


def _segments_from_answer(
    job: dict[str, Any], offset_ms: int, duration_ms: int
) -> list[RawSegment]:
    try:
        items = _Answer.model_validate(job).segments
    except ValidationError:  # its text quotes the transcript
        raise RemoteDiarizationError("the service sent an invalid transcript") from None
    if any(item.end_ms < item.start_ms for item in items):
        raise RemoteDiarizationError("the service sent an invalid transcript")

    def at(ms: int) -> int:
        return offset_ms + min(ms, duration_ms)

    segments: list[RawSegment] = []
    for item in items:
        text = item.text.strip()
        if not text:
            continue
        segment = RawSegment(start_ms=at(item.start_ms), end_ms=at(item.end_ms), text=text)
        words = [
            WordTime(start_ms=at(w.start_ms), end_ms=at(w.end_ms), end_char=w.end_char)
            for w in item.usable_words()
        ]
        segments.append(_with_words(segment, words))
    return segments


# --------------------------------------------------------------------------- local


def load_local_model() -> None:
    """Load the model now instead of in the first ``transcribe`` call (diarize_server.py)."""
    settings = get_settings()
    _local_model(settings.local_whisper_model, settings.local_whisper_device)


@lru_cache(maxsize=1)
def _local_model(size: str, device: str = "cpu") -> Any:
    """Load faster-whisper once per worker process (loading takes seconds)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            'local transcription needs faster-whisper: pip install -e ".[local]"'
        ) from exc
    try:
        model = WhisperModel(size, device=device, compute_type=LOCAL_COMPUTE_TYPE[device])
        if device == "cuda":
            _try_out(model)
        return model
    except RuntimeError as exc:  # no GPU, or a CUDA library is missing
        if device != "cuda":
            raise
        raise RuntimeError(
            f"LOCAL_WHISPER_DEVICE=cuda, but faster-whisper cannot use the GPU ({exc}). It needs "
            "an NVIDIA GPU and the CUDA 12 cuBLAS library in a folder on PATH; or set "
            "LOCAL_WHISPER_DEVICE=cpu"
        ) from exc
    except (OSError, ValueError) as exc:  # e.g. not in the cache while HF_HUB_OFFLINE=1
        raise RuntimeError(
            f"faster-whisper model {size!r} could not be loaded. If it is not downloaded yet, "
            "run once with internet access (HF_HUB_OFFLINE unset) to download it."
        ) from exc


def _try_out(model: Any) -> None:
    """One second of silence: a missing CUDA library only shows when the model runs, and using
    PyTorch in the same process after that failure can hang."""
    segments, _info = model.transcribe(np.zeros(16_000, dtype=np.float32), language=STT_LANGUAGE)
    list(segments)


def _transcribe_local(chunks: list[AudioChunk], settings: Settings) -> list[RawSegment]:
    model = _local_model(settings.local_whisper_model, settings.local_whisper_device)
    segments: list[RawSegment] = []
    for chunk in chunks:
        items, _info = model.transcribe(
            str(chunk.path), language=STT_LANGUAGE, beam_size=LOCAL_BEAM_SIZE, **LOCAL_OPTIONS
        )
        for item in items:
            segment = _segment(chunk.offset_ms, item.start, item.end, item.text)
            if segment is not None:
                segments.append(_with_words(segment, _word_times(chunk.offset_ms, item, segment)))
    return segments


def _with_words(segment: RawSegment, words: list[WordTime]) -> RawSegment:
    return TimedSegment(**segment.model_dump(), words=words) if words else segment


def _word_times(offset_ms: int, item: Any, segment: RawSegment) -> list[WordTime]:
    """faster-whisper's word times; none if its words do not add up to the segment's text.

    A piece without a space before it ("-friendly", ".4") belongs to the word before: a segment is
    never split inside a word, a number or a key, which masking could then not recognise.
    """
    words = getattr(item, "words", None) or []
    joined = "".join(w.word for w in words)
    if joined.strip() != segment.text:
        return []
    times: list[WordTime] = []
    end = len(joined.lstrip()) - len(joined)  # leading spaces are not part of the text
    for word in words:
        end += len(word.word)
        start_ms = offset_ms + round(float(word.start) * 1000)
        end_ms = max(start_ms, offset_ms + round(float(word.end) * 1000))
        end_char = min(end, len(segment.text))
        if times and not word.word[:1].isspace():
            times[-1] = WordTime(
                start_ms=times[-1].start_ms, end_ms=max(times[-1].end_ms, end_ms), end_char=end_char
            )
        elif end_char > (times[-1].end_char if times else 0):
            times.append(WordTime(start_ms=start_ms, end_ms=end_ms, end_char=end_char))
    return times
