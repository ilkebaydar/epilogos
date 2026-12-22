"""WBS-10.1: unit tests for app/api/jira.py and UI-07 (admin_jira.html + admin_jira.js)."""

import json
import shutil
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

_ADMIN_JIRA_JS = Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "admin_jira.js"


@pytest.fixture(autouse=True)
def _reset_jira_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    from app.api import jira

    monkeypatch.setattr(jira, "_JiraConnectionModel", None)
    monkeypatch.setattr(jira, "_MeetingModel", None)

    async def _stub_get_meeting_for_user(
        db: Any,
        meeting_id: UUID,
        user: Any,
        *,
        write: bool = False,
    ) -> Any:
        role = getattr(user, "role", "")
        role_name = str(role.name) if hasattr(role, "name") else str(role)
        stub_meeting = jira._STUB_MEETINGS.get(meeting_id)
        if stub_meeting is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found")
        has_access = (
            role_name == "Admin"
            or stub_meeting.owner_id == user.id
            or user.id in stub_meeting.shared_user_ids
        )
        if not has_access:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found")
        if write and role_name == "Viewer":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Viewers cannot modify or export meetings",
            )
        return stub_meeting

    monkeypatch.setattr(jira, "get_meeting_for_user", _stub_get_meeting_for_user)

    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", key)
    get_settings.cache_clear()
    jira.reset_stub_connection_store()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    jira.reset_stub_connection_store()
    get_settings.cache_clear()


def _as_user(role: str, email: str | None = None) -> None:
    from app.api import jira

    user = SimpleNamespace(
        id=uuid4(),
        email=email or f"{role.lower()}@example.com",
        role=role,
    )
    app.dependency_overrides[jira.get_current_user] = lambda: user


def test_unauthenticated_jira_endpoints_return_401() -> None:
    client = TestClient(app)

    assert client.get("/api/jira/connection").status_code == 401
    assert (
        client.put(
            "/api/jira/connection",
            json={
                "site_url": "https://example-team.atlassian.net",
                "account_email": "admin@example.com",
                "api_token": "tok",
                "project_key": "EPI",
            },
        ).status_code
        == 401
    )
    assert client.post("/api/jira/connection/test").status_code == 401
    assert client.get("/api/jira/users?q=Fur").status_code == 401


@pytest.mark.parametrize("role", ["Member", "Viewer"])
def test_non_admin_cannot_read_save_or_test_jira_connection_fr04_ac04(role: str) -> None:
    _as_user(role)
    client = TestClient(app)

    assert client.get("/api/jira/connection").status_code == 403
    assert (
        client.put(
            "/api/jira/connection",
            json={
                "site_url": "https://example-team.atlassian.net",
                "account_email": "admin@example.com",
                "api_token": "tok",
                "project_key": "EPI",
            },
        ).status_code
        == 403
    )
    assert client.post("/api/jira/connection/test").status_code == 403


def test_viewer_cannot_search_jira_users_but_member_can() -> None:
    from app.api import jira
    from app.schemas.jira import JiraUser

    _as_user("Viewer")
    client = TestClient(app)
    assert client.get("/api/jira/users?q=Fur").status_code == 403

    _as_user("Admin")
    client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira@example.com",
            "api_token": "secret-token",
            "project_key": "EPI",
            "issue_type": "Task",
        },
    )

    seen_queries: list[str] = []

    def _fake_search(cfg: object, query: str) -> list[JiraUser]:
        seen_queries.append(query)
        return [JiraUser(account_id="acc-1", display_name="Furkan K.", email=None)]

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(jira.jira_client, "search_users", _fake_search)
    try:
        _as_user("Member")
        res = client.get("/api/jira/users?q=Fur")
        assert res.status_code == 200
        assert res.json() == [
            {"account_id": "acc-1", "display_name": "Furkan K.", "email": None}
        ]
        assert seen_queries == ["Fur"]
    finally:
        monkeypatch.undo()


