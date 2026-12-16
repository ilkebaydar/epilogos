"""WBS-9.2: UI-06 review and export tab (`partials/review.html` + `static/js/review.js`).

The markup is checked through the page route. The rules in review.js (which buttons a state has, what
an edit sends, who is suggested as assignee, what the export banner says) are plain functions without
DOM access; they run in Node when it is installed (GitHub's runners have it) and are skipped otherwise.
"""

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app

MEETING = "00000000-0000-4000-8000-000000000001"
REVIEW_JS = Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "review.js"
NODE = shutil.which("node")

client = TestClient(app)


# --- markup ---------------------------------------------------------------------------------


class _Elements(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.by_id: dict[str, dict[str, str | None]] = {}
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.by_id[a["id"]] = a
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])


@pytest.fixture(scope="module")
def page() -> _Elements:
    res = client.get(f"/meetings/{MEETING}")
    assert res.status_code == 200
    parser = _Elements()
    parser.feed(res.text)
    return parser


def test_items_and_decisions_are_separate_lists(page: _Elements) -> None:  # AC-18, FR-25
    assert "review-items" in page.by_id
    assert "review-decisions" in page.by_id
    assert "/static/js/review.js" in page.scripts


def test_decisions_are_marked_as_not_exported() -> None:  # AC-18, FR-28
    html = client.get(f"/meetings/{MEETING}").text
    decisions = html.split('id="review-decisions-panel"', 1)[1].split("</aside>", 1)[0]
    assert "Not exported to Jira" in decisions
    assert "<button" not in decisions and "<input" not in decisions


def test_export_button_is_hidden_for_viewers_and_starts_disabled(page: _Elements) -> None:  # FR-05
    button = page.by_id["review-export"]
    assert button["data-hide-for"] == "Viewer"
    assert "hidden" in button and "disabled" in button


def test_result_banner_starts_hidden_and_is_announced(page: _Elements) -> None:
    banner = page.by_id["review-result"]
    assert "hidden" in banner and banner["role"] == "status"
    assert "hidden" in page.by_id["review-error"]
    assert page.by_id["review-error"]["role"] == "alert"


def test_script_never_parses_api_data_as_html() -> None:
    src = REVIEW_JS.read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write", src)


# --- rules in review.js, run in Node --------------------------------------------------------


