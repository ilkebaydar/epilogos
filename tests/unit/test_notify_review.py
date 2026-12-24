"""WBS-11.1 notifications and "needs review" (UI redesign, part C).

When a job ends while the meeting list or that meeting's progress page is open, a toast (and, if
allowed, a browser notification) links to the meeting. The meeting list marks completed meetings that still have pending action
items, from GET /api/meetings/{id}/items (no API change). Pure helpers run in Node; the markup is
checked here and the behaviour in the browser.
"""

import json
import re
import subprocess

import pytest

from tests.unit.test_ui_polish import JS_DIR, NODE, classes, page, run_js, text_of

UI_JS = (JS_DIR / "ui.js").read_text(encoding="utf-8")
MEETINGS_JS = JS_DIR / "meetings.js"
PROGRESS_JS = JS_DIR / "progress.js"


# --- 13. toast and browser notification -------------------------------------------------------


def test_only_jobs_that_were_running_and_have_now_ended_are_reported() -> None:
    before = {"a": "transcribing", "b": "queued", "c": "completed", "d": "extracting",
              "e": "masking"}
    now = [
        {"id": "a", "job_status": "completed"},  # ended: report
        {"id": "b", "job_status": "failed"},  # ended: report
        {"id": "c", "job_status": "completed"},  # was already done
        {"id": "d", "job_status": "masking"},  # still running
        {"id": "f", "job_status": "completed"},  # new in the list: no "before"
    ]
    assert run_js(["ui.js"], "endedJobs(a[0], a[1]).map((m) => m.id)", before, now) == ["a", "b"]
    # The first load reports nothing (there is no "before").
    assert run_js(["ui.js"], "endedJobs(null, a[0])", now) == []


def test_toast_text_for_a_finished_and_a_failed_job() -> None:
    done = run_js(["ui.js"], "toastFor({ id: 'm1', title: 'Sprint 4 planning' }, "
                  "{ status: 'completed' })")
    assert done == {
        "kind": "ok",
        "title": "Sprint 4 planning is ready",
        "text": "Processing finished. The transcript and the items are waiting for your review.",
        "href": "/meetings/m1",
        "linkText": "Open meeting",
    }
    failed = run_js(["ui.js"], "toastFor({ id: 'm2', title: 'Deployment check' }, "
                    "{ status: 'failed', failed_stage: 'transcribing' })")
    assert failed == {
        "kind": "fail",
        "title": "Deployment check failed",
        "text": "Processing stopped at transcribing.",
        "href": "/meetings/m2/progress",
        "linkText": "See what happened",
    }
    unknown = run_js(["ui.js"], "toastFor({ id: 'm3', title: 'X' }, { status: 'failed' })")
    assert unknown["text"] == "Processing stopped."


def test_the_notify_button_follows_the_browser_permission() -> None:
    expr = "a.map(([p, s]) => notifyState(p, s))"
    states = run_js(["ui.js"], expr, ["default", True], ["granted", True], ["denied", True],
                    ["default", False])
    assert states == [
        {"button": True, "text": ""},
        {"button": False, "text": "Notifications are on. You get one when this job ends, while "
                                  "the meeting list or this meeting's progress page is open."},
        {"button": False, "text": "Notifications are blocked for this site in the browser "
                                  "settings."},
        {"button": False, "text": "This browser cannot show notifications."},
    ]


def test_ui_js_builds_the_toast_as_a_status_with_a_close_button() -> None:
    toast = UI_JS.split("function showToast(", 1)[1].split("\n}\n", 1)[0]
    assert "role: 'status'" in toast
    assert "'aria-label': 'Close'" in toast
    assert "ensureToastRegion()" in toast and "id: 'toast-region'" in UI_JS
    assert "innerHTML" not in UI_JS  # texts are never parsed as HTML
    notify = UI_JS.split("function browserNotify(", 1)[1].split("\n}\n", 1)[0]
    assert "Notification.permission === 'granted'" in notify


def test_progress_page_has_the_notify_button() -> None:
    _, p = page("/meetings/00000000-0000-4000-8000-000000000001/progress")
    row = p.by_id["notify-row"]
    assert "hidden" in row
    assert p.by_id["notify-me"]["_tag"] == "button"
    assert text_of(p, "notify-me") == "Notify me when it's done"
    assert p.by_id["notify-state"]["aria-live"] == "polite"


