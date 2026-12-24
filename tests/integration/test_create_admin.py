"""WBS-1.1: the first Admin is created at setup, not by registration (FR-01)."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.db.create_admin import AccountExistsError, create_admin
from app.db.models import Role, User


async def test_creates_an_admin_with_a_hashed_password(db: AsyncSession) -> None:
    outcome = await create_admin(db, "first-admin@example.com", "s3cret-pass")

    user = (
        await db.execute(select(User).where(User.email == "first-admin@example.com"))
    ).scalar_one()
    assert outcome == "created"
    assert user.role.name == "Admin"
    assert user.password_hash != "s3cret-pass"
    assert verify_password("s3cret-pass", user.password_hash)


@pytest.mark.parametrize("role", ["Member", "Admin"])
async def test_an_existing_account_is_refused_and_left_unchanged(
    db: AsyncSession, role: str
) -> None:
    # The script never changes an existing account: promotions go through the Admin UI (FR-03).
    role_id = (await db.execute(select(Role.id).where(Role.name == role))).scalar_one()
    user = User(
        email="taken@example.com", password_hash=hash_password("original-pass"), role_id=role_id
    )
    db.add(user)
    await db.flush()

    with pytest.raises(AccountExistsError):
        await create_admin(db, "taken@example.com", "another-pass")

    await db.refresh(user)
    assert user.role_id == role_id
    assert verify_password("original-pass", user.password_hash)
