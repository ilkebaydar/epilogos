"""Unit tests for app/api/transcript.py that need no database (WBS-11.2)."""

import warnings

from fastapi.testclient import TestClient

from app.main import app

MEDIA = "/api/meetings/{meeting_id}/media"


def test_the_media_route_has_one_unique_operation_in_the_api_schema() -> None:
    app.openapi_schema = None
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        schema = TestClient(app).get("/openapi.json").json()
    operations = schema["paths"][MEDIA]
    assert list(operations) == ["get"]
    ids = [op["operationId"] for path in schema["paths"].values() for op in path.values()]
    assert len(ids) == len(set(ids))

