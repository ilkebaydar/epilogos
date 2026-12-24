"""WBS-3.1: settings load from the environment, with safe defaults and no .env file."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings

ALL_KEYS = [
    "APP_ENV", "SECRET_KEY", "INFERENCE_MODE", "DATABASE_URL", "REDIS_URL",
    "INFERENCE_API_BASE", "INFERENCE_API_KEY", "STT_MODEL", "LLM_MODEL", "JIRA_ENCRYPTION_KEY",
    "MEDIA_DIR", "HF_TOKEN", "LOCAL_WHISPER_MODEL", "ACCESS_TOKEN_MINUTES", "REFRESH_TOKEN_DAYS",
    "MAX_UPLOAD_MB", "MAX_DURATION_MIN",
]


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in ALL_KEYS:
        monkeypatch.delenv(key, raising=False)
    return monkeypatch


def test_defaults_without_env_file(clean_env: pytest.MonkeyPatch) -> None:
    s = Settings(_env_file=None)
    assert s.app_env == "development"
    assert s.inference_mode == "stub"
    assert s.media_dir == Path("media")
    assert s.local_whisper_model == "small"
    assert s.access_token_minutes == 30
    assert s.refresh_token_days == 7
    assert s.max_upload_mb == 1024
    assert s.max_duration_min == 90
    assert s.database_url.startswith("postgresql+asyncpg://")
    assert s.redis_url.startswith("redis://")



ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


def test_the_agreed_groq_models_are_the_defaults(clean_env: pytest.MonkeyPatch) -> None:
    s = Settings(_env_file=None)
    assert s.stt_model == "whisper-large-v3"
    assert s.llm_model == "openai/gpt-oss-120b"


def test_the_api_base_has_no_default_so_local_mode_never_falls_back_to_the_cloud(
    clean_env: pytest.MonkeyPatch,
) -> None:
    # Local mode requires its own server address (NFR-05); a cloud default here would send
    # local-mode requests to Groq. The Groq address is in .env.example instead.
    assert Settings(_env_file=None).inference_api_base == ""


def test_env_example_has_the_groq_defaults_and_no_key() -> None:
    values = dict(
        line.split("=", 1)
        for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#") and "=" in line
    )
    assert values["INFERENCE_API_BASE"] == "https://api.groq.com/openai/v1"
    assert values["STT_MODEL"] == "whisper-large-v3"
    assert values["LLM_MODEL"] == "openai/gpt-oss-120b"
    assert values["INFERENCE_API_KEY"] == ""

def test_every_team_key_is_a_setting(clean_env: pytest.MonkeyPatch) -> None:
    fields = set(Settings.model_fields)
    assert {k.lower() for k in ALL_KEYS} <= fields


def test_env_overrides_defaults(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("INFERENCE_MODE", "cloud")
    clean_env.setenv("MAX_UPLOAD_MB", "10")
    clean_env.setenv("MEDIA_DIR", "/data/media")
    s = Settings(_env_file=None)
    assert s.inference_mode == "cloud"
    assert s.max_upload_mb == 10
    assert s.media_dir == Path("/data/media")


def test_unknown_inference_mode_is_rejected(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("INFERENCE_MODE", "gpu")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secrets_are_not_shown_in_repr(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("SECRET_KEY", "super-secret-value")
    clean_env.setenv("INFERENCE_API_KEY", "gsk_live_value")
    s = Settings(_env_file=None)
    assert isinstance(s.secret_key, SecretStr)
    assert s.secret_key.get_secret_value() == "super-secret-value"
    assert "super-secret-value" not in repr(s)
    assert "gsk_live_value" not in repr(s)


def test_connection_urls_are_not_shown_in_repr(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("DATABASE_URL", "postgresql+asyncpg://u:db-pass-123@db:5432/x")
    clean_env.setenv("REDIS_URL", "redis://:redis-pass-456@redis:6379/0")
    s = Settings(_env_file=None)
    assert "db-pass-123" in s.database_url
    assert "db-pass-123" not in repr(s)
    assert "redis-pass-456" not in repr(s)


def test_production_requires_secret_keys(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "production")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    clean_env.setenv("SECRET_KEY", "x" * 32)
    clean_env.setenv("JIRA_ENCRYPTION_KEY", "k" * 44)
    assert Settings(_env_file=None).app_env == "production"


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()
