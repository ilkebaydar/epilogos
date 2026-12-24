"""Async engine and sessions.

- Web requests: ``get_db()`` in ``app/api/deps.py`` uses the shared engine below.
- Celery tasks: ``async with worker_session() as db:`` inside ``asyncio.run(...)`` gets a fresh
  engine with ``NullPool``, so no connection is shared between event loops (CONTRACTS §2.7).

The engine is created on first use, so importing this module never needs a database.
``dispose_engine()`` runs on app shutdown; tests that change ``DATABASE_URL`` call it too.
Sessions do not commit on their own: call ``await db.commit()`` in the handler or task.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine:
    return create_async_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def dispose_engine() -> None:
    """Close pooled connections and forget the cached engine (app shutdown, tests)."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
    get_sessionmaker.cache_clear()
    get_engine.cache_clear()


@asynccontextmanager
async def worker_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            yield session
    finally:
        await engine.dispose()
