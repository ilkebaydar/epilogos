"""WBS-3.1: DB session factories. No database is contacted: sessions are only created."""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.pool import NullPool

from app.db.session import dispose_engine, get_engine, get_sessionmaker, worker_session


def test_engine_is_shared_and_async() -> None:
    assert get_engine() is get_engine()
    assert get_engine().url.drivername == "postgresql+asyncpg"


def test_sessionmaker_does_not_expire_on_commit() -> None:
    maker = get_sessionmaker()
    assert maker is get_sessionmaker()
    assert maker.kw["expire_on_commit"] is False


async def test_dispose_engine_resets_the_cached_engine() -> None:
    # Called on app shutdown and by tests that change DATABASE_URL.
    old_engine, old_maker = get_engine(), get_sessionmaker()
    await dispose_engine()
    assert get_engine() is not old_engine
    assert get_sessionmaker() is not old_maker
    await dispose_engine()  # safe to call twice


async def test_worker_session_uses_a_fresh_nullpool_engine() -> None:
    async with worker_session() as db:
        assert isinstance(db, AsyncSession)
        assert db.bind is not get_engine()
        assert isinstance(db.bind.sync_engine.pool, NullPool)