def test_save_jira_connection_encrypts_token_and_allows_tokenless_updates_fr30_ac22() -> None:
    from app.api import jira

    _as_user("Admin")
    client = TestClient(app)

    # Initial state has no token.
    initial = client.get("/api/jira/connection")
    assert initial.status_code == 200
    assert initial.json()["has_token"] is False

    # Initial save without api_token is rejected.
    missing_token = client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "project_key": "EPI",
        },
    )
    assert missing_token.status_code == 422

    raw_token = "ATATT3xFfGF0-super-secret-token"
    saved = client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net/",
            "account_email": "jira-export@example.com",
            "api_token": raw_token,
            "project_key": "EPI",
            "issue_type": "Task",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body == {
        "site_url": "https://example-team.atlassian.net",
        "account_email": "jira-export@example.com",
        "project_key": "EPI",
        "issue_type": "Task",
        "has_token": True,
        "last_test_result": None,
        "last_tested_at": None,
    }
    assert raw_token not in saved.text

    # Stored record holds encrypted bytes, never plaintext (AC-22).
    stored = jira.get_stub_connection_record()
    assert stored is not None
    assert isinstance(stored.api_token_encrypted, bytes)
    assert raw_token.encode("utf-8") not in stored.api_token_encrypted
    assert jira.decrypt_token(stored.api_token_encrypted) == raw_token

    # Updating project_key without sending api_token keeps the existing encrypted token.
    updated = client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "project_key": "NEWPROJ",
            "issue_type": "Story",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["has_token"] is True
    assert updated.json()["project_key"] == "NEWPROJ"
    assert updated.json()["issue_type"] == "Story"
    stored_after = jira.get_stub_connection_record()
    assert stored_after is not None
    assert jira.decrypt_token(stored_after.api_token_encrypted) == raw_token


def test_test_connection_endpoint_records_result_and_handles_unconfigured_ac21(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import jira
    from app.schemas.jira import JiraConfig, JiraTestResult

    _as_user("Admin")
    client = TestClient(app)

    # Unconfigured test returns 404.
    assert client.post("/api/jira/connection/test").status_code == 404

    client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "api_token": "bad-token-123",
            "project_key": "EPI",
            "issue_type": "Task",
        },
    )

    seen_tokens: list[str] = []

    def _fail_test(cfg: JiraConfig) -> JiraTestResult:
        seen_tokens.append(cfg.api_token)
        return JiraTestResult(
            ok=False,
            message="Jira rejected the API token (401 Unauthorized).",
        )

    monkeypatch.setattr(jira.jira_client, "test_connection", _fail_test)
    res = client.post("/api/jira/connection/test")
    assert res.status_code == 200
    assert res.json() == {
        "ok": False,
        "message": "Jira rejected the API token (401 Unauthorized).",
        "issue_types": [],
    }
    assert seen_tokens == ["bad-token-123"]

    after_fail = client.get("/api/jira/connection").json()
    assert "401 Unauthorized" in after_fail["last_test_result"]
    assert after_fail["last_tested_at"] is not None
    parsed_dt = datetime.fromisoformat(after_fail["last_tested_at"])
    assert parsed_dt.tzinfo == UTC

    monkeypatch.setattr(
        jira.jira_client,
        "test_connection",
        lambda cfg: JiraTestResult(
            ok=True, message="Connected to EPI (Task).", issue_types=["Task", "Story"]
        ),
    )
    ok_res = client.post("/api/jira/connection/test")
    assert ok_res.status_code == 200
    assert ok_res.json()["ok"] is True
    # The page fills its issue-type list from these (a Jira in another language has other names).
    assert ok_res.json()["issue_types"] == ["Task", "Story"]
    assert client.get("/api/jira/connection").json()["last_test_result"] == "ok"


