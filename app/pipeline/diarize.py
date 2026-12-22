"""Speaker diarization (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-6.1, WBS-12.4.

``diarize(audio_path, num_speakers)`` returns who spoke when, as time-ordered ``SpeakerTurn``s
labelled "Speaker 1", "Speaker 2", … in order of first appearance (FR-17). ``num_speakers`` is
the meeting's speaker-count hint; ``None`` lets the model decide.

- ``stub``: fixed turns that match the stub transcript in transcribe.py; no file read.
- ``local``: pyannote.audio on ``DIARIZATION_DEVICE`` (default: CPU; ``.[local]`` extra). The model is gated: ``HF_TOKEN`` must be
  set and its Hugging Face account must have accepted the model's licence. Works with pyannote
  3.x and 4.x (their login argument and output object differ). pyannote 4.x usage telemetry
  (otel.pyannote.ai) is switched off before loading: local mode makes no outside calls (NFR-05).
  Model files still come from the Hugging Face cache, so set HF_HUB_OFFLINE=1 once downloaded.
- ``cloud`` without ``DIARIZATION_URL``: not available — cloud mode has no speaker labels (FR-18)
  and skips this stage.
- ``cloud`` with ``DIARIZATION_URL``: the audio goes to scripts/diarize_server.py on a computer with
  a GPU, through an HTTPS tunnel. Tunnels cut long requests (after about 100 s), so the audio is
  uploaded once and short requests then ask for the result. The job id comes from the audio and
  the hint, so a retry finds the job it started before. Speakers are optional here: if that
  computer is off, too slow or answers nonsense, a warning is logged and there are no turns
  (``assign_speakers`` then leaves ``speaker=None``). Nothing heavy is imported or held in memory
  in this mode: the server has 512 MB. Never log the token or an answer.

The output holds times and labels only, so the job may checkpoint it (CONTRACTS §2.7).
"""

import hashlib
import inspect
import json
import logging
import tempfile
import time
import wave
from collections.abc import Callable, Iterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, BinaryIO, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings, get_settings
from app.pipeline.preprocess import compress_audio
from app.pipeline.types import SpeakerTurn

logger = logging.getLogger(__name__)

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

# --- remote (cloud mode with DIARIZATION_URL)
REMOTE_TOTAL_S = 15 * 60.0  # upload, waiting and retries together
REMOTE_POLL_S = 3.0
REMOTE_MAX_FAILURES = 4  # failed requests in a row
REMOTE_BACKOFF_BASE_S = 2.0  # 2, 4, 8 s
REMOTE_MAX_UPLOADS = 3
REMOTE_TIMEOUT = httpx.Timeout(30.0, connect=10.0)  # per network operation
REMOTE_MAX_ANSWER_BYTES = 5_000_000  # a 90-minute meeting needs far less than 1 MB
REMOTE_MAX_TURNS = 50_000
REMOTE_END_TOLERANCE_MS = 2_000  # a turn may end slightly after the audio (model frames)
_READ_BYTES = 64 * 1024
_sleep: Callable[[float], None] = time.sleep  # replaced in tests
_now: Callable[[], float] = time.monotonic
_Result = TypeVar("_Result")


def diarize(audio_path: Path, num_speakers: int | None) -> list[SpeakerTurn]:
    """Speaker turns of a recording, labelled "Speaker 1", "Speaker 2", …"""
    if num_speakers is not None and num_speakers < 1:
        raise ValueError(f"num_speakers must be at least 1, got {num_speakers}")

    settings = get_settings()
    if settings.inference_mode == "stub":
        return _diarize_stub(num_speakers)
    if settings.inference_mode == "cloud" and not settings.remote_diarization:
        raise RuntimeError(
            "diarization runs only in local mode or with DIARIZATION_URL (cloud mode has no speakers)"
        )

    audio_path = Path(audio_path)
    if not audio_path.is_file():
        raise FileNotFoundError(audio_path)
    if settings.remote_diarization:
        return _diarize_remote(audio_path, num_speakers, settings)

    pipeline = _local_pipeline(settings)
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


def load_local_model() -> None:
    """Load the model now instead of in the first ``diarize`` call (diarize_server.py)."""
    _local_pipeline(get_settings())


def _local_pipeline(settings: Settings) -> Any:
    token = settings.hf_token.get_secret_value().strip()
    if not token:
        raise RuntimeError("local diarization needs HF_TOKEN in the settings")
    return _load_pipeline(DIARIZATION_MODEL, token, settings.diarization_device)


