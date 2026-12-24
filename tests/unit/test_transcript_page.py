"""WBS-11.2: UI-05 transcript and playback tab (`meeting.html` + `static/js/transcript.js`).

The markup is checked through the page route. The rules in transcript.js (time format, which
segment is playing, masked placeholders, who may rename, the notices) are plain functions without
DOM access; they run in Node when it is installed (GitHub's runners have it) and are skipped
otherwise, the same way as tests/unit/test_review_page.py.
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
TRANSCRIPT_JS = Path(__file__).resolve().parents[2] / "app" / "static" / "js" / "transcript.js"
NODE = shutil.which("node")

client = TestClient(app)


class _Elements(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.by_id: dict[str, dict[str, str | None]] = {}
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get("id"):
            self.by_id[a["id"]] = {"tag": tag, **a}
        if tag == "script" and a.get("src"):
            self.scripts.append(a["src"])


@pytest.fixture(scope="module")
def page() -> _Elements:
    res = client.get(f"/meetings/{MEETING}")
    assert res.status_code == 200
    parser = _Elements()
    parser.feed(res.text)
    return parser


# --- markup ----------------------------------------------------------------------------------


def test_the_player_the_speakers_and_the_transcript_are_on_the_tab(page: _Elements) -> None:
    for element_id in ("player-box", "player-notice", "speaker-panel", "transcript-list"):
        assert element_id in page.by_id, element_id
    assert "/static/js/transcript.js" in page.scripts


def test_the_notices_start_hidden(page: _Elements) -> None:  # FR-38
    assert "hidden" in page.by_id["player-notice"]
    assert "hidden" in page.by_id["speaker-panel"]  # Admins and Members, with speakers


def test_the_transcript_is_a_list_announced_to_screen_readers(page: _Elements) -> None:
    assert page.by_id["transcript-list"]["tag"] == "ol"
    assert page.by_id["transcript-list"].get("aria-live") is None  # no chatter while playing


# --- rules in transcript.js, run in Node -------------------------------------------------------


def js(expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with transcript.js loaded and ``args`` available as ``a``."""
    if NODE is None:
        pytest.skip("node is not installed")
    script = (
        "const vm = require('vm'), fs = require('fs');"
        f"vm.runInThisContext(fs.readFileSync({json.dumps(str(TRANSCRIPT_JS))}, 'utf8'));"
        f"const a = {json.dumps(args)};"
        f"const out = vm.runInThisContext('(a) => (' + {json.dumps(expression)} + ')')(a);"
        "process.stdout.write(JSON.stringify(out === undefined ? null : out));"
    )
    done = subprocess.run(
        [NODE, "-e", script], capture_output=True, check=False, encoding="utf-8", timeout=30
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def segment(seq: int, start: int, end: int, speaker: str | None = None, text: str = "x") -> dict:
    return {
        "id": f"s{seq}",
        "seq": seq,
        "start_ms": start,
        "end_ms": end,
        "speaker_id": speaker and f"id-{speaker}",
        "speaker_name": speaker,
        "masked_text": text,
    }


@pytest.mark.parametrize(
    ("ms", "text"),
    [(0, "0:00"), (61_000, "1:01"), (760_000, "12:40"), (3_725_000, "1:02:05"), (-5, "0:00")],
)
def test_times_are_shown_as_minutes_and_seconds(ms: int, text: str) -> None:
    assert js("formatTime(a[0])", ms) == text


SEGMENTS = [segment(0, 0, 4_000), segment(1, 4_000, 9_000), segment(2, 12_000, 15_000)]


@pytest.mark.parametrize(
    ("ms", "index"),
    [(0, 0), (3_999, 0), (4_000, 1), (8_999, 1), (10_000, -1), (12_000, 2), (15_000, -1)],
)
def test_the_segment_being_played_is_found_ac29(ms: int, index: int) -> None:  # FR-40
    assert js("activeIndex(a[0], a[1])", SEGMENTS, ms) == index


@pytest.mark.parametrize(("ms", "index"), [(1_000, 0), (3_000, 1), (6_000, 0), (10_000, -1)])
def test_an_overlapping_segment_stays_highlighted_while_it_plays(ms: int, index: int) -> None:
    # Two speakers at once: segment 0 runs 0–10 s, segment 1 runs 2–4 s inside it.
    overlapping = [segment(0, 0, 10_000), segment(1, 2_000, 4_000)]
    assert js("activeIndex(a[0], a[1])", overlapping, ms) == index


def test_no_segment_is_active_in_an_empty_transcript() -> None:
    assert js("activeIndex([], 1000)") == -1


def test_selecting_a_segment_seeks_to_its_start_ac28() -> None:  # FR-39
    assert js("seekSeconds(a[0])", segment(0, 760_000, 778_000)) == 760


def test_masked_values_become_chips() -> None:  # UI-05 note 5
    parts = js("textParts(a[0])", "The key is [API key masked], mail [e-mail masked].")
    assert parts == [
        {"text": "The key is ", "masked": False},
        {"text": "[API key masked]", "masked": True},
        {"text": ", mail ", "masked": False},
        {"text": "[e-mail masked]", "masked": True},
        {"text": ".", "masked": False},
    ]


def test_every_placeholder_kind_becomes_a_chip_and_other_brackets_do_not() -> None:
    text = "[token masked][password masked] [not masked] [e-mail masked]"
    masked = [p["text"] for p in js("textParts(a[0])", text) if p["masked"]]
    assert masked == ["[token masked]", "[password masked]", "[e-mail masked]"]


def test_plain_text_is_one_part() -> None:
    assert js("textParts('Hello.')") == [{"text": "Hello.", "masked": False}]


def test_speakers_are_listed_once_in_order_of_first_appearance() -> None:
    segments = [
        segment(0, 0, 1, "Speaker 2"),
        segment(1, 1, 2, None),
        segment(2, 2, 3, "Ayşe"),
        segment(3, 3, 4, "Speaker 2"),
    ]
    assert js("speakerList(a[0])", segments) == [
        {"id": "id-Speaker 2", "name": "Speaker 2"},
        {"id": "id-Ayşe", "name": "Ayşe"},
    ]


WITH_SPEAKERS = [
    {"speaker_id": "id-1", "speaker_name": "Speaker 1"},
    {"speaker_id": None, "speaker_name": None},
]
NO_SPEAKERS = [{"speaker_id": None, "speaker_name": None}]


@pytest.mark.parametrize(
    ("role", "segments", "allowed"),
    [
        ("Member", WITH_SPEAKERS, True),
        ("Admin", WITH_SPEAKERS, True),
        ("Viewer", WITH_SPEAKERS, False),  # FR-05: a Viewer never renames
        (None, WITH_SPEAKERS, False),
        ("Member", NO_SPEAKERS, False),  # cloud mode without remote speakers (FR-18)
        ("Admin", [], False),
    ],
)
def test_admins_and_members_rename_when_the_transcript_has_speakers(
    role: str | None, segments: list[dict], allowed: bool
) -> None:  # FR-05, FR-19, UI-05 note 2
    assert js("canRename(a[0], a[1])", role, segments) is allowed


def test_renaming_does_not_depend_on_the_mode() -> None:
    # Cloud mode has speakers when they come from the remote service (#85, #88).
    src = TRANSCRIPT_JS.read_text(encoding="utf-8")
    rule = re.search(r"function canRename\([^)]*\) \{(.*?)\n\}", src, re.DOTALL)
    assert rule, "no canRename in transcript.js"
    assert "inference_mode" not in src and "cloud" not in rule.group(1)


def test_a_deleted_recording_gives_a_notice_ac34() -> None:  # FR-38
    notice = js("recordingNotice(a[0])", {"has_recording": False, "job_status": "completed"})
    assert "no longer available" in notice
    assert js("recordingNotice(a[0])", {"has_recording": True, "job_status": "completed"}) is None


@pytest.mark.parametrize(
    ("status", "count", "state"),
    [
        ("completed", 3, "ready"),
        ("completed", 0, "empty"),
        ("transcribing", 0, "processing"),
        ("queued", 0, "processing"),
        ("failed", 0, "failed"),
        ("failed", 5, "ready"),
    ],
)
def test_the_transcript_area_says_why_it_is_empty(status: str, count: int, state: str) -> None:
    assert js("transcriptState(a[0], a[1])", status, count) == state


@pytest.mark.parametrize(
    ("now", "delta", "duration", "expected"),
    [(30, -10, 100, 20), (5, -10, 100, 0), (95, 10, 100, 100), (30, 10, None, 40)],
)
def test_the_skip_buttons_stay_inside_the_recording(
    now: float, delta: float, duration: float | None, expected: float
) -> None:
    assert js("skipTo(a[0], a[1], a[2])", now, delta, duration) == expected



# --- recovering the player after a media error (review on #57) --------------------------------
# MediaError codes: 1 aborted, 2 network, 3 decode, 4 source not supported. An expired session
# makes /media answer 401, which the browser reports as 2 (during playback) or 4 (on load).


@pytest.mark.parametrize("code", [2, 4])
def test_a_network_or_source_error_is_retried_once(code: int) -> None:
    assert js("playbackRetry(a[0], false)", code) is True
    assert js("playbackRetry(a[0], true)", code) is False  # an unsupported file does not loop


@pytest.mark.parametrize("code", [1, 3, None])
def test_other_errors_are_not_retried(code: int | None) -> None:
    assert js("playbackRetry(a[0], false)", code) is False

# --- what the page sets up from the meeting header and the user ------------------------------

MEMBER = {"role": "Member"}
LOCAL = {"has_recording": True, "job_status": "completed", "inference_mode": "local"}


def test_a_normal_meeting_gets_the_player_and_the_rename_panel() -> None:
    setup = js("pageSetup(a[0], a[1])", LOCAL, MEMBER)
    assert setup == {
        "player": True,
        "notice": None,
        "warning": None,
        "jobStatus": "completed",
        "role": "Member",
    }


def test_a_deleted_recording_gets_the_notice_and_no_player_ac34() -> None:
    setup = js("pageSetup(a[0], a[1])", {**LOCAL, "has_recording": False}, MEMBER)
    assert setup["player"] is False
    assert "no longer available" in setup["notice"]


def test_when_the_meeting_header_fails_nothing_is_claimed_about_the_meeting() -> None:
    setup = js("pageSetup(a[0], a[1])", None, MEMBER)
    # The player is still tried (its own error notice covers a missing recording), but the page
    # does not say the job completed. Renaming depends on the role and the transcript only.
    assert setup["player"] is True
    assert setup["jobStatus"] is None
    assert setup["role"] == "Member"
    assert "could not be loaded" in setup["warning"]
    assert js("transcriptState(a[0], 0)", setup["jobStatus"]) == "unknown"
