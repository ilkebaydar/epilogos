"""WBS-1.1: the first Admin is created at setup, not by registration (FR-01)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.db.create_admin import create_admin
from app.db.models import User


async def test_creates_an_admin_with_a_hashed_password(db: AsyncSession) -> None:
    outcome = await create_admin(db, "first-admin@example.com", "s3cret-pass")

    user = (
        await db.execute(select(User).where(User.email == "first-admin@example.com"))
    ).scalar_one()
    assert outcome == "created"
    assert user.role.name == "Admin"
    assert user.password_hash != "s3cret-pass"
    assert verify_password("s3cret-pass", user.password_hash)