@lru_cache(maxsize=1)
def _load_pipeline(model: str, token: str, device: str = "cpu") -> Any:
    """Load the pyannote pipeline once per worker process (it takes several seconds)."""
    try:
        from pyannote.audio import Pipeline
    except ImportError as exc:
        raise RuntimeError(
            'local diarization needs pyannote.audio: pip install -e ".[local]"'
        ) from exc
    if device == "cuda":
        import torch  # pyannote needs it, so it is installed

        if not torch.cuda.is_available():
            raise RuntimeError(
                "DIARIZATION_DEVICE=cuda, but this PyTorch finds no CUDA GPU: install a CUDA "
                "build of PyTorch, or set DIARIZATION_DEVICE=cpu"
            )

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
    if device == "cuda":  # pyannote starts on the CPU
        pipeline.to(torch.device(device))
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


# --------------------------------------------------------------------------- remote


class RemoteDiarizationError(Exception):
    """No result from the other computer. The message goes to the log: no secrets, no content."""


class _RetryLater(Exception):
    """One request failed in a way that may pass (network, tunnel, full queue)."""


def _diarize_remote(
    audio_path: Path, num_speakers: int | None, settings: Settings
) -> list[SpeakerTurn]:
    """Turns from the remote service, or none (with a warning) if it cannot give them."""
    try:
        return run_remote_job(
            settings,
            audio_path,
            lambda: remote_job_id(audio_path, num_speakers),
            {} if num_speakers is None else {"num_speakers": str(num_speakers)},
            lambda job: turns_from_answer(job, duration_ms=wav_duration_ms(audio_path)),
            total_s=REMOTE_TOTAL_S,
        )
    except RemoteDiarizationError as exc:
        reason = str(exc)
    logger.warning("Remote diarization failed, the meeting gets no speaker labels: %s", reason)
    return []


def run_remote_job(
    settings: Settings,
    audio_path: Path,
    job_id: Callable[[], str],
    params: dict[str, str],
    parse: Callable[[dict[str, Any]], _Result],
    *,
    total_s: float,
    forget: bool = False,
) -> _Result:
    """One job on the service at ``DIARIZATION_URL``, also used by transcribe.py.

    ``parse`` checks the finished job's answer. ``forget`` deletes the result there once it is
    here. Everything that goes wrong is a ``RemoteDiarizationError``.
    """
    token = settings.diarization_token.get_secret_value().strip()
    try:
        with httpx.Client(
            headers={"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"},
            timeout=REMOTE_TIMEOUT,
            follow_redirects=False,  # a redirect would carry the audio and the token elsewhere
        ) as client:
            job = _RemoteJob(
                client, settings.diarization_url, audio_path, job_id(), params, total_s
            )
            return job.result(parse, forget=forget)
    except (OSError, RuntimeError, EOFError, wave.Error, httpx.InvalidURL) as exc:
        raise RemoteDiarizationError(
            f"the audio could not be prepared or sent ({type(exc).__name__})"
        ) from None


def remote_job_id(audio_path: Path, num_speakers: int | None) -> str:
    """The same audio with the same hint is the same job, so a retry does not start a second one."""
    with audio_path.open("rb") as file:
        audio = hashlib.file_digest(file, "sha256").hexdigest()
    return hashlib.sha256(f"epilogos-diarize-1:{num_speakers}:{audio}".encode()).hexdigest()


