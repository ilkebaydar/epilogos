"""Application settings. The only place that reads environment variables (AGENTS.md §3).

Usage: ``from app.core.config import get_settings`` then ``get_settings().inference_mode``.
Secrets are ``SecretStr``: call ``.get_secret_value()`` where the raw value is needed and never
log it. Tests that change the environment call ``get_settings.cache_clear()`` afterwards.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

InferenceMode = Literal["cloud", "local", "stub"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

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
    hf_token: SecretStr = SecretStr("")  # pyannote models (local mode)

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
