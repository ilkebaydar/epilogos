"""WBS-6.1: speaker diarization — stub turns and pyannote in local mode (FR-17, AC-12).

pyannote is not imported for real: local mode is tested against a fake ``pyannote.audio`` module
that mimics both the 3.x and the 4.x API. No network, no model download.
"""

import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

import pytest

from app.core.config import Settings
from app.pipeline import diarize as dz
from app.pipeline.diarize import diarize
from app.pipeline.types import SpeakerTurn

HF_TOKEN = "hf_test_token_not_real"


def _use_settings(monkeypatch: pytest.MonkeyPatch, **overrides: Any) -> Settings:
    settings = Settings(_env_file=None, **overrides)
    monkeypatch.setattr(dz, "get_settings", lambda: settings)
    return settings


def _assert_valid_turns(turns: list[SpeakerTurn]) -> None:
    assert turns
    assert [t.start_ms for t in turns] == sorted(t.start_ms for t in turns)
    for t in turns:
        assert 0 <= t.start_ms < t.end_ms
        assert t.label.startswith("Speaker ")


# --------------------------------------------------------------------------- stub


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_settings(monkeypatch, inference_mode="stub")


@pytest.mark.usefixtures("stub")
def test_stub_returns_fixed_turns_without_reading_the_file() -> None:
    turns = diarize(Path("does/not/exist.wav"), None)
    _assert_valid_turns(turns)
    assert {t.label for t in turns} == {"Speaker 1", "Speaker 2"}
    assert turns == diarize(Path("other.wav"), None)  # deterministic


@pytest.mark.usefixtures("stub")
@pytest.mark.parametrize("n", [1, 2, 3])
def test_stub_respects_the_speaker_count_hint(n: int) -> None:
    turns = diarize(Path("a.wav"), n)
    _assert_valid_turns(turns)
    assert {t.label for t in turns} == {f"Speaker {i}" for i in range(1, n + 1)}


@pytest.mark.usefixtures("stub")
@pytest.mark.parametrize("n", [0, -1])
def test_invalid_speaker_count(n: int) -> None:
    with pytest.raises(ValueError, match="num_speakers"):
        diarize(Path("a.wav"), n)


# --------------------------------------------------------------------------- cloud


def test_cloud_mode_has_no_diarization(monkeypatch: pytest.MonkeyPatch) -> None:
    # FR-18: no speaker labels in cloud mode; the job chain skips this stage.
    _use_settings(monkeypatch, inference_mode="cloud")
    with pytest.raises(RuntimeError, match="local"):
        diarize(Path("a.wav"), None)


# --------------------------------------------------------------------------- local (fake pyannote)


class _Seg:
    def __init__(self, start: float, end: float) -> None:
        self.start, self.end = start, end


class _Annotation:
    """The part of pyannote.core.Annotation that diarize uses."""

    def __init__(self, tracks: list[tuple[float, float, str]]) -> None:
        self.tracks = tracks

    def itertracks(self, yield_label: bool = False) -> Iterator[tuple[_Seg, str, str]]:
        assert yield_label
        for i, (start, end, label) in enumerate(self.tracks):
            yield _Seg(start, end), f"t{i}", label


RAW_TRACKS = [
    (4.0, 9.5, "SPEAKER_00"),  # not in time order on purpose
    (0.0, 4.0, "SPEAKER_01"),
    (9.5, 9.5, "SPEAKER_01"),  # empty turn: dropped
    (9.5, 15.25, "SPEAKER_01"),
]
EXPECTED = [
    SpeakerTurn(start_ms=0, end_ms=4000, label="Speaker 1"),  # SPEAKER_01 talks first
    SpeakerTurn(start_ms=4000, end_ms=9500, label="Speaker 2"),
    SpeakerTurn(start_ms=9500, end_ms=15_250, label="Speaker 1"),
]


class _FakePipeline:
    """pyannote 4.x: ``from_pretrained(..., token=)`` and an output object."""

    loads: ClassVar[list[tuple[str, dict[str, Any]]]] = []
    calls: ClassVar[list[tuple[Any, dict[str, Any]]]] = []
    return_none: ClassVar[bool] = False
    raise_on_load: ClassVar[BaseException | None] = None

    @classmethod
    def from_pretrained(
        cls, checkpoint: str, revision: str | None = None, token: str | None = None
    ) -> "_FakePipeline | None":
        return cls._load(checkpoint, {"token": token})

    @classmethod
    def _load(cls, model: str, kwargs: dict[str, Any]) -> "_FakePipeline | None":
        cls.loads.append((model, kwargs))
        if cls.raise_on_load is not None:
            raise cls.raise_on_load
        return None if cls.return_none else cls()

    def __call__(self, audio: Any, **kwargs: Any) -> Any:
        _FakePipeline.calls.append((audio, kwargs))
        # 4.x: an output object; the exclusive (no overlap) annotation suits transcript alignment.
        return types.SimpleNamespace(
            speaker_diarization=_Annotation([(0.0, 99.0, "WRONG")]),
            exclusive_speaker_diarization=_Annotation(RAW_TRACKS),
        )


