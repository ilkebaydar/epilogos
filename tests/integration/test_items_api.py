"""WBS-9.1: review lists and actions on PostgreSQL (CONTRACTS §2.6, §2.8).

`GET /api/meetings/{id}/items|decisions`, `PATCH /api/items/{id}`, `POST /api/items/{id}/approve`
and `/reject`. FR-05, FR-21, FR-25–FR-28, FR-44. AC-18, AC-19, AC-20, AC-39 (edits), AC-51, AC-52.
The UI that calls them is Abdul's review tab (WBS-9.2, `static/js/review.js`).
"""

from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import ActionItem, Decision, Meeting, MeetingShare, User
from tests.auth_helpers import bearer, make_user, use_test_secret

ACCOUNT_ID = "5b10ac8d82e05b22cc7d4ef5"  # looks like a token, but is a Jira id: never masked


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


async def add_meeting(
    db: AsyncSession, owner: User, *, shared_with: tuple[User, ...] = ()
) -> Meeting:
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode="stub")
    db.add(meeting)
    await db.flush()
    db.add_all(MeetingShare(meeting_id=meeting.id, user_id=u.id) for u in shared_with)
    await db.flush()
    return meeting


async def add_item(db: AsyncSession, meeting: Meeting, **columns: Any) -> ActionItem:
    item = ActionItem(meeting_id=meeting.id, **{"title": "Update the API docs", **columns})
    db.add(item)
    await db.flush()
    return item


def path(item: ActionItem, action: str = "") -> str:
    return f"/api/items/{item.id}{action}"


async def patch(client: AsyncClient, item: ActionItem, user: User, body: dict[str, Any]) -> Any:
    return await client.patch(path(item), json=body, headers=bearer(user))


async def post(client: AsyncClient, item: ActionItem, user: User, action: str) -> Any:
    return await client.post(path(item, f"/{action}"), headers=bearer(user))


async def reload(db: AsyncSession, item: ActionItem) -> ActionItem:
    await db.refresh(item)
    return item


# --- lists -----------------------------------------------------------------------------------


async def test_items_and_decisions_are_separate_lists_ac18(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(db, member)
    items = [await add_item(db, meeting, title=f"Item {i}") for i in range(3)]
    decision = Decision(meeting_id=meeting.id, statement="Ship on Friday", rationale="QA is done")
    db.add(decision)
    await db.flush()

    listed = await db_client.get(f"/api/meetings/{meeting.id}/items", headers=bearer(member))
    assert listed.status_code == 200
    # A stable order (by id), so the review page does not reshuffle after each reload.
    assert [i["id"] for i in listed.json()] == sorted(str(i.id) for i in items)

    decisions = await db_client.get(
        f"/api/meetings/{meeting.id}/decisions", headers=bearer(member)
    )
    assert decisions.status_code == 200
    assert decisions.json() == [
        {"id": str(decision.id), "statement": "Ship on Friday", "rationale": "QA is done"}
    ]


async def test_item_json_is_the_contracts_action_item_out(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(db, member)
    item = await add_item(
        db, meeting, description="Before the demo", priority="High", assignee_name="Speaker 2",
        parent_issue_key="EPI-12",
    )

    [body] = (
        await db_client.get(f"/api/meetings/{meeting.id}/items", headers=bearer(member))
    ).json()
    assert body == {
        "id": str(item.id),
        "title": "Update the API docs",
        "description": "Before the demo",
        "priority": "High",
        "assignee_name": "Speaker 2",
        "jira_account_id": None,
        "parent_issue_key": "EPI-12",
        "state": "pending",
        "jira_issue_key": None,
    }


async def test_lists_follow_meeting_access_fr44(db: AsyncSession, db_client: AsyncClient) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    stranger = await make_user(db)
    meeting = await add_meeting(db, owner, shared_with=(viewer,))
    await add_item(db, meeting)

    admin = await make_user(db, "Admin")
    for kind in ("items", "decisions"):
        url = f"/api/meetings/{meeting.id}/{kind}"
        for reader in (owner, viewer, admin):
            assert (await db_client.get(url, headers=bearer(reader))).status_code == 200
        other = await db_client.get(url, headers=bearer(stranger))
        missing = await db_client.get(f"/api/meetings/{uuid4()}/{kind}", headers=bearer(stranger))
        assert other.status_code == missing.status_code == 404
        assert other.json() == missing.json()
        assert (await db_client.get(url)).status_code == 401


# --- state changes ---------------------------------------------------------------------------


async def test_member_edits_the_assignee_and_approves_ac19(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member), assignee_name="Speaker 2")

    edited = await patch(db_client, item, member, {"assignee_name": "Furkan"})
    assert edited.status_code == 200
    assert edited.json()["assignee_name"] == "Furkan"
    approved = await post(db_client, item, member, "approve")
    assert approved.status_code == 200
    assert approved.json()["state"] == "approved"
    assert approved.json()["assignee_name"] == "Furkan"
    stored = await reload(db, item)  # the state is saved, so it survives a page reload
    assert (stored.state, stored.assignee_name) == ("approved", "Furkan")


async def test_member_rejects_an_item_ac20(db: AsyncSession, db_client: AsyncClient) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member))

    response = await post(db_client, item, member, "reject")
    assert response.status_code == 200
    assert response.json()["state"] == "rejected"
    assert (await reload(db, item)).state == "rejected"


