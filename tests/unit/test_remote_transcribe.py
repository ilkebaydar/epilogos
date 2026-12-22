"""WBS-12.4: cloud mode lets the GPU computer transcribe (``REMOTE_TRANSCRIPTION``).

The service and the cloud provider are ``respx`` mocks and time does not pass: no network, no GPU.
The rule tested most: whatever goes wrong on the other computer, the cloud provider takes over, so
a computer that is off never costs the meeting its transcript.
"""

import logging
import wave
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.types import AudioChunk, RawSegment

URL = "https://gpu.example.test"
TOKEN = "unit-test-token-not-real"
CLOUD = "https://stt.test/v1"
ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
REMOTE = {
    "inference_mode": "cloud",
    "diarization_url": URL,
    "diarization_token": TOKEN,
    "remote_transcription": True,
}


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def _done(*segments: tuple[int, int, str]) -> dict[str, Any]:
    return {
        "status": "done",
        "segments": [{"start_ms": s, "end_ms": e, "text": t} for s, e, t in segments],
    }


class Computers:
    """The GPU computer (``answers``: one per audio chunk, in order) and the cloud provider."""

    def __init__(self, router: respx.Router) -> None:
        self.answers: list[Any] = []
        self.jobs: dict[str, Any] = {}
        self.uploads: list[dict[str, str]] = []
        self.deleted: list[str] = []
        self.gpu_requests = self.cloud_requests = 0
        router.route(host="gpu.example.test").mock(side_effect=self._gpu)
        router.post(f"{CLOUD}/audio/transcriptions").mock(side_effect=self._cloud)

    def _gpu(self, request: httpx.Request) -> httpx.Response:
        self.gpu_requests += 1
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        if request.method == "POST":
            params = dict(request.url.params)
            self.uploads.append(params)
            self.jobs[params["job_id"]] = self.answers.pop(0)
            return httpx.Response(202, json={"status": "queued"})
        job_id = request.url.path.rsplit("/", 1)[1]
        if request.method == "DELETE":
            self.deleted.append(job_id)
            return httpx.Response(204)
        if job_id not in self.jobs:
            return httpx.Response(404)
        answer = self.jobs[job_id]
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, json=answer)

    def _cloud(self, request: httpx.Request) -> httpx.Response:
        self.cloud_requests += 1
        assert request.headers["Authorization"] == "Bearer cloud-key"
        assert TOKEN.encode() not in request.read()
        return httpx.Response(200, json={"segments": [{"start": 1, "end": 3, "text": "cloud"}]})


@pytest.fixture
def computers(monkeypatch: pytest.MonkeyPatch) -> Any:
    settings = _settings(
        **REMOTE, inference_api_base=CLOUD, inference_api_key="cloud-key", stt_model="whisper"
    )
    monkeypatch.setattr(tr, "get_settings", lambda: settings)
    monkeypatch.setattr(dz, "_sleep", lambda _s: None)
    monkeypatch.setattr(dz, "compress_audio", lambda _wav, out: (out.write_bytes(b"flac"), out)[1])
    monkeypatch.setattr(tr, "cut_gaps", lambda _path: None)
    with respx.mock(assert_all_called=False) as router:
        yield Computers(router)


@pytest.fixture
def chunks(tmp_path: Path) -> list[AudioChunk]:
    found = []
    for i in range(2):
        path = tmp_path / f"chunk_{i:03d}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16_000)
            w.writeframes(bytes([i, 0]) * 16_000 * 10)
        found.append(AudioChunk(path=path, offset_ms=i * 600_000))
    return found


# --------------------------------------------------------------------------- when it works


def test_the_gpu_computer_transcribes_and_the_cloud_is_not_asked(
    computers: Computers, chunks: list[AudioChunk]
) -> None:
    computers.answers = [_done((0, 1500, " Hello ")), _done((500, 2000, "World"), (2000, 2100, " "))]
    assert tr.transcribe(chunks) == [
        RawSegment(start_ms=0, end_ms=1500, text="Hello"),
        RawSegment(start_ms=600_500, end_ms=602_000, text="World"),  # offset added, empty dropped
    ]
    assert computers.cloud_requests == 0
    assert [u["kind"] for u in computers.uploads] == ["transcribe"] * 2


def test_the_transcript_is_deleted_from_the_other_computer(
    computers: Computers, chunks: list[AudioChunk]
) -> None:
    # It is unmasked text: it must not wait there for the result to expire.
    computers.answers = [_done(), _done()]
    tr.transcribe(chunks)
    assert len(computers.deleted) == 2
    assert computers.deleted == [u["job_id"] for u in computers.uploads]


def test_a_transcription_never_shares_a_job_with_diarization(chunks: list[AudioChunk]) -> None:
    path = chunks[0].path
    assert tr.remote_transcription_id(path) != dz.remote_job_id(path, None)
    assert tr.remote_transcription_id(path) != tr.remote_transcription_id(chunks[1].path)
    assert len(tr.remote_transcription_id(path)) == 64


def test_times_are_kept_inside_the_audio(computers: Computers, chunks: list[AudioChunk]) -> None:
    computers.answers = [_done((9_000, 12_000, "end"))]  # Whisper may round up past the end
    assert tr.transcribe(chunks[:1])[0].end_ms == 10_000


def _with_words(*words: tuple[int, int, int], text: str = "Hello world") -> dict[str, Any]:
    answer = _done((0, 1500, text))
    answer["segments"][0]["words"] = [
        {"start_ms": s, "end_ms": e, "end_char": c} for s, e, c in words
    ]
    return answer