def test_search_users_returns_502_when_jira_fails_and_404_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import jira
    from app.services.jira_client import JiraClientError

    _as_user("Member")
    client = TestClient(app)

    assert client.get("/api/jira/users?q=Fur").status_code == 404

    _as_user("Admin")
    client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "api_token": "tok-123",
            "project_key": "EPI",
        },
    )

    def _boom(cfg: object, q: str) -> list[object]:
        raise JiraClientError("Jira returned HTTP 503")

    monkeypatch.setattr(jira.jira_client, "search_users", _boom)
    _as_user("Member")
    res = client.get("/api/jira/users?q=Fur")
    assert res.status_code == 502
    assert "503" in res.json()["detail"]


def test_ui07_admin_jira_page_and_script_served() -> None:
    client = TestClient(app)
    html = client.get("/admin/jira").text

    assert "Jira connection" in html
    assert "/static/js/admin_jira.js" in html
    assert 'id="site-url"' in html
    assert 'id="account-email"' in html
    assert 'id="api-token"' in html
    assert 'id="project-key"' in html
    assert 'id="issue-type"' in html
    assert 'id="test-btn"' in html
    assert 'id="save-btn"' in html
    assert "Stored encrypted" in html

    js_res = client.get("/static/js/admin_jira.js")
    assert js_res.status_code == 200
    assert "/api/jira/connection" in js_res.text
    assert "/api/jira/connection/test" in js_res.text
    # The issue-type list is filled from the project's real types after a test.
    assert "result.issue_types" in js_res.text


_CONNECTION = {
    "site_url": "https://example-team.atlassian.net",
    "account_email": "jira-export@example.com",
    "api_token": "secret-token",
    "project_key": "EPI",
    "issue_type": "Task",
}


def test_save_rejects_an_empty_issue_type() -> None:
    # The admin page leaves the type empty until the Admin picks one, so an empty value is an
    # error, not a silent "Task" that the project may not have.
    _as_user("Admin")
    client = TestClient(app)

    res = client.put("/api/jira/connection", json={**_CONNECTION, "issue_type": "  "})

    assert res.status_code == 422
    assert "issue_type" in res.text


@pytest.mark.parametrize("field", ["issue_type", "project_key"])
def test_save_rejects_values_longer_than_the_32_character_column(field: str) -> None:
    # jira_connection.issue_type and project_key are String(32): a longer value must be a 422,
    # not a database error. Real project issue types can now be picked, and some are long.
    _as_user("Admin")
    client = TestClient(app)

    too_long = client.put("/api/jira/connection", json={**_CONNECTION, field: "A" * 33})
    longest = client.put("/api/jira/connection", json={**_CONNECTION, field: "A" * 32})

    assert too_long.status_code == 422
    assert field in too_long.text
    assert longest.status_code == 200
    assert longest.json()[field] == "A" * 32


