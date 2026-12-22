"""Jira integration Pydantic schemas (CONTRACTS §2.8, WBS-10.1/10.2)."""

import ipaddress
from datetime import datetime
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_COLUMN_LENGTH = 32  # jira_connection.project_key and .issue_type are String(32)


def _strip_required(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty")
    return cleaned


def _normalize_site_url(value: str) -> str:
    cleaned = value.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("site_url must be a valid https:// URL")
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname == "localhost" or hostname.endswith((".local", ".internal")):
        raise ValueError("site_url must point to a public Jira Cloud host")
    try:
        ip = ipaddress.ip_address(hostname)
    except ValueError:
        ip = None
    if ip is not None and (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
    ):
        raise ValueError("site_url must not point to a private or link-local IP address")
    return cleaned


class ExportItemResult(BaseModel):
    """Per-item outcome returned by POST /api/meetings/{id}/export."""

    item_id: UUID
    status: Literal["created", "already_exported", "failed"]
    jira_issue_key: str | None = None
    error: str | None = None


class JiraExportResponse(BaseModel):
    """Response body for POST /api/meetings/{id}/export."""

    results: list[ExportItemResult]


class JiraConfig(BaseModel):
    """In-memory Jira configuration with decrypted API token (never serialized to clients)."""

    site_url: str
    account_email: str
    api_token: str = Field(repr=False)
    project_key: str
    issue_type: str = "Task"

    @field_validator("site_url")
    @classmethod
    def _validate_site_url(cls, value: str) -> str:
        return _normalize_site_url(value)

    @field_validator("account_email", "api_token", "project_key")
    @classmethod
    def _validate_non_empty(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "value")
        return _strip_required(value, str(field_name))

    @field_validator("issue_type")
    @classmethod
    def _normalize_issue_type(cls, value: str) -> str:
        return value.strip() or "Task"


class JiraConnectionIn(BaseModel):
    """Request body for PUT /api/jira/connection (api_token optional on update)."""

    site_url: str
    account_email: str
    api_token: str | None = Field(default=None, repr=False)
    project_key: str
    issue_type: str = "Task"

    @field_validator("site_url")
    @classmethod
    def _validate_site_url(cls, value: str) -> str:
        return _normalize_site_url(value)

    @field_validator("account_email", "project_key")
    @classmethod
    def _validate_non_empty(cls, value: str, info: object) -> str:
        field_name = getattr(info, "field_name", "value")
        return _strip_required(value, str(field_name))

    @field_validator("api_token")
    @classmethod
    def _normalize_optional_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("issue_type")
    @classmethod
    def _require_issue_type(cls, value: str) -> str:
        # Empty means the Admin has not picked one of the project's types yet (admin page).
        return _strip_required(value, "issue_type")

    @field_validator("project_key", "issue_type")
    @classmethod
    def _fit_column(cls, value: str, info: object) -> str:
        # Both columns are String(32): a longer value is a 422 here, not a database error.
        if len(value) > _COLUMN_LENGTH:
            field_name = getattr(info, "field_name", "value")
            raise ValueError(f"{field_name} must be at most {_COLUMN_LENGTH} characters")
        return value


class JiraConnectionOut(BaseModel):
    """Response body for GET/PUT /api/jira/connection — never returns the token."""

    model_config = ConfigDict(from_attributes=True)

    site_url: str
    account_email: str
    project_key: str
    issue_type: str
    has_token: bool
    last_test_result: str | None = None
    last_tested_at: datetime | None = None


class JiraTestResult(BaseModel):
    """Response body for POST /api/jira/connection/test."""

    ok: bool
    message: str
    # The project's issue types (sub-tasks left out) once the project was reached, so the admin
    # page can offer the real names: a Jira in another language stores e.g. "Görev", not "Task".
    issue_types: list[str] = Field(default_factory=list)


class JiraUser(BaseModel):
    """Assignable Jira project user returned by GET /api/jira/users?q=."""

    account_id: str
    display_name: str
    email: str | None = None
