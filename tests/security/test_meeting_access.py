"""WBS-1.2, NFR-18: meeting access across users, and sharing (FR-41, FR-44).

AC-30 (another user's meeting is 404), AC-31 (sharing grants read), AC-32 (unsharing removes it),
AC-33 (Admin reaches every meeting), AC-03 (Viewer cannot write).
"""

from collections.abc import Iterator
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_meeting_for_user, require_owner_or_admin
from app.core.config import get_settings
from tests.auth_helpers import bearer, make_meeting, make_user, use_test_secret


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


async def _status(coro: object) -> int:
    try:
        await coro  # type: ignore[misc]
    except HTTPException as exc:
        return exc.status_code
    return 200


# --- get_meeting_for_user (the check every meeting endpoint must use) -------------------------


async def test_owner_shared_user_and_admin_can_read(db: AsyncSession) -> None:
    owner, viewer, admin = (
        await make_user(db, "Member"),
        await make_user(db, "Viewer"),
        await make_user(db, "Admin"),
    )
    meeting = await make_meeting(db, owner, shared_with=[viewer])
    for user in (owner, viewer, admin):
        found = await get_meeting_for_user(db, meeting.id, user)
        assert found.id == meeting.id


async def test_someone_elses_meeting_looks_like_it_does_not_exist_ac30(db: AsyncSession) -> None:
    owner, stranger = await make_user(db), await make_user(db)
    meeting = await make_meeting(db, owner)
    hidden = await _status(get_meeting_for_user(db, meeting.id, stranger))
    missing = await _status(get_meeting_for_user(db, uuid4(), stranger))
    assert hidden == missing == 404  # no way to tell "exists" from "not yours"


async def test_write_access(db: AsyncSession) -> None:
    owner = await make_user(db, "Member")
    viewer, member, stranger_viewer = (
        await make_user(db, "Viewer"),
        await make_user(db, "Member"),
        await make_user(db, "Viewer"),
    )
    meeting = await make_meeting(db, owner, shared_with=[viewer, member])

    assert await _status(get_meeting_for_user(db, meeting.id, owner, write=True)) == 200
    assert await _status(get_meeting_for_user(db, meeting.id, member, write=True)) == 200
    assert await _status(get_meeting_for_user(db, meeting.id, viewer, write=True)) == 403  # AC-03
    # Access is checked first: a Viewer without access still sees 404, not 403.
    assert await _status(get_meeting_for_user(db, meeting.id, stranger_viewer, write=True)) == 404


async def test_require_owner_or_admin(db: AsyncSession) -> None:
    owner, shared, admin = (
        await make_user(db, "Member"),
        await make_user(db, "Member"),
        await make_user(db, "Admin"),
    )
    meeting = await make_meeting(db, owner, shared_with=[shared])
    require_owner_or_admin(meeting, owner)
    require_owner_or_admin(meeting, admin)
    with pytest.raises(HTTPException) as exc:
        require_owner_or_admin(meeting, shared)
    assert exc.value.status_code == 403


# --- shares API (FR-41) -----------------------------------------------------------------------


async def test_owner_shares_and_unshares_ac31_ac32(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    owner, viewer = await make_user(db, "Member"), await make_user(db, "Viewer")
    meeting = await make_meeting(db, owner)
    base = f"/api/meetings/{meeting.id}/shares"

    created = await db_client.post(
        base, json={"email": viewer.email.upper()}, headers=bearer(owner)
    )
    assert created.status_code == 201
    assert created.json() == {"user_id": str(viewer.id), "email": viewer.email, "role": "Viewer"}
    assert await _status(get_meeting_for_user(db, meeting.id, viewer)) == 200

    listed = await db_client.get(base, headers=bearer(owner))
    assert listed.status_code == 200
    assert [s["email"] for s in listed.json()] == [viewer.email]

    removed = await db_client.delete(f"{base}/{viewer.id}", headers=bearer(owner))
    assert removed.status_code == 204
    assert await _status(get_meeting_for_user(db, meeting.id, viewer)) == 404
    assert (await db_client.delete(f"{base}/{viewer.id}", headers=bearer(owner))).status_code == 404


async def test_share_input_errors(db_client: httpx.AsyncClient, db: AsyncSession) -> None:
    owner, member = await make_user(db), await make_user(db)
    meeting = await make_meeting(db, owner)
    base = f"/api/meetings/{meeting.id}/shares"
    headers = bearer(owner)

    unknown = await db_client.post(base, json={"email": "ghost@example.com"}, headers=headers)
    to_owner = await db_client.post(base, json={"email": owner.email}, headers=headers)
    first = await db_client.post(base, json={"email": member.email}, headers=headers)
    again = await db_client.post(base, json={"email": member.email}, headers=headers)
    assert unknown.status_code == 404  # share_dialog.js shows "No registered user …"
    assert to_owner.status_code == 400
    assert first.status_code == 201
    assert again.status_code == 409


async def test_only_owner_or_admin_manage_shares(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    owner, shared, stranger, admin, extra = (
        await make_user(db, "Member"),
        await make_user(db, "Member"),
        await make_user(db, "Member"),
        await make_user(db, "Admin"),
        await make_user(db, "Viewer"),
    )
    meeting = await make_meeting(db, owner, shared_with=[shared])
    base = f"/api/meetings/{meeting.id}/shares"

    # A user who cannot see the meeting gets 404 everywhere (no enumeration).
    assert (await db_client.get(base, headers=bearer(stranger))).status_code == 404
    post = await db_client.post(base, json={"email": extra.email}, headers=bearer(stranger))
    assert post.status_code == 404
    # A user it is shared with can read the meeting but not manage who else sees it.
    assert (await db_client.get(base, headers=bearer(shared))).status_code == 403
    post = await db_client.post(base, json={"email": extra.email}, headers=bearer(shared))
    assert post.status_code == 403
    delete = await db_client.delete(f"{base}/{shared.id}", headers=bearer(shared))
    assert delete.status_code == 403
    # An Admin manages the shares of any meeting (AC-33).
    post = await db_client.post(base, json={"email": extra.email}, headers=bearer(admin))
    assert post.status_code == 201
    assert (await db_client.get(base)).status_code == 401