def _admin_jira_js(expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with admin_jira.js loaded and ``args`` available as ``a``."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = (
        "const vm = require('vm'), fs = require('fs');"
        # The page code needs a DOM; without one it stops at once. Only the helpers are tested.
        "globalThis.document = { getElementById: () => null };"
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(_ADMIN_JIRA_JS))}, 'utf8'));"
        f"const a = {json.dumps(args)};"
        f"const out = vm.runInThisContext('(a) => (' + {json.dumps(expression)} + ')')(a);"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [node, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_issue_type_is_left_unselected_when_the_project_lacks_the_saved_one() -> None:
    # Selecting the first type would pick "Epik" in a Turkish project: items would be exported
    # as epics if the Admin saved without looking.
    names = ["Epik", "Görev", "Hikaye"]

    assert _admin_jira_js("matchingIssueType(a[0], a[1])", names, "Task") == ""
    assert _admin_jira_js("matchingIssueType(a[0], a[1])", names, "görev") == "Görev"
    assert _admin_jira_js("matchingIssueType(a[0], a[1])", names, "") == ""


def test_admin_page_asks_for_an_issue_type_instead_of_defaulting_to_task() -> None:
    js_text = _ADMIN_JIRA_JS.read_text(encoding="utf-8")

    assert "Select a type" in js_text
    assert "names[0]" not in js_text
    assert "issueTypeSelect.value || 'Task'" not in js_text


def test_admin_page_has_no_fixed_issue_types() -> None:
    # Every Jira names its types itself ("Task", "Görev", ...): the list comes only from the
    # connected project, never from a fixed Task / Story / Bug list.
    html = TestClient(app).get("/admin/jira").text

    for fixed in ('value="Task"', 'value="Story"', 'value="Bug"'):
        assert fixed not in html
    assert "Save the connection to load the project" in html


def test_save_body_leaves_out_an_issue_type_that_was_not_picked() -> None:
    # Before the first save no type can be listed yet: the server then keeps its default.
    fields = {
        "site_url": " https://example-team.atlassian.net ",
        "account_email": " jira@example.com ",
        "project_key": " epi ",
        "issue_type": "",
        "api_token": "",
    }

    body = _admin_jira_js("connectionBody(a[0])", fields)
    picked = _admin_jira_js("connectionBody(a[0])", {**fields, "issue_type": "Görev"})
    with_token = _admin_jira_js("connectionBody(a[0])", {**fields, "api_token": " tok "})

    assert body == {
        "site_url": "https://example-team.atlassian.net",
        "account_email": "jira@example.com",
        "project_key": "EPI",
    }
    assert picked["issue_type"] == "Görev"
    assert with_token["api_token"] == "tok"


def test_issue_types_are_loaded_after_save_and_when_the_page_opens() -> None:
    # The list is filled from the connected Jira without pressing "Test connection": once after
    # saving and once on opening the page with a stored token (and still by the button).
    js_text = _ADMIN_JIRA_JS.read_text(encoding="utf-8")

    assert "async function runConnectionTest(" in js_text
    assert "await runConnectionTest(true)" in js_text  # after Save
    assert js_text.count("runConnectionTest()") >= 2  # button and page open


def test_test_banner_after_save_still_says_the_connection_was_saved() -> None:
    # The automatic test after Save replaces the "Connection saved" banner, so its own banner has
    # to say it; otherwise a failed test hides that the settings were stored.
    missing_type = {
        "ok": False,
        "message": "Issue type 'Task' was not found in project 'EPI'. Available: Epic, Story.",
        "issue_types": ["Epic", "Story"],
    }
    passed = {"ok": True, "message": "Connected to EPI (Story).", "issue_types": ["Story"]}

    after_save = _admin_jira_js("testBanner(a[0], a[1], a[2])", missing_type, False, True)
    passed_after_save = _admin_jira_js("testBanner(a[0], a[1], a[2])", passed, True, True)
    from_button = _admin_jira_js("testBanner(a[0], a[1], a[2])", missing_type, False, False)

    assert after_save[0] == "error"
    assert after_save[1].startswith("Connection saved.")
    assert "Pick one" in after_save[2]
    assert passed_after_save[0] == "success"
    assert passed_after_save[1].startswith("Connection saved.")
    assert from_button[1] == "Connection test failed."


def test_export_endpoint_enforces_auth_and_meeting_access_and_exports_approved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import jira

    meeting_id = uuid4()
    other_meeting_id = uuid4()
    owner_id = uuid4()
    stranger_id = uuid4()
    shared_viewer_id = uuid4()

    jira.reset_stub_export_store()
    client = TestClient(app)

    # Unauthenticated -> 401
    assert client.post(f"/api/meetings/{meeting_id}/export").status_code == 401

    # Configure Jira connection as Admin
    _as_user("Admin")
    client.put(
        "/api/jira/connection",
        json={
            "site_url": "https://example-team.atlassian.net",
            "account_email": "jira-export@example.com",
            "api_token": "tok-export",
            "project_key": "EPI",
            "issue_type": "Task",
        },
    )

    approved_item = jira.StubActionItemRecord(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Ship export",
        description="Implement inline export.",
        priority="High",
        state="approved",
        export_ref=uuid4(),
    )
    pending_item = jira.StubActionItemRecord(
        id=uuid4(),
        meeting_id=meeting_id,
        title="Draft item",
        description="Not approved yet.",
        priority="Low",
        state="pending",
        export_ref=uuid4(),
    )
    jira.seed_stub_meeting_for_export(
        meeting_id=meeting_id,
        owner_id=owner_id,
        items=[approved_item, pending_item],
        shared_user_ids={shared_viewer_id},
    )

    # Unshared Viewer -> 404 (CONTRACTS §2.5: access checked before write role)
    _as_user("Viewer")
    assert client.post(f"/api/meetings/{meeting_id}/export").status_code == 404

    # Shared Viewer -> 403 (FR-05: write=True blocked for Viewers with access)
    shared_viewer = SimpleNamespace(
        id=shared_viewer_id, email="viewer@example.com", role="Viewer"
    )
    app.dependency_overrides[jira.get_current_user] = lambda: shared_viewer
    assert client.post(f"/api/meetings/{meeting_id}/export").status_code == 403

    # Stranger Member (not owner, not shared) -> 404 (FR-44 / NFR-18)
    stranger = SimpleNamespace(id=stranger_id, email="stranger@example.com", role="Member")
    app.dependency_overrides[jira.get_current_user] = lambda: stranger
    assert client.post(f"/api/meetings/{meeting_id}/export").status_code == 404
    assert client.post(f"/api/meetings/{other_meeting_id}/export").status_code == 404

    # Owner Member exports approved item -> 200 with ExportItemResult list
    owner = SimpleNamespace(id=owner_id, email="owner@example.com", role="Member")
    app.dependency_overrides[jira.get_current_user] = lambda: owner

    res = client.post(f"/api/meetings/{meeting_id}/export")
    assert res.status_code == 200
    payload = res.json()
    assert len(payload["results"]) == 1
    assert payload["results"][0]["item_id"] == str(approved_item.id)
    assert payload["results"][0]["status"] == "created"
    assert payload["results"][0]["jira_issue_key"].startswith("EPI-")
    assert payload["results"][0]["error"] is None

    # Re-export reports already_exported
    res_again = client.post(f"/api/meetings/{meeting_id}/export")
    assert res_again.status_code == 200
    assert res_again.json()["results"][0]["status"] == "already_exported"
    assert (
        res_again.json()["results"][0]["jira_issue_key"]
        == payload["results"][0]["jira_issue_key"]
    )
    jira.reset_stub_export_store()


def test_export_endpoint_returns_400_when_jira_not_configured() -> None:
    from app.api import jira

    meeting_id = uuid4()
    owner_id = uuid4()
    jira.reset_stub_export_store()
    jira.seed_stub_meeting_for_export(meeting_id=meeting_id, owner_id=owner_id, items=[])

    owner = SimpleNamespace(id=owner_id, email="owner@example.com", role="Member")
    app.dependency_overrides[jira.get_current_user] = lambda: owner

    client = TestClient(app)
    res = client.post(f"/api/meetings/{meeting_id}/export")
    assert res.status_code == 400
    assert "not configured" in res.json()["detail"].lower()
    jira.reset_stub_export_store()

def test_missing_encryption_key_gives_a_clear_error_not_a_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api import jira
    from app.core.crypto import CryptoConfigError

    def _no_key(_: Any) -> Any:
        raise CryptoConfigError("JIRA_ENCRYPTION_KEY is not set")

    _as_user("Admin")
    client = TestClient(app)
    body = {
        "site_url": "https://example-team.atlassian.net",
        "account_email": "jira@example.com",
        "api_token": "secret-token",
        "project_key": "EPI",
    }
    assert client.put("/api/jira/connection", json=body).status_code == 200

    monkeypatch.setattr(jira, "encrypt_token", _no_key)
    monkeypatch.setattr(jira, "decrypt_token", _no_key)

    saved = client.put("/api/jira/connection", json=body)
    assert saved.status_code == 500
    assert "JIRA_ENCRYPTION_KEY" in saved.json()["detail"]
    assert "secret-token" not in saved.text

    tested = client.post("/api/jira/connection/test")
    assert tested.status_code == 500
    assert "JIRA_ENCRYPTION_KEY" in tested.json()["detail"]
