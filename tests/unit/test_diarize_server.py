"""WBS-12.4: the diarization service on the GPU computer (scripts/diarize_server.py).

The app is called in-process (``ASGITransport``): no port, no network, no GPU, no model. The
diarization itself is a fake the test can hold and release.
"""

import asyncio
import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline.types import (
    AudioChunk,
    MediaInfo,
    RawSegment,
    SpeakerTurn,
    TimedSegment,
    WordTime,
)
from scripts import diarize_server as srv

TOKEN = "unit-test-token-not-real"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ID_A, ID_B, ID_C, ID_D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)
AUDIO = b"not really audio"
TURNS = [
    SpeakerTurn(start_ms=0, end_ms=4000, label="Speaker 1"),
    SpeakerTurn(start_ms=4000, end_ms=9500, label="Speaker 2"),
]


class FakeDiarization:
    """Records its calls; waits for ``release`` when the test closed the gate."""

    def __init__(self) -> None:
        self.calls: list[tuple[bytes, int | None]] = []
        self.folders: list[Path] = []
        self.error: Exception | None = None
        self.gate = threading.Event()
        self.gate.set()
        self.active = self.most_active = 0

    def __call__(self, upload: Path, num_speakers: int | None) -> list[SpeakerTurn]:
        self.active += 1
        self.most_active = max(self.most_active, self.active)
        try:
            self.calls.append((upload.read_bytes(), num_speakers))
            self.folders.append(upload.parent)
            assert self.gate.wait(10)
            if self.error:
                raise self.error
            return TURNS
        finally:
            self.active -= 1


@pytest.fixture
def work(tmp_path: Path) -> Path:
    return tmp_path / "work"


@pytest.fixture
def fake() -> Iterator[FakeDiarization]:
    fake = FakeDiarization()
    yield fake
    fake.gate.set()  # never leave the worker thread waiting


@asynccontextmanager
async def _serve(
    store: srv.JobStore, **options: Any
) -> AsyncIterator[httpx.AsyncClient]:
    app = srv.create_app(TOKEN, store, **options)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://service", headers=AUTH
        ) as client,
    ):
        yield client


@pytest.fixture
async def client(work: Path, fake: FakeDiarization) -> AsyncIterator[httpx.AsyncClient]:
    async with _serve(srv.JobStore(work, fake, max_waiting=2)) as client:
        yield client


async def _post(
    client: httpx.AsyncClient, job_id: str = ID_A, content: Any = AUDIO, **params: Any
) -> httpx.Response:
    return await client.post("/jobs", params={"job_id": job_id, **params}, content=content)


async def _until(client: httpx.AsyncClient, job_id: str, *statuses: str) -> dict[str, Any]:
    async with asyncio.timeout(10):
        while True:
            body = (await client.get(f"/jobs/{job_id}")).json()
            if body.get("status") in statuses:
                return body
            await asyncio.sleep(0.005)


def _files(folder: Path) -> list[Path]:
    # os.walk: a folder the worker deletes meanwhile is skipped, not an error.
    return [Path(root, name) for root, _, names in os.walk(folder) for name in names]


# --------------------------------------------------------------------------- a job


async def test_a_job_from_upload_to_result(
    client: httpx.AsyncClient, fake: FakeDiarization, work: Path
) -> None:
    fake.gate.clear()
    answer = await _post(client, num_speakers=4)
    assert answer.status_code == 202
    assert answer.json() == {"status": "queued"}

    assert await _until(client, ID_A, "running") == {"status": "running"}  # no turns yet
    fake.gate.set()

    body = await _until(client, ID_A, "done", "failed")
    assert body == {"status": "done", "turns": [t.model_dump() for t in TURNS]}
    assert fake.calls == [(AUDIO, 4)]
    assert list(work.iterdir()) == []  # the audio is gone


async def test_the_client_in_diarize_understands_the_result(
    client: httpx.AsyncClient,
) -> None:
    await _post(client)
    body = await _until(client, ID_A, "done")
    assert dz.turns_from_answer(body, duration_ms=10_000) == TURNS


