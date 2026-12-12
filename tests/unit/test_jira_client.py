"""WBS-10.1: unit tests for app/schemas/jira.py and app/services/jira_client.py."""

import base64

import httpx
import pytest
import respx
from pydantic import ValidationError

from app.core.config import get_settings
from app.schemas.jira import (
    JiraConfig,
    JiraConnectionIn,
    JiraConnectionOut,
    JiraTestResult,
    JiraUser,
)
from app.services import jira_client
from app.services.jira_client import JiraClientError


def _sample_config(**overrides: str) -> JiraConfig:
    data = {
        "site_url": "https://example-team.atlassian.net",
        "account_email": "jira-export@example.com",
        "api_token": "jira-secret-token-123",
        "project_key": "EPI",
        "issue_type": "Task",
    }
    data.update(overrides)
    return JiraConfig(**data)


def test_jira_connection_in_validates_and_normalizes_fields() -> None:
    payload = JiraConnectionIn(
        site_url=" https://example-team.atlassian.net/ ",
        account_email=" jira-export@example.com ",
        api_token="   ",
        project_key=" EPI ",
        issue_type="   ",
    )
    assert payload.site_url == "https://example-team.atlassian.net"
    assert payload.account_email == "jira-export@example.com"
    assert payload.api_token is None
    assert payload.project_key == "EPI"
    assert payload.issue_type == "Task"


@pytest.mark.parametrize("bad_url", ["", "example.atlassian.net", "ftp://example.com", "https://"])
def test_jira_connection_in_rejects_invalid_site_url(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        JiraConnectionIn(
            site_url=bad_url,
            account_email="jira-export@example.com",
            project_key="EPI",
        )


def test_jira_config_hides_api_token_in_repr() -> None:
    cfg = _sample_config(api_token="super-secret-jira-token")
    assert "super-secret-jira-token" not in repr(cfg)


def test_jira_connection_out_never_exposes_token_fields() -> None:
    out = JiraConnectionOut(
        site_url="https://example-team.atlassian.net",
        account_email="jira-export@example.com",
        project_key="EPI",
        issue_type="Task",
        has_token=True,
        last_test_result="ok",
        last_tested_at=None,
    )
    dumped = out.model_dump()
    assert "api_token" not in dumped
    assert "api_token_encrypted" not in dumped


def test_test_connection_succeeds_with_basic_auth_and_valid_project_issue_type() -> None:
    cfg = _sample_config()
    expected_auth = "Basic " + base64.b64encode(
        f"{cfg.account_email}:{cfg.api_token}".encode()
    ).decode()

    with respx.mock() as mock:
        myself_route = mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(200, json={"accountId": "acc-1", "displayName": "Admin"})
        )
        project_route = mock.get(
            "https://example-team.atlassian.net/rest/api/3/project/EPI"
        ).mock(
            return_value=httpx.Response(
                200,
                json={
                    "key": "EPI",
                    "name": "Epilogos Demo",
                    "issueTypes": [{"name": "Task"}, {"name": "Sub-task"}],
                },
            )
        )

        result = jira_client.test_connection(cfg)

    assert isinstance(result, JiraTestResult)
    assert result.ok is True
    assert "EPI" in result.message
    assert myself_route.called
    assert project_route.called
    assert myself_route.calls.last.request.headers["authorization"] == expected_auth


def test_test_connection_reports_401_reason_without_leaking_token() -> None:
    cfg = _sample_config(api_token="wrong-secret-token")

    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(401, json={"message": "Unauthorized"})
        )

        result = jira_client.test_connection(cfg)

    assert result.ok is False
    assert "401" in result.message
    assert "wrong-secret-token" not in result.message


def test_test_connection_reports_missing_project_or_issue_type() -> None:
    cfg = _sample_config(issue_type="Epic")

    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(200, json={"accountId": "acc-1"})
        )
        mock.get("https://example-team.atlassian.net/rest/api/3/project/EPI").mock(
            return_value=httpx.Response(404, json={"errorMessages": ["No project could be found"]})
        )
        missing_project = jira_client.test_connection(cfg)

    assert missing_project.ok is False
    assert "EPI" in missing_project.message

    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(200, json={"accountId": "acc-1"})
        )
        mock.get("https://example-team.atlassian.net/rest/api/3/project/EPI").mock(
            return_value=httpx.Response(
                200,
                json={"key": "EPI", "issueTypes": [{"name": "Task"}, {"name": "Bug"}]},
            )
        )
        missing_type = jira_client.test_connection(cfg)

    assert missing_type.ok is False
    assert "Epic" in missing_type.message


def test_test_connection_handles_network_error_cleanly() -> None:
    cfg = _sample_config(api_token="token-must-not-leak")

    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            side_effect=httpx.ConnectError("DNS lookup failed")
        )
        result = jira_client.test_connection(cfg)

    assert result.ok is False
    assert "reach" in result.message.lower() or "connect" in result.message.lower()
    assert "token-must-not-leak" not in result.message


def test_search_users_returns_active_jira_users_and_handles_missing_email() -> None:
    cfg = _sample_config()

    with respx.mock() as mock:
        route = mock.get(
            "https://example-team.atlassian.net/rest/api/3/user/assignable/search",
            params={"project": "EPI", "query": "Fur"},
        ).mock(
            return_value=httpx.Response(
                200,
                json=[
                    {
                        "accountId": "acc-furkan",
                        "displayName": "Furkan K.",
                        "emailAddress": "furkan@example.com",
                        "active": True,
                    },
                    {
                        "accountId": "acc-hidden",
                        "displayName": "Furkan Private",
                        "active": True,
                    },
                    {
                        "accountId": "acc-inactive",
                        "displayName": "Old Account",
                        "active": False,
                    },
                ],
            )
        )

        users = jira_client.search_users(cfg, "Fur")

    assert route.called
    assert users == [
        JiraUser(
            account_id="acc-furkan",
            display_name="Furkan K.",
            email="furkan@example.com",
        ),
        JiraUser(
            account_id="acc-hidden",
            display_name="Furkan Private",
            email=None,
        ),
    ]


def test_search_users_raises_jira_client_error_on_upstream_failure() -> None:
    cfg = _sample_config(api_token="secret-should-not-leak")

    with respx.mock() as mock:
        mock.get(
            "https://example-team.atlassian.net/rest/api/3/user/assignable/search"
        ).mock(return_value=httpx.Response(503, text="Service Unavailable"))

        with pytest.raises(JiraClientError) as exc_info:
            jira_client.search_users(cfg, "alice")

    assert "503" in str(exc_info.value)
    assert "secret-should-not-leak" not in str(exc_info.value)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example-team.atlassian.net",
        "http://169.254.169.254",
        "https://169.254.169.254/latest/meta-data",
        "https://127.0.0.1:8080",
        "https://localhost/jira",
    ],
)
def test_site_url_rejects_non_https_and_internal_hosts(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        JiraConnectionIn(
            site_url=bad_url,
            account_email="admin@example.com",
            api_token="tok-123",
            project_key="EPI",
        )


def test_jira_client_stub_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    get_settings.cache_clear()
    try:
        cfg = JiraConfig(
            site_url="https://example-team.atlassian.net",
            account_email="admin@example.com",
            api_token="tok-123",
            project_key="EPI",
            issue_type="Task",
        )
        res = jira_client.test_connection(cfg)
        assert res.ok is True
        assert "EPI" in res.message

        users = jira_client.search_users(cfg, "ada")
        assert len(users) == 1
        assert users[0].account_id == "stub-user-1"
    finally:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.delenv("INFERENCE_MODE", raising=False)
        get_settings.cache_clear()