def js(expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with review.js loaded and ``args`` available as ``a``."""
    if NODE is None:
        pytest.skip("node is not installed")
    script = (
        "const vm = require('vm'), fs = require('fs');"
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(REVIEW_JS))}, 'utf8'));"
        f"const a = {json.dumps(args)};"
        f"const out = vm.runInThisContext('(a) => (' + {json.dumps(expression)} + ')')(a);"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [NODE, "-e", script],
        capture_output=True, check=False, encoding="utf-8", timeout=30,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def item(**values: Any) -> dict[str, Any]:
    base = {
        "id": "i1", "title": "Update Redis", "description": "Staging only", "priority": "High",
        "assignee_name": "Speaker 2", "jira_account_id": None, "parent_issue_key": None,
        "state": "pending", "jira_issue_key": None,
    }
    return base | values


@pytest.mark.parametrize(
    ("state", "actions"),
    [
        ("pending", ["edit", "reject", "approve"]),
        ("approved", ["edit", "reject"]),
        ("rejected", ["approve"]),  # undoes a mis-click on Reject
        ("exported", []),  # AC-51
    ],
)
def test_actions_per_state(state: str, actions: list[str]) -> None:  # AC-19, AC-20, FR-27
    assert js("reviewActions(a[0], 'Member')", state) == actions
    assert js("reviewActions(a[0], 'Admin')", state) == actions
    assert js("reviewActions(a[0], 'Viewer')", state) == []  # FR-05


def test_no_actions_while_the_role_is_unknown() -> None:
    assert js("reviewActions('pending', undefined)") == []


def test_state_counts() -> None:
    items = [item(state=s) for s in ("approved", "pending", "approved", "rejected")]
    assert js("countStates(a[0])", items) == {
        "exported": 0, "approved": 2, "pending": 1, "rejected": 1,
    }


@pytest.mark.parametrize(
    ("count", "label"),
    [
        (0, "No approved items to export"),
        (1, "Export 1 approved item to Jira"),
        (2, "Export 2 approved items to Jira"),
    ],
)
def test_export_label(count: int, label: str) -> None:  # AC-23
    assert js("exportLabel(a[0])", count) == label


def test_edit_sends_only_changed_fields() -> None:
    draft = {"title": "  Update Redis ", "description": "All stages", "priority": "High"}
    assert js("changedFields(a[0], a[1])", item(), draft) == {"description": "All stages"}


def test_edit_without_changes_sends_nothing() -> None:
    # An empty PATCH would still set an approved item back to pending (FR-27).
    draft = {"title": "Update Redis", "description": "Staging only", "parent_issue_key": ""}
    assert js("changedFields(a[0], a[1])", item(state="approved"), draft) == {}


def test_clearing_a_field_sends_null() -> None:
    linked = item(jira_account_id="acc-1", assignee_name="Furkan K.", parent_issue_key="EPI-12")
    draft = {"jira_account_id": None, "assignee_name": None, "parent_issue_key": ""}
    assert js("changedFields(a[0], a[1])", linked, draft) == {
        "jira_account_id": None, "assignee_name": None, "parent_issue_key": None,
    }


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", {"ok": True, "key": None}),  # no parent: a task (AC-46)
        (" epi-12 ", {"ok": True, "key": "EPI-12"}),  # sub-task (AC-47)
        ("A2_B-7", {"ok": True, "key": "A2_B-7"}),
        ("EPI", {"ok": False, "key": None}),
        ("EPI-0", {"ok": False, "key": None}),
        ("EPI-12 Queue", {"ok": False, "key": None}),
        ("A" * 31 + "-12", {"ok": False, "key": None}),  # column is varchar(32)
    ],
)
def test_parent_issue_key(text: str, expected: dict[str, Any]) -> None:
    assert js("parseParentKey(a[0])", text) == expected


@pytest.mark.parametrize(
    ("spoken", "display", "match"),
    [
        ("Furkan K.", "Furkan K.", True),
        ("Furkan", "Furkan Kaya", True),
        ("furkan k", "Furkan Kaya", True),
        ("Elif Yilmaz", "Elif Yılmaz", True),
        ("İlke", "Ilke Baydar", True),
        ("Furkan K.", "Furkan Demir", False),
        ("Fur", "Furkan Demir", False),  # a first name must match in full
        ("Speaker 2", "Speaker 2", False),  # generated label, not a name
        ("", "Furkan Demir", False),
        (None, "Furkan Demir", False),
    ],
)
def test_assignee_suggestions(spoken: str | None, display: str, match: bool) -> None:  # FR-33
    assert js("matchesSpokenName(a[0], a[1])", spoken, display) is match


@pytest.mark.parametrize(
    ("spoken", "query"),
    [("Furkan K.", "Furkan"), ("Speaker 3", ""), (None, ""), ("  ", "")],
)
def test_first_search_uses_the_first_name(spoken: str | None, query: str) -> None:
    # Jira matches prefixes of the full name, so "Furkan K." would not find "Furkan Kaya".
    assert js("spokenNameQuery(a[0])", spoken) == query


def test_unlinked_assignee_is_shown_as_unassigned_in_jira() -> None:  # AC-24
    assert js("assigneeNote(a[0])", item()) == "No Jira user chosen: exported unassigned."
    assert js("assigneeNote(a[0])", item(jira_account_id="acc-1")) == ""
    assert js("assigneeNote(a[0])", item(assignee_name=None)) == ""


def test_export_summary_lists_new_keys_and_failed_items() -> None:  # AC-23, AC-25, AC-26
    items = [item(id="i1"), item(id="i2", title="Add retry metrics"), item(id="i3")]
    results = [
        {"item_id": "i1", "status": "created", "jira_issue_key": "EPI-34", "error": None},
        {"item_id": "i2", "status": "failed", "jira_issue_key": None, "error": "HTTP 503."},
        {"item_id": "i3", "status": "already_exported", "jira_issue_key": "EPI-1", "error": None},
    ]
    assert js("summarizeExport(a[0], a[1])", results, items) == {
        "created": ["EPI-34"],
        "failed": [{"title": "Add retry metrics", "error": "HTTP 503"}],
    }


@pytest.mark.parametrize(
    ("site", "url"),
    [
        ("https://epi.atlassian.net/", "https://epi.atlassian.net/browse/EPI-34"),
        ("", None),  # only Admins may read the site URL; others see the key as text
        ("javascript:alert(1)//", None),
    ],
)
def test_issue_link(site: str, url: str | None) -> None:  # FR-34
    assert js("issueUrl(a[0], 'EPI-34')", site) == url
