"""Shared test fixtures (WBS-12.1, Enes).

Pytest loads this file before any test module imports the app, so every test:
- runs with ``INFERENCE_MODE=stub`` and ``APP_ENV=test``: no network,
- ignores a developer's local ``.env`` file,
- uses the ``epilogos_test`` database (created by docker compose and by the CI service container).

Fixtures:
- ``client``: ``httpx.AsyncClient`` on the app, no database.
- ``db``: ``AsyncSession`` on ``epilogos_test`` inside a transaction that is rolled back after the
  test. ``alembic upgrade head`` runs once per test session. Only ``tests/integration`` and
  ``tests/security`` use it (AGENTS.md §3: unit tests use no database).
- ``db_client``: like ``client``, but the app's ``get_db`` yields the same rolled-back session.
- ``run``: awaits a coroutine from sync code (pytest-bdd steps) on the test's event loop.
- ``test_secret``: sets a test ``SECRET_KEY`` so tokens can be signed.
- ``make_user`` / ``make_meeting``: create rows in ``db`` (``await make_user("Viewer")``).
- ``auth_headers``: ``auth_headers(user)`` gives a ``Authorization: Bearer`` header.

The last four wrap tests/auth_helpers.py (WBS-1.2), so existing imports keep working.
"""

import asyncio
import os
import warnings
from collections.abc import AsyncIterator, Callable
from functools import partial
from pathlib import Path

import httpx
import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings

TEST_DATABASE = "epilogos_test"
ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"

# Test settings: set before anything reads them. Environment variables win over .env, and the
# .env file is switched off entirely, so a developer's API keys never reach a test.
Settings.model_config["env_file"] = None
os.environ["INFERENCE_MODE"] = "stub"
os.environ["APP_ENV"] = "test"
get_settings.cache_clear()
os.environ["DATABASE_URL"] = (
    make_url(get_settings().database_url)
    .set(database=TEST_DATABASE)
    .render_as_string(hide_password=False)
)
get_settings.cache_clear()


def _app():  # imported lazily so the settings above are in place first
    from app.main import app

    return app


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    """Run ``alembic upgrade head`` on the test database once and return its URL."""
    if ALEMBIC_INI.exists():
        from alembic import command
        from alembic.config import Config

        command.upgrade(Config(str(ALEMBIC_INI)), "head")
    else:
        warnings.warn("alembic.ini not found (WBS-1.1): test database has no tables", stacklevel=1)
    return get_settings().database_url


@pytest.fixture
async def db(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(migrated_database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def db_client(db: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    from app.api.deps import get_db

    async def _get_db() -> AsyncIterator[AsyncSession]:
        yield db

    app = _app()
    app.dependency_overrides[get_db] = _get_db
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.fixture
async def run() -> Callable:
    """``run(coro)`` awaits ``coro`` on this test's loop, the one the async fixtures use."""
    return asyncio.get_running_loop().run_until_complete


@pytest.fixture
def test_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.auth_helpers import use_test_secret

    use_test_secret(monkeypatch)


@pytest.fixture
def make_user(db: AsyncSession) -> Callable:
    from tests.auth_helpers import make_user

    return partial(make_user, db)


@pytest.fixture
def make_meeting(db: AsyncSession) -> Callable:
    from tests.auth_helpers import make_meeting

    return partial(make_meeting, db)


@pytest.fixture
def auth_headers(test_secret: None) -> Callable:
    from tests.auth_helpers import bearer

    return bearer
