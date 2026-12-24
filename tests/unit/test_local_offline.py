"""WBS-6.3 / NFR-05: a local-mode run makes no network call outside this machine.

Every socket connection and DNS lookup to a non-local address is blocked and recorded. Then
local transcription → diarization → alignment runs and nothing may have been attempted.

- In CI the models are fakes, so this proves our pipeline code never reaches out.
- With the real models (``pip install -e ".[local]"``, models already downloaded), set
  ``EPILOGOS_REAL_MODELS=1`` to run the same check against faster-whisper and pyannote.
  It runs in a child process: ``HF_HUB_OFFLINE=1`` is in its environment from the start
  (huggingface_hub reads it once, at import), and hosts are collected until the process exits,
  so telemetry sent at exit is caught too. The child also checks pyannote telemetry is off.

The guard is active only while a test runs (the fixture) or while the child process lives:
it shows what this code path did, not what other processes on the machine do.
"""

import importlib.util
import json
import math
import os
import socket
import subprocess
import sys
import types
import wave
from array import array
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.align import assign_speakers
from app.pipeline.types import AudioChunk

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}


class OutsideNetworkCall(OSError):
    """Raised instead of connecting anywhere but this machine."""


@pytest.fixture
def no_outside_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def host_of(address: Any) -> str:
        return str(address[0]) if isinstance(address, tuple) else str(address)

    def guard(host: str) -> None:
        if host not in LOCAL_HOSTS:
            attempts.append(host)
            raise OutsideNetworkCall(f"blocked network call to {host}")

    def connect(self: socket.socket, address: Any) -> None:
        if self.family in (socket.AF_INET, socket.AF_INET6):
            guard(host_of(address))
        return real_connect(self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        if self.family in (socket.AF_INET, socket.AF_INET6):
            guard(host_of(address))
        return real_connect_ex(self, address)

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        guard("" if host is None else str(host.decode() if isinstance(host, bytes) else host))
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return attempts


def _speech_like_wav(path: Path, seconds: float = 3.0, rate: int = 16_000) -> Path:
    n = int(seconds * rate)
    samples = array("h", (int(8000 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(n)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return path


# --------------------------------------------------------------------------- the guard itself


def test_guard_blocks_and_records_outside_calls(no_outside_network: list[str]) -> None:
    with pytest.raises(httpx.ConnectError):
        httpx.get("https://example.com/", timeout=2)
    assert no_outside_network == ["example.com"]


def test_guard_catches_the_cloud_code_path(
    no_outside_network: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Sanity check: the cloud STT call is exactly the kind of call the guard must stop.
    cloud = Settings(
        _env_file=None, inference_mode="cloud", inference_api_base="https://stt.example.com/v1",
        inference_api_key="test-key", stt_model="whisper-large-v3",
    )
    monkeypatch.setattr(tr, "get_settings", lambda: cloud)
    monkeypatch.setattr(tr, "_sleep", lambda _s: None)

    audio = _speech_like_wav(tmp_path / "audio.wav")

    with pytest.raises(RuntimeError):
        tr.transcribe([AudioChunk(path=audio, offset_ms=0)])
    assert no_outside_network and set(no_outside_network) == {"stt.example.com"}


def test_guard_allows_localhost(no_outside_network: list[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        with socket.create_connection(server.getsockname(), timeout=2):
            pass
    assert no_outside_network == []


# --------------------------------------------------------------------------- local mode (fakes)


class _FakeWhisper:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def transcribe(self, audio: str, **kwargs: Any) -> tuple[Any, Any]:
        seg = types.SimpleNamespace(start=0.0, end=2.0, text="Local only.")
        return iter([seg]), None


class _FakeAnnotation:
    def itertracks(self, yield_label: bool = False) -> Iterator[tuple[Any, str, str]]:
        yield types.SimpleNamespace(start=0.0, end=3.0), "t0", "SPEAKER_00"


class _FakePipeline:
    @classmethod
    def from_pretrained(cls, model: str, **kwargs: Any) -> "_FakePipeline":
        return cls()

    def __call__(self, audio: str, **kwargs: Any) -> Any:
        return _FakeAnnotation()


@pytest.fixture
def fake_local_models(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    fw = types.ModuleType("faster_whisper")
    fw.WhisperModel = _FakeWhisper  # type: ignore[attr-defined]
    pa_pkg = types.ModuleType("pyannote")
    pa = types.ModuleType("pyannote.audio")
    pa.Pipeline = _FakePipeline  # type: ignore[attr-defined]
    pa_pkg.audio = pa  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", fw)
    monkeypatch.setitem(sys.modules, "pyannote", pa_pkg)
    monkeypatch.setitem(sys.modules, "pyannote.audio", pa)
    tr._local_model.cache_clear()
    dz._load_pipeline.cache_clear()
    yield
    tr._local_model.cache_clear()
    dz._load_pipeline.cache_clear()


@pytest.mark.usefixtures("fake_local_models")
def test_local_pipeline_makes_no_outside_call(
    no_outside_network: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    local = Settings(_env_file=None, inference_mode="local", hf_token="hf_fake")
    monkeypatch.setattr(tr, "get_settings", lambda: local)
    monkeypatch.setattr(dz, "get_settings", lambda: local)
    audio = _speech_like_wav(tmp_path / "audio.wav")

    segments = tr.transcribe([AudioChunk(path=audio, offset_ms=0)])
    labelled = assign_speakers(segments, dz.diarize(audio, None))

    assert [s.speaker for s in labelled] == ["Speaker 1"]
    assert no_outside_network == []


# --------------------------------------------------------------------- local mode (real models)


REAL = os.environ.get("EPILOGOS_REAL_MODELS") == "1"
INSTALLED = all(importlib.util.find_spec(m) for m in ("faster_whisper", "pyannote.audio"))


# Runs in the child: install the guard before anything else is imported, report at exit.
_CHILD = r"""
import atexit, json, math, os, socket, sys, wave
from array import array
from pathlib import Path

attempts = []
LOCAL = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}
real_getaddrinfo, real_connect = socket.getaddrinfo, socket.socket.connect

def getaddrinfo(host, *args, **kwargs):
    name = host.decode() if isinstance(host, bytes) else str(host or "")
    if name not in LOCAL:
        attempts.append(name)
        raise OSError(f"blocked {name}")
    return real_getaddrinfo(host, *args, **kwargs)

def connect(self, address):
    name = str(address[0]) if isinstance(address, tuple) else str(address)
    if self.family in (socket.AF_INET, socket.AF_INET6) and name not in LOCAL:
        attempts.append(name)
        raise OSError(f"blocked {name}")
    return real_connect(self, address)

socket.getaddrinfo, socket.socket.connect = getaddrinfo, connect
report = {"attempts": attempts}
atexit.register(lambda: Path(sys.argv[2]).write_text(json.dumps(report), encoding="utf-8"))

from app.pipeline import diarize as dz
from app.pipeline import transcribe as tr
from app.pipeline.align import assign_speakers
from app.pipeline.types import AudioChunk

wav_path = Path(sys.argv[1])
with wave.open(str(wav_path), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    w.writeframes(array("h", (int(8000 * math.sin(2 * math.pi * 220 * i / 16000))
                              for i in range(48000))).tobytes())
segments = tr.transcribe([AudioChunk(path=wav_path, offset_ms=0)])
assign_speakers(segments, dz.diarize(wav_path, 1))

from pyannote.audio.telemetry.metrics import is_metrics_enabled
report["telemetry_enabled"] = is_metrics_enabled()
report["PYANNOTE_METRICS_ENABLED"] = os.environ.get("PYANNOTE_METRICS_ENABLED")
report["completed"] = True
"""


@pytest.mark.skipif(
    not (REAL and INSTALLED),
    reason="opt-in: EPILOGOS_REAL_MODELS=1 with the .[local] extra and models downloaded",
)
def test_real_local_models_make_no_outside_call(tmp_path: Path) -> None:
    env = {**os.environ, "INFERENCE_MODE": "local", "HF_HUB_OFFLINE": "1"}
    env.pop("PYANNOTE_METRICS_ENABLED", None)  # our code must switch telemetry off itself
    out = tmp_path / "report.json"
    repo_root = Path(__file__).resolve().parents[2]  # reads HF_TOKEN from the repo's .env

    child = subprocess.run(
        [sys.executable, "-c", _CHILD, str(tmp_path / "audio.wav"), str(out)],
        cwd=repo_root, env=env, capture_output=True, text=True, timeout=600, check=False,
    )

    assert child.returncode == 0, child.stderr[-2000:]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report.get("completed") is True
    assert report["attempts"] == []  # until the process exited
    assert report["telemetry_enabled"] is False
    assert report["PYANNOTE_METRICS_ENABLED"] == "false"
