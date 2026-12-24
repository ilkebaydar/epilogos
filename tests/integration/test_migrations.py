"""WBS-1.1: `alembic upgrade head` on a clean PostgreSQL database.

Uses its own throw-away database so that downgrading never disturbs the shared ``epilogos_test``
schema the other integration tests run on. Sync tests on purpose: Alembic's async env calls
``asyncio.run`` itself.
"""

import asyncio
from collections.abc import Iterator

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.base import Base
from tests.conftest import ALEMBIC_INI

SCRATCH_DB = "epilogos_migration_check"


async def _admin_execute(sql: str) -> None:
    engine = create_async_engine(
        get_settings().database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    async with engine.connect() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


async def _fetch(url: str, sql: str) -> list:
    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql))).all()
    await engine.dispose()
    return [tuple(r) for r in rows]


async def _diff(url: str) -> list:
    import app.db.models  # noqa: F401

    engine = create_async_engine(url, poolclass=NullPool)
    async with engine.connect() as conn:
        diff = await conn.run_sync(
            lambda sync_conn: compare_metadata(MigrationContext.configure(sync_conn), Base.metadata)
        )
    await engine.dispose()
    return diff


@pytest.fixture
def scratch_url() -> Iterator[str]:
    asyncio.run(_admin_execute(f"DROP DATABASE IF EXISTS {SCRATCH_DB} WITH (FORCE)"))
    asyncio.run(_admin_execute(f"CREATE DATABASE {SCRATCH_DB}"))
    url = (
        make_url(get_settings().database_url)
        .set(database=SCRATCH_DB)
        .render_as_string(hide_password=False)
    )
    try:
        yield url
    finally:
        asyncio.run(_admin_execute(f"DROP DATABASE IF EXISTS {SCRATCH_DB} WITH (FORCE)"))


def _config(url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.attributes["database_url"] = url
    return cfg


def test_upgrade_head_creates_every_table_and_seeds_roles(scratch_url: str) -> None:
    command.upgrade(_config(scratch_url), "head")

    tables = {
        name
        for (name,) in asyncio.run(
            _fetch(scratch_url, "select tablename from pg_tables where schemaname = 'public'")
        )
    }
    assert {
        "roles", "users", "meetings", "meeting_shares", "media_files", "jobs", "checkpoints",
        "speakers", "transcript_segments", "action_items", "decisions", "jira_connection",
    } <= tables

    roles = asyncio.run(_fetch(scratch_url, "select id, name from roles order by id"))
    assert roles == [(1, "Admin"), (2, "Member"), (3, "Viewer")]


def test_migration_matches_the_models(scratch_url: str) -> None:
    command.upgrade(_config(scratch_url), "head")
    assert asyncio.run(_diff(scratch_url)) == []


def test_downgrade_to_base_and_upgrade_again(scratch_url: str) -> None:
    cfg = _config(scratch_url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")

    left = asyncio.run(
        _fetch(scratch_url, "select tablename from pg_tables where schemaname = 'public'")
    )
    assert left == [("alembic_version",)]

    command.upgrade(cfg, "head")  # idempotent round trip
