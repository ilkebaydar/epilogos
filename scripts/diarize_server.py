"""Diarization and transcription for the deployed site, on a GPU computer (WBS-12.4). Owner: Furkan.

The site runs in cloud mode on a small server that cannot run the models. It sends a meeting's
audio to this service through an HTTPS tunnel and gets back who spoke when (times and labels), and
with ``REMOTE_TRANSCRIPTION`` on the site also the transcript. The clients are
``app/pipeline/diarize.py`` (``DIARIZATION_URL``) and ``app/pipeline/transcribe.py``.

    POST   /jobs?job_id=<64 hex digits>&kind=<diarize (default) | transcribe>
           &num_speakers=<1-20, optional>   body: the audio → 202
    GET    /jobs/{job_id}   {"status": "queued" | "running" | "done" | "failed"}; when done also
                            "turns" (diarize) or "segments" (transcribe)
    DELETE /jobs/{job_id}   forget the job and its audio → 204
    GET    /health          {"status": "ok"}, the only route without the token

- Every other route needs ``Authorization: Bearer <DIARIZATION_TOKEN>``, checked before the body is
  read. The service listens on 127.0.0.1 only; the tunnel brings the requests in.
- The audio is a raw body, not a form: FastAPI would store a whole form before any check.
- Posting a job id again never starts a second run. One job runs at a time, in its own thread.
- Uploads are untrusted: they are opened by the guarded ``extract_audio``, and nothing the client
  sends is used in a file path. Audio is deleted when its job ends and when the service starts.
- Results are kept in memory for an hour: after a restart the client sends the audio again. A
  transcript is unmasked text, so the client deletes it as soon as it has it; never on disk.
- The log has no token, no audio content, no transcript and no error texts, only error types.

Run from the project folder (needs the ``.[local]`` extra, FFmpeg and the downloaded models):
``INFERENCE_MODE=local`` and ``DIARIZATION_TOKEN`` set; for the GPU ``DIARIZATION_DEVICE=cuda`` and
``LOCAL_WHISPER_DEVICE=cuda``, with the folder of ``cublas64_12.dll`` on PATH:

    python -m scripts.diarize_server [--port 8200] [--no-transcription]
"""

import argparse
import asyncio
import contextlib
import logging
import queue
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi import Path as PathParam
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings, get_settings
from app.pipeline import diarize as diarize_module
from app.pipeline import transcribe as transcribe_module
from app.pipeline.preprocess import SAMPLE_RATE, extract_audio, probe
from app.pipeline.types import AudioChunk, RawSegment, SpeakerTurn, TimedSegment

logger = logging.getLogger("diarize_server")

HOST = "127.0.0.1"
DEFAULT_PORT = 8200
UPLOAD_NAME = "upload"
MAX_SPEAKERS = 20  # as in POST /api/meetings
# 90 minutes of 16 kHz 16-bit mono audio are 173 MB before compression.
MAX_UPLOAD_BYTES = 200 * 1000 * 1000
UPLOAD_IDLE_S = 30.0  # an upload that sends nothing for this long is dropped
MAX_WAITING = 3  # the site sends one meeting at a time
RESULT_TTL_S = 60 * 60.0
CLEAN_EVERY_S = 60.0
STOP_WAIT_S = 5.0
BUSY_RETRY_AFTER_S = 30
DURATION_TOLERANCE_S = 1.0

JobId = Annotated[str, PathParam(pattern=r"\A[0-9a-f]{64}\z")]
Status = Literal["queued", "running", "done", "failed"]
Kind = Literal["diarize", "transcribe"]
Diarize = Callable[[Path, int | None], list[SpeakerTurn]]
Transcribe = Callable[[Path], list[RawSegment]]


class StartError(Exception):
    """The service must not start; the message is shown to the user."""


class QueueFull(Exception):
    pass


class KindNotOffered(Exception):
    pass


# --------------------------------------------------------------------------- jobs


@dataclass
class Job:
    folder: Path
    num_speakers: int | None
    kind: Kind = "diarize"
    status: Status = "queued"
    uploaded: bool = False
    forgotten: bool = False
    result: dict[str, Any] = field(default_factory=dict)  # "turns" or "segments"
    finished_at: float | None = None

    def answer(self) -> dict[str, Any]:
        return {"status": self.status, **self.result}