@pytest.mark.parametrize(
    ("start", "action", "end"),
    [
        ("rejected", "approve", "approved"),  # undoes a mis-click (review.js offers it)
        ("approved", "reject", "rejected"),
        ("approved", "approve", "approved"),  # a second click changes nothing
        ("rejected", "reject", "rejected"),
    ],
)
async def test_approve_and_reject_from_other_states(
    db: AsyncSession, db_client: AsyncClient, start: str, action: str, end: str
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member), state=start)

    response = await post(db_client, item, member, action)
    assert response.status_code == 200
    assert response.json()["state"] == end


async def test_editing_an_approved_item_sets_it_back_to_pending_ac52(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member), state="approved")

    response = await patch(db_client, item, member, {"description": "Also the README"})
    assert response.status_code == 200
    assert response.json()["state"] == "pending"
    assert response.json()["description"] == "Also the README"
    assert (await reload(db, item)).state == "pending"


async def test_editing_a_rejected_item_keeps_it_rejected(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member), state="rejected")

    response = await patch(db_client, item, member, {"title": "Mail a@b.co later"})
    assert response.status_code == 200
    assert response.json()["state"] == "rejected"
    assert response.json()["title"] == "Mail [e-mail masked] later"


async def test_saving_the_same_values_keeps_an_approved_item_approved(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member), state="approved", priority="High")

    response = await patch(db_client, item, member, {"priority": "High"})
    assert response.status_code == 200
    assert response.json()["state"] == "approved"


async def test_an_exported_item_cannot_be_changed_ac51(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(
        db, await add_meeting(db, member), state="exported", jira_issue_key="EPI-40"
    )

    attempts = [
        await patch(db_client, item, member, {"title": "Something else"}),
        await post(db_client, item, member, "approve"),
        await post(db_client, item, member, "reject"),
    ]
    assert [r.status_code for r in attempts] == [409, 409, 409]
    assert attempts[0].json() == {"detail": "An exported item cannot be changed."}
    stored = await reload(db, item)
    assert (stored.state, stored.title, stored.jira_issue_key) == (
        "exported", "Update the API docs", "EPI-40"
    )


# --- PATCH body ------------------------------------------------------------------------------


async def test_null_clears_a_field_and_unsent_fields_stay(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(
        db, await add_meeting(db, member), description="Keep me", assignee_name="Elif Yılmaz",
        jira_account_id=ACCOUNT_ID, parent_issue_key="EPI-12",
    )

    response = await patch(
        db_client, item, member,
        {"assignee_name": None, "jira_account_id": None, "parent_issue_key": None},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["assignee_name"], body["jira_account_id"], body["parent_issue_key"]) == (
        None, None, None
    )
    assert body["description"] == "Keep me"


async def test_jira_user_and_parent_are_saved_as_sent(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member))

    response = await patch(
        db_client, item, member,
        {"assignee_name": "Furkan Kaya", "jira_account_id": ACCOUNT_ID, "parent_issue_key": "epi-7"},
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["assignee_name"], body["jira_account_id"], body["parent_issue_key"]) == (
        "Furkan Kaya", ACCOUNT_ID, "EPI-7"
    )


async def test_edited_text_is_masked_before_it_is_saved_fr21(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member))

    response = await patch(
        db_client, item, member,
        {
            "title": "Mail ali.veli@example.com the build",
            "description": "Use password=Hunter2024! for the staging box",
            "assignee_name": "ali.veli@example.com",
        },
    )
    assert response.status_code == 200
    stored = await reload(db, item)
    for text in (stored.title, stored.description, stored.assignee_name):
        assert "ali.veli@example.com" not in text and "Hunter2024!" not in text
    assert "[e-mail masked]" in stored.title
    assert "[password masked]" in stored.description
    assert response.json()["title"] == stored.title


