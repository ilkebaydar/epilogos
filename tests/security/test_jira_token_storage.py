"""WBS-1.3 / NFR-02, AC-22: the Jira API token is never stored or logged in plain text.

Goes through the real endpoint (`PUT /api/jira/connection`), the real `app/core/crypto.py` and
PostgreSQL, then scans the stored row and every log record for the token.
"""

import logging
from collections.abc import Iterator
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.config import get_settings

TOKEN = "ATATT3xFakeJiraTokenNFR02-9f8e7d6c5b4a"


@pytest.fixture(autouse=True)
def _key_and_admin(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.api import jira
    from app.main import app

    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    admin = SimpleNamespace(id=uuid4(), email="admin@example.com", role="Admin")
    app.dependency_overrides[jira.get_current_user] = lambda: admin
    yield
    app.dependency_overrides.pop(jira.get_current_user, None)
    get_settings.cache_clear()


async def _save(db_client: httpx.AsyncClient) -> httpx.Response:
    return await db_client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "api_token": TOKEN,
            "project_key": "EPI",
        },
    )


async def test_stored_row_contains_no_plain_token(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    assert (await _save(db_client)).status_code == 200

    # The whole row as PostgreSQL renders it (bytea as \x… hex), and the raw ciphertext bytes.
    row_text = await db.scalar(text("select j::text from jira_connection j"))
    stored = await db.scalar(text("select api_token_encrypted from jira_connection"))
    assert row_text is not None and stored is not None
    assert TOKEN not in row_text
    assert TOKEN.encode().hex() not in row_text
    assert TOKEN.encode() not in bytes(stored)
    assert crypto.decrypt(bytes(stored)) == TOKEN  # it is our ciphertext, not a dropped value


async def test_api_responses_never_return_the_token(db_client: httpx.AsyncClient) -> None:
    saved = await _save(db_client)
    read = await db_client.get("/api/jira/connection")
    for response in (saved, read):
        assert TOKEN not in response.text
        assert "api_token" not in response.json()
    assert read.json()["has_token"] is True


async def test_no_log_record_contains_the_token(
    db_client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        await _save(db_client)
        await db_client.get("/api/jira/connection")
    for record in caplog.records:
        assert TOKEN not in record.getMessage()
        assert TOKEN not in repr(record.args)
