"""Request dependencies (CONTRACTS §2.5).

``get_db`` is Yunus's (WBS-3.1). Abdul adds ``get_current_user``, ``require_role``,
``get_meeting_for_user`` and ``require_owner_or_admin`` here in WBS-1.2.
"""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_sessionmaker


async def get_db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session
