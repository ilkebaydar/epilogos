"""Steps for 08_jira_integration.feature (FR-29…FR-36).

Requests go through the real API, export service and Jira client; only the network is replaced:
``FakeJira`` answers Jira Cloud REST v3 calls through ``httpx.MockTransport``.
"""

import json
import re
from dataclasses import dataclass, field

import httpx
import pytest
from cryptography.fernet import Fernet
from pytest_bdd import given, parsers, then, when
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import ActionItem, JiraConnection
from app.services import jira_client

SITE = "https://example.atlassian.net"
GOOD_TOKEN = "jira-token-0123456789"
BAD_TOKEN = "invalid-token"


@dataclass
class FakeJira:
    """A tiny Jira Cloud: issues by key, assignable users, and an optional outage."""

    users: list[dict] = field(default_factory=list)
    issues: dict[str, dict] = field(default_factory=dict)
    create_attempts: int = 0
    search_attempts: int = 0  # duplicate checks (FR-35); one per creation round
    requests: int = 0  # every call, so a scenario can check Jira was not touched
    down: bool = False

    def add_issue(self, key: str, labels: tuple[str, ...] = ()) -> None:
        self.issues[key] = {"fields": {"labels": list(labels)}}

    @property
    def created(self) -> list[dict]:
        return [i for i in self.issues.values() if i.get("created")]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        path = request.url.path
        creating = path == "/rest/api/3/issue" and request.method == "POST"
        self.create_attempts += creating
        self.search_attempts += path in ("/rest/api/3/search", "/rest/api/3/search/jql")
        if self.down:
            return httpx.Response(500)
        if path == "/rest/api/3/myself":
            ok = request.headers["authorization"] == _basic(GOOD_TOKEN)
            return httpx.Response(200 if ok else 401, json={})
        if path.startswith("/rest/api/3/project/"):
            return httpx.Response(200, json={"issueTypes": [{"name": "Task"}, {"name": "Sub-task"}]})
        if path in ("/rest/api/3/search", "/rest/api/3/search/jql"):
            label = re.search(r'labels = "([^"]+)"', request.url.params["jql"]).group(1)
            found = [{"key": k} for k, i in self.issues.items() if label in i["fields"]["labels"]]
            return httpx.Response(200, json={"issues": found[:1]})
        if path == "/rest/api/3/user/assignable/search":
            q = request.url.params["query"].casefold()
            return httpx.Response(
                200, json=[u for u in self.users if q in u["displayName"].casefold()]
            )
        if creating:
            key = f"EPI-{100 + len(self.issues)}"
            self.issues[key] = {**json.loads(request.content), "created": True, "key": key}
            return httpx.Response(201, json={"key": key})
        return httpx.Response(404)


def _basic(token: str) -> str:
    request = httpx.Request("GET", SITE)
    httpx.BasicAuth("admin@example.com", token).auth_flow(request).__next__()
    return request.headers["authorization"]


@pytest.fixture
def fake_jira(monkeypatch: pytest.MonkeyPatch) -> FakeJira:
    jira = FakeJira()

    def build_client(cfg):
        return httpx.Client(
            base_url=cfg.site_url.rstrip("/"),
            auth=httpx.BasicAuth(cfg.account_email, cfg.api_token),
            transport=httpx.MockTransport(jira.handle),
        )

    monkeypatch.setattr(jira_client, "_build_client", build_client)
    monkeypatch.setattr(jira_client, "_sleep", lambda _seconds: None)
    # The stub mode short-cuts issue creation; "cloud" sends it to Jira (here: FakeJira).
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    get_settings.cache_clear()
    yield jira
    get_settings.cache_clear()


def _save_connection(ctx: dict, db_client, run, token: str) -> None:
    body = {
        "site_url": SITE,
        "account_email": "admin@example.com",
        "api_token": token,
        "project_key": "EPI",
    }
    response = run(db_client.put("/api/jira/connection", json=body, headers=ctx["admin_headers"]))
    assert response.status_code == 200, response.text


@pytest.fixture
def admin(ctx: dict, make_user, auth_headers, run):
    ctx["admin"] = run(make_user("Admin"))
    ctx["admin_headers"] = auth_headers(ctx["admin"])
    return ctx["admin"]


@pytest.fixture
def connected(ctx: dict, fake_jira: FakeJira, admin, db_client, run) -> FakeJira:
    """A saved, working Jira connection and a Member who owns a meeting."""
    _save_connection(ctx, db_client, run, GOOD_TOKEN)
    return fake_jira


