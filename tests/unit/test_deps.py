"""WBS-3.1: get_db yields one session per request and closes it."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.db.session import get_engine


async def test_get_db_yields_session_on_shared_engine() -> None:
    gen = get_db()
    db = await anext(gen)
    assert isinstance(db, AsyncSession)
    assert db.bind is get_engine()
    await gen.aclose()