async def test_a_failed_job_says_nothing_about_the_reason(
    client: httpx.AsyncClient, fake: FakeDiarization, work: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    fake.error = RuntimeError("private detail C:/Users/someone")
    await _post(client)
    assert await _until(client, ID_A, "done", "failed") == {"status": "failed"}
    assert list(work.iterdir()) == []
    assert "private detail" not in caplog.text
    assert "RuntimeError" in caplog.text
    # The worker is still alive.
    fake.error = None
    await _post(client, ID_B)
    await _until(client, ID_B, "done")


async def test_the_same_job_twice_runs_once(
    client: httpx.AsyncClient, fake: FakeDiarization
) -> None:
    fake.gate.clear()
    await _post(client)
    await _until(client, ID_A, "running")
    again = await _post(client)
    assert (again.status_code, again.json()) == (202, {"status": "running"})
    fake.gate.set()
    await _until(client, ID_A, "done")
    finished = await _post(client)
    assert (finished.status_code, finished.json()["status"]) == (202, "done")
    assert len(fake.calls) == 1


async def test_the_same_job_twice_at_the_same_moment_runs_once(
    client: httpx.AsyncClient, fake: FakeDiarization
) -> None:
    answers = await asyncio.gather(*(_post(client) for _ in range(5)))
    assert {a.status_code for a in answers} == {202}
    await _until(client, ID_A, "done")
    assert len(fake.calls) == 1


async def test_one_job_at_a_time_and_the_service_keeps_answering(
    client: httpx.AsyncClient, fake: FakeDiarization
) -> None:
    fake.gate.clear()
    await _post(client, ID_A)
    await _until(client, ID_A, "running")
    await _post(client, ID_B)
    started = time.monotonic()
    assert (await client.get("/health")).status_code == 200
    assert (await client.get(f"/jobs/{ID_B}")).json() == {"status": "queued"}
    assert time.monotonic() - started < 2
    fake.gate.set()
    await _until(client, ID_B, "done")
    assert fake.most_active == 1


async def test_the_waiting_line_is_limited(
    client: httpx.AsyncClient, fake: FakeDiarization, work: Path
) -> None:
    fake.gate.clear()
    await _post(client, ID_A)
    await _until(client, ID_A, "running")
    for job_id in (ID_B, ID_C):  # max_waiting=2
        assert (await _post(client, job_id)).status_code == 202
    full = await _post(client, ID_D)
    assert full.status_code == 503
    assert int(full.headers["Retry-After"]) > 0
    assert (await client.get(f"/jobs/{ID_D}")).status_code == 404
    assert len(_files(work)) == 3
    fake.gate.set()


async def test_delete(client: httpx.AsyncClient, fake: FakeDiarization, work: Path) -> None:
    assert (await client.delete(f"/jobs/{ID_A}")).status_code == 404

    fake.gate.clear()
    await _post(client, ID_A)
    await _until(client, ID_A, "running")
    await _post(client, ID_B)
    assert (await client.delete(f"/jobs/{ID_B}")).status_code == 204  # waiting
    assert len(_files(work)) == 1  # its audio is deleted at once
    assert (await client.delete(f"/jobs/{ID_A}")).status_code == 204  # running
    assert (await client.get(f"/jobs/{ID_A}")).status_code == 404
    fake.gate.set()

    await _post(client, ID_C)
    await _until(client, ID_C, "done")
    assert len(fake.calls) == 2  # B never ran
    assert (await client.get(f"/jobs/{ID_A}")).status_code == 404  # the result was dropped
    assert (await client.delete(f"/jobs/{ID_C}")).status_code == 204  # finished
    assert list(work.iterdir()) == []


async def test_old_results_expire(work: Path, fake: FakeDiarization) -> None:
    now = [100.0]
    store = srv.JobStore(work, fake, result_ttl_s=60, now=lambda: now[0])
    async with _serve(store) as client:
        await _post(client)
        await _until(client, ID_A, "done")
        now[0] += 59
        assert (await client.get(f"/jobs/{ID_A}")).status_code == 200
        now[0] += 2
        assert (await client.get(f"/jobs/{ID_A}")).status_code == 404


async def test_left_over_audio_is_deleted_at_start(work: Path, fake: FakeDiarization) -> None:
    (work / "old-job").mkdir(parents=True)
    (work / "old-job" / "audio.wav").write_bytes(AUDIO)
    (work / "loose.mka").write_bytes(AUDIO)
    async with _serve(srv.JobStore(work, fake)):
        assert list(work.iterdir()) == []


async def test_waiting_audio_is_deleted_at_stop(work: Path, fake: FakeDiarization) -> None:
    fake.gate.clear()
    store = srv.JobStore(work, fake, stop_wait_s=0.05)
    async with _serve(store) as client:
        await _post(client, ID_A)
        await _until(client, ID_A, "running")
        await _post(client, ID_B)
        assert len(_files(work)) == 2
    assert len(_files(work)) == 1  # only the running job's, deleted when it ends
    fake.gate.set()
    for _ in range(1000):
        if not _files(work):
            break
        await asyncio.sleep(0.005)
    assert _files(work) == []
    assert len(fake.calls) == 1


# --------------------------------------------------------------------------- transcription


SEGMENTS = [RawSegment(start_ms=0, end_ms=1500, text="private words")]


async def test_a_transcription_job(
    work: Path, fake: FakeDiarization, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    seen: list[bytes] = []

    def transcribe(upload: Path) -> list[RawSegment]:
        seen.append(upload.read_bytes())
        return SEGMENTS

    async with _serve(srv.JobStore(work, fake, transcribe)) as client:
        assert (await _post(client, kind="transcribe")).status_code == 202
        body = await _until(client, ID_A, "done", "failed")
        assert body == {
            "status": "done",
            "segments": [{"start_ms": 0, "end_ms": 1500, "text": "private words"}],
        }
        await _post(client, ID_B)  # no kind: diarization, as before
        assert "turns" in await _until(client, ID_B, "done")
    assert (seen, len(fake.calls)) == ([AUDIO], 1)
    assert "private words" not in caplog.text


async def test_word_times_are_sent(work: Path, fake: FakeDiarization) -> None:
    word = WordTime(start_ms=0, end_ms=900, end_char=5)
    segment = TimedSegment(start_ms=0, end_ms=900, text="Hello", words=[word])
    async with _serve(srv.JobStore(work, fake, lambda _upload: [segment])) as client:
        await _post(client, kind="transcribe")
        body = await _until(client, ID_A, "done", "failed")
    assert body["segments"] == [
        {"start_ms": 0, "end_ms": 900, "text": "Hello", "words": [word.model_dump()]}
    ]


async def test_transcription_and_diarization_share_one_line(
    work: Path, fake: FakeDiarization
) -> None:
    # Both need the GPU: they never run at the same time.
    ran: list[int] = []

    def transcribe(_upload: Path) -> list[RawSegment]:
        ran.append(fake.active)
        return SEGMENTS

    fake.gate.clear()
    async with _serve(srv.JobStore(work, fake, transcribe)) as client:
        await _post(client, ID_A)
        await _until(client, ID_A, "running")
        await _post(client, ID_B, kind="transcribe")
        assert (await client.get(f"/jobs/{ID_B}")).json() == {"status": "queued"}
        fake.gate.set()
        await _until(client, ID_B, "done")
    assert ran == [0]


async def test_kinds_it_cannot_do_are_refused_before_the_upload(
    client: httpx.AsyncClient, work: Path
) -> None:
    assert (await _post(client, kind="transcribe")).status_code == 501  # started without it
    assert (await _post(client, kind="translate")).status_code == 422
    assert _files(work) == []


def test_an_upload_to_transcribe_is_opened_like_one_to_diarize(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _fake_pipeline(monkeypatch)
    chunks: list[AudioChunk] = []
    monkeypatch.setattr(
        srv.transcribe_module, "transcribe", lambda c: (chunks.extend(c), SEGMENTS)[1]
    )
    assert srv.transcribe_upload(tmp_path / "upload", max_duration_s=60) == SEGMENTS
    assert [c[0] for c in calls] == ["probe", "extract"]
    assert chunks == [AudioChunk(path=tmp_path / "audio.wav", offset_ms=0)]
    _fake_pipeline(monkeypatch, duration_s=62)
    with pytest.raises(ValueError, match="too long"):
        srv.transcribe_upload(tmp_path / "upload", max_duration_s=60)


# --------------------------------------------------------------------------- who may ask


@pytest.mark.parametrize(
    "header",
    [
        None, "", "Bearer", "Bearer ", "Bearer wrong", f"Basic {TOKEN}", TOKEN,
        f"Bearer {TOKEN}x", f"Bearer {TOKEN[:-1]}", "Bearer \xff",
    ],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", f"/jobs?job_id={ID_A}"), ("GET", f"/jobs/{ID_A}"), ("DELETE", f"/jobs/{ID_A}"),
        ("GET", "/"), ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/health/"),
    ],
)
async def test_everything_but_health_needs_the_token(
    client: httpx.AsyncClient, work: Path, header: str | None, method: str, path: str
) -> None:
    del client.headers["Authorization"]
    headers = [] if header is None else [(b"Authorization", header.encode("latin-1"))]
    answer = await client.request(method, path, headers=headers)
    assert answer.status_code == 401
    assert answer.headers["WWW-Authenticate"] == "Bearer"
    assert _files(work) == []


async def test_without_the_token_the_upload_is_not_even_read(client: httpx.AsyncClient) -> None:
    read = 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal read
        read += 1
        yield AUDIO

    answer = await client.post(
        "/jobs", params={"job_id": ID_A}, content=body(), headers={"Authorization": "Bearer no"}
    )
    assert answer.status_code == 401
    assert read == 0


async def test_the_token_is_compared_in_constant_time(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    compared: list[tuple[bytes, bytes]] = []
    real = srv.secrets.compare_digest
    monkeypatch.setattr(
        srv.secrets, "compare_digest", lambda a, b: (compared.append((a, b)), real(a, b))[1]
    )
    await client.get(f"/jobs/{ID_A}")
    assert compared == [(TOKEN.encode(), TOKEN.encode())]


async def test_health_is_open_and_says_nothing_else(client: httpx.AsyncClient) -> None:
    del client.headers["Authorization"]
    answer = await client.get("/health")
    assert (answer.status_code, answer.json()) == (200, {"status": "ok"})


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"])
async def test_there_are_no_api_docs(client: httpx.AsyncClient, path: str) -> None:
    assert (await client.get(path)).status_code == 404


# --------------------------------------------------------------------------- what is accepted


@pytest.mark.parametrize(
    "job_id", ["", "short", "A" * 64, "g" * 64, "a" * 65, "../" * 21 + "a", "a" * 63 + "\n"]
)
async def test_other_job_ids_are_refused(
    client: httpx.AsyncClient, work: Path, job_id: str
) -> None:
    assert (await _post(client, job_id)).status_code == 422
    assert _files(work) == []


async def test_nothing_from_the_client_is_used_in_a_path(
    client: httpx.AsyncClient, fake: FakeDiarization
) -> None:
    await _post(client)
    await _until(client, ID_A, "done")
    assert ID_A not in str(fake.folders[0])


@pytest.mark.parametrize("number", ["0", "21", "-1", "two", "2.5"])
async def test_the_hint_is_1_to_20(client: httpx.AsyncClient, number: str) -> None:
    assert (await _post(client, num_speakers=number)).status_code == 422


async def test_an_empty_upload_is_refused(client: httpx.AsyncClient, work: Path) -> None:
    assert (await _post(client, content=b"")).status_code == 400
    assert (await client.get(f"/jobs/{ID_A}")).status_code == 404
    assert list(work.iterdir()) == []


async def test_a_large_upload_is_stopped_while_it_arrives(
    work: Path, fake: FakeDiarization
) -> None:
    sent = 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal sent
        for _ in range(100):
            sent += 10
            yield b"x" * 10

    async with _serve(srv.JobStore(work, fake), max_upload_bytes=50) as client:
        answer = await _post(client, content=body())  # no Content-Length
        assert answer.status_code == 413
        assert sent <= 70
        assert (await _post(client, content=b"x" * 51)).status_code == 413  # announced size
        assert list(work.iterdir()) == []
        assert (await client.get(f"/jobs/{ID_A}")).status_code == 404
        assert (await _post(client, content=b"x" * 50)).status_code == 202


async def test_a_stalled_upload_is_dropped_and_can_be_sent_again(
    work: Path, fake: FakeDiarization
) -> None:
    async def body() -> AsyncIterator[bytes]:
        yield AUDIO
        await asyncio.sleep(30)

    async with _serve(srv.JobStore(work, fake), upload_idle_s=0.05) as client:
        assert (await _post(client, content=body())).status_code == 408
        assert list(work.iterdir()) == []
        await _post(client)
        await _until(client, ID_A, "done")


# --------------------------------------------------------------------------- opening the audio


def _fake_pipeline(
    monkeypatch: pytest.MonkeyPatch, *, duration_s: float = 10, wav_bytes: int = 100
) -> list[Any]:
    calls: list[Any] = []

    def probe(path: Path) -> MediaInfo:
        calls.append(("probe", path))
        return MediaInfo(format="mkv", duration_s=duration_s, size_bytes=1)

    def extract(path: Path, work_dir: Path, *, chunk_for_cloud: bool) -> list[AudioChunk]:
        calls.append(("extract", path, work_dir, chunk_for_cloud))
        wav = work_dir / "audio.wav"
        wav.write_bytes(b"x" * wav_bytes)
        return [AudioChunk(path=wav, offset_ms=0)]

    def diarize(path: Path, num_speakers: int | None) -> list[SpeakerTurn]:
        calls.append(("diarize", path, num_speakers))
        return TURNS

    monkeypatch.setattr(srv, "probe", probe)
    monkeypatch.setattr(srv, "extract_audio", extract)
    monkeypatch.setattr(srv.diarize_module, "diarize", diarize)
    return calls


def test_the_upload_goes_through_the_guarded_extract_audio(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _fake_pipeline(monkeypatch)
    upload = tmp_path / "upload"
    assert srv.diarize_upload(upload, 3, max_duration_s=60) == TURNS
    assert calls == [
        ("probe", upload),
        ("extract", upload, tmp_path, False),
        ("diarize", tmp_path / "audio.wav", 3),
    ]


def test_a_recording_that_is_too_long_is_not_diarized(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _fake_pipeline(monkeypatch, duration_s=62)
    with pytest.raises(ValueError, match="too long"):
        srv.diarize_upload(tmp_path / "upload", None, max_duration_s=60)
    assert [c[0] for c in calls] == ["probe"]
    # The header may lie: the extracted audio is checked as well.
    calls = _fake_pipeline(monkeypatch, duration_s=1, wav_bytes=62 * 32_000)
    with pytest.raises(ValueError, match="too long"):
        srv.diarize_upload(tmp_path / "upload", None, max_duration_s=60)
    assert [c[0] for c in calls] == ["probe", "extract"]


# --------------------------------------------------------------------------- starting


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **{"inference_mode": "local", **values})


@pytest.mark.parametrize("token", ["", "  "])
def test_it_does_not_start_without_a_token(token: str) -> None:
    with pytest.raises(srv.StartError, match="DIARIZATION_TOKEN"):
        srv.checked_token(_settings(diarization_token=token))


@pytest.mark.parametrize("mode", ["stub", "cloud"])
def test_it_runs_in_local_mode_only(mode: str) -> None:
    with pytest.raises(srv.StartError, match="INFERENCE_MODE=local"):
        srv.checked_token(_settings(inference_mode=mode, diarization_token=TOKEN))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch, work: Path) -> dict[str, Any]:
    """``main`` with the model and the web server replaced; records what they got."""
    seen: dict[str, Any] = {"order": []}

    class Server:
        def __init__(self, config: Any) -> None:
            seen["config"] = config

        def run(self, sockets: list[Any]) -> None:
            seen["order"].append("serve")
            seen["address"] = sockets[0].getsockname()

    settings = _settings(diarization_token=TOKEN)
    monkeypatch.setattr(srv, "get_settings", lambda: settings)
    monkeypatch.setattr(
        srv.diarize_module, "load_local_model", lambda: seen["order"].append("load")
    )
    monkeypatch.setattr(
        srv.transcribe_module, "load_local_model", lambda: seen["order"].append("load stt")
    )
    monkeypatch.setattr(srv.uvicorn, "Server", Server)
    monkeypatch.setattr(srv, "work_folder", lambda _port: work)
    return seen


def test_main_loads_the_model_then_listens_on_this_computer_only(
    started: dict[str, Any],
) -> None:
    assert srv.main(["--port", "0"]) == 0
    assert started["order"] == ["load stt", "load", "serve"]
    assert started["address"][0] == "127.0.0.1"
    assert started["config"].access_log is False


def test_main_can_leave_transcription_out(started: dict[str, Any]) -> None:
    assert srv.main(["--port", "0", "--no-transcription"]) == 0
    assert started["order"] == ["load", "serve"]


def test_main_reports_a_model_error_without_serving(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_gpu() -> None:
        raise RuntimeError("DIARIZATION_DEVICE=cuda, but there is no CUDA GPU")

    monkeypatch.setattr(srv.diarize_module, "load_local_model", no_gpu)
    assert srv.main(["--port", "0"]) == 1
    assert "DIARIZATION_DEVICE=cuda" in capsys.readouterr().err
    assert "serve" not in started["order"]


def test_a_second_service_on_the_same_port_stops_before_touching_anything(
    started: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    with srv.local_socket(0) as first:
        port = first.getsockname()[1]
        assert srv.main(["--port", str(port)]) == 1
    assert str(port) in capsys.readouterr().err
    assert started["order"] == []


def test_the_work_folder_belongs_to_one_port() -> None:
    assert srv.work_folder(8200) != srv.work_folder(8201)


def test_ctrl_c_is_a_normal_stop(
    started: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(_self: Any, sockets: list[Any]) -> None:
        raise KeyboardInterrupt  # what uvicorn does after its own clean shutdown

    monkeypatch.setattr(srv.uvicorn.Server, "run", interrupted)
    assert srv.main(["--port", "0"]) == 0