async def test_a_new_name_without_a_jira_user_drops_the_old_jira_user(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    # Otherwise the export would assign the issue to the previous person.
    member = await make_user(db)
    meeting = await add_meeting(db, member)
    renamed = await add_item(db, meeting, assignee_name="Elif Yılmaz", jira_account_id=ACCOUNT_ID)
    same = await add_item(db, meeting, assignee_name="Elif Yılmaz", jira_account_id=ACCOUNT_ID)

    body = (await patch(db_client, renamed, member, {"assignee_name": "Furkan"})).json()
    assert (body["assignee_name"], body["jira_account_id"]) == ("Furkan", None)
    body = (await patch(db_client, same, member, {"assignee_name": "Elif Yılmaz"})).json()
    assert body["jira_account_id"] == ACCOUNT_ID  # the same name: nothing changes


async def test_blank_parent_and_jira_user_clear_the_field(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(
        db, await add_meeting(db, member), jira_account_id=ACCOUNT_ID, parent_issue_key="EPI-1"
    )

    response = await patch(
        db_client, item, member, {"jira_account_id": "  ", "parent_issue_key": " "}
    )
    assert response.status_code == 200
    assert (response.json()["jira_account_id"], response.json()["parent_issue_key"]) == (None, None)


async def test_a_name_that_grows_past_the_column_when_masked_is_422(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    # 250 characters pass the schema; "[e-mail masked]" makes it 259, the column holds 255.
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member))

    response = await patch(db_client, item, member, {"assignee_name": "x" * 244 + " a@b.co"})
    assert response.status_code == 422
    assert (await reload(db, item)).assignee_name is None


async def test_invalid_body_is_422_and_changes_nothing(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    item = await add_item(db, await add_meeting(db, member))

    for body in ({"title": None}, {"priority": "Urgent"}, {"state": "approved"}):
        assert (await patch(db_client, item, member, body)).status_code == 422
    stored = await reload(db, item)
    assert (stored.title, stored.priority, stored.state) == (
        "Update the API docs", "Medium", "pending"
    )


# --- access ----------------------------------------------------------------------------------


async def test_viewers_can_read_but_not_change_items_fr05(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    item = await add_item(db, await add_meeting(db, owner, shared_with=(viewer,)))

    attempts = [
        await patch(db_client, item, viewer, {"title": "Mine now"}),
        await post(db_client, item, viewer, "approve"),
        await post(db_client, item, viewer, "reject"),
    ]
    assert [r.status_code for r in attempts] == [403, 403, 403]
    assert (await reload(db, item)).state == "pending"


async def test_access_is_checked_before_the_exported_state(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    outsider_viewer = await make_user(db, "Viewer")
    item = await add_item(
        db, await add_meeting(db, owner, shared_with=(viewer,)), state="exported",
        jira_issue_key="EPI-41",
    )

    assert (await post(db_client, item, viewer, "approve")).status_code == 403
    for user in (outsider_viewer, await make_user(db)):  # cannot open the meeting
        response = await patch(db_client, item, user, {"title": "x"})
        assert response.status_code == 404
        assert response.json() == {"detail": "Item not found"}


async def test_shared_member_and_admin_can_review(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    member = await make_user(db)
    admin = await make_user(db, "Admin")
    meeting = await add_meeting(db, owner, shared_with=(member,))
    first = await add_item(db, meeting)
    second = await add_item(db, meeting)

    assert (await post(db_client, first, member, "approve")).status_code == 200
    assert (await post(db_client, second, admin, "reject")).status_code == 200


async def test_someone_elses_item_looks_like_a_missing_one_fr44(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    stranger = await make_user(db)
    item = await add_item(db, await add_meeting(db, await make_user(db)))
    missing = ActionItem(id=uuid4(), meeting_id=item.meeting_id, title="never saved")

    for action in ("", "/approve", "/reject"):
        if action:
            other = await post(db_client, item, stranger, action[1:])
            gone = await post(db_client, missing, stranger, action[1:])
        else:
            other = await patch(db_client, item, stranger, {"title": "x"})
            gone = await patch(db_client, missing, stranger, {"title": "x"})
        assert other.status_code == gone.status_code == 404
        assert other.json() == gone.json() == {"detail": "Item not found"}
    assert (await db_client.post(path(item, "/approve"))).status_code == 401
    assert (await db_client.post(path(item, "/reject"))).status_code == 401
    assert (await db_client.patch(path(item), json={"title": "x"})).status_code == 401


async def test_decisions_cannot_be_approved_or_exported_fr28(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(db, member)
    decision = Decision(meeting_id=meeting.id, statement="Ship on Friday")
    db.add(decision)
    await db.flush()

    response = await db_client.post(f"/api/items/{decision.id}/approve", headers=bearer(member))
    assert response.status_code == 404