@pytest.fixture
def member_meeting(ctx: dict, make_user, make_meeting, auth_headers, run):
    ctx["member"] = run(make_user("Member"))
    ctx["member_headers"] = auth_headers(ctx["member"])
    ctx["meeting"] = run(make_meeting(ctx["member"]))
    ctx["items"] = []
    return ctx["meeting"]


def _item(ctx: dict, db, run, state: str = "approved", **fields) -> ActionItem:
    item = ActionItem(meeting_id=ctx["meeting"].id, title=f"Item {len(ctx['items']) + 1}",
                      state=state, **fields)
    if state == "exported":
        item.jira_issue_key = f"EPI-{len(ctx['items']) + 1}"
    db.add(item)
    run(db.flush())
    ctx["items"].append(item)
    return item


# --- Given ----------------------------------------------------------------------------------


@given("a logged-in Admin")
def logged_in_admin(fake_jira, admin) -> None:
    pass


@given("an Admin saved a Jira connection")
def admin_saved_connection(connected) -> None:
    pass


@given(parsers.parse("a meeting with {approved:d} approved, {pending:d} pending and {rejected:d} rejected action item"))
def mixed_items(ctx, connected, member_meeting, db, run, approved, pending, rejected) -> None:
    for state, count in (("approved", approved), ("pending", pending), ("rejected", rejected)):
        for _ in range(count):
            _item(ctx, db, run, state)


@given(parsers.parse('an approved item whose assignee "{name}" matches no Jira user and for which no Jira user was chosen'))
def unmatched_assignee(ctx, connected, member_meeting, db, run, name) -> None:
    _item(ctx, db, run, assignee_name=name, jira_account_id=None)


@given(parsers.parse("a meeting whose {count:d} approved items were already exported"))
def already_exported(ctx, connected, member_meeting, db, run, count) -> None:
    for _ in range(count):
        _item(ctx, db, run, "exported")


@given("Jira answers every request with a server error")
def jira_down(ctx, connected, member_meeting, db, run) -> None:
    _item(ctx, db, run)
    _item(ctx, db, run)
    connected.down = True


@given(parsers.parse('an approved action item with priority "{priority}" and no parent'))
def item_with_priority(ctx, connected, member_meeting, db, run, priority) -> None:
    _item(ctx, db, run, priority=priority)


@given(parsers.parse('the Jira issue "{key}" exists'))
def jira_issue_exists(connected, key) -> None:
    connected.add_issue(key)


@given(parsers.parse('an approved action item whose parent was set to "{key}" during review'))
def item_with_parent(ctx, connected, member_meeting, db, run, key) -> None:
    _item(ctx, db, run, parent_issue_key=key)


@given(parsers.parse('the target Jira project has a user "{name}"'))
def jira_user(ctx, connected, member_meeting, db, run, name) -> None:
    connected.users.append({"accountId": "acc-furkan", "displayName": name, "active": True})
    _item(ctx, db, run, "pending")


@given("Jira created an issue for an approved item but the system stopped before storing its key")
def created_but_not_stored(ctx, connected, member_meeting, db, run) -> None:
    item = _item(ctx, db, run)
    connected.add_issue("EPI-77", labels=(f"epilogos-{item.export_ref}",))


# --- When -----------------------------------------------------------------------------------


@when("the Admin saves a Jira connection with an invalid API token and tests it")
def save_and_test_bad_token(ctx, db_client, run) -> None:
    _save_connection(ctx, db_client, run, BAD_TOKEN)
    ctx["response"] = run(
        db_client.post("/api/jira/connection/test", headers=ctx["admin_headers"])
    )


@when("the stored connection data is inspected")
def inspect_connection(ctx, db, run) -> None:
    ctx["row"] = run(db.scalar(select(JiraConnection)))


@when("a Member exports the meeting to Jira")
@when("a Member exports the meeting again")
@when("a Member exports the meeting")
@when("the item is exported")
def export(ctx, db_client, run) -> None:
    ctx["response"] = run(
        db_client.post(f"/api/meetings/{ctx['meeting'].id}/export", headers=ctx["member_headers"])
    )


