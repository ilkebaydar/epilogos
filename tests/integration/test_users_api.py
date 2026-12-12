"""WBS-1.2: Admin user list and role changes (FR-03, FR-06). AC-03, AC-45."""

from collections.abc import Iterator

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Role, User
from tests.auth_helpers import bearer, make_user, use_test_secret


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


async def _role_of(db: AsyncSession, user: User) -> str:
    """The role stored in the database (a plain query, no cached ORM objects)."""
    return (
        await db.execute(
            select(Role.name).join(User, User.role_id == Role.id).where(User.id == user.id)
        )
    ).scalar_one()


async def test_only_an_admin_lists_users(db_client: httpx.AsyncClient, db: AsyncSession) -> None:
    admin = await make_user(db, "Admin")
    member = await make_user(db, "Member")
    viewer = await make_user(db, "Viewer")

    assert (await db_client.get("/api/users")).status_code == 401
    for user in (member, viewer):
        assert (await db_client.get("/api/users", headers=bearer(user))).status_code == 403

    res = await db_client.get("/api/users", headers=bearer(admin))
    assert res.status_code == 200
    listed = {u["email"]: u for u in res.json()}
    assert {admin.email, member.email, viewer.email} <= set(listed)
    assert set(listed[member.email]) == {"id", "email", "role", "created_at"}
    assert listed[viewer.email]["role"] == "Viewer"


async def test_a_member_cannot_change_a_role_ac45(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    member = await make_user(db, "Member")
    other = await make_user(db, "Member")
    res = await db_client.patch(
        f"/api/users/{other.id}/role", json={"role": "Admin"}, headers=bearer(member)
    )
    assert res.status_code == 403
    assert await _role_of(db, other) == "Member"


async def test_an_admin_changes_a_member_to_viewer_ac45(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    admin = await make_user(db, "Admin")
    member = await make_user(db, "Member")
    res = await db_client.patch(
        f"/api/users/{member.id}/role", json={"role": "Viewer"}, headers=bearer(admin)
    )
    assert res.status_code == 200
    assert res.json()["role"] == "Viewer"
    assert await _role_of(db, member) == "Viewer"


async def test_unknown_role_or_user_is_refused(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    admin = await make_user(db, "Admin")
    member = await make_user(db, "Member")
    bad_role = await db_client.patch(
        f"/api/users/{member.id}/role", json={"role": "Owner"}, headers=bearer(admin)
    )
    missing = await db_client.patch(
        "/api/users/00000000-0000-0000-0000-000000000000/role",
        json={"role": "Viewer"},
        headers=bearer(admin),
    )
    assert bad_role.status_code == 422
    assert missing.status_code == 404


async def test_the_last_admin_cannot_be_demoted(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    # Remove every other Admin first, so `admin` is the only one in this transaction.
    for other in (await db.execute(select(User))).scalars():
        if other.role.name == "Admin":
            await db.delete(other)
    await db.flush()
    admin = await make_user(db, "Admin")

    res = await db_client.patch(
        f"/api/users/{admin.id}/role", json={"role": "Member"}, headers=bearer(admin)
    )
    assert res.status_code == 409
    assert await _role_of(db, admin) == "Admin"

    second = await make_user(db, "Admin")
    res = await db_client.patch(
        f"/api/users/{admin.id}/role", json={"role": "Member"}, headers=bearer(second)
    )
    assert res.status_code == 200


async def test_admin_rows_are_locked_while_checking_the_last_admin(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    # Two Admins demoting each other at once must not both pass the count (review of #25).
    from sqlalchemy import event

    statements: list[str] = []
    sync_engine = (await db.connection()).sync_connection.engine

    def _record(conn, cursor, statement, *args):  # type: ignore[no-untyped-def]
        statements.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _record)
    try:
        admin, other = await make_user(db, "Admin"), await make_user(db, "Admin")
        res = await db_client.patch(
            f"/api/users/{other.id}/role", json={"role": "Member"}, headers=bearer(admin)
        )
    finally:
        event.remove(sync_engine, "before_cursor_execute", _record)
    assert res.status_code == 200
    assert any("FOR UPDATE" in s and "roles" in s for s in statements)
