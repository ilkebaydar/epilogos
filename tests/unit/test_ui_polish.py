"""WBS-11.1 UI polish: one look for every page (brand colors, fonts, logo, top bar, footer).

Checks the server-rendered markup and the small pure helpers in static/js (run in Node). How the
pages look is checked in the browser; these tests keep the ids, texts and rules the look relies on.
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
APP_PAGES = [
    "/",
    "/upload",
    f"/meetings/{MEETING}/progress",
    f"/meetings/{MEETING}",
    "/admin/jira",
    "/admin/users",
]
ALL_PAGES = ["/login", *APP_PAGES]

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "app" / "static"
JS_DIR = STATIC / "js"
TEMPLATES = ROOT / "app" / "templates"
NODE = shutil.which("node")

client = TestClient(app)


class _Page(HTMLParser):
    """Every start tag with its attributes, plus the text inside each element with an id."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.by_id: dict[str, dict[str, str]] = {}
        self._open: list[tuple[str, str | None]] = []
        self.text_by_id: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        a["_tag"] = tag
        self.tags.append((tag, a))
        if a.get("id"):
            self.by_id[a["id"]] = a
            self.text_by_id.setdefault(a["id"], "")
        if tag not in ("img", "input", "link", "meta", "br", "hr", "source", "path", "line",
                       "rect", "circle"):
            self._open.append((tag, a.get("id")))

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i][0] == tag:
                del self._open[i:]
                break

    def handle_data(self, data: str) -> None:
        for _, open_id in self._open:
            if open_id:
                self.text_by_id[open_id] += data


def page(path: str) -> tuple[str, _Page]:
    res = client.get(path)
    assert res.status_code == 200
    p = _Page()
    p.feed(res.text)
    return res.text, p


def classes(attrs: dict[str, str]) -> set[str]:
    return set(attrs.get("class", "").split())


def text_of(p: _Page, element_id: str) -> str:
    return " ".join(p.text_by_id[element_id].split())