def test_progress_js_notifies_when_the_job_ends_while_the_page_is_open() -> None:
    src = PROGRESS_JS.read_text(encoding="utf-8")
    assert "Notification.requestPermission()" in src
    assert "showToast(toastFor(" in src and "browserNotify(" in src
    assert "notifyState(" in src


def test_meeting_list_notifies_when_a_job_ends() -> None:
    src = MEETINGS_JS.read_text(encoding="utf-8")
    assert "endedJobs(" in src
    assert "showToast(toastFor(" in src and "browserNotify(" in src


# --- 14. "needs review" in the meeting list ---------------------------------------------------


def test_pending_items_are_counted() -> None:
    items = [{"state": "pending"}, {"state": "approved"}, {"state": "pending"},
             {"state": "rejected"}, {"state": "exported"}]
    assert run_js(["ui.js"], "pendingCount(a[0])", items) == 2
    assert run_js(["ui.js"], "pendingCount([])") == 0


def test_only_completed_meetings_with_items_are_checked() -> None:
    cases = [
        {"job_status": "completed", "action_item_count": 3},
        {"job_status": "completed", "action_item_count": 0},
        {"job_status": "completed"},
        {"job_status": "extracting", "action_item_count": 2},
        {"job_status": "failed", "action_item_count": 1},
    ]
    assert run_js(["ui.js"], "a.map(needsItemsCheck)", *cases) == [
        True, False, False, False, False,
    ]


def test_the_summary_line_under_the_heading() -> None:
    assert run_js(["ui.js"], "[reviewSummary(0), reviewSummary(1), reviewSummary(2)]") == [
        "",
        "1 meeting has items waiting for your review.",
        "2 meetings have items waiting for your review.",
    ]


def test_meeting_list_has_the_needs_review_tab_and_summary() -> None:
    html, p = page("/")
    tab = next(a for t, a in p.tags if a.get("data-filter") == "review")
    assert tab["_tag"] == "button" and tab["role"] == "tab"
    assert "Needs review" in html.split('data-filter="review"', 1)[1].split("</button>", 1)[0]
    assert 'data-count="review"' in html
    summary = p.by_id["review-summary"]
    assert "hidden" in summary
    assert {"font-semibold", "text-brand-700"} <= classes(summary)
    # Under the heading, before the table.
    assert html.index('id="list-subtitle"') < html.index('id="review-summary"') \
        < html.index('id="meetings-rows"')


def test_meeting_list_loads_each_meetings_items_once_in_parallel() -> None:
    src = MEETINGS_JS.read_text(encoding="utf-8")
    assert re.search(r"apiFetch\(`/api/meetings/\$\{m\.id\}/items`, \{ signal \}\)", src)
    assert "needsItemsCheck" in src and "loadPendingCount(" in src
    pending = src.split("function loadPending(", 1)[1].split("\n  }\n", 1)[0]
    # Known counts are kept until the list is shown again; one request per meeting at a time.
    assert "pendingKnown.has(m.id)" in pending and "itemsInFlight.has(m.id)" in pending


def test_a_meeting_that_needs_review_is_marked_for_eyes_and_screen_readers() -> None:
    src = MEETINGS_JS.read_text(encoding="utf-8")
    for part in ("bg-[#FDF5F7]", "font-bold", "(needs review)", "sr-only", "to review",
                 "bg-[#D92D4A]"):
        assert part in src, part


# --- review points (Gemini, checked) ----------------------------------------------------------


def test_the_toast_is_in_the_page_before_its_text_so_screen_readers_announce_it() -> None:
    toast = UI_JS.split("function showToast(", 1)[1].split("\n}\n", 1)[0]
    assert toast.index("region.append(toast)") < toast.index("setTimeout(")
    assert "function ensureToastRegion(" in UI_JS
    assert "break-words" in toast  # long titles wrap instead of covering the close button
    assert "max-h-[calc(100vh-2rem)]" in UI_JS and "overflow-y-auto" in UI_JS


def test_closing_a_toast_keeps_the_keyboard_focus_on_the_page() -> None:
    toast = UI_JS.split("function showToast(", 1)[1].split("\n}\n", 1)[0]
    closing = toast.split("close.addEventListener('click'", 1)[1].split("});", 1)[0]
    assert ".focus(" in closing and "toast.remove()" in closing


