"""Steps for the meeting list, detail and job status scenarios (WBS-3.3, PR #53).

AC-02 (01), AC-07 (03) and AC-30, AC-32, AC-33 (10) go through the real endpoints and
PostgreSQL. AC-07 uploads through the upload endpoint (``probe`` and ``kick_worker`` replaced,
see ``uploads.py``) and lets the worker drain the queue with recorded fake stages
(``processing.py``), so the status is read before and after processing.
"""

from datetime import UTC, datetime, timedelta

import pytest
from pytest_bdd import given, parsers, then, when

from app.core import security
from app.core.config import get_settings
from app.core.security import create_access_token
from app.workers.tasks import drain_queue
from tests.acceptance.steps.processing import Stages
from tests.acceptance.steps.uploads import Media, _upload
from tests.auth_helpers import bearer

FINISHED = ("completed", "failed")


def _listed_ids(db_client, run, user) -> set[str]:
    response = run(db_client.get("/api/meetings", headers=bearer(user)))
    assert response.status_code == 200, response.text
    return {m["id"] for m in response.json()}


# --- Given ----------------------------------------------------------------------------------


@given("a user whose access token has expired")
def expired_access_token(ctx: dict, make_user, run, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx["user"] = run(make_user())
    issued = datetime.now(UTC) - timedelta(minutes=get_settings().access_token_minutes + 1)
    with monkeypatch.context() as patch:
        patch.setattr(security, "_now", lambda: issued)
        token = create_access_token(ctx["user"].id)
    ctx["headers"] = {"Authorization": f"Bearer {token}"}


@given(parsers.parse(
    'a Member "{reader}" and a meeting uploaded by Member "{owner}" that is not shared with "{other}"'
))
def unshared_meeting(ctx: dict, make_user, make_meeting, run,
                     reader: str, owner: str, other: str) -> None:
    assert other == reader
    ctx["users"] = {reader: run(make_user("Member")), owner: run(make_user("Member"))}
    ctx["meeting"] = run(make_meeting(ctx["users"][owner]))


@given(parsers.parse('a meeting shared with Viewer "{viewer}"'))
def meeting_shared_with_viewer(ctx: dict, make_user, make_meeting, run, viewer: str) -> None:
    ctx["owner"] = run(make_user("Member"))
    ctx["users"] = {viewer: run(make_user("Viewer"))}
    ctx["meeting"] = run(make_meeting(ctx["owner"], shared_with=[ctx["users"][viewer]]))


@given("meetings uploaded by two different Members")
def meetings_of_two_members(ctx: dict, make_user, make_meeting, run) -> None:
    ctx["meetings"] = [run(make_meeting(run(make_user("Member")))) for _ in range(2)]


@given("a Member uploaded a valid recording")
def member_uploaded(ctx: dict, make_user, auth_headers, db_client, run, media: Media) -> None:
    ctx["user"] = run(make_user("Member"))
    ctx["headers"] = auth_headers(ctx["user"])
    _upload(ctx, db_client, run, media, filename="sprint-review.mp4", size_mb=10)
    assert ctx["response"].status_code == 201, ctx["response"].text
    ctx["meeting_id"] = ctx["response"].json()["id"]


# --- When -----------------------------------------------------------------------------------


@when("the user requests the meeting list")
def request_list(ctx: dict, db_client, run) -> None:
    ctx["response"] = run(db_client.get("/api/meetings", headers=ctx["headers"]))


@when(parsers.parse('"{name}" requests that meeting by its identifier'))
def request_meeting(ctx: dict, db_client, run, name: str) -> None:
    path = f"/api/meetings/{ctx['meeting'].id}"
    ctx["response"] = run(db_client.get(path, headers=bearer(ctx["users"][name])))


@when("the owner stops sharing it")
def stop_sharing(ctx: dict, db_client, run) -> None:
    (viewer,) = ctx["users"].values()
    path = f"/api/meetings/{ctx['meeting'].id}/shares/{viewer.id}"
    response = run(db_client.delete(path, headers=bearer(ctx["owner"])))
    assert response.status_code == 204, response.text


@when("an Admin opens the meeting list")
def admin_opens_list(ctx: dict, make_user, run) -> None:
    ctx["admin"] = run(make_user("Admin"))


@when("the Member opens the meeting")
def open_meeting(ctx: dict, db_client, run) -> None:
    path = f"/api/meetings/{ctx['meeting_id']}/job"
    ctx["response"] = run(db_client.get(path, headers=ctx["headers"]))
    ctx["statuses"] = [ctx["response"].json().get("status")]


# --- Then -----------------------------------------------------------------------------------


@then(parsers.parse('the meeting is not listed for "{name}"'))
def not_listed(ctx: dict, db_client, run, name: str) -> None:
    assert str(ctx["meeting"].id) not in _listed_ids(db_client, run, ctx["users"][name])


@then(parsers.parse('"{name}" no longer sees the meeting'))
def no_longer_sees(ctx: dict, db_client, run, name: str) -> None:
    user = ctx["users"][name]
    assert str(ctx["meeting"].id) not in _listed_ids(db_client, run, user)
    response = run(db_client.get(f"/api/meetings/{ctx['meeting'].id}", headers=bearer(user)))
    assert response.status_code == 404


@then("both meetings are listed")
def both_listed(ctx: dict, db_client, run) -> None:
    listed = _listed_ids(db_client, run, ctx["admin"])
    assert {str(m.id) for m in ctx["meetings"]} <= listed


@then("the current job status is shown")
def status_shown(ctx: dict) -> None:
    assert ctx["response"].status_code == 200, ctx["response"].text
    assert ctx["statuses"] == ["queued"]


@then(parsers.parse('the status changes until it is "{first}" or "{second}"'))
def status_changes(ctx: dict, db, db_client, run, first: str, second: str) -> None:
    assert (first, second) == FINISHED
    run(drain_queue(db, runners=Stages().runners()))
    path = f"/api/meetings/{ctx['meeting_id']}/job"
    response = run(db_client.get(path, headers=ctx["headers"]))
    assert response.status_code == 200, response.text
    ctx["statuses"].append(response.json()["status"])
    assert ctx["statuses"][-1] in FINISHED
    assert ctx["statuses"][0] != ctx["statuses"][-1]
