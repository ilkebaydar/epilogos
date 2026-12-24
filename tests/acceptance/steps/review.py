"""Steps for 07_review_and_approval.feature and AC-03 (WBS-9.1, PR #54; FR-25–FR-28, FR-05).

Everything goes through the real review endpoints and PostgreSQL: the lists
(`GET /api/meetings/{id}/items` and `/decisions`), the edit (`PATCH /api/items/{id}`) and the
actions (`POST /api/items/{id}/approve` and `/reject`).

AC-03's Viewer gets the meeting shared with them: a Viewer who cannot open the meeting gets 404
(FR-44), and the scenario is about the 403 of a Viewer who can read it (FR-05).
"""

from pytest_bdd import given, parsers, then, when
from sqlalchemy import select

from app.db.models import ActionItem, Decision
from tests.auth_helpers import bearer


def _owned_meeting(ctx: dict, make_user, make_meeting, run, *, shared_with=()):
    ctx["owner"] = run(make_user("Member"))
    ctx["meeting"] = run(make_meeting(ctx["owner"], shared_with=list(shared_with)))
    return ctx["meeting"]


def _add_item(ctx: dict, db, run, state: str = "pending", **fields) -> ActionItem:
    item = ActionItem(meeting_id=ctx["meeting"].id, title="Ship the export",
                      description="Before Friday", state=state, **fields)
    if state == "exported":
        item.jira_issue_key = "EPI-12"
    db.add(item)
    run(db.flush())
    ctx["item"] = item
    return item


def _item_state(db, run, item: ActionItem) -> str:
    return run(db.scalar(select(ActionItem.state).where(ActionItem.id == item.id)))


def _owner_headers(ctx: dict) -> dict[str, str]:
    return bearer(ctx["owner"])


# --- Given ----------------------------------------------------------------------------------


@given("a meeting with a pending action item")
def meeting_with_pending_item(ctx: dict, db, make_user, make_meeting, run) -> None:
    _owned_meeting(ctx, make_user, make_meeting, run, shared_with=[ctx["user"]])
    _add_item(ctx, db, run)


@given("a completed meeting with action items and decisions")
def meeting_with_items_and_decisions(ctx: dict, db, make_user, make_meeting, run) -> None:
    meeting = _owned_meeting(ctx, make_user, make_meeting, run)
    db.add_all([
        ActionItem(meeting_id=meeting.id, title="Ship the export"),
        ActionItem(meeting_id=meeting.id, title="Write the release note"),
        Decision(meeting_id=meeting.id, statement="The export ships on Friday."),
    ])
    run(db.flush())


@given(parsers.parse('a pending action item with assignee "{name}"'))
def pending_item_with_assignee(ctx: dict, db, make_user, make_meeting, run, name: str) -> None:
    _owned_meeting(ctx, make_user, make_meeting, run)
    _add_item(ctx, db, run, assignee_name=name)


@given("a pending action item")
def pending_item(ctx: dict, db, make_user, make_meeting, run) -> None:
    _owned_meeting(ctx, make_user, make_meeting, run)
    _add_item(ctx, db, run)


@given(parsers.parse('an action item in state "{state}"'))
def item_in_state(ctx: dict, db, make_user, make_meeting, run, state: str) -> None:
    _owned_meeting(ctx, make_user, make_meeting, run)
    _add_item(ctx, db, run, state=state)


# --- When -----------------------------------------------------------------------------------


@when("the user tries to approve the action item")
def viewer_approves(ctx: dict, db_client, run) -> None:
    path = f"/api/items/{ctx['item'].id}/approve"
    ctx["response"] = run(db_client.post(path, headers=ctx["headers"]))


@when("a Member opens the review screen")
def open_review(ctx: dict, db_client, run) -> None:
    base = f"/api/meetings/{ctx['meeting'].id}"
    ctx["items_response"] = run(db_client.get(f"{base}/items", headers=_owner_headers(ctx)))
    ctx["decisions_response"] = run(
        db_client.get(f"{base}/decisions", headers=_owner_headers(ctx))
    )


