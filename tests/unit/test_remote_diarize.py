"""WBS-12.4: cloud mode asks another computer who spoke when (remote diarization).

The service is a ``respx`` mock and time is a fake clock: no network, no GPU, no waiting. The rule
tested most here: whatever goes wrong on the other computer, ``diarize`` returns no turns and the
meeting is finished without speakers.
"""

import logging
import subprocess
import sys
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline.align import assign_speakers
from app.pipeline.diarize import diarize
from app.pipeline.types import RawSegment, SpeakerTurn

URL = "https://gpu.example.test"
TOKEN = "unit-test-token-not-real"
PACKED = b"packed-audio" * 10_000
TURNS = [
    {"start_ms": 0, "end_ms": 4000, "label": "Speaker 1"},
    {"start_ms": 4000, "end_ms": 9500, "label": "Speaker 2"},
]
DONE = {"status": "done", "turns": TURNS}


class Clock:
    """Stands in for ``time``: sleeping only moves the clock."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(dz, "_sleep", clock.sleep)
    monkeypatch.setattr(dz, "_now", lambda: clock.now)
    return clock


@pytest.fixture(autouse=True)
def remote(monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = Settings(
        _env_file=None, inference_mode="cloud", diarization_url=URL, diarization_token=TOKEN
    )
    monkeypatch.setattr(dz, "get_settings", lambda: settings)
    return settings


@pytest.fixture(autouse=True)
def packed(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """FFmpeg is replaced: records where the compressed copy was written."""
    written: list[Path] = []

    def compress(wav_path: Path, out_path: Path) -> Path:
        out_path.write_bytes(PACKED)
        written.append(out_path)
        return out_path

    monkeypatch.setattr(dz, "compress_audio", compress)
    return written


def _wav(path: Path, seconds: float = 10, sample: bytes = b"\x01\x00") -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(sample * int(16_000 * seconds))
    return path


@pytest.fixture
def audio(tmp_path: Path) -> Path:
    return _wav(tmp_path / "audio.wav")


Reply = httpx.Response | Exception | Callable[[httpx.Request], httpx.Response]


class Service:
    """The other computer: answers in turn, repeating the last answer of each kind."""

    def __init__(self, router: respx.Router, gets: list[Reply], posts: list[Reply]) -> None:
        self.gets, self.posts = gets, posts
        self.requests: list[httpx.Request] = []
        self.bodies: list[bytes] = []
        router.route().mock(side_effect=self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "POST":
            self.bodies.append(request.read())
        replies = self.gets if request.method == "GET" else self.posts
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply

    def count(self, method: str) -> int:
        return sum(r.method == method for r in self.requests)


def _json(status: int, body: Any) -> Reply:
    return lambda _request: httpx.Response(status, json=body)


UNKNOWN = _json(404, {"detail": "unknown job"})
ACCEPTED = _json(202, {"status": "queued"})


@pytest.fixture
def service() -> Any:
    with respx.mock(assert_all_called=False) as router:
        yield lambda gets, posts=None: Service(router, gets, posts or [ACCEPTED])


def _assert_no_speakers(caplog: pytest.LogCaptureFixture, turns: list[SpeakerTurn]) -> str:
    """No turns, exactly one warning, and nothing secret in any log line."""
    assert turns == []
    warnings = [r for r in caplog.records if r.name == dz.__name__]
    assert [r.levelno for r in warnings] == [logging.WARNING]
    text = "\n".join(r.getMessage() for r in warnings)
    assert TOKEN not in caplog.text
    assert "gpu.example.test" not in text
    return text


# --------------------------------------------------------------------------- when it works


def test_sends_the_audio_and_polls_until_the_turns_are_there(
    service: Any, audio: Path, packed: list[Path], clock: Clock
) -> None:
    fake = service([UNKNOWN, _json(200, {"status": "queued"}), _json(200, {"status": "running"}),
                    _json(200, DONE)])

    assert diarize(audio, 2) == [SpeakerTurn(**t) for t in TURNS]

    assert [r.method for r in fake.requests] == ["GET", "POST", "GET", "GET", "GET"]
    assert {r.headers["Authorization"] for r in fake.requests} == {f"Bearer {TOKEN}"}
    post = fake.requests[1]
    job_id = post.url.params["job_id"]
    assert post.url.path == "/jobs"
    assert post.url.params["num_speakers"] == "2"
    assert post.headers["Content-Length"] == str(len(PACKED))
    assert fake.bodies == [PACKED]
    assert {r.url.path for r in fake.requests if r.method == "GET"} == {f"/jobs/{job_id}"}
    assert clock.sleeps == [dz.REMOTE_POLL_S] * 2
    # The copy is written next to the audio (deleted with the meeting) and removed afterwards.
    assert packed[0].suffix == ".mka"
    assert packed[0].parent.parent == audio.parent
    assert [p.name for p in audio.parent.iterdir()] == ["audio.wav"]


def test_without_a_hint_no_number_is_sent(service: Any, audio: Path) -> None:
    fake = service([UNKNOWN, _json(200, DONE)])
    diarize(audio, None)
    assert "num_speakers" not in fake.requests[1].url.params


def test_a_retry_takes_the_result_without_sending_the_audio_again(
    service: Any, audio: Path, packed: list[Path]
) -> None:
    fake = service([_json(200, DONE)])
    assert len(diarize(audio, None)) == 2
    assert [r.method for r in fake.requests] == ["GET"]
    assert packed == []


def test_the_job_id_depends_on_the_audio_and_the_hint_only(tmp_path: Path) -> None:
    a = _wav(tmp_path / "a.wav")
    same = _wav(tmp_path / "copy.wav")
    other = _wav(tmp_path / "b.wav", sample=b"\x02\x00")

    assert dz.remote_job_id(a, 2) == dz.remote_job_id(same, 2)
    ids = {dz.remote_job_id(p, n) for p in (a, other) for n in (None, 1, 2, 11)}
    assert len(ids) == 8
    assert all(len(i) == 64 and set(i) <= set("0123456789abcdef") for i in ids)


def test_a_recording_without_speech_is_a_result_not_a_failure(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service([_json(200, {"status": "done", "turns": []})])
    assert diarize(audio, None) == []
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_turns_come_back_in_time_order(service: Any, audio: Path) -> None:
    service([_json(200, {"status": "done", "turns": TURNS[::-1]})])
    assert diarize(audio, None) == [SpeakerTurn(**t) for t in TURNS]


def test_neither_torch_nor_pyannote_is_imported(
    service: Any, audio: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("torch", "pyannote", "pyannote.audio"):
        monkeypatch.setitem(sys.modules, name, None)  # importing it would raise ImportError
    service([_json(200, DONE)])
    assert len(diarize(audio, None)) == 2
    code = (
        "import sys, app.pipeline.diarize; "
        "sys.exit(any(m.split('.')[0] in ('torch', 'pyannote') for m in sys.modules))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


# --------------------------------------------------------------------------- when it does not


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout])
def test_a_computer_that_is_off_means_no_speakers(
    service: Any, audio: Path, clock: Clock, caplog: pytest.LogCaptureFixture,
    error: type[httpx.TransportError],
) -> None:
    fake = service([error(f"refused by {URL}")])
    segments = [RawSegment(start_ms=0, end_ms=900, text="hello")]

    turns = diarize(audio, None)

    assert error.__name__ in _assert_no_speakers(caplog, turns)
    assert fake.count("GET") == dz.REMOTE_MAX_FAILURES
    assert clock.sleeps == [2.0, 4.0, 8.0][: dz.REMOTE_MAX_FAILURES - 1]
    assert [s.speaker for s in assign_speakers(segments, turns)] == [None]


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504, 530])
def test_tunnel_and_server_errors_are_retried(
    service: Any, audio: Path, clock: Clock, status: int
) -> None:
    service([_json(status, {}), _json(200, {"status": "running"}), _json(status, {}),
             _json(200, DONE)])
    assert len(diarize(audio, None)) == 2
    assert clock.sleeps == [2.0, dz.REMOTE_POLL_S, 2.0]  # an answer resets the backoff


@pytest.mark.parametrize("status", [301, 302, 307, 400, 401, 403, 422])
def test_refusals_and_redirects_end_at_once(
    service: Any, audio: Path, clock: Clock, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    elsewhere = {"Location": "https://elsewhere.example.test/jobs"}
    fake = service([lambda _r: httpx.Response(status, headers=elsewhere)])

    text = _assert_no_speakers(caplog, diarize(audio, None))

    assert f"HTTP {status}" in text
    assert [r.url.host for r in fake.requests if r.method != "DELETE"] == ["gpu.example.test"]
    assert all(r.url.host == "gpu.example.test" for r in fake.requests)  # token stays home
    assert clock.sleeps == []


def test_an_upload_cut_by_the_tunnel_is_sent_again_only_if_it_did_not_arrive(
    service: Any, audio: Path
) -> None:
    cut = httpx.RemoteProtocolError("cut")
    arrived = service([UNKNOWN, _json(200, DONE)], [cut])
    assert len(diarize(audio, None)) == 2
    assert arrived.count("POST") == 1


def test_a_service_that_forgets_the_job_gets_the_audio_again_but_not_forever(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = service([UNKNOWN])  # e.g. restarted again and again
    _assert_no_speakers(caplog, diarize(audio, None))
    assert fake.count("POST") == dz.REMOTE_MAX_UPLOADS


def test_a_slow_computer_is_given_up_after_the_total_limit(
    service: Any, audio: Path, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    fake = service([UNKNOWN, _json(200, {"status": "running"})])
    started = clock.now
    _assert_no_speakers(caplog, diarize(audio, None))
    assert clock.now - started <= dz.REMOTE_TOTAL_S
    assert fake.requests[-1].method == "DELETE"  # nobody waits for the result any more


def test_a_slow_upload_is_cut_at_the_total_limit(
    service: Any, audio: Path, clock: Clock, caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SlowLine(Clock):  # every look at the clock during the upload costs a quarter
        def read(self) -> float:
            clock.now += dz.REMOTE_TOTAL_S / 4
            return clock.now

    monkeypatch.setattr(dz, "_now", SlowLine().read)
    fake = service([UNKNOWN, _json(200, DONE)])
    _assert_no_speakers(caplog, diarize(audio, None))
    assert fake.bodies == []  # the body was never sent completely


def test_every_request_is_short() -> None:
    # Tunnels cut a request after about 100 s; no single wait may come near that.
    waits = dz.REMOTE_TIMEOUT.as_dict().values()
    assert all(wait is not None and wait <= 30 for wait in waits)


def test_a_failed_job_means_no_speakers_and_can_be_tried_again_later(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fake = service([_json(200, {"status": "failed"})])
    _assert_no_speakers(caplog, diarize(audio, None))
    assert [r.method for r in fake.requests] == ["GET", "DELETE"]  # forgotten on the other side


def _turns(*turns: Any) -> dict[str, Any]:
    return {"status": "done", "turns": list(turns)}


GOOD = TURNS[0]


@pytest.mark.parametrize(
    "body",
    [
        [],
        "done",
        {},
        {"status": "finished"},
        {"status": ["done"]},
        {"status": "done"},
        {"status": "done", "turns": None},
        {"status": "done", "turns": {"0": GOOD}},
        _turns("turn"),
        _turns({"start_ms": 0, "end_ms": 10}),
        _turns({**GOOD, "start_ms": -1}),
        _turns({**GOOD, "start_ms": 4000}),  # empty
        _turns({**GOOD, "start_ms": 5000}),  # reversed
        _turns({**GOOD, "start_ms": "0"}),
        _turns({**GOOD, "start_ms": 0.5}),
        _turns({**GOOD, "end_ms": True}),
        _turns({**GOOD, "end_ms": 60_000}),  # far past the end of a 10 s recording
        _turns({**GOOD, "label": ""}),
        _turns({**GOOD, "label": "Speaker 0"}),
        _turns({**GOOD, "label": "Speaker 1\n"}),
        _turns({**GOOD, "label": "<script>alert(1)</script>"}),
        _turns({**GOOD, "text": "private words"}),
    ],
)
def test_broken_answers_mean_no_speakers(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture, body: Any
) -> None:
    service([_json(200, body)])
    _assert_no_speakers(caplog, diarize(audio, None))
    assert "private words" not in caplog.text
    assert "script" not in caplog.text


def test_an_answer_that_is_not_json_means_no_speakers(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture
) -> None:
    service([lambda _r: httpx.Response(200, text="<html>tunnel page</html>")])
    _assert_no_speakers(caplog, diarize(audio, None))


def test_a_huge_answer_is_not_read_into_memory(
    service: Any, audio: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sent = 0

    def endless() -> Any:
        nonlocal sent
        while sent < 50 * dz.REMOTE_MAX_ANSWER_BYTES:
            sent += 65_536
            yield b" " * 65_536

    service([lambda _r: httpx.Response(200, content=endless())])
    _assert_no_speakers(caplog, diarize(audio, None))
    assert sent <= dz.REMOTE_MAX_ANSWER_BYTES + 2 * 65_536


def test_audio_that_cannot_be_compressed_means_no_speakers(
    service: Any, audio: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(_wav: Path, _out: Path) -> Path:
        raise RuntimeError("ffmpeg said something about a file")

    monkeypatch.setattr(dz, "compress_audio", broken)
    service([UNKNOWN])
    text = _assert_no_speakers(caplog, diarize(audio, None))
    assert "ffmpeg said" not in text


def test_a_missing_audio_file_is_still_an_error(tmp_path: Path) -> None:
    # A fault of our own pipeline, not of the other computer: the stage must fail as before.
    with pytest.raises(FileNotFoundError):
        diarize(tmp_path / "missing.wav", None)


def test_an_invalid_hint_is_still_an_error(audio: Path) -> None:
    with pytest.raises(ValueError, match="num_speakers"):
        diarize(audio, 0)
