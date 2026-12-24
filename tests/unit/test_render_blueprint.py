"""WBS-12.2: the Render blueprint deploys cloud mode as one free web service (Plan §1.1).

One web service runs the API and an embedded worker; Postgres and Key Value are free Render
instances; no secret is written in the file.
"""

from pathlib import Path

import pytest
import yaml

from app.core.config import Settings

BLUEPRINT = Path(__file__).resolve().parents[2] / "render.yaml"
SECRETS = {"SECRET_KEY", "JIRA_ENCRYPTION_KEY", "INFERENCE_API_KEY", "HF_TOKEN", "DIARIZATION_TOKEN"}


@pytest.fixture(scope="module")
def blueprint() -> dict:
    return yaml.safe_load(BLUEPRINT.read_text())


@pytest.fixture(scope="module")
def web(blueprint: dict) -> dict:
    webs = [s for s in blueprint["services"] if s["type"] == "web"]
    assert len(webs) == 1, "cloud mode is exactly one web service"
    return webs[0]


def env(web: dict) -> dict[str, dict]:
    return {item["key"]: item for item in web["envVars"]}


def test_web_service_is_free_docker_with_health_check(web: dict) -> None:
    assert web["runtime"] == "docker"
    assert web["plan"] == "free"
    assert web["healthCheckPath"] == "/health"


def test_web_service_starts_api_and_embedded_worker_with_the_start_script(web: dict) -> None:
    assert "scripts/render-start.sh" in web["dockerCommand"]


def test_web_service_deploys_the_released_main_branch(web: dict) -> None:
    """From v1.0.0 Render deploys main, the released code; until the code freeze it deployed
    project-template so the deploy was tried before the demo (PR #20 review)."""
    assert web["branch"] == "main"


def test_cloud_mode_in_production(web: dict) -> None:
    assert env(web)["INFERENCE_MODE"]["value"] == "cloud"
    assert env(web)["APP_ENV"]["value"] == "production"


def test_no_secret_is_written_in_the_file(web: dict) -> None:
    for key in SECRETS & env(web).keys():
        item = env(web)[key]
        assert "value" not in item, key
        assert item.get("generateValue") is True or item.get("sync") is False, key


def test_both_production_secrets_are_declared(web: dict) -> None:
    # Settings refuses to start in production without them.
    assert {"SECRET_KEY", "JIRA_ENCRYPTION_KEY"} <= env(web).keys()


def test_the_gpu_computer_is_set_by_hand_in_the_dashboard(web: dict) -> None:
    # WBS-12.4: the tunnel address changes and the token is a secret, so neither is in the file.
    # Transcription there is switched on by hand too, once the computer runs.
    for key in ("DIARIZATION_URL", "DIARIZATION_TOKEN", "REMOTE_TRANSCRIPTION"):
        assert env(web)[key] == {"key": key, "sync": False}, key


def test_database_url_comes_from_the_free_render_database(blueprint: dict, web: dict) -> None:
    source = env(web)["DATABASE_URL"]["fromDatabase"]
    assert source["property"] == "connectionString"
    (db,) = [d for d in blueprint["databases"] if d["name"] == source["name"]]
    assert db["plan"] == "free"


def test_redis_url_comes_from_the_free_key_value_instance(blueprint: dict, web: dict) -> None:
    source = env(web)["REDIS_URL"]["fromService"]
    assert source["type"] == "keyvalue"
    assert source["property"] == "connectionString"
    (kv,) = [
        s for s in blueprint["services"] if s["type"] == "keyvalue" and s["name"] == source["name"]
    ]
    assert kv["plan"] == "free"


def test_every_env_var_is_a_setting(web: dict) -> None:
    fields = {name.upper() for name in Settings.model_fields}
    assert set(env(web)) - fields == set()
