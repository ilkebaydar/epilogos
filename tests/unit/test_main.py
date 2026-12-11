"""WBS-3.1: the app factory registers every router module from AGENTS.md §2."""

import importlib

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.main import API_ROUTER_MODULES, app, create_app

EXPECTED = {"auth", "users", "shares", "meetings", "jobs", "transcript", "items", "jira"}


def test_create_app_returns_fastapi() -> None:
    assert isinstance(create_app(), FastAPI)


def test_every_api_module_exposes_a_router() -> None:
    assert set(API_ROUTER_MODULES) == EXPECTED
    for name in EXPECTED:
        module = importlib.import_module(f"app.api.{name}")
        assert isinstance(module.router, APIRouter)


def test_api_routers_are_mounted_under_api_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    # A route in a module's router must appear under /api after create_app().
    from app.api import jobs

    probe = APIRouter()

    @probe.get("/_probe")
    async def _probe() -> dict[str, str]:
        return {"ok": "yes"}

    monkeypatch.setattr(jobs, "router", probe)
    client = TestClient(create_app())
    assert client.get("/api/_probe").json() == {"ok": "yes"}


def test_shutdown_disposes_engine() -> None:
    from app.db import session

    with TestClient(create_app()):
        engine = session.get_engine()
    assert session.get_engine() is not engine


def test_health_and_openapi() -> None:
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/openapi.json").status_code == 200


def test_static_api_helper_is_served() -> None:
    client = TestClient(app)
    res = client.get("/static/js/api.js")
    assert res.status_code == 200
    assert "apiFetch" in res.text