class JobStore:
    """The jobs, their audio in ``work_dir`` and the one thread that runs them.

    A job is "queued" from the moment its upload starts, so a second request with the same id
    finds it. ``_lock`` guards ``_jobs`` and the fields of every job.
    """

    def __init__(
        self,
        work_dir: Path,
        diarize: Diarize,
        transcribe: Transcribe | None = None,
        *,
        max_waiting: int = MAX_WAITING,
        result_ttl_s: float = RESULT_TTL_S,
        stop_wait_s: float = STOP_WAIT_S,
        now: Callable[[], float] = time.monotonic,
    ) -> None:
        self._work_dir = work_dir
        self._diarize = diarize
        self._transcribe = transcribe
        self._max_waiting = max_waiting
        self._result_ttl_s = result_ttl_s
        self._stop_wait_s = stop_wait_s
        self._now = now
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._line: queue.Queue[Job | None] = queue.Queue()
        # A daemon: stopping the service does not wait for a long recording.
        self._thread = threading.Thread(target=self._work, name="diarize", daemon=True)

    def start(self) -> None:
        self._work_dir.mkdir(parents=True, exist_ok=True)
        for left_over in self._work_dir.iterdir():
            _delete(left_over)
        self._thread.start()

    def stop(self) -> None:
        with self._lock:
            jobs, self._jobs = list(self._jobs.values()), {}
            for job in jobs:
                self._forget(job)
        self._line.put(None)
        self._thread.join(self._stop_wait_s)
        if self._thread.is_alive():
            logger.warning("Stopped during a job; its audio is deleted at the next start")

    def find(self, job_id: str) -> dict[str, Any] | None:
        self._drop_old_results()
        with self._lock:
            job = self._jobs.get(job_id)
            return job.answer() if job else None

    def reserve(
        self, job_id: str, num_speakers: int | None, kind: Kind = "diarize"
    ) -> Job | dict[str, Any]:
        """A new job with an empty folder for its upload, or the answer of the one that exists."""
        if kind == "transcribe" and self._transcribe is None:
            raise KindNotOffered
        self._drop_old_results()
        with self._lock:
            if known := self._jobs.get(job_id):
                return known.answer()
            if sum(j.status == "queued" for j in self._jobs.values()) >= self._max_waiting:
                raise QueueFull
            # A name of our own: the client's id is never part of a path.
            job = Job(self._work_dir / uuid.uuid4().hex, num_speakers, kind)
            job.folder.mkdir()
            self._jobs[job_id] = job
            return job

    def submit(self, job: Job) -> None:
        """The upload is complete: the job may run."""
        with self._lock:
            job.uploaded = True
        self._line.put(job)

    def abandon(self, job_id: str, job: Job) -> None:
        """The upload failed: as if it had never started."""
        with self._lock:
            if self._jobs.get(job_id) is job:
                del self._jobs[job_id]
        _delete(job.folder)

    def delete(self, job_id: str) -> bool:
        self._drop_old_results()
        with self._lock:
            job = self._jobs.pop(job_id, None)
            if job:
                self._forget(job)
            return job is not None

    def _forget(self, job: Job) -> None:
        """Lock held. Audio in use (arriving or running) is deleted by whoever uses it."""
        job.forgotten = True
        if job.status == "queued" and job.uploaded:
            _delete(job.folder)

    def _drop_old_results(self) -> None:
        with self._lock:
            oldest = self._now() - self._result_ttl_s
            self._jobs = {
                job_id: job
                for job_id, job in self._jobs.items()
                if job.finished_at is None or job.finished_at > oldest
            }

    def _work(self) -> None:
        while True:
            try:
                job = self._line.get(timeout=CLEAN_EVERY_S)
            except queue.Empty:
                self._drop_old_results()
                continue
            if job is None:
                return
            self._run(job)

    def _run(self, job: Job) -> None:
        with self._lock:
            if not job.forgotten:
                job.status = "running"
        if job.forgotten:
            _delete(job.folder)
            return
        started = time.monotonic()
        result: dict[str, Any] = {}
        status: Status = "failed"
        try:
            result = self._result(job)
            status = "done"
        except Exception as exc:  # noqa: BLE001 - one bad recording must not stop the service
            # The text may quote the file (FFmpeg, parsers): the type only.
            logger.warning(
                "A job (%s) failed after %.0f s: %s",
                job.kind, _since(started), type(exc).__name__,
            )
        else:
            speakers = {t["label"] for t in result.get("turns", ())}
            found = f"{len(speakers)} speaker(s)" if job.kind == "diarize" else "a transcript"
            logger.info("A job is done after %.0f s: %s", _since(started), found)
        finally:
            _delete(job.folder)
        with self._lock:
            job.status, job.result, job.finished_at = status, result, self._now()

    def _result(self, job: Job) -> dict[str, Any]:
        upload = job.folder / UPLOAD_NAME
        if job.kind == "transcribe":
            assert self._transcribe is not None  # checked in reserve
            return {"segments": [_segment_answer(s) for s in self._transcribe(upload)]}
        return {"turns": [t.model_dump() for t in self._diarize(upload, job.num_speakers)]}


