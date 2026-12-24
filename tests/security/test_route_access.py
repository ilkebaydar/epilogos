"""WBS-12.4, NFR-18: access checks on **every** API route, read from the app itself.

A route added later is tested without changing this file. If it needs a new path parameter or is
meant to be public or Admin-only, it has to be added to the lists below, on purpose.

FR-02 (login needed), FR-03/FR-06 (Admin only), FR-05 (Viewers do not write), FR-44 (a meeting of
somebody else looks like it does not exist).
"""

from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ActionItem, Job, Meeting
from app.db.models.transcript import Speaker
from app.main import app

Route = tuple[str, str]

PUBLIC: set[Route] = {
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/refresh"),
    ("POST", "/api/auth/logout"),
}
ADMIN_ONLY: set[Route] = {
    ("GET", "/api/users"),
    ("PATCH", "/api/users/{user_id}/role"),
    ("GET", "/api/jira/connection"),
    ("PUT", "/api/jira/connection"),
    ("POST", "/api/jira/connection/test"),
}
# Valid bodies, so a request is refused for the missing right and not for its input.
BODIES: dict[Route, dict[str, Any]] = {
    ("PATCH", "/api/users/{user_id}/role"): {"role": "Admin"},
    ("PUT", "/api/jira/connection"): {
        "site_url": "https://example.atlassian.net", "account_email": "a@example.com",
        "api_token": "fake-token-123", "project_key": "EPI",
    },
    ("POST", "/api/meetings/{meeting_id}/shares"): {"email": "someone@example.com"},
    ("PATCH", "/api/meetings/{meeting_id}/speakers/{speaker_id}"): {"display_name": "Ali"},
    ("PATCH", "/api/items/{item_id}"): {"title": "Changed by a stranger"},
}

ROUTES: list[Route] = sorted(
    (method.upper(), path)
    for path, operations in app.openapi()["paths"].items()
    if path.startswith("/api/")
    for method in operations
)
MEETING_ROUTES = [r for r in ROUTES if "{meeting_id}" in r[1] or "{item_id}" in r[1]]


def _ids(routes: list[Route]) -> list[str]:
    return [f"{method} {path}" for method, path in routes]


async def _call(
    http: httpx.AsyncClient, route: Route, ids: dict[str, object], headers: dict[str, str]
) -> httpx.Response:
    method, path = route
    return await http.request(method, path.format(**ids), json=BODIES.get(route), headers=headers)


def _random_ids() -> dict[str, object]:
    return {name: uuid4() for name in ("meeting_id", "item_id", "speaker_id", "user_id")}


@pytest.fixture
async def owned(db: AsyncSession, make_user, make_meeting) -> dict[str, Any]:
    """A meeting with a job, a speaker and an item, shared with one Viewer."""
    owner, viewer = await make_user("Member"), await make_user("Viewer")
    meeting: Meeting = await make_meeting(owner, shared_with=[viewer])
    speaker = Speaker(meeting_id=meeting.id, generated_label="Speaker 1")
    item = ActionItem(meeting_id=meeting.id, title="Original", description="")
    db.add_all([speaker, item, Job(meeting_id=meeting.id, status="failed", stage_attempts={})])
    await db.flush()
    ids = {"meeting_id": meeting.id, "item_id": item.id, "speaker_id": speaker.id,
           "user_id": viewer.id}
    return {"ids": ids, "viewer": viewer, "item": item, "speaker": speaker}


def test_the_lists_name_existing_routes() -> None:
    assert len(MEETING_ROUTES) >= 15  # the app's routes were really found
    assert (PUBLIC | ADMIN_ONLY | set(BODIES)) <= set(ROUTES)


@pytest.mark.parametrize("route", [r for r in ROUTES if r not in PUBLIC],
                         ids=_ids([r for r in ROUTES if r not in PUBLIC]))
async def test_every_route_needs_a_login(
    db_client: httpx.AsyncClient, test_secret: None, route: Route
) -> None:
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        assert (await _call(db_client, route, _random_ids(), headers)).status_code == 401


@pytest.mark.parametrize("role", ["Member", "Viewer"])
@pytest.mark.parametrize("route", sorted(ADMIN_ONLY), ids=_ids(sorted(ADMIN_ONLY)))
async def test_admin_routes_refuse_other_roles(
    db_client: httpx.AsyncClient, make_user, auth_headers, route: Route, role: str
) -> None:
    headers = auth_headers(await make_user(role))
    assert (await _call(db_client, route, _random_ids(), headers)).status_code == 403


@pytest.mark.parametrize("role", ["Member", "Viewer"])
@pytest.mark.parametrize("route", MEETING_ROUTES, ids=_ids(MEETING_ROUTES))
async def test_a_strangers_meeting_looks_like_a_missing_one(
    db: AsyncSession, db_client: httpx.AsyncClient, owned: dict[str, Any], make_user,
    auth_headers, route: Route, role: str,
) -> None:
    headers = auth_headers(await make_user(role))
    hidden = await _call(db_client, route, owned["ids"], headers)
    missing = await _call(db_client, route, _random_ids(), headers)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()  # the text does not tell them apart either
    await db.refresh(owned["item"])
    assert owned["item"].title == "Original" and owned["item"].state == "pending"
    assert await db.get(Meeting, owned["ids"]["meeting_id"]) is not None


WRITES = [r for r in MEETING_ROUTES if r[0] != "GET"]


@pytest.mark.parametrize("route", WRITES, ids=_ids(WRITES))
async def test_a_viewer_reads_a_shared_meeting_but_changes_nothing(
    db: AsyncSession, db_client: httpx.AsyncClient, owned: dict[str, Any], auth_headers,
    route: Route,
) -> None:
    headers = auth_headers(owned["viewer"])
    readable = await db_client.get(f"/api/meetings/{owned['ids']['meeting_id']}", headers=headers)
    assert readable.status_code == 200
    assert (await _call(db_client, route, owned["ids"], headers)).status_code == 403
    await db.refresh(owned["item"])
    assert owned["item"].title == "Original" and owned["item"].state == "pending"


async def test_a_viewer_cannot_upload(
    db_client: httpx.AsyncClient, make_user, auth_headers
) -> None:
    answer = await db_client.post(
        "/api/meetings", data={"title": "x"}, files={"file": ("a.wav", b"RIFF", "audio/wav")},
        headers=auth_headers(await make_user("Viewer")),
    )
    assert answer.status_code == 403
