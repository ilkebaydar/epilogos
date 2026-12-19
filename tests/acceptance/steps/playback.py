"""Steps for 09_meeting_dashboard_and_synchronized_playback.feature, AC-31 and AC-34
(WBS-3.3, WBS-11.2; FR-37–FR-42).

Data comes from the real endpoints and PostgreSQL. The player itself lives in the browser and
no browser runs in these tests, so AC-28, AC-29 and the notice of AC-34 run the page's own rules
from `app/static/js/transcript.js` in Node, on what the API returned: `formatTime` (the time
shown on a line), `seekSeconds` (where selecting a line moves playback), `activeIndex` (which
line is highlighted at a playback time) and `pageSetup` (player or notice). What these steps do
not cover is the `<video>` element itself: its seeking and its events.
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, then, when
from sqlalchemy import func, select

from app.db.models import ActionItem, Job, MediaFile, TranscriptSegment
from tests.acceptance.steps.uploads import Media, _add_recording, completed_meeting
from tests.auth_helpers import bearer

TRANSCRIPT_JS = Path(__file__).resolve().parents[3] / "app" / "static" / "js" / "transcript.js"
NODE = shutil.which("node")
SEGMENT_STARTS_MS = (0, 300_000, 760_000, 900_000)  # 0:00, 5:00, 12:40, 15:00


def page_rule(expression: str, *args: Any) -> Any:
    """Evaluate ``expression`` with transcript.js loaded and ``args`` available as ``a``."""
    if NODE is None:
        pytest.skip("node is not installed: the page rules cannot run")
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


def _transcript(ctx: dict, db_client, run, user) -> list[dict]:
    path = f"/api/meetings/{ctx['meeting'].id}/transcript"
    response = run(db_client.get(path, headers=bearer(user)))
    assert response.status_code == 200, response.text
    return response.json()


def _playable_meeting(ctx: dict, db, make_user, make_meeting, run) -> None:
    ctx["owner"] = run(make_user("Member"))
    meeting = ctx["meeting"] = run(make_meeting(ctx["owner"]))
    ctx["folder"] = run(_add_recording(db, meeting))
    db.add_all(
        TranscriptSegment(meeting_id=meeting.id, seq=seq, start_ms=start, end_ms=start + 20_000,
                          masked_text=f"Line {seq + 1}.")
        for seq, start in enumerate(SEGMENT_STARTS_MS)
    )
    run(db.flush())


# --- Given ----------------------------------------------------------------------------------


@given("a Member with one completed and one queued meeting")
def completed_and_queued(ctx: dict, db, make_user, make_meeting, run) -> None:
    ctx["owner"] = run(make_user("Member"))
    ctx["statuses"] = {}
    for status in ("completed", "queued"):
        meeting = run(make_meeting(ctx["owner"]))
        db.add(Job(meeting_id=meeting.id, status=status))
        ctx["statuses"][str(meeting.id)] = status
    run(db.flush())


@given("a completed meeting is open with its recording and transcript")
@given("a completed meeting is playing")
def playable_meeting(ctx: dict, db, make_user, make_meeting, db_client, run,
                     media: Media) -> None:
    _playable_meeting(ctx, db, make_user, make_meeting, run)
    ctx["segments"] = _transcript(ctx, db_client, run, ctx["owner"])


@given(parsers.parse('a meeting owned by Member "{owner}" and a Viewer "{viewer}"'))
def meeting_and_viewer(ctx: dict, db, make_user, make_meeting, run,
                       owner: str, viewer: str) -> None:
    ctx["users"] = {owner: run(make_user("Member")), viewer: run(make_user("Viewer"))}
    ctx["owner"] = ctx["users"][owner]
    meeting = ctx["meeting"] = run(make_meeting(ctx["owner"]))
    db.add_all([
        TranscriptSegment(meeting_id=meeting.id, seq=0, start_ms=0, end_ms=4000,
                          masked_text="We ship the export on Friday."),
        ActionItem(meeting_id=meeting.id, title="Ship the export"),
    ])
    run(db.flush())


@given("a completed meeting whose recording exists")
def completed_with_recording(ctx: dict, db, make_user, make_meeting, run, media: Media,
                             fake_jira) -> None:
    completed_meeting(ctx, db, make_user, make_meeting, run, media, fake_jira)
    assert (ctx["folder"] / "original.mp4").is_file()


# --- When -----------------------------------------------------------------------------------


@when("the Member opens the meeting list")
def member_opens_list(ctx: dict, db_client, run) -> None:
    ctx["response"] = run(db_client.get("/api/meetings", headers=bearer(ctx["owner"])))


@when(parsers.parse("the Member selects the segment that starts at {label}"))
def select_segment(ctx: dict, label: str) -> None:
    ctx["selected"] = page_rule(
        "a[0].findIndex((s) => formatTime(s.start_ms) === a[1])", ctx["segments"], label
    )
    assert ctx["selected"] >= 0, f"no line shows {label}"
    ctx["seek_to"] = page_rule("seekSeconds(a[0])", ctx["segments"][ctx["selected"]])


@when("playback reaches a segment")
def playback_reaches(ctx: dict) -> None:
    ctx["reached"] = 2
    ctx["playing_ms"] = ctx["segments"][ctx["reached"]]["start_ms"] + 1000


@when(parsers.parse('"{owner}" shares the meeting with "{viewer}"'))
def share(ctx: dict, db_client, run, owner: str, viewer: str) -> None:
    path = f"/api/meetings/{ctx['meeting'].id}/shares"
    body = {"email": ctx["users"][viewer].email}
    response = run(db_client.post(path, json=body, headers=bearer(ctx["users"][owner])))
    assert response.status_code == 201, response.text


@when("the owner deletes the recording")
def owner_deletes_recording(ctx: dict, db_client, run) -> None:
    path = f"/api/meetings/{ctx['meeting'].id}/recording"
    ctx["response"] = run(db_client.delete(path, headers=bearer(ctx["owner"])))
    assert ctx["response"].status_code == 204, ctx["response"].text


# --- Then -----------------------------------------------------------------------------------


@then("both meetings are listed with upload date and status")
def listed_with_status(ctx: dict) -> None:
    assert ctx["response"].status_code == 200, ctx["response"].text
    listed = {m["id"]: m for m in ctx["response"].json()}
    assert set(ctx["statuses"]) <= set(listed)
    for meeting_id, status in ctx["statuses"].items():
        assert listed[meeting_id]["uploaded_at"]
        assert listed[meeting_id]["job_status"] == status


@then(parsers.parse("playback continues from {label}"))
def playback_from(ctx: dict, db_client, run, label: str) -> None:
    assert page_rule("formatTime(a[0] * 1000)", ctx["seek_to"]) == label
    assert ctx["seek_to"] * 1000 == ctx["segments"][ctx["selected"]]["start_ms"]
    # The recording answers byte ranges, so the player can move there without a full download.
    media = run(db_client.get(f"/api/meetings/{ctx['meeting'].id}/media",
                              headers={**bearer(ctx["owner"]), "Range": "bytes=2-5"}))
    assert media.status_code == 206, media.text


@then("that segment is highlighted in the transcript")
def segment_highlighted(ctx: dict) -> None:
    assert page_rule("activeIndex(a[0], a[1])", ctx["segments"], ctx["playing_ms"]) == (
        ctx["reached"]
    )


@then(parsers.parse('"{viewer}" sees the meeting in the list and can read its transcript and items'))
def viewer_reads(ctx: dict, db_client, run, viewer: str) -> None:
    user = ctx["users"][viewer]
    listed = run(db_client.get("/api/meetings", headers=bearer(user))).json()
    assert str(ctx["meeting"].id) in {m["id"] for m in listed}
    assert [s["masked_text"] for s in _transcript(ctx, db_client, run, user)] == [
        "We ship the export on Friday."
    ]
    items = run(db_client.get(f"/api/meetings/{ctx['meeting'].id}/items", headers=bearer(user)))
    assert items.status_code == 200, items.text
    assert [i["title"] for i in items.json()] == ["Ship the export"]


@then("the recording and any audio extracted from it are deleted")
def recording_files_deleted(ctx: dict, db, run) -> None:
    count = select(func.count()).select_from(MediaFile).where(
        MediaFile.meeting_id == ctx["meeting"].id)
    assert run(db.scalar(count)) == 0
    assert not (ctx["folder"] / "original.mp4").exists()
    assert not (ctx["folder"] / "audio.wav").exists()


@then("the transcript, the items and the Jira issue keys remain")
def transcript_and_items_remain(ctx: dict, db_client, run) -> None:
    assert len(_transcript(ctx, db_client, run, ctx["owner"])) == 1
    path = f"/api/meetings/{ctx['meeting'].id}/items"
    items = run(db_client.get(path, headers=bearer(ctx["owner"]))).json()
    assert len(items) == 2
    assert "EPI-7" in {i["jira_issue_key"] for i in items}


@then("the playback area tells the user that the recording is no longer available")
def no_recording_notice(ctx: dict, db_client, run) -> None:
    base = f"/api/meetings/{ctx['meeting'].id}"
    assert run(db_client.get(f"{base}/media", headers=bearer(ctx["owner"]))).status_code == 404
    detail = run(db_client.get(base, headers=bearer(ctx["owner"]))).json()
    assert detail["has_recording"] is False
    setup = page_rule("pageSetup(a[0], {role: 'Member'})", detail)
    assert setup["player"] is False
    assert "no longer available" in setup["notice"]
