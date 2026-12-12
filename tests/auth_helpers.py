"""Users, meetings and tokens for WBS-1.2 tests (Abdul).

Not fixtures on purpose: tests/conftest.py belongs to Enes. When it gains user/auth fixtures,
these helpers can move there (AGENTS.md brief, WBS-1.2).
"""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.db.models import Meeting, MeetingShare, Role, User

TEST_SECRET_KEY = "wbs-1.2-test-secret-key-0123456789abcdefgh"
PASSWORD = "s3cret-pass"


def use_test_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRET_KEY", TEST_SECRET_KEY)
    get_settings.cache_clear()


async def make_user(
    db: AsyncSession, role: str = "Member", *, email: str | None = None, password: str = PASSWORD
) -> User:
    role_id = (await db.execute(select(Role.id).where(Role.name == role))).scalar_one()
    user = User(
        email=email or f"{role.lower()}-{uuid4().hex[:8]}@example.com",
        password_hash=hash_password(password),
        role_id=role_id,
    )
    db.add(user)
    await db.flush()
    await db.refresh(user, ["role"])
    return user


async def make_meeting(db: AsyncSession, owner: User, *, shared_with: list[User] = ()) -> Meeting:
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode="stub")
    db.add(meeting)
    await db.flush()
    db.add_all(MeetingShare(meeting_id=meeting.id, user_id=u.id) for u in shared_with)
    await db.flush()
    return meeting


def bearer(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}