@when(parsers.parse('a Member searches "{query}" in the assignee list of an item and chooses "{name}"'))
def choose_assignee(ctx, db_client, db, run, query, name) -> None:
    response = run(
        db_client.get("/api/jira/users", params={"q": query}, headers=ctx["member_headers"])
    )
    assert response.status_code == 200, response.text
    chosen = next(u for u in response.json() if u["display_name"] == name)
    body = {"assignee_name": chosen["display_name"], "jira_account_id": chosen["account_id"]}
    edit = run(db_client.patch(f"/api/items/{ctx['items'][0].id}", json=body,
                               headers=ctx["member_headers"]))
    assert edit.status_code == 200, edit.text


@when("the Member approves and exports the item")
def approve_and_export(ctx, db, db_client, run) -> None:
    approve = run(db_client.post(f"/api/items/{ctx['items'][0].id}/approve",
                                 headers=ctx["member_headers"]))
    assert approve.status_code == 200, approve.text
    export(ctx, db_client, run)


# --- Then -----------------------------------------------------------------------------------


def _refreshed(ctx, db, run) -> list[ActionItem]:
    for item in ctx["items"]:
        run(db.refresh(item))
    return ctx["items"]


@then("the test reports a failure with its reason")
def test_failed(ctx) -> None:
    body = ctx["response"].json()
    assert body["ok"] is False
    assert "401" in body["message"]


@then("the API token does not appear in plain text")
def token_not_plain(ctx) -> None:
    row = ctx["row"]
    stored = " ".join(str(getattr(row, c.key)) for c in row.__table__.columns)
    assert GOOD_TOKEN not in stored
    assert GOOD_TOKEN.encode() not in row.api_token_encrypted


@then(parsers.parse("exactly {count:d} Jira issues are created"))
def issues_created(ctx, connected, count) -> None:
    assert ctx["response"].status_code == 200, ctx["response"].text
    assert len(connected.created) == count


@then("the Jira issue key of each exported item is stored")
def keys_stored(ctx, db, run) -> None:
    for item in _refreshed(ctx, db, run):
        if item.state == "exported":
            assert item.jira_issue_key


@then("the Jira issue is created without an assignee")
def no_assignee(connected) -> None:
    (issue,) = connected.created
    assert "assignee" not in issue["fields"]


@then(parsers.parse("no new Jira issues are created for those {count:d} items"))
def no_new_issues(ctx, connected, count) -> None:
    assert ctx["response"].status_code == 200
    assert connected.create_attempts == 0
    statuses = [r["status"] for r in ctx["response"].json()["results"]]
    assert statuses == ["already_exported"] * count


@then("the system retries the export")
def retried(ctx, connected) -> None:
    # Each of the 2 items: the first round plus MAX_CREATE_RETRIES retries. Every round starts
    # with the duplicate check; when that check fails, no issue is created in that round, so
    # the rounds are counted by checks, not by POSTs.
    assert connected.search_attempts == 2 * (jira_client.MAX_CREATE_RETRIES + 1)


@then("the user is told which items were not exported")
def told_which_failed(ctx, db, run) -> None:
    results = ctx["response"].json()["results"]
    assert {r["item_id"] for r in results} == {str(i.id) for i in ctx["items"]}
    assert all(r["status"] == "failed" and r["error"] for r in results)
    assert all(i.state == "approved" for i in _refreshed(ctx, db, run))


@then(parsers.parse('a Jira task with priority "{priority}" is created'))
def task_created(connected, priority) -> None:
    (issue,) = connected.created
    assert issue["fields"]["issuetype"]["name"] == "Task"
    assert issue["fields"]["priority"]["name"] == priority
    assert "parent" not in issue["fields"]


@then(parsers.parse('a Jira sub-task of "{key}" is created'))
def subtask_created(connected, key) -> None:
    (issue,) = connected.created
    assert issue["fields"]["issuetype"]["name"] == "Sub-task"
    assert issue["fields"]["parent"] == {"key": key}


@then(parsers.parse('the Jira issue is assigned to "{name}"'))
def assigned(connected, name) -> None:
    (issue,) = connected.created
    user = next(u for u in connected.users if u["displayName"] == name)
    assert issue["fields"]["assignee"] == {"accountId": user["accountId"]}


@then("no second Jira issue is created for that item")
def no_second_issue(connected) -> None:
    assert connected.create_attempts == 0


@then("the key of the existing issue is stored")
def existing_key_stored(ctx, db, run) -> None:
    (item,) = _refreshed(ctx, db, run)
    assert item.jira_issue_key == "EPI-77"
    assert item.state == "exported"