class _RemoteJob:
    """One recording on the remote service: upload if it is not there yet, then poll."""

    def __init__(
        self,
        client: httpx.Client,
        base_url: str,
        audio_path: Path,
        job_id: str,
        params: dict[str, str],
        total_s: float,
    ) -> None:
        self._client = client
        self._deadline = _now() + total_s
        self._arrived = False  # the service knows the job
        self._audio_path = audio_path
        self._jobs_url = f"{base_url}/jobs"
        self._job_url = f"{self._jobs_url}/{job_id}"
        self._params = {"job_id": job_id, **params}

    def result(self, parse: Callable[[dict[str, Any]], _Result], *, forget: bool) -> _Result:
        try:
            result = parse(self._wait())
        except RemoteDiarizationError:
            if self._arrived:
                self._forget()
            raise
        if forget:
            self._forget()
        return result

    def _wait(self) -> dict[str, Any]:
        """Ask for the job until it is done. Every request, the upload too, is retried by asking
        again: only the service knows what arrived."""
        failures = uploads = 0
        while True:
            try:
                job = self._ask()
                if job is None:
                    if uploads == REMOTE_MAX_UPLOADS:
                        raise RemoteDiarizationError("the service keeps losing the job")
                    uploads += 1
                    self._upload()
                    continue
            except _RetryLater as exc:
                failures += 1
                if failures == REMOTE_MAX_FAILURES:
                    raise RemoteDiarizationError(f"{exc}, {failures} times in a row") from None
                self._pause(REMOTE_BACKOFF_BASE_S * 2 ** (failures - 1))
                continue
            failures = 0
            status = job.get("status")
            if status == "done":
                return job
            if status == "failed":
                raise RemoteDiarizationError("the service could not process the audio")
            if status not in ("queued", "running"):
                raise RemoteDiarizationError("the service sent an invalid answer")
            self._pause(REMOTE_POLL_S)

    def _ask(self) -> dict[str, Any] | None:
        """The job's state; ``None`` if the service does not know it."""
        status, body = self._request("GET", self._job_url)
        if status == 404:
            return None
        if status != 200:
            raise RemoteDiarizationError(f"the service answered HTTP {status}")
        self._arrived = True
        try:
            job = json.loads(body)
        except (ValueError, RecursionError):
            job = None
        if not isinstance(job, dict):
            raise RemoteDiarizationError("the service sent an invalid answer")
        return job

    def _upload(self) -> None:
        # Beside the audio, so deleting the meeting also removes it if the worker was killed here.
        with tempfile.TemporaryDirectory(prefix="diarize-", dir=self._audio_path.parent) as folder:
            packed = compress_audio(self._audio_path, Path(folder) / "upload.mka")
            with packed.open("rb") as file:
                status, _ = self._request(
                    "POST",
                    self._jobs_url,
                    params=self._params,
                    content=_read_until(file, self._deadline),
                    headers={
                        "Content-Length": str(packed.stat().st_size),
                        "Content-Type": "audio/x-matroska",
                    },
                )
        if status != 202:
            raise RemoteDiarizationError(f"the service refused the audio with HTTP {status}")

    def _request(self, method: str, url: str, **options: Any) -> tuple[int, bytes]:
        _check_time(self._deadline)
        try:
            with self._client.stream(method, url, **options) as response:
                status = response.status_code
                if status in (408, 429) or status >= 500:
                    raise _RetryLater(f"the service answered HTTP {status}")
                return status, self._read_answer(response) if status == 200 else b""
        except httpx.HTTPError as exc:  # the text may contain the address: name the type only
            raise _RetryLater(f"the service could not be reached ({type(exc).__name__})") from None

    def _read_answer(self, response: httpx.Response) -> bytes:
        body = bytearray()
        for part in response.iter_raw(_READ_BYTES):
            _check_time(self._deadline)
            body += part
            if len(body) > REMOTE_MAX_ANSWER_BYTES:
                raise RemoteDiarizationError("the service sent an invalid answer (too large)")
        return bytes(body)

    def _pause(self, seconds: float) -> None:
        _sleep(max(0.0, min(seconds, self._deadline - _now())))

    def _forget(self) -> None:
        """Nobody waits for this job any more. Best effort; also lets a later run start fresh."""
        try:
            self._client.delete(self._job_url)
        except httpx.HTTPError:
            pass


def _check_time(deadline: float) -> None:
    if _now() >= deadline:
        raise RemoteDiarizationError("no result in time")


def _read_until(file: BinaryIO, deadline: float) -> Iterator[bytes]:
    while part := file.read(_READ_BYTES):
        _check_time(deadline)
        yield part


def wav_duration_ms(path: Path) -> int:
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() * 1000 // wav.getframerate()


class _AnswerTurn(BaseModel):
    """A turn as the service sends it: exact types, nothing extra."""

    model_config = ConfigDict(strict=True, extra="forbid")

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: int
    label: Annotated[str, Field(pattern=r"\ASpeaker [1-9][0-9]{0,2}\z")]


class _Answer(BaseModel):
    turns: Annotated[list[_AnswerTurn], Field(max_length=REMOTE_MAX_TURNS)]


def turns_from_answer(job: dict[str, Any], *, duration_ms: int) -> list[SpeakerTurn]:
    """Check a finished job's turns: they go into the database and onto the page."""
    try:
        turns = _Answer.model_validate(job).turns
    except ValidationError:
        raise RemoteDiarizationError("the service sent invalid speaker turns") from None
    latest_end = duration_ms + REMOTE_END_TOLERANCE_MS
    if any(not turn.start_ms < turn.end_ms <= latest_end for turn in turns):
        raise RemoteDiarizationError("the service sent invalid speaker turns")
    turns.sort(key=lambda t: (t.start_ms, t.end_ms))
    return [SpeakerTurn(**turn.model_dump()) for turn in turns]