def test_the_list_is_shown_before_the_pending_counts_arrive() -> None:
    src = MEETINGS_JS.read_text(encoding="utf-8")
    load = src.split("async function load()", 1)[1]
    assert load.index("render();") < load.index("loadPending(")


def test_viewers_get_no_needs_review_tab_and_wrapped_tabs_keep_apart() -> None:
    html, p = page("/")
    tab = next(a for t, a in p.tags if a.get("data-filter") == "review")
    assert tab["data-hide-for"] == "Viewer"
    tablist = html.split('role="tablist"', 1)[0].rsplit("<div", 1)[1]
    assert "gap-y-2" in tablist


def test_allowing_notifications_keeps_the_focus_and_only_final_statuses_count() -> None:
    _, p = page("/meetings/00000000-0000-4000-8000-000000000001/progress")
    assert p.by_id["notify-state"]["tabindex"] == "-1"
    src = PROGRESS_JS.read_text(encoding="utf-8")
    end = src.split("function announceEnd(job)", 1)[1].split("\n  }\n", 1)[0]
    assert "FINAL_STATUSES.includes(job.status)" in end
    click = src.split("$('notify-me').addEventListener('click'", 1)[1].split("});", 1)[0]
    assert "$('notify-state').focus()" in click


# --- review points (Furkan, PR #101) ----------------------------------------------------------


