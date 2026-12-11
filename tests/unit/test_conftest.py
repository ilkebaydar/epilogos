"""WBS-12.1: the shared test fixtures keep every test offline and away from real data."""

import httpx
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings


def test_tests_run_in_stub_mode() -> None:
    assert get_settings().inference_mode == "stub"


def test_tests_run_with_app_env_test() -> None:
    assert get_settings().app_env == "test"


def test_local_env_file_is_ignored() -> None:
    assert Settings.model_config.get("env_file") is None


def test_database_is_the_test_database() -> None:
    assert make_url(get_settings().database_url).database == "epilogos_test"


async def test_client_reaches_the_app(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