def test_word_times_arrive_with_the_offset(computers: Computers, chunks: list[AudioChunk]) -> None:
    computers.answers = [_done(), _with_words((0, 700, 5), (700, 1500, 11))]
    (segment,) = tr.transcribe(chunks)
    assert [(w.start_ms, w.end_ms, w.end_char) for w in segment.words] == [
        (600_000, 600_700, 5), (600_700, 601_500, 11),
    ]


@pytest.mark.parametrize(
    "words", [[(0, 700, 5)], [(0, 700, 5), (700, 1500, 12)], [(0, 9, 5), (9, 5, 11)],
              [(0, 9, 5), (9, 10, 5), (10, 11, 11)], [],
              [(0, 9, 3), (9, 10, 11)]]
)
def test_word_times_that_do_not_fit_are_ignored_but_the_text_is_kept(
    computers: Computers, chunks: list[AudioChunk], words: list[tuple[int, int, int]]
) -> None:
    computers.answers = [_with_words(*words)]
    assert tr.transcribe(chunks[:1]) == [RawSegment(start_ms=0, end_ms=1500, text="Hello world")]
    assert computers.cloud_requests == 0


def test_short_segments_stay_apart_until_the_speakers_are_known(
    computers: Computers, chunks: list[AudioChunk]
) -> None:
    computers.answers = [_done((0, 400, "yes"), (400, 800, "no"))]
    assert len(tr.transcribe(chunks[:1])) == 2


# --------------------------------------------------------------------------- when it does not


BAD_ANSWERS = [
    {"status": "failed"},
    {"status": "done"},
    {"status": "done", "turns": []},  # an older service that only knows diarization
    {"status": "done", "segments": [{"start_ms": 5, "end_ms": 1, "text": "x"}]},
    {"status": "done", "segments": [{"start_ms": -5, "end_ms": 1, "text": "x"}]},
    {"status": "done", "segments": [{"start_ms": "0", "end_ms": 1, "text": "x"}]},
    {"status": "done", "segments": [{"start_ms": 0, "end_ms": 1, "text": None}]},
    {"status": "done", "segments": [{"start_ms": 0, "end_ms": 1, "text": "x" * 10_001}]},
    {"status": "done", "segments": [{"start_ms": 0, "end_ms": 1, "text": "x", "more": 1}]},
    httpx.ConnectError("no route to gpu.example.test"),
]


@pytest.mark.parametrize("answer", BAD_ANSWERS)
def test_the_cloud_takes_over(
    computers: Computers,
    chunks: list[AudioChunk],
    answer: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    computers.answers = [_done((0, 1000, "private words")), answer]
    segments = tr.transcribe(chunks)
    # The first chunk is kept, only the second is sent to the cloud.
    assert [(s.start_ms, s.text) for s in segments] == [(0, "private words"), (601_000, "cloud")]
    assert computers.cloud_requests == 1
    (warning,) = [r for r in caplog.records if r.name == tr.__name__]
    assert warning.levelno == logging.WARNING
    for secret in (TOKEN, "gpu.example.test", "private words"):
        assert secret not in warning.getMessage()


def test_a_computer_that_is_off_is_not_asked_again_for_every_chunk(
    computers: Computers, chunks: list[AudioChunk]
) -> None:
    computers.answers = [httpx.ConnectError("off")] * 2
    assert [s.text for s in tr.transcribe(chunks)] == ["cloud", "cloud"]
    assert computers.cloud_requests == 2
    assert len(computers.uploads) == 1


def test_waiting_has_a_limit(
    computers: Computers, chunks: list[AudioChunk], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    monkeypatch.setattr(dz, "_now", lambda: now[0])
    monkeypatch.setattr(dz, "_sleep", lambda s: now.__setitem__(0, now[0] + s))
    computers.answers = [{"status": "running"}]
    assert [s.text for s in tr.transcribe(chunks[:1])] == ["cloud"]
    assert now[0] <= tr.REMOTE_CHUNK_TOTAL_S


# --------------------------------------------------------------------------- settings


def test_it_is_off_by_default(
    computers: Computers, chunks: list[AudioChunk], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(
        **{**REMOTE, "remote_transcription": False},
        inference_api_base=CLOUD, inference_api_key="cloud-key", stt_model="whisper",
    )
    monkeypatch.setattr(tr, "get_settings", lambda: settings)
    tr.transcribe(chunks)
    assert (computers.gpu_requests, computers.cloud_requests) == (0, 2)
    assert _settings().remote_transcription is False
    assert _settings().local_whisper_device == "cpu"


@pytest.mark.parametrize("mode", ["local", "stub"])
def test_only_cloud_mode_uses_the_other_computer(mode: str) -> None:
    # The service itself runs in local mode: it must never call itself.
    assert _settings(**REMOTE).uses_remote_transcription is True
    assert _settings(**{**REMOTE, "inference_mode": mode}).uses_remote_transcription is False


def test_it_needs_the_address_of_the_service() -> None:
    with pytest.raises(ValidationError, match="REMOTE_TRANSCRIPTION needs DIARIZATION_URL"):
        _settings(inference_mode="cloud", remote_transcription=True)


def test_env_example_documents_the_settings() -> None:
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert "REMOTE_TRANSCRIPTION=false" in lines
    assert "LOCAL_WHISPER_DEVICE=cpu" in lines