def _segment_answer(segment: RawSegment) -> dict[str, Any]:
    answer = segment.model_dump(exclude={"speaker"})
    if isinstance(segment, TimedSegment):  # left out of a dump on purpose (types.py)
        answer["words"] = [w.model_dump() for w in segment.words]
    return answer


def _since(started: float) -> float:
    return time.monotonic() - started


def _delete(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)
    if path.exists():  # e.g. still open in a virus scanner
        logger.warning("Audio of a job could not be deleted; it is deleted at the next start")


def diarize_upload(
    upload: Path, num_speakers: int | None, *, max_duration_s: float
) -> list[SpeakerTurn]:
    """Open an untrusted upload and diarize it; works in the upload's own folder."""
    return diarize_module.diarize(_open_upload(upload, max_duration_s), num_speakers)


def transcribe_upload(upload: Path, *, max_duration_s: float) -> list[RawSegment]:
    """Open an untrusted upload and transcribe it; works in the upload's own folder."""
    audio = _open_upload(upload, max_duration_s)
    return transcribe_module.transcribe([AudioChunk(path=audio, offset_ms=0)])


def _open_upload(upload: Path, max_duration_s: float) -> Path:
    limit_s = max_duration_s + DURATION_TOLERANCE_S
    if probe(upload).duration_s > limit_s:  # before a small file unpacks into a huge one
        raise ValueError("the recording is too long")
    (chunk,) = extract_audio(upload, upload.parent, chunk_for_cloud=False)
    if chunk.path.stat().st_size > limit_s * SAMPLE_RATE * 2:  # the header may lie
        raise ValueError("the recording is too long")
    return chunk.path


# --------------------------------------------------------------------------- HTTP


