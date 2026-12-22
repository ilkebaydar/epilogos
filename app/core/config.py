"""Application settings. The only place that reads environment variables (AGENTS.md §3).

Usage: ``from app.core.config import get_settings`` then ``get_settings().inference_mode``.
Secrets are ``SecretStr``: call ``.get_secret_value()`` where the raw value is needed and never
log it. Tests that change the environment call ``get_settings.cache_clear()`` afterwards.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

InferenceMode = Literal["cloud", "local", "stub"]
THIS_COMPUTER = frozenset({"localhost", "127.0.0.1", "::1"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # the input holds every secret; an error ends up in the log
    )

    # Application & security
    app_env: Literal["development", "test", "production"] = "development"
    secret_key: SecretStr = SecretStr("")  # signs JWTs (Abdul, WBS-1.2)
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # Inference: stub = fake outputs, no network (CI); cloud = demo; local = CPU models
    inference_mode: InferenceMode = "stub"
    # OpenAI-compatible endpoint. No default: local mode must name its own server and never fall
    # back to the cloud (NFR-05); .env.example has the Groq address for cloud mode.
    inference_api_base: str = ""
    inference_api_key: SecretStr = SecretStr("")
    stt_model: str = "whisper-large-v3"  # Groq STT (cloud mode), agreed with the team
    llm_model: str = "openai/gpt-oss-120b"  # Groq extraction model (cloud mode), agreed with İlke
    local_whisper_model: str = "small"  # faster-whisper size in local mode
    local_whisper_device: Literal["cpu", "cuda"] = "cpu"  # where it runs in local mode
    hf_token: SecretStr = SecretStr("")  # pyannote models (local mode)

    # Speaker diarization on another computer (WBS-12.4): cloud mode sends the audio to
    # scripts/diarize_server.py at this address. Empty = cloud mode has no speakers (FR-18).
    diarization_url: str = ""
    diarization_token: SecretStr = SecretStr("")  # the same on both computers
    # Cloud mode: the same service also transcribes; the cloud provider is the fallback.
    remote_transcription: bool = False
    diarization_device: Literal["cpu", "cuda"] = "cpu"  # where pyannote runs in local mode

    # Database & Redis (defaults match docker-compose for local development).
    # Plain strings for the drivers, but hidden from repr: they may contain passwords.
    database_url: str = Field(
        "postgresql+asyncpg://user:password@localhost:5432/epilogos_db", repr=False
    )
    redis_url: str = Field("redis://localhost:6379/0", repr=False)

    # Media and upload limits (FR-08)
    media_dir: Path = Path("media")
    max_upload_mb: int = 1024
    max_duration_min: int = 90

    # Jira token encryption (Fernet key, Abdul WBS-1.3)
    jira_encryption_key: SecretStr = SecretStr("")

    @property
    def remote_diarization(self) -> bool:
        """Cloud mode with speakers from the service at ``diarization_url``."""
        return self.inference_mode == "cloud" and bool(self.diarization_url)

    @property
    def uses_remote_transcription(self) -> bool:
        """Cloud mode with the transcript from the service at ``diarization_url``."""
        return self.remote_diarization and self.remote_transcription

    @field_validator("diarization_url")
    @classmethod
    def _clean_diarization_url(cls, url: str) -> str:
        return url.strip().rstrip("/")

    @model_validator(mode="after")
    def _diarization_is_private(self) -> "Settings":
        """The recording and the token go to this address, so both must be safe to send."""
        token = self.diarization_token.get_secret_value().strip()
        if not all("!" <= char <= "~" for char in token):  # it is sent in an HTTP header
            raise ValueError("DIARIZATION_TOKEN must be ASCII letters, digits or signs, no spaces")
        if not self.diarization_url:
            if self.remote_transcription:
                raise ValueError("REMOTE_TRANSCRIPTION needs DIARIZATION_URL")
            return self
        if not token:
            raise ValueError("DIARIZATION_URL needs DIARIZATION_TOKEN")
        if not _is_private_address(self.diarization_url):
            raise ValueError(
                "DIARIZATION_URL must be https://host[:port][/path] "
                "(http only for localhost), without a password, query or fragment"
            )
        return self

    @model_validator(mode="after")
    def _production_needs_secrets(self) -> "Settings":
        if self.app_env == "production":
            missing = [
                name
                for name in ("secret_key", "jira_encryption_key")
                if not getattr(self, name).get_secret_value()
            ]
            if missing:
                raise ValueError(f"missing in production: {', '.join(missing).upper()}")
        return self


def _is_private_address(url: str) -> bool:
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises ValueError if it is not a number
    except ValueError:
        return False
    if not parts.hostname or "@" in parts.netloc or "?" in url or "#" in url:
        return False
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in THIS_COMPUTER)


@lru_cache
def get_settings() -> Settings:
    return Settings()