def run_js(files: list[str], expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with ``files`` (from static/js) loaded and ``args`` as ``a``."""
    if NODE is None:
        pytest.skip("node is not installed")
    loads = "".join(
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(JS_DIR / f))}, 'utf8'));"
        for f in files
    )
    script = (
        "const vm = require('vm'), fs = require('fs');"
        + loads
        + f"const a = {json.dumps(args)};"
        f"const out = vm.runInThisContext('(a) => (' + {json.dumps(expression)} + ')')(a);"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [NODE, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# --- base.html: favicon, fonts, brand colors ------------------------------------------------


@pytest.mark.parametrize("path", ALL_PAGES)
def test_every_page_has_the_favicon(path: str) -> None:
    html, _ = page(path)
    assert '<link rel="icon" href="/static/img/favicon.svg" type="image/svg+xml">' in html


@pytest.mark.parametrize("path", ALL_PAGES)
def test_fonts_are_self_hosted_not_loaded_from_google(path: str) -> None:
    # Team decision: no request to Google (visitor IPs), the fonts are OFL and served by us.
    html, _ = page(path)
    assert "fonts.googleapis.com" not in html and "fonts.gstatic.com" not in html
    for font in (
        "inter-latin-400-normal", "inter-latin-500-normal", "inter-latin-600-normal",
        "poppins-latin-500-normal", "poppins-latin-600-normal",
        "inter-latin-ext-400-normal", "poppins-latin-ext-600-normal",  # Turkish letters
    ):
        assert f"/static/fonts/{font}.woff2" in html, font


def test_logo_and_font_files_are_served() -> None:
    for name in ("logo.svg", "logo-dark.svg", "logo-mark.svg", "favicon.svg"):
        res = client.get(f"/static/img/{name}")
        assert res.status_code == 200 and res.content.lstrip().startswith(b"<svg"), name
    for weight in ("400", "500", "600"):
        assert client.get(f"/static/fonts/inter-latin-{weight}-normal.woff2").status_code == 200
    for weight in ("500", "600"):
        assert client.get(f"/static/fonts/poppins-latin-{weight}-normal.woff2").status_code == 200
    # The OFL asks for the licence to travel with the fonts.
    for licence in ("Inter-OFL.txt", "Poppins-OFL.txt"):
        assert "SIL Open Font License" in (STATIC / "fonts" / licence).read_text(encoding="utf-8")


def test_tailwind_config_has_the_brand_colors_after_the_cdn() -> None:
    html, _ = page("/")
    cdn = html.index("cdn.tailwindcss.com")
    config = html.index("tailwind.config")
    assert cdn < config  # the CDN script defines `tailwind`; the config must come after it
    block = html[config : html.index("</script>", config)]
    for shade, hex_ in {
        "50": "#FBF1F3", "100": "#F5DCE1", "200": "#E3C3CA", "600": "#A3223A",
        "700": "#8C1A2E", "800": "#6E1426", "900": "#4F0E1B",
    }.items():
        assert re.search(rf"{shade}:\s*'{hex_}'", block), shade
    assert re.search(r"ink:\s*'#1C1517'", block)
    assert re.search(r"sans:\s*\[\s*'Inter'", block)
    assert re.search(r"display:\s*\[\s*'Poppins'", block)


@pytest.mark.parametrize("path", APP_PAGES)
def test_body_is_a_flex_column_on_the_ground_color(path: str) -> None:
    _, p = page(path)
    body = next(a for tag, a in p.tags if tag == "body")
    assert {"flex", "min-h-screen", "flex-col", "bg-[#FAF8F7]", "text-ink"} <= classes(body)


@pytest.mark.parametrize("path", ALL_PAGES)
def test_page_headings_use_the_display_font(path: str) -> None:
    _, p = page(path)
    headings = [a for tag, a in p.tags if tag in ("h1", "h2")]
    assert headings
    for a in headings:
        assert {"font-display", "font-semibold", "tracking-tight"} <= classes(a), a


def test_no_indigo_or_slate_classes_are_left() -> None:
    files = [*TEMPLATES.rglob("*.html"), *JS_DIR.glob("*.js")]
    left = [
        f"{f.name}: {m.group(0)}"
        for f in files
        for m in re.finditer(r"\b(?:indigo|slate)-\d{2,3}\b", f.read_text(encoding="utf-8"))
    ]
    assert left == []


# --- top bar ----------------------------------------------------------------------------------


def test_top_bar_shows_the_logo_and_a_brand_avatar() -> None:
    _, p = page("/")
    logo = next(a for tag, a in p.tags if tag == "img" and a.get("src") == "/static/img/logo.svg")
    assert logo["alt"] == "Epilogos" and "h-[30px]" in classes(logo)
    assert {"bg-brand-700", "text-white"} <= classes(p.by_id["user-avatar"])


NAV = {"/": "Meetings", "/upload": "Upload", "/admin/users": "Users", "/admin/jira": "Jira"}


@pytest.mark.parametrize("path", ["/", "/upload", "/admin/users", "/admin/jira"])
def test_nav_links_have_an_icon_and_the_active_one_is_marked(path: str) -> None:
    html, _ = page(path)
    nav = html[html.index('<nav aria-label="Main"') : html.index("</nav>", html.index("<header"))]
    for href, label in NAV.items():
        link = re.search(rf'<a href="{re.escape(href)}"[^>]*>(.*?)</a>', nav, re.DOTALL)
        assert link, href
        assert "<svg" in link.group(1) and 'aria-hidden="true"' in link.group(1)
        assert label in re.sub(r"<[^>]+>", "", link.group(1))
        tag = link.group(0).split(">", 1)[0]
        if href == path:
            assert 'aria-current="page"' in tag
            assert all(c in tag for c in ("bg-brand-50", "text-brand-700", "border-brand-200"))
        else:
            assert "aria-current" not in tag and "bg-brand-50" not in tag
        assert all(c in tag for c in ("text-[15px]", "font-semibold", "h-[42px]"))


def test_mode_is_a_quiet_label_not_a_chip() -> None:
    _, p = page("/")
    badge = p.by_id["mode-badge"]
    mode = get_settings().inference_mode.capitalize()
    assert {"text-sm", "text-stone-500"} <= classes(badge)
    assert not {"rounded-full", "bg-amber-100", "bg-sky-100", "bg-emerald-100"} & classes(badge)
    assert badge["title"] == f"{mode} mode"
    assert text_of(p, "mode-badge") == f"{mode} mode"  # visible "Stub" + screen-reader " mode"
    assert "data-only-for" not in badge and "data-hide-for" not in badge  # every role sees it


# --- footer -----------------------------------------------------------------------------------


@pytest.mark.parametrize("path", APP_PAGES)
def test_app_pages_have_the_footer(path: str) -> None:
    html, p = page(path)
    assert p.by_id["footer"]["_tag"] == "footer"
    text = text_of(p, "footer")
    assert "© 2026 Epilogos · BLG 411E, Team 4 Bytes, İTÜ" in text
    assert "v1.0.0" in text
    assert re.search(r'<a [^>]*data-open-privacy[^>]*>Privacy notice \(KVKK\)</a>', html)
    assert re.search(
        r'<a href="https://github\.com/ilkebaydar/epilogos"[^>]*>Source on GitHub</a>', html
    )
    assert any(tag == "img" and a.get("src") == "/static/img/logo-mark.svg" for tag, a in p.tags)


def test_login_page_has_no_footer() -> None:
    _, p = page("/login")
    assert "footer" not in p.by_id


# --- login (UI-01) ----------------------------------------------------------------------------

STEPS = [
    ("Upload the recording", "When the meeting ends, drop in the video. That is all you do."),
    ("Epilogos listens for you",
     "It writes down who said what, and hides passwords, keys and e-mail addresses."),
    ("Tasks and decisions, found",
     "Action items become Jira tasks. Every decision is listed beside them."),
    ("Review and send to Jira", "Check them over, then send them to Jira in one click."),
]


def test_login_has_a_dark_story_panel_beside_the_form() -> None:
    html, p = page("/login")
    assert "lg:grid-cols-2" in classes(p.by_id["login-layout"])
    story = p.by_id["login-story"]
    assert "bg-ink" in classes(story)
    logo = next(a for tag, a in p.tags if tag == "img" and a.get("src") == "/static/img/logo-dark.svg")
    assert "h-11" in classes(logo)
    text = text_of(p, "login-story")
    assert "Your meeting is over. Epilogos takes it from here." in text
    for title, body in STEPS:
        assert title in text and body in text
    steps = [a for tag, a in p.tags if tag == "li" and "data-login-step" in a]
    assert len(steps) == 4
    panel = html[html.index('id="login-story"') : html.index('id="login-column"')]
    assert "<svg" not in panel and panel.count("<img") == 1  # the logo, no decorative graphic


def test_login_form_column_says_welcome_back() -> None:
    _, p = page("/login")
    assert "max-w-md" in classes(p.by_id["login-column"])
    assert "Welcome back" in text_of(p, "login-column")
    for kept in ("login-form", "register-form", "login-email", "register-password"):
        assert kept in p.by_id


# --- upload (UI-03) ---------------------------------------------------------------------------


def test_drop_hint_names_the_limits_from_the_settings() -> None:
    # The server's limits (MAX_UPLOAD_MB, MAX_DURATION_MIN) decide what the page promises.
    _, p = page("/upload")
    s = get_settings()
    size = f"{s.max_upload_mb // 1024} GB" if s.max_upload_mb % 1024 == 0 else f"{s.max_upload_mb} MB"
    assert text_of(p, "drop-hint") == f"MP4, MKV or WAV · up to {size} and {s.max_duration_min} minutes"


def test_several_dropped_files_keep_the_last_one_with_a_note() -> None:
    assert run_js(["ui.js"], "droppedFilesNote(1)") == ""
    assert run_js(["ui.js"], "droppedFilesNote(3)") == (
        "One recording at a time. You dropped 3 files, so we kept the last one. "
        "Upload the others one by one."
    )
    src = (JS_DIR / "upload.js").read_text(encoding="utf-8")
    assert "droppedFilesNote(" in src
    assert "rule: 'one file'" not in src  # the extra files are not rejected one by one any more
    _, p = page("/upload")
    note = p.by_id["drop-note"]
    assert "hidden" in note and note["role"] == "status"
    assert {"bg-amber-50", "border-amber-200"} <= classes(note)


def test_speaker_field_asks_how_many_people_spoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "local")
    get_settings.cache_clear()
    try:
        _, p = page("/upload")
    finally:
        get_settings.cache_clear()
    field = p.by_id["speaker-count"]
    assert field["name"] == "speaker_count_hint"
    label = next(a for tag, a in p.tags if tag == "label" and a.get("for") == "speaker-count")
    assert label["id"] == "speaker-count-label"
    assert text_of(p, "speaker-count-label") == "How many people spoke? (optional)"
    assert text_of(p, "speaker-count-tip") == (
        "Tip: with the right number, speakers are separated more accurately and the transcript "
        "shows who said what more reliably."
    )


@pytest.mark.parametrize("path", ["/upload", "/login"])
def test_inputs_use_the_field_style(path: str) -> None:
    _, p = page(path)
    fields = [a for tag, a in p.tags if tag == "input" and a.get("type") in ("text", "email",
                                                                              "password", "date")]
    assert fields
    for a in fields:
        assert {"h-12", "rounded-[10px]", "border-stone-300"} <= classes(a), a.get("id")


# --- status chips (ui.js) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected", "mark"),
    [
        ("completed", "bg-emerald-50 text-emerald-800", "check"),
        ("transcribing", "bg-blue-50 text-blue-700", "dot"),
        ("queued", "bg-stone-100 text-stone-700", None),
        ("failed", "bg-red-50 text-red-700", "cross"),
    ],
)
def test_status_chip_colors(status: str, expected: str, mark: str | None) -> None:
    style = run_js(["ui.js"], "chipStyle(a[0])", status)
    assert all(c in style["class"].split() for c in expected.split())
    assert style["mark"] == mark


# --- progress (UI-04) ---------------------------------------------------------------------------

FIVE = ["preprocessing", "transcribing", "diarizing", "masking", "extracting"]
FOUR = ["preprocessing", "transcribing", "masking", "extracting"]


def progress_js(expression: str, *args: Any) -> Any:
    return run_js(["ui.js", "progress.js"], expression, *args)


def test_every_running_stage_has_a_sentence() -> None:
    assert progress_js("stageSentence('transcribing')") == "Turning speech into text"
    for stage in FIVE:
        assert progress_js("stageSentence(a[0])", stage), stage


@pytest.mark.parametrize(
    ("ms", "text"),
    [
        (0, "Started just now"),
        (45_000, "Started just now"),
        (59_999, "Started just now"),
        (60_000, "Running for 1 min"),
        (134_000, "Running for 2 min"),
        (3_780_000, "Running for 63 min"),
    ],
)
def test_running_time_never_shows_seconds(ms: int, text: str) -> None:
    # İlke's review: a counter that ticks every second looks restless; minutes only.
    assert progress_js("runningText(a[0])", ms) == text


def test_running_for_counts_from_the_jobs_last_update() -> None:
    now = "Date.parse('2026-12-24T10:02:14Z')"
    assert progress_js(f"runningFor('2026-12-24T10:00:00Z', {now})") == "Running for 2 min"
    # clock skew: the server's time is ahead of the browser's
    assert progress_js(f"runningFor('2026-12-24T10:05:00Z', {now})") == "Started just now"


@pytest.mark.parametrize(
    ("age_ms", "text"),
    [
        (0, "Status refreshed automatically"),
        (3_000, "Status refreshed automatically"),
        (6_000, "Status refreshed automatically"),
        (14_000, "Status refreshed automatically · last update 14 s ago, retrying"),
    ],
)
def test_refresh_line_shows_the_age_only_when_two_polls_were_missed(age_ms: int, text: str) -> None:
    # İlke's review on #99: "last update 0 s ago" restarted on every poll; it stays calm while the
    # polls succeed and shows the age only once the last answer is older than two polls (6 s).
    assert progress_js("refreshText(a[0])", age_ms) == text


def test_the_card_starts_with_the_first_minute_text() -> None:
    html, p = page(f"/meetings/{MEETING}/progress")
    assert text_of(p, "now-running-for") == "Started just now"
    assert "Running for <span" not in html  # the whole phrase comes from runningText


@pytest.mark.parametrize(
    ("stages", "current", "line"),
    [
        (FIVE, "transcribing", "Next: diarizing tells the speakers apart."),
        (FOUR, "transcribing",
         "Next: masking removes e-mail addresses, keys and tokens before anything is stored."),
        (FIVE, "extracting", "Next: the transcript and the items are ready for your review."),
    ],
)
def test_next_stage_line_follows_the_stages_the_job_runs(
    stages: list[str], current: str, line: str
) -> None:
    assert progress_js("nextStageLine(a[0], a[1])", stages, current) == line


def test_rotating_lines_and_their_order() -> None:
    assert progress_js("ROTATING_LINES") == [
        "The meeting was long enough. Waiting for its notes shouldn't be.",
        "We're doing the boring part so you don't have to.",
        "You can leave this page. We'll let you know when it's ready.",
        "AI does the first draft. You get the final say on every item.",
    ]
    assert progress_js("nextLineIndex(0, 4)") == 1
    assert progress_js("nextLineIndex(3, 4)") == 0
    assert progress_js("ROTATE_MS") == 6000


def test_progress_page_has_the_now_running_card_above_the_stages() -> None:
    html, p = page(f"/meetings/{MEETING}/progress")
    for el in ("now-card", "now-sentence", "now-running-for", "now-attempt", "now-next",
               "now-line", "now-dots", "now-bars"):
        assert el in p.by_id, el
    assert "hidden" in p.by_id["now-card"]
    assert p.by_id["now-line"]["aria-live"] == "polite"
    # The card (and the queued, failed and completed cards that replace it) come first.
    stepper = html.index('id="stepper"')
    for el in ("now-card", "queued-panel", "failed-panel", "completed-panel"):
        assert html.index(f'id="{el}"') < stepper, el
    # Animation stops for people who asked for less motion.
    assert "prefers-reduced-motion: reduce" in html
    src = (JS_DIR / "progress.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in src  # the line does not rotate either


def test_progress_end_cards() -> None:
    html, p = page(f"/meetings/{MEETING}/progress")
    for el in ("failed-panel", "failed-title", "failed-message", "resubmit", "completed-panel",
               "completed-title", "completed-link"):
        assert el in p.by_id, el
    assert p.by_id["failed-message"]["role"] == "alert"
    assert re.search(r'<a id="back-to-meetings" href="/"[^>]*>Back to meetings</a>', html)
    assert "Re-submit job" in text_of(p, "resubmit")
    assert text_of(p, "completed-link") == "Open transcript and review items"


def test_current_stage_pulses_and_the_bar_has_moving_stripes() -> None:
    src = (JS_DIR / "progress.js").read_text(encoding="utf-8")
    assert "stage-pulse" in src
    html, _ = page(f"/meetings/{MEETING}/progress")
    assert "progress-stripes" in html and "@keyframes" in html


# --- meeting page (UI-05) and review tab (UI-06) -----------------------------------------------


def test_selected_transcript_line_has_a_brand_inset() -> None:
    src = (JS_DIR / "transcript.js").read_text(encoding="utf-8")
    assert "const ACTIVE = ['bg-brand-50', 'shadow-[inset_3px_0_0_#8C1A2E]'];" in src


def test_review_tab_says_the_items_come_from_ai() -> None:
    html, p = page(f"/meetings/{MEETING}")
    assert text_of(p, "review-ai-note") == (
        "These items were suggested by AI from the transcript. AI can miss or misread things, "
        "so check each one before it goes to Jira."
    )
    assert html.index('id="review-ai-note"') < html.index('id="review-items"')


# --- found in review ------------------------------------------------------------------------------


def test_progress_helpers_survive_odd_input() -> None:
    assert progress_js("runningText(NaN)") == "Started just now"
    assert progress_js("runningFor('not a date', Date.now())") == "Started just now"
    assert progress_js("refreshText(NaN)") == ""
    # A status that is not among the job's stages does not point at its first stage.
    assert progress_js("nextStageLine(a[0], 'queued')", FIVE) == (
        "Next: the transcript and the items are ready for your review."
    )


def test_the_rotating_line_is_written_only_when_it_changes() -> None:
    # #now-line is aria-live; rewriting the same text on every 3 s poll would repeat it aloud.
    src = (JS_DIR / "progress.js").read_text(encoding="utf-8")
    body = re.search(r"function renderLine\(\) \{(.*?)\n  \}", src, re.DOTALL)
    assert body and "=== text) return" in body.group(1)


def test_login_has_one_heading_order_and_reads_step_numbers_once() -> None:
    html, p = page("/login")
    assert next(tag for tag, _ in p.tags if tag in ("h1", "h2")) == "h1"
    steps = html[html.index('id="login-story"') : html.index('id="login-column"')]
    assert steps.count('aria-hidden="true"') == 4  # the four step numbers


def test_tailwind_config_does_not_break_the_page_without_the_cdn() -> None:
    html, _ = page("/")
    assert "if (window.tailwind) tailwind.config = {" in html
