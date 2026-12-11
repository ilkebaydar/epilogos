"""WBS-3.1: every page route from CONTRACTS §2.6 renders its template inside base.html."""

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