def run_js_async(files: list[str], expression: str) -> object:
    """Like run_js, but waits for the promise ``expression`` gives."""
    if NODE is None:
        pytest.skip("node is not installed")
    loads = "".join(
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(JS_DIR / f))}, 'utf8'));"
        for f in files
    )
    script = (
        "const vm = require('vm'), fs = require('fs');"
        + loads
        + f"Promise.resolve(vm.runInThisContext({json.dumps(expression)}))"
        ".then((out) => process.stdout.write(JSON.stringify(out === undefined ? null : out)));"
    )
    done = subprocess.run(
        [NODE, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# A fake GET /api/meetings/{id}/items: `answers` are given one per call (an Error is thrown),
# the waits between attempts are recorded instead of slept.
FAKE_ITEMS = """
(async () => {{
  const answers = {answers};
  const calls = [], waits = [];
  const fetchItems = (signal) => {{
    calls.push(signal instanceof AbortSignal);
    const a = answers[Math.min(calls.length, answers.length) - 1];
    if (a === 'hang') {{
      return new Promise((_, reject) => signal.addEventListener('abort',
        () => reject(new DOMException('The operation was aborted.', 'AbortError'))));
    }}
    if (a.error) return Promise.reject(new Error(a.error));
    return Promise.resolve({{ ok: a.status < 300, status: a.status,
      json: () => Promise.resolve(a.items || []) }});
  }};
  let out;
  try {{
    out = await loadPendingCount(fetchItems, {{ timeoutMs: {timeout},
      sleep: (ms) => {{ waits.push(ms); return Promise.resolve(); }} }});
  }} catch (err) {{
    out = {{ thrown: err.message }};
  }}
  return {{ out, calls: calls.length, signals: calls.every(Boolean), waits }};
}})()
"""


def fake_items(answers: list[object], timeout: int = 10000) -> object:
    return run_js_async(["ui.js"], FAKE_ITEMS.format(answers=json.dumps(answers), timeout=timeout))


def test_a_failed_items_request_is_tried_three_more_times_with_longer_waits() -> None:
    # 4. A server error: three retries after 1, 2 and 4 s, then the error is reported.
    assert fake_items([{"status": 500}]) == {
        "out": {"failed": True}, "calls": 4, "signals": True, "waits": [1000, 2000, 4000],
    }


def test_the_items_arrive_once_a_retry_works() -> None:
    pending = [{"state": "pending"}, {"state": "approved"}, {"state": "pending"}]
    answers = [{"error": "Failed to fetch"}, {"status": 503}, {"status": 200, "items": pending}]
    assert fake_items(answers) == {
        "out": {"count": 2}, "calls": 3, "signals": True, "waits": [1000, 2000],
    }


def test_no_access_and_gone_are_answers_and_a_bad_request_is_not_retried() -> None:
    for status, out in ((403, {"count": 0}), (404, {"count": 0}), (422, {"failed": True})):
        assert fake_items([{"status": status}]) == {
            "out": out, "calls": 1, "signals": True, "waits": [],
        }, status
    # Too many requests is tried again.
    assert fake_items([{"status": 429}, {"status": 200, "items": [{"state": "pending"}]}]) == {
        "out": {"count": 1}, "calls": 2, "signals": True, "waits": [1000],
    }


def test_a_redirect_to_the_login_page_is_not_retried() -> None:
    result = fake_items([{"error": "Not logged in"}])
    assert result["out"] == {"thrown": "Not logged in"} and result["calls"] == 1


def test_a_hanging_items_request_times_out_and_is_retried() -> None:
    # 2. A request that never answers is aborted after the timeout (10 s in the page).
    assert run_js(["ui.js"], "ITEMS_TIMEOUT_MS") == 10000
    assert fake_items(["hang"], timeout=30) == {
        "out": {"failed": True}, "calls": 4, "signals": True, "waits": [1000, 2000, 4000],
    }


def test_the_list_says_when_review_marks_could_not_be_loaded() -> None:
    assert run_js(["ui.js"], "[itemsError(0), itemsError(1), itemsError(2)]") == [
        "",
        "The review marks of 1 meeting could not be loaded. Reload the page to try again.",
        "The review marks of 2 meetings could not be loaded. Reload the page to try again.",
    ]
    html, p = page("/")
    error = p.by_id["review-error"]
    # Always in the page (empty when all is well), so screen readers announce the text.
    assert "hidden" not in error and error["role"] == "status"
    assert html.index('id="review-summary"') < html.index('id="review-error"') \
        < html.index('id="meetings-rows"')
    src = MEETINGS_JS.read_text(encoding="utf-8")
    assert "itemsError(" in src and "itemsFailed" in src
    assert "$('review-error').hidden" not in src


def test_a_meeting_whose_retries_are_used_up_waits_for_the_user_to_come_back() -> None:
    # 4. No new round of retries on every poll; the old mark is not shown as if it were current.
    src = MEETINGS_JS.read_text(encoding="utf-8")
    pending = src.split("function loadPending(", 1)[1].split("\n  }\n", 1)[0]
    failed = pending.split("if (result.failed) {", 1)[1].split("}", 1)[0]
    assert "itemsFailed.add(m.id)" in failed and "pendingKnown.add(m.id)" in failed
    assert "pending.delete(m.id)" in failed


def test_an_answer_asked_before_the_user_came_back_is_not_kept() -> None:
    # 1. A request that started before refresh() may hold the old count: it is asked again.
    src = MEETINGS_JS.read_text(encoding="utf-8")
    refresh = src.split("function refresh()", 1)[1].split("\n  }\n", 1)[0]
    assert "pendingRound += 1" in refresh
    assert "Date.now() - lastRefresh < 300" in refresh  # pageshow + visibilitychange count once
    pending = src.split("function loadPending(", 1)[1].split("\n  }\n", 1)[0]
    assert "const round = pendingRound" in pending
    assert "round !== pendingRound" in pending


def test_the_next_poll_does_not_wait_for_the_items() -> None:
    # 2. load() schedules the next poll without waiting for the review counts.
    src = MEETINGS_JS.read_text(encoding="utf-8")
    load = src.split("async function load()", 1)[1].split("\n  }\n", 1)[0]
    assert "await loadPending" not in load
    assert load.index("loadPending(") < load.index("schedule(")


def test_back_to_the_list_loads_the_review_counts_again_without_a_second_poll() -> None:
    # 1. Back (back/forward cache) or back to the tab: forget the counts and load again.
    src = MEETINGS_JS.read_text(encoding="utf-8")
    assert re.search(r"addEventListener\('pageshow', \(e\) => \{\s*if \(e\.persisted\) refresh\(\)",
                     src)
    assert re.search(r"addEventListener\('visibilitychange', \(\) => \{\s*"
                     r"if \(document\.visibilityState === 'visible'\) refresh\(\)", src)
    refresh = src.split("function refresh()", 1)[1].split("\n  }\n", 1)[0]
    assert "pendingKnown.clear()" in refresh and "load()" in refresh
    assert "setTimeout(" not in refresh and "schedule(" not in refresh
    # load() takes over the one poll: it stops the waiting timer and outdates older loads.
    load = src.split("async function load()", 1)[1]
    assert load.index("++loadSeq") < load.index("clearTimeout(timer)") < load.index("apiFetch(")