class TokenRequired:
    """401 for every request without the token, except ``/health``; also for unknown paths.

    Outside the routes, so a refused request's body is never read.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/health" or self._allowed(scope):
            await self._app(scope, receive, send)
            return
        refusal = JSONResponse(
            {"detail": "unauthorized"}, 401, headers={"WWW-Authenticate": "Bearer"}
        )
        await refusal(scope, receive, send)

    def _allowed(self, scope: Scope) -> bool:
        scheme, _, token = Headers(scope=scope).get("authorization", "").partition(" ")
        return scheme.lower() == "bearer" and secrets.compare_digest(
            token.encode("latin-1"), self._token
        )


def create_app(
    token: str,
    store: JobStore,
    *,
    max_upload_bytes: int = MAX_UPLOAD_BYTES,
    upload_idle_s: float = UPLOAD_IDLE_S,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        store.start()
        yield
        await asyncio.to_thread(store.stop)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TokenRequired, token=token)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/jobs", status_code=202)
    async def post_job(
        request: Request,
        job_id: Annotated[str, Query(pattern=r"\A[0-9a-f]{64}\z")],
        num_speakers: Annotated[int | None, Query(ge=1, le=MAX_SPEAKERS)] = None,
        kind: Kind = "diarize",
    ) -> dict[str, Any]:
        announced = request.headers.get("content-length", "")
        if announced.isdecimal() and int(announced) > max_upload_bytes:
            raise HTTPException(413, "the audio is too large")
        try:
            job = store.reserve(job_id, num_speakers, kind)
        except KindNotOffered:
            raise HTTPException(501, "this service does not transcribe") from None
        except QueueFull:
            raise HTTPException(
                503, "too many waiting jobs", headers={"Retry-After": str(BUSY_RETRY_AFTER_S)}
            ) from None
        if not isinstance(job, Job):
            return job
        try:
            await _receive(request, job.folder / UPLOAD_NAME, max_upload_bytes, upload_idle_s)
        except BaseException:  # also when the client disconnects or the service stops
            store.abandon(job_id, job)
            raise
        store.submit(job)
        return {"status": "queued"}

    @app.get("/jobs/{job_id}")
    async def get_job(job_id: JobId) -> dict[str, Any]:
        answer = store.find(job_id)
        if answer is None:
            raise HTTPException(404, "unknown job")
        return answer

    @app.delete("/jobs/{job_id}", status_code=204)
    async def delete_job(job_id: JobId) -> Response:
        if not store.delete(job_id):
            raise HTTPException(404, "unknown job")
        return Response(status_code=204)

    return app


async def _receive(request: Request, path: Path, max_bytes: int, idle_s: float) -> None:
    """Write the body to ``path`` as it arrives; never more than ``max_bytes``."""
    size = 0
    parts = request.stream()
    with path.open("wb") as file:
        while True:
            try:
                async with asyncio.timeout(idle_s):
                    part = await anext(parts, None)
            except TimeoutError:
                raise HTTPException(408, "the upload stalled") from None
            except ClientDisconnect:
                raise HTTPException(400, "the upload was cut") from None
            if part is None:
                break
            size += len(part)
            if size > max_bytes:
                raise HTTPException(413, "the audio is too large")
            await asyncio.to_thread(file.write, part)
    if size == 0:
        raise HTTPException(400, "the audio is empty")


# --------------------------------------------------------------------------- start


def checked_token(settings: Settings) -> str:
    if settings.inference_mode != "local":
        raise StartError("the diarization service needs INFERENCE_MODE=local")
    token = settings.diarization_token.get_secret_value().strip()
    if not token:
        raise StartError("the diarization service needs DIARIZATION_TOKEN")
    return token


def local_socket(port: int) -> socket.socket:
    """This computer's own address only, and only if no other program has the port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":  # Windows lets two programs share a port unless told otherwise
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind((HOST, port))
    except OSError as exc:
        sock.close()
        raise StartError(f"port {port} is in use: is the service already running?") from exc
    return sock


def work_folder(port: int) -> Path:
    """One folder per port: it is emptied at start, so two services must not share it."""
    return Path(tempfile.gettempdir()) / f"epilogos-diarize-{port}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GPU service for the site (localhost only)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-transcription", action="store_true", help="speakers only")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = get_settings()
        token = checked_token(settings)
        sock = local_socket(args.port)  # before anything is loaded or deleted
    except (StartError, ValueError) as exc:  # ValueError: invalid settings
        print(f"Not started: {exc}", file=sys.stderr)
        return 1
    with sock:
        port = sock.getsockname()[1]
        try:
            if not args.no_transcription:
                logger.info(
                    "Loading faster-whisper %s on %s …",
                    settings.local_whisper_model, settings.local_whisper_device,
                )
                transcribe_module.load_local_model()
            logger.info("Loading pyannote on %s …", settings.diarization_device)
            diarize_module.load_local_model()
        except RuntimeError as exc:
            print(f"Not started: {exc}", file=sys.stderr)
            return 1
        max_duration_s = settings.max_duration_min * 60
        diarize = partial(diarize_upload, max_duration_s=max_duration_s)
        transcribe = (
            None if args.no_transcription
            else partial(transcribe_upload, max_duration_s=max_duration_s)
        )
        config = uvicorn.Config(
            create_app(token, JobStore(work_folder(port), diarize, transcribe)),
            access_log=False,
            server_header=False,
            ws="none",
            timeout_graceful_shutdown=int(STOP_WAIT_S),
        )
        logger.info("Ready on http://%s:%d (Ctrl+C stops it)", HOST, port)
        with contextlib.suppress(KeyboardInterrupt):  # Ctrl+C, after uvicorn's own shutdown
            uvicorn.Server(config).run(sockets=[sock])
    return 0


if __name__ == "__main__":
    sys.exit(main())