class _FakePipelineV3(_FakePipeline):
    """pyannote 3.x: ``from_pretrained(..., use_auth_token=)`` and a bare Annotation."""

    @classmethod
    def from_pretrained(  # type: ignore[override]
        cls, checkpoint_path: str, hparams_file: str | None = None,
        use_auth_token: str | None = None,
    ) -> "_FakePipeline | None":
        return cls._load(checkpoint_path, {"use_auth_token": use_auth_token})

    def __call__(self, audio: Any, **kwargs: Any) -> Any:
        _FakePipeline.calls.append((audio, kwargs))
        return _Annotation(RAW_TRACKS)


@pytest.fixture
def fake_pyannote(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[_FakePipeline]]:
    package = types.ModuleType("pyannote")
    audio = types.ModuleType("pyannote.audio")
    audio.Pipeline = _FakePipeline  # type: ignore[attr-defined]
    package.audio = audio  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyannote", package)
    monkeypatch.setitem(sys.modules, "pyannote.audio", audio)
    _FakePipeline.loads, _FakePipeline.calls = [], []
    _FakePipeline.return_none, _FakePipeline.raise_on_load = False, None
    dz._load_pipeline.cache_clear()
    yield _FakePipeline
    dz._load_pipeline.cache_clear()


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch) -> Settings:
    return _use_settings(monkeypatch, inference_mode="local", hf_token=HF_TOKEN)


@pytest.fixture
def wav(tmp_path: Path) -> Path:
    path = tmp_path / "audio.wav"
    path.write_bytes(b"RIFF-fake")
    return path