@when(parsers.parse('a Member changes the assignee to "{name}" and approves the item'))
def change_assignee_and_approve(ctx: dict, db_client, run, name: str) -> None:
    path = f"/api/items/{ctx['item'].id}"
    edit = run(db_client.patch(path, json={"assignee_name": name}, headers=_owner_headers(ctx)))
    assert edit.status_code == 200, edit.text
    ctx["response"] = run(db_client.post(f"{path}/approve", headers=_owner_headers(ctx)))


@when("a Member rejects the item")
def reject(ctx: dict, db_client, run) -> None:
    path = f"/api/items/{ctx['item'].id}/reject"
    ctx["response"] = run(db_client.post(path, headers=_owner_headers(ctx)))


@when("a Member tries to change its title")
def change_title(ctx: dict, db_client, run) -> None:
    path = f"/api/items/{ctx['item'].id}"
    body = {"title": "Ship the export next week"}
    ctx["response"] = run(db_client.patch(path, json=body, headers=_owner_headers(ctx)))


@when("a Member changes its description")
def change_description(ctx: dict, db_client, run) -> None:
    path = f"/api/items/{ctx['item'].id}"
    body = {"description": "Before Thursday"}
    ctx["response"] = run(db_client.patch(path, json=body, headers=_owner_headers(ctx)))


# --- Then -----------------------------------------------------------------------------------


@then(parsers.parse('the item stays "{state}"'))
def item_stays(ctx: dict, db, run, state: str) -> None:
    assert _item_state(db, run, ctx["item"]) == state


@then("the action items and the decisions are shown in separate lists")
def separate_lists(ctx: dict) -> None:
    assert ctx["items_response"].status_code == 200, ctx["items_response"].text
    assert ctx["decisions_response"].status_code == 200, ctx["decisions_response"].text
    items = {i["title"] for i in ctx["items_response"].json()}
    decisions = {d["statement"] for d in ctx["decisions_response"].json()}
    assert items == {"Ship the export", "Write the release note"}
    assert decisions == {"The export ships on Friday."}


@then("decisions cannot be selected for export")
def decisions_not_exportable(ctx: dict, db_client, run) -> None:
    decision_id = ctx["decisions_response"].json()[0]["id"]
    answer = run(db_client.post(f"/api/items/{decision_id}/approve", headers=_owner_headers(ctx)))
    assert answer.status_code == 404  # a decision is not an item: it is never approved
    assert all("state" not in d for d in ctx["decisions_response"].json())


@then(parsers.re(r'the item is "(?P<state>[^"]+)" with assignee "(?P<name>[^"]+)"$'))
def item_state_and_assignee(ctx: dict, state: str, name: str) -> None:
    assert ctx["response"].status_code == 200, ctx["response"].text
    body = ctx["response"].json()
    assert (body["state"], body["assignee_name"]) == (state, name)


@then(parsers.re(r'the item is "(?P<state>[^"]+)"(?: again)?$'))
def item_is(ctx: dict, db, run, state: str) -> None:
    assert ctx["response"].status_code == 200, ctx["response"].text
    assert ctx["response"].json()["state"] == state
    assert _item_state(db, run, ctx["item"]) == state


@then(parsers.parse('the state is still "{state}" after the page is reloaded'))
def state_after_reload(ctx: dict, db_client, run, state: str) -> None:
    path = f"/api/meetings/{ctx['meeting'].id}/items"
    listed = run(db_client.get(path, headers=_owner_headers(ctx))).json()
    (item,) = [i for i in listed if i["id"] == str(ctx["item"].id)]
    assert item["state"] == state


@then("the change is refused")
def change_refused(ctx: dict) -> None:
    assert ctx["response"].status_code == 409, ctx["response"].text
