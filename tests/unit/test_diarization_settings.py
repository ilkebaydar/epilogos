"""WBS-12.4: the settings for speaker diarization on another computer (remote diarization)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings

URL = "https://gpu.example.test"
TOKEN = "unit-test-token-not-real"
ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("DIARIZATION_URL", "DIARIZATION_TOKEN", "DIARIZATION_DEVICE"):
        monkeypatch.delenv(key, raising=False)


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_remote_diarization_is_off_by_default() -> None:
    s = _settings(inference_mode="cloud")
    assert s.diarization_url == ""
    assert s.diarization_token.get_secret_value() == ""
    assert s.diarization_device == "cpu"
    assert s.remote_diarization is False


def test_the_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIARIZATION_URL", f" {URL}/ ")
    monkeypatch.setenv("DIARIZATION_TOKEN", TOKEN)
    monkeypatch.setenv("DIARIZATION_DEVICE", "cuda")
    s = _settings(inference_mode="cloud")
    assert s.diarization_url == URL  # no spaces, no slash at the end
    assert s.diarization_token.get_secret_value() == TOKEN
    assert s.diarization_device == "cuda"
    assert s.remote_diarization is True


@pytest.mark.parametrize("mode", ["local", "stub"])
def test_only_cloud_mode_uses_the_remote_service(mode: str) -> None:
    # The service itself runs in local mode: it must never call itself.
    s = _settings(inference_mode=mode, diarization_url=URL, diarization_token=TOKEN)
    assert s.remote_diarization is False


@pytest.mark.parametrize("token", ["", "   "])
def test_a_url_without_a_token_is_a_configuration_error(token: str) -> None:
    with pytest.raises(ValidationError, match="DIARIZATION_TOKEN"):
        _settings(diarization_url=URL, diarization_token=token)


def test_a_token_without_a_url_is_fine() -> None:
    # The computer that runs the service has only the token.
    assert _settings(inference_mode="local", diarization_token=TOKEN).remote_diarization is False


@pytest.mark.parametrize("token", ["two words", "line\nbreak", "şifre"])
def test_a_token_that_cannot_be_sent_in_a_header_is_refused(token: str) -> None:
    with pytest.raises(ValidationError, match="DIARIZATION_TOKEN") as exc_info:
        _settings(diarization_token=token)
    assert token not in str(exc_info.value)


@pytest.mark.parametrize(
    "url", ["http://localhost:8200", "http://127.0.0.1:8200", "http://[::1]:8200", URL]
)
def test_http_is_allowed_on_this_computer_only(url: str) -> None:
    assert _settings(diarization_url=url, diarization_token=TOKEN).diarization_url == url


@pytest.mark.parametrize(
    "url",
    [
        "http://gpu.example.test",
        "http://localhost.example.test",
        "http://127.0.0.1.example.test",
        "http://192.168.1.5:8200",
        "ftp://gpu.example.test",
        "gpu.example.test",
        "https://",
        "https://user:secret-in-url@gpu.example.test",
        "https://gpu.example.test/?key=secret-in-url",
        "https://gpu.example.test/#part",
        "https://gpu.example.test:notaport",
    ],
)
def test_other_addresses_are_refused_without_showing_them(url: str) -> None:
    with pytest.raises(ValidationError, match="DIARIZATION_URL") as exc_info:
        _settings(diarization_url=url, diarization_token=TOKEN)
    assert "secret-in-url" not in str(exc_info.value)


def test_unknown_device_is_refused() -> None:
    with pytest.raises(ValidationError):
        _settings(diarization_device="gpu")


def test_configuration_errors_and_repr_never_show_secrets() -> None:
    # Pydantic prints the input of a failed model by default: that would put keys in the log.
    with pytest.raises(ValidationError) as exc_info:
        _settings(
            diarization_url="http://gpu.example.test", diarization_token=TOKEN, secret_key="s3cr3t"
        )
    assert TOKEN not in str(exc_info.value)
    assert "s3cr3t" not in str(exc_info.value)
    assert TOKEN not in repr(_settings(diarization_url=URL, diarization_token=TOKEN))


def test_env_example_documents_the_settings_without_values() -> None:
    lines = ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
    assert "DIARIZATION_URL=" in lines
    assert "DIARIZATION_TOKEN=" in lines
    assert "DIARIZATION_DEVICE=cpu" in lines
