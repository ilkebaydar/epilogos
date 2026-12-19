"""WBS-12.3: the user, meeting and token fixtures in tests/conftest.py.

They wrap the helpers in tests/auth_helpers.py, so tests (and pytest-bdd steps) can ask for
them by name instead of importing them.
"""

from sqlalchemy import select, text

from app.core.security import decode_token
from app.db.models import MeetingShare


def test_run_awaits_on_the_test_event_loop(db, run) -> None:
    assert run(db.scalar(text("select 1"))) == 1


async def test_make_user_creates_a_user_with_the_role(make_user) -> None:
    viewer = await make_user("Viewer", email="v@example.com")

    assert viewer.email == "v@example.com"
    assert viewer.role.name == "Viewer"


async def test_make_meeting_shares_with_the_given_users(db, make_user, make_meeting) -> None:
    owner, guest = await make_user(), await make_user("Viewer")

    meeting = await make_meeting(owner, shared_with=[guest])

    assert meeting.owner_id == owner.id
    shared = await db.scalars(select(MeetingShare.user_id).where(MeetingShare.meeting_id == meeting.id))
    assert list(shared) == [guest.id]


async def test_auth_headers_carry_a_valid_token(make_user, auth_headers) -> None:
    user = await make_user()

    scheme, token = auth_headers(user)["Authorization"].split()

    assert scheme == "Bearer"
    assert decode_token(token, expected_type="access") == user.id


async def test_auth_headers_are_accepted_by_the_api(db_client, make_user, auth_headers) -> None:
    user = await make_user("Admin")

    response = await db_client.get("/api/auth/me", headers=auth_headers(user))

    assert response.status_code == 200
    assert response.json()["role"] == "Admin"