@pytest.mark.usefixtures("local")
def test_local_runs_pyannote_and_normalises_turns(
    fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    turns = diarize(wav, 2)

    assert turns == EXPECTED
    assert fake_pyannote.loads == [(dz.DIARIZATION_MODEL, {"token": HF_TOKEN})]
    assert fake_pyannote.calls == [(str(wav), {"num_speakers": 2})]


@pytest.mark.usefixtures("local")
def test_local_without_hint_lets_pyannote_choose(
    fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    diarize(wav, None)
    assert fake_pyannote.calls == [(str(wav), {})]


@pytest.mark.usefixtures("local")
def test_local_pipeline_is_loaded_once(fake_pyannote: type[_FakePipeline], wav: Path) -> None:
    diarize(wav, None)
    diarize(wav, 3)
    assert len(fake_pyannote.loads) == 1
    assert len(fake_pyannote.calls) == 2


@pytest.mark.usefixtures("local")
def test_local_supports_pyannote_3_api(
    fake_pyannote: type[_FakePipeline], wav: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.modules["pyannote.audio"], "Pipeline", _FakePipelineV3)
    assert diarize(wav, 2) == EXPECTED
    assert fake_pyannote.loads == [(dz.DIARIZATION_MODEL, {"use_auth_token": HF_TOKEN})]


def _install_fake_telemetry(
    monkeypatch: pytest.MonkeyPatch, setter: Any, is_enabled: Any
) -> None:
    telemetry = types.ModuleType("pyannote.audio.telemetry")
    telemetry.set_telemetry_metrics = setter  # type: ignore[attr-defined]
    metrics = types.ModuleType("pyannote.audio.telemetry.metrics")
    metrics.is_metrics_enabled = is_enabled  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyannote.audio.telemetry", telemetry)
    monkeypatch.setitem(sys.modules, "pyannote.audio.telemetry.metrics", metrics)


@pytest.mark.usefixtures("local", "fake_pyannote")
def test_local_refuses_to_run_if_telemetry_stays_on(
    wav: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_fake_telemetry(monkeypatch, lambda enabled, **_: None, lambda: True)
    with pytest.raises(RuntimeError, match="telemetry"):
        diarize(wav, None)


@pytest.mark.usefixtures("local")
def test_local_type_error_inside_pyannote_is_not_swallowed(
    fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    # Only a signature mismatch may pick the 3.x argument; a real TypeError must surface.
    fake_pyannote.raise_on_load = TypeError("bug inside pyannote")
    with pytest.raises(TypeError, match="bug inside pyannote"):
        diarize(wav, None)
    assert len(fake_pyannote.loads) == 1  # not retried with use_auth_token


@pytest.mark.usefixtures("local")
def test_local_model_not_downloaded_gives_a_clear_error(
    fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    missing = FileNotFoundError("cannot find the requested files in the local cache")
    fake_pyannote.raise_on_load = missing
    with pytest.raises(RuntimeError, match="download") as exc_info:
        diarize(wav, None)
    assert exc_info.value.__cause__ is missing


@pytest.mark.usefixtures("local")
def test_local_turns_off_pyannote_telemetry_before_loading(
    fake_pyannote: type[_FakePipeline], wav: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # NFR-05: pyannote 4.x sends usage telemetry to otel.pyannote.ai unless it is switched off.
    events: list[str] = []
    state = {"enabled": True}

    def set_telemetry_metrics(enabled: bool, **_: Any) -> None:
        events.append(f"telemetry={enabled}")
        state["enabled"] = enabled

    _install_fake_telemetry(monkeypatch, set_telemetry_metrics, lambda: state["enabled"])
    real_load = fake_pyannote.from_pretrained.__func__
    monkeypatch.setattr(
        fake_pyannote, "from_pretrained",
        classmethod(lambda cls, *a, **k: (events.append("load"), real_load(cls, *a, **k))[1]),
    )

    diarize(wav, None)

    assert events == ["telemetry=False", "load"]


@pytest.mark.usefixtures("local")
def test_local_gated_model_gives_a_clear_error(
    fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    # pyannote 3.x returns None when the token cannot open the gated model.
    fake_pyannote.return_none = True
    with pytest.raises(RuntimeError, match="licen") as exc_info:
        diarize(wav, None)
    assert HF_TOKEN not in str(exc_info.value)


def test_local_needs_hf_token(
    monkeypatch: pytest.MonkeyPatch, fake_pyannote: type[_FakePipeline], wav: Path
) -> None:
    _use_settings(monkeypatch, inference_mode="local", hf_token="")
    with pytest.raises(RuntimeError, match="HF_TOKEN"):
        diarize(wav, None)
    assert fake_pyannote.loads == []


@pytest.mark.usefixtures("local")
def test_local_without_pyannote_installed(monkeypatch: pytest.MonkeyPatch, wav: Path) -> None:
    monkeypatch.setitem(sys.modules, "pyannote.audio", None)  # makes the import fail
    dz._load_pipeline.cache_clear()
    with pytest.raises(RuntimeError, match=r"\[local\]"):
        diarize(wav, None)


@pytest.mark.usefixtures("local", "fake_pyannote")
def test_local_missing_audio_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        diarize(tmp_path / "missing.wav", None)


# --------------------------------------------------------------------------- local, on the GPU


class _DevicePipeline(_FakePipeline):
    moved_to: ClassVar[list[str]] = []

    def to(self, device: str) -> "_DevicePipeline":
        _DevicePipeline.moved_to.append(device)
        return self


@pytest.fixture
def fake_torch(
    monkeypatch: pytest.MonkeyPatch, fake_pyannote: type[_FakePipeline]
) -> types.SimpleNamespace:
    """A ``torch`` whose CUDA can be switched on; devices are plain strings."""
    torch = types.ModuleType("torch")
    state = types.SimpleNamespace(cuda=True, moved_to=[])
    torch.cuda = types.SimpleNamespace(is_available=lambda: state.cuda)  # type: ignore[attr-defined]
    torch.device = str  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(sys.modules["pyannote.audio"], "Pipeline", _DevicePipeline)
    _DevicePipeline.moved_to = state.moved_to
    return state


def test_the_model_is_loaded_once_on_the_gpu(
    monkeypatch: pytest.MonkeyPatch, fake_torch: types.SimpleNamespace, wav: Path
) -> None:
    _use_settings(
        monkeypatch, inference_mode="local", hf_token=HF_TOKEN, diarization_device="cuda"
    )
    dz.load_local_model()
    assert fake_torch.moved_to == ["cuda"]
    assert diarize(wav, 2) == EXPECTED
    assert len(_FakePipeline.loads) == 1
    assert fake_torch.moved_to == ["cuda"]


def test_cuda_that_is_missing_stops_with_a_clear_error(
    monkeypatch: pytest.MonkeyPatch, fake_torch: types.SimpleNamespace
) -> None:
    _use_settings(
        monkeypatch, inference_mode="local", hf_token=HF_TOKEN, diarization_device="cuda"
    )
    fake_torch.cuda = False
    with pytest.raises(RuntimeError, match="DIARIZATION_DEVICE=cuda"):
        dz.load_local_model()
    assert _FakePipeline.loads == []  # said before the slow load


@pytest.mark.usefixtures("local")
def test_the_default_device_leaves_the_model_where_it_is(
    fake_torch: types.SimpleNamespace, wav: Path
) -> None:
    diarize(wav, None)
    assert fake_torch.moved_to == []
