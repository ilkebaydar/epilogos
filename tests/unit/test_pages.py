"""WBS-3.1: every page route from CONTRACTS §2.6 renders its template inside base.html.
WBS-11.1: UI-01 login/register, UI-02 list, UI-03 upload, UI-04 progress, UI-08 users, UI-09 dialog.

Page behaviour lives in static/js; these tests check the server-rendered markup the scripts rely on,
plus the rule names in upload.js that AC-06 quotes (the clicking itself is not run in CI).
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

from app.core.config import get_settings
from app.main import app

MEETING = "00000000-0000-4000-8000-000000000001"

PAGES = [
    "/login",
    "/",
    "/upload",
    f"/meetings/{MEETING}/progress",
    f"/meetings/{MEETING}",
    "/admin/jira",
    "/admin/users",
]

client = TestClient(app)

JS_DIR = Path(__file__).resolve().parents[2] / "app" / "static" / "js"
UPLOAD_JS = JS_DIR / "upload.js"
NODE = shutil.which("node")


@pytest.mark.parametrize("path", PAGES)
def test_page_renders_html(path: str) -> None:
    res = client.get(path)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert "<html" in res.text
    assert "/static/js/api.js" in res.text
    assert "cdn.tailwindcss.com" in res.text


@pytest.mark.parametrize("path", PAGES[1:])
def test_app_pages_have_top_bar(path: str) -> None:
    html = client.get(path).text
    assert 'id="topbar"' in html
    assert 'id="mode-badge"' in html
    assert 'id="logout"' in html


def test_role_links_start_hidden() -> None:
    # Shown by topbar.js only after the role is known, so a Viewer never sees Upload flash.
    html = client.get("/").text
    for href in ("/upload", "/admin/users", "/admin/jira"):
        tag = html.split(f'<a href="{href}"', 1)[1].split(">", 1)[0]
        assert "hidden" in tag


def test_login_page_has_no_top_bar() -> None:
    # The login page must not call /api/auth/me (it would redirect to itself on 401).
    assert 'id="topbar"' not in client.get("/login").text


def test_mode_badge_shows_inference_mode() -> None:
    mode = get_settings().inference_mode
    assert f"{mode.capitalize()} mode" in client.get("/").text


def test_meeting_page_includes_review_partial() -> None:
    html = client.get(f"/meetings/{MEETING}").text
    assert 'id="review-tab"' in html
    assert MEETING in html


def test_invalid_meeting_id_is_not_found() -> None:
    assert client.get("/meetings/not-a-uuid").status_code in (404, 422)


# --- WBS-11.1 -------------------------------------------------------------------------------


class _Elements(HTMLParser):
    """Collects the attributes of every element, by id, and every script src."""

    def __init__(self) -> None:
        super().__init__()
        self.by_id: dict[str, dict[str, str | None]] = {}
        self.scripts: list[str] = []
        self.all: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        a["_tag"] = tag
        self.all.append((tag, a))
        if a.get("id"):
            self.by_id[a["id"]] = a
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])


def parse(path: str) -> _Elements:
    res = client.get(path)
    assert res.status_code == 200
    p = _Elements()
    p.feed(res.text)
    return p


def columns(p: _Elements) -> list[str]:
    """The data-col names of the table header cells, in order."""
    return [a["data-col"] or "" for tag, a in p.all if tag == "th" and "data-col" in a]


def test_login_page_ui01() -> None:
    p = parse("/login")
    assert "/static/js/login.js" in p.scripts
    assert p.by_id["login-email"]["type"] == "email"
    assert p.by_id["login-password"]["type"] == "password"
    assert "login-error" in p.by_id  # generic message, FR-06
    reg_pw = p.by_id["register-password"]
    assert reg_pw["type"] == "password" and reg_pw["minlength"] == "8"  # NFR-17
    assert "register-password-error" in p.by_id
    assert "new accounts get the role" in client.get("/login").text.lower()  # FR-01: Member


def test_meeting_list_ui02() -> None:
    p = parse("/")
    assert "/static/js/meetings.js" in p.scripts
    filters = [a.get("data-filter") for _, a in p.all if a.get("data-filter")]
    assert filters == ["all", "owned", "shared", "review"]  # "review": WBS-11.1 part C
    assert p.by_id["search"]["type"] == "search"
    assert "meetings-rows" in p.by_id
    assert "auto-refresh" in p.by_id
    upload = p.by_id["upload-button"]  # hidden for Viewers (FR-07)
    assert upload["data-hide-for"] == "Viewer" and "hidden" in upload
    # CONTRACTS §2.8 MeetingOut.action_item_count / decision_count fill the Items column.
    assert columns(p) == ["title", "meeting-date", "uploaded", "owner", "items", "status"]


def test_upload_page_ui03_limits_come_from_settings() -> None:
    p = parse("/upload")
    s = get_settings()
    form = p.by_id["upload-form"]
    assert form["data-max-upload-mb"] == str(s.max_upload_mb)
    assert form["data-max-duration-min"] == str(s.max_duration_min)
    assert p.by_id["file-input"]["accept"] == ".mp4,.mkv,.wav"
    title = p.by_id["title"]
    assert "required" in title and title["name"] == "title"  # FR-09
    assert p.by_id["meeting-date"]["type"] == "date"
    assert p.by_id["meeting-date"]["name"] == "meeting_date"
    assert "upload-progress" in p.by_id
    assert "/static/js/upload.js" in p.scripts


def test_upload_js_names_the_rules_as_in_ac06() -> None:
    # AC-06: the message names the rule "format", "file size" or "duration".
    rules = re.findall(r"rule: '([^']+)'", UPLOAD_JS.read_text(encoding="utf-8"))
    assert {"format", "file size", "duration"} <= set(rules)
    assert "size" not in rules


def test_upload_js_413_shows_server_detail_else_names_file_size() -> None:
    src = UPLOAD_JS.read_text(encoding="utf-8")
    branch = re.search(r"req\.status === 413\) \{(.*?)\n\s*\} else", src, re.DOTALL)
    assert branch, "no 413 branch in upload.js"
    code = branch.group(1)
    # The server's message ("Rejected by the file size rule: ...") wins when it sent a string.
    assert "typeof body.detail === 'string'" in code
    assert "body.detail" in code.replace("typeof body.detail", "")
    assert "Rejected — file size:" in code
    assert "Rejected — size:" not in code


def _page_with(monkeypatch: pytest.MonkeyPatch, path: str, mode: str, diarization_url: str) -> str:
    monkeypatch.setenv("INFERENCE_MODE", mode)
    monkeypatch.setenv("DIARIZATION_URL", diarization_url)
    monkeypatch.setenv("DIARIZATION_TOKEN", "test-token" if diarization_url else "")
    get_settings.cache_clear()
    try:
        return client.get(path).text
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize(
    ("mode", "diarization_url", "shown"),
    [
        ("local", "", True),
        ("cloud", "", False),  # FR-18: no speakers in cloud mode
        ("cloud", "https://gpu.example.org", True),  # remote speakers (WBS-12.4, #85, #88)
        ("stub", "", False),
    ],
)
def test_speaker_count_where_speakers_are_separated(
    monkeypatch: pytest.MonkeyPatch, mode: str, diarization_url: str, shown: bool
) -> None:
    html = _page_with(monkeypatch, "/upload", mode, diarization_url)
    p = _Elements()
    p.feed(html)
    assert ("speaker-count" in p.by_id) is shown
    if shown:
        field = p.by_id["speaker-count"]
        assert field["name"] == "speaker_count_hint" and field["type"] == "number"
    # The label no longer says the field is for local mode only.
    assert "local mode only" not in html


@pytest.mark.parametrize(
    ("mode", "diarization_url", "separated"),
    [
        ("local", "", True),
        ("stub", "", True),
        ("cloud", "", False),
        ("cloud", "https://gpu.example.org", True),
    ],
)
def test_upload_steps_say_whether_speakers_are_separated(
    monkeypatch: pytest.MonkeyPatch, mode: str, diarization_url: str, separated: bool
) -> None:
    html = _page_with(monkeypatch, "/upload", mode, diarization_url)
    step = re.search(r'<li data-step="diarizing">(.*?)</li>', html, re.DOTALL)
    assert step, "no diarizing step on the upload page"
    text = re.sub(r"<[^>]+>", "", step.group(1))
    assert "(local mode)" not in text
    if separated:
        assert "speakers are separated" in text
    else:
        assert "skipped" in text and "speakers are separated" not in text


def test_progress_page_ui04() -> None:
    p = parse(f"/meetings/{MEETING}/progress")
    assert p.by_id["progress"]["data-meeting-id"] == MEETING
    stages = [a["data-stage"] for _, a in p.all if a.get("data-stage")]
    assert stages == [
        "queued", "preprocessing", "transcribing", "diarizing", "masking", "extracting",
        "completed",
    ]
    # Which stages run comes from JobStatusOut.stages, not from the mode (cloud may diarize).
    diarizing = next(a for _, a in p.all if a.get("data-stage") == "diarizing")
    assert "data-local-only" not in diarizing
    assert "local mode only" not in client.get(f"/meetings/{MEETING}/progress").text
    for el in ("overall-progress", "attempt-info", "queued-panel", "failed-panel", "resubmit"):
        assert el in p.by_id
    assert p.by_id["resubmit"]["data-hide-for"] == "Viewer"  # FR-14: Admin or Member
    assert "/static/js/progress.js" in p.scripts
    # CONTRACTS §2.7: at most 4 attempts per stage; JobStatusOut.checkpoints per stage (FR-45).
    assert p.by_id["attempt-info"]["data-max-attempts"] == "4"
    with_checkpoint = [a["data-checkpoint"] for _, a in p.all if "data-checkpoint" in a]
    assert with_checkpoint == [
        "preprocessing", "transcribing", "diarizing", "masking", "extracting",
    ]


def test_users_page_ui08() -> None:
    p = parse("/admin/users")
    assert "users-rows" in p.by_id
    assert "role-confirm" in p.by_id and "hidden" in p.by_id["role-confirm"]
    assert "/static/js/admin_users.js" in p.scripts
    assert columns(p) == ["user", "role", "registered", "change"]  # UserOut.created_at


def test_share_dialog_ui09_on_meeting_page() -> None:
    p = parse(f"/meetings/{MEETING}")
    assert p.by_id["share-button"]["data-opens"] == "share-dialog"
    assert p.by_id["share-dialog"]["_tag"] == "dialog"
    assert p.by_id["share-email"]["type"] == "email"
    assert "share-list" in p.by_id
    danger = p.by_id["danger-zone"]  # only owner and Admins (FR-42, FR-43)
    assert "hidden" in danger
    for el in ("delete-recording", "delete-meeting"):
        assert el in p.by_id
    assert "/static/js/share_dialog.js" in p.scripts


# --- progress: the stages the job runs come from JobStatusOut.stages (ui.js, run in Node) -------

FIVE = ["preprocessing", "transcribing", "diarizing", "masking", "extracting"]
FOUR = ["preprocessing", "transcribing", "masking", "extracting"]


def ui_js(expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with ui.js loaded and ``args`` available as ``a``."""
    if NODE is None:
        pytest.skip("node is not installed")
    script = (
        "const vm = require('vm'), fs = require('fs');"
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(JS_DIR / 'ui.js'))}, 'utf8'));"
        f"const a = {json.dumps(args)};"
        f"const out = vm.runInThisContext('(a) => (' + {json.dumps(expression)} + ')')(a);"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [NODE, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize(
    ("status", "stages", "percent"),
    [
        ("transcribing", FOUR, 38),  # cloud without speakers: 4 stages
        ("transcribing", FIVE, 30),  # cloud with remote speakers, local, stub: 5 stages
        ("diarizing", FIVE, 50),
        ("masking", FOUR, 63),
        ("masking", FIVE, 70),
        ("completed", FOUR, 100),
        ("queued", FIVE, 0),
    ],
)
def test_progress_percent_counts_the_stages_the_job_runs(
    status: str, stages: list[str], percent: int
) -> None:
    assert ui_js("progressPercent(a[0], a[1])", status, stages) == percent


def test_progress_percent_without_stages_counts_all_five() -> None:
    # Only a bare status is known (the list before the job was fetched): a rough guess is enough.
    assert ui_js("progressPercent(a[0], undefined)", "masking") == 70


@pytest.mark.parametrize("script", ["progress.js", "meetings.js"])
def test_pages_pass_the_jobs_stages_not_the_mode(script: str) -> None:
    calls = re.findall(r"progressPercent\(([^)]*)\)", (JS_DIR / script).read_text(encoding="utf-8"))
    assert calls, f"{script} does not call progressPercent"
    for args in calls:
        assert args.split(",")[-1].strip().endswith(".stages"), args
        assert "inference_mode" not in args and "mode" not in args.split(",")[-1]


def test_progress_stepper_hides_only_the_stages_the_job_skips() -> None:
    src = (JS_DIR / "progress.js").read_text(encoding="utf-8")
    assert "localOnly" not in src and "local-only" not in src
    assert "job.stages" in src


def test_meeting_list_loads_the_job_of_every_running_meeting() -> None:
    # The list's progress bar needs JobStatusOut.stages; without the job it would count five
    # stages for a cloud job that skips diarizing (found in the browser check).
    src = (JS_DIR / "meetings.js").read_text(encoding="utf-8")
    which = re.search(r"\.filter\(\(m\) => ([^\n]*)\)\s*\.map\(\(m\) => fetchJob", src)
    assert which, "meetings.js does not pick the meetings whose job it loads"
    assert "isActive(m.job_status)" in which.group(1)
