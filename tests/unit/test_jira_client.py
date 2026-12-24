"""WBS-10.1: unit tests for app/schemas/jira.py and app/services/jira_client.py."""

import base64
from uuid import uuid4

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
        issue_type=" Görev ",
    )
    assert payload.site_url == "https://example-team.atlassian.net"
    assert payload.account_email == "jira-export@example.com"
    assert payload.api_token is None
    assert payload.project_key == "EPI"
    assert payload.issue_type == "Görev"


def test_jira_connection_in_rejects_a_blank_issue_type() -> None:
    # Blank used to become "Task", which a Jira in another language does not have.
    with pytest.raises(ValidationError):
        JiraConnectionIn(
            site_url="https://example-team.atlassian.net",
            account_email="jira-export@example.com",
            project_key="EPI",
            issue_type="   ",
        )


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


# A team-managed project created by a Turkish-language Jira account: Jira stores the issue types
# under Turkish names, and the API returns them so whatever language the client asks for.
_TURKISH_PROJECT = {
    "key": "SCRUM",
    "issueTypes": [
        {"id": "10001", "name": "Epik", "subtask": False},
        {"id": "10002", "name": "Subtask", "subtask": True},
        {"id": "10003", "name": "Görev", "subtask": False},
        {"id": "10004", "name": "Hikaye", "subtask": False},
    ],
}


def _test_against(project: dict[str, object], cfg: JiraConfig) -> JiraTestResult:
    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(200, json={"accountId": "acc-1"})
        )
        mock.get(
            f"https://example-team.atlassian.net/rest/api/3/project/{cfg.project_key}"
        ).mock(return_value=httpx.Response(200, json=project))
        return jira_client.test_connection(cfg)


def test_test_connection_returns_the_projects_issue_types_without_subtasks() -> None:
    cfg = _sample_config(project_key="SCRUM", issue_type="Görev")
    result = _test_against(_TURKISH_PROJECT, cfg)

    assert result.ok is True
    assert result.issue_types == ["Epik", "Görev", "Hikaye"]  # Jira's order; sub-tasks left out


def test_test_connection_names_the_available_issue_types_when_the_chosen_one_is_missing() -> None:
    cfg = _sample_config(project_key="SCRUM", issue_type="Task")
    result = _test_against(_TURKISH_PROJECT, cfg)

    assert result.ok is False
    assert "Issue type 'Task' was not found in project 'SCRUM'" in result.message
    assert "Available: Epik, Görev, Hikaye." in result.message
    assert result.issue_types == ["Epik", "Görev", "Hikaye"]


def test_test_connection_returns_no_issue_types_when_the_project_is_not_reached() -> None:
    cfg = _sample_config()
    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/myself").mock(
            return_value=httpx.Response(401, json={"message": "Unauthorized"})
        )
        result = jira_client.test_connection(cfg)

    assert result.ok is False
    assert result.issue_types == []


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
def test_create_issue_stub_mode_is_deterministic_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "stub")
    get_settings.cache_clear()

    cfg = _sample_config()
    ref = uuid4()

    with respx.mock(assert_all_called=False) as mock:
        first = jira_client.create_issue(
            cfg,
            summary="Update CI",
            description="Add ruff check.",
            priority="High",
            assignee_account_id=None,
            parent_key=None,
            export_ref=ref,
        )
        second = jira_client.create_issue(
            cfg,
            summary="Update CI",
            description="Add ruff check.",
            priority="High",
            assignee_account_id=None,
            parent_key=None,
            export_ref=ref,
        )
        assert len(mock.calls) == 0

    assert first.startswith("EPI-")
    assert first == second


def test_create_issue_task_and_subtask_payloads_and_priority_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    get_settings.cache_clear()

    cfg = _sample_config(issue_type="Task")
    ref_task = uuid4()
    ref_sub = uuid4()

    with respx.mock() as mock:
        search_route = mock.get(
            "https://example-team.atlassian.net/rest/api/3/search/jql"
        ).mock(return_value=httpx.Response(200, json={"issues": []}))
        # Team-managed projects call the sub-task type "Subtask": it is looked up, not hard-coded.
        mock.get("https://example-team.atlassian.net/rest/api/3/project/EPI").mock(
            return_value=httpx.Response(
                200,
                json={
                    "key": "EPI",
                    "issueTypes": [
                        {"id": "10001", "name": "Task", "subtask": False},
                        {"id": "10003", "name": "Subtask", "subtask": True},
                    ],
                },
            )
        )
        create_route = mock.post(
            "https://example-team.atlassian.net/rest/api/3/issue"
        ).mock(
            side_effect=[
                httpx.Response(201, json={"key": "EPI-12"}),
                httpx.Response(201, json={"key": "EPI-13"}),
            ]
        )

        task_key = jira_client.create_issue(
            cfg,
            summary="Build Docker image",
            description="Ensure Python 3.11.",
            priority="High",
            assignee_account_id="acc-furkan",
            parent_key=None,
            export_ref=ref_task,
        )
        sub_key = jira_client.create_issue(
            cfg,
            summary="Add healthcheck",
            description="Check /health.",
            priority="Medium",
            assignee_account_id=None,
            parent_key="EPI-12",
            export_ref=ref_sub,
        )

    assert task_key == "EPI-12"
    assert sub_key == "EPI-13"
    assert search_route.call_count == 2

    task_body = json.loads(create_route.calls[0].request.content)["fields"]
    assert task_body["project"] == {"key": "EPI"}
    assert task_body["issuetype"] == {"name": "Task"}
    assert task_body["priority"] == {"name": "High"}
    assert task_body["assignee"] == {"accountId": "acc-furkan"}
    assert f"epilogos-{ref_task}" in task_body["labels"]
    assert "parent" not in task_body

    sub_body = json.loads(create_route.calls[1].request.content)["fields"]
    assert sub_body["issuetype"] == {"id": "10003"}
    assert sub_body["parent"] == {"key": "EPI-12"}
    assert sub_body["priority"] == {"name": "Medium"}
    assert "assignee" not in sub_body
    assert f"epilogos-{ref_sub}" in sub_body["labels"]


def test_create_issue_idempotent_returns_existing_key_from_jql_fr35_ac42(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    get_settings.cache_clear()

    cfg = _sample_config()
    ref = uuid4()

    with respx.mock(assert_all_called=False) as mock:
        search_route = mock.get(
            "https://example-team.atlassian.net/rest/api/3/search/jql",
            params={"jql": f'labels = "epilogos-{ref}"', "fields": "key", "maxResults": 1},
        ).mock(return_value=httpx.Response(200, json={"issues": [{"key": "EPI-99"}]}))
        create_route = mock.post(
            "https://example-team.atlassian.net/rest/api/3/issue"
        ).mock(return_value=httpx.Response(201, json={"key": "EPI-100"}))

        key = jira_client.create_issue(
            cfg,
            summary="Already created before crash",
            description="Desc",
            priority="Low",
            assignee_account_id=None,
            parent_key=None,
            export_ref=ref,
        )

    assert key == "EPI-99"
    assert search_route.called
    assert not create_route.called


def test_create_issue_retries_429_and_5xx_with_backoff_and_raises_after_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    get_settings.cache_clear()

    sleeps: list[float] = []
    monkeypatch.setattr(jira_client, "_sleep", sleeps.append)

    cfg = _sample_config(api_token="secret-token")
    ref = uuid4()

    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/search/jql").mock(
            return_value=httpx.Response(200, json={"issues": []})
        )
        create_route = mock.post("https://example-team.atlassian.net/rest/api/3/issue").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}),
                httpx.Response(503, text="Upstream error"),
                httpx.Response(201, json={"key": "EPI-77"}),
            ]
        )

        key = jira_client.create_issue(
            cfg,
            summary="Retry succeeds",
            description="Desc",
            priority="Medium",
            assignee_account_id=None,
            parent_key=None,
            export_ref=ref,
        )

    assert key == "EPI-77"
    assert create_route.call_count == 3
    assert len(sleeps) == 2
    assert sleeps[0] >= 2.0

    sleeps.clear()
    with respx.mock() as mock:
        mock.get("https://example-team.atlassian.net/rest/api/3/search/jql").mock(
            return_value=httpx.Response(200, json={"issues": []})
        )
        mock.post("https://example-team.atlassian.net/rest/api/3/issue").mock(
            return_value=httpx.Response(502, text="Bad Gateway")
        )

        with pytest.raises(JiraClientError) as exc_info:
            jira_client.create_issue(
                cfg,
                summary="Always fails",
                description="Desc",
                priority="High",
                assignee_account_id=None,
                parent_key=None,
                export_ref=uuid4(),
            )

    assert "502" in str(exc_info.value)
    assert "secret-token" not in str(exc_info.value)
    assert len(sleeps) == jira_client.MAX_CREATE_RETRIES



# --- WBS-12.4 audit fixes -------------------------------------------------------------------

_SITE = "https://example-team.atlassian.net"


def _create(cfg: JiraConfig, **overrides: object) -> str:
    kwargs: dict[str, object] = {
        "summary": "Summary",
        "description": "Desc",
        "priority": "Medium",
        "assignee_account_id": None,
        "parent_key": None,
        "export_ref": uuid4(),
    }
    kwargs.update(overrides)
    return jira_client.create_issue(cfg, **kwargs)  # type: ignore[arg-type]


@pytest.fixture
def _cloud_mode(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    monkeypatch.setenv("INFERENCE_MODE", "cloud")
    get_settings.cache_clear()
    sleeps: list[float] = []
    monkeypatch.setattr(jira_client, "_sleep", sleeps.append)
    return sleeps


def test_duplicate_check_falls_back_to_legacy_search_when_jql_endpoint_missing_fr35(
    _cloud_mode: list[float],
) -> None:
    cfg = _sample_config()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(return_value=httpx.Response(404))
        mock.get(f"{_SITE}/rest/api/3/search").mock(
            return_value=httpx.Response(200, json={"issues": [{"key": "EPI-5"}]})
        )
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-6"})
        )
        key = _create(cfg)
    assert key == "EPI-5"
    assert not create_route.called


def test_rate_limited_duplicate_check_is_retried_before_creating_fr35_fr36(
    _cloud_mode: list[float],
) -> None:
    cfg = _sample_config()
    with respx.mock() as mock:
        search_route = mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "2"}),
                httpx.Response(200, json={"issues": []}),
            ]
        )
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-7"})
        )
        key = _create(cfg)
    assert key == "EPI-7"
    assert search_route.call_count == 2
    assert create_route.call_count == 1
    assert _cloud_mode and _cloud_mode[0] >= 2.0


def test_failing_duplicate_check_never_creates_an_issue_fr35(_cloud_mode: list[float]) -> None:
    cfg = _sample_config(api_token="secret-token")
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(return_value=httpx.Response(503))
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-8"})
        )
        with pytest.raises(JiraClientError) as exc_info:
            _create(cfg)
    assert not create_route.called
    assert "secret-token" not in str(exc_info.value)
    assert len(_cloud_mode) == jira_client.MAX_CREATE_RETRIES

    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(return_value=httpx.Response(401))
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-9"})
        )
        with pytest.raises(JiraClientError, match="401"):
            _create(cfg)
    assert not create_route.called


def test_subtask_type_falls_back_to_sub_task_name_when_project_lookup_fails_ac47(
    _cloud_mode: list[float],
) -> None:
    import json

    cfg = _sample_config()
    with respx.mock() as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            return_value=httpx.Response(200, json={"issues": []})
        )
        mock.get(f"{_SITE}/rest/api/3/project/EPI").mock(return_value=httpx.Response(500))
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-13"})
        )
        _create(cfg, parent_key="EPI-12")
    body = json.loads(create_route.calls[0].request.content)["fields"]
    assert body["issuetype"] == {"name": "Sub-task"}
    assert body["parent"] == {"key": "EPI-12"}


def test_summary_is_single_line_within_jira_limit_and_description_keeps_lines(
    _cloud_mode: list[float],
) -> None:
    import json

    cfg = _sample_config()
    long_title = "Update the CI pipeline\nand the docs " + "x" * 400
    with respx.mock() as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            return_value=httpx.Response(200, json={"issues": []})
        )
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-14"})
        )
        _create(cfg, summary=long_title, description="First line.\n\nSecond line.")
    body = json.loads(create_route.calls[0].request.content)["fields"]
    assert "\n" not in body["summary"]
    assert len(body["summary"]) <= jira_client.MAX_SUMMARY_LENGTH == 255
    assert body["summary"].startswith("Update the CI pipeline and the docs")
    paragraphs = body["description"]["content"]
    assert [p["content"][0]["text"] for p in paragraphs] == ["First line.", "Second line."]


@pytest.mark.parametrize("status_code", [401, 403])
def test_auth_failure_on_duplicate_check_hints_at_the_token_and_permissions(
    _cloud_mode: list[float], status_code: int
) -> None:
    cfg = _sample_config(api_token="secret-token")
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            return_value=httpx.Response(status_code)
        )
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-10"})
        )
        with pytest.raises(JiraClientError) as exc_info:
            _create(cfg)

    message = str(exc_info.value)
    assert str(status_code) in message
    assert "/admin/jira" in message
    assert "token" in message.lower()
    assert "secret-token" not in message
    assert not create_route.called
    assert _cloud_mode == []  # not a transient error: no retry


# --- Error paths of the Jira client (WBS-12.4: coverage of the missed branches) ---


def _connection_result(
    myself: httpx.Response, project: httpx.Response | None = None
) -> JiraTestResult:
    cfg = _sample_config()
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/myself").mock(return_value=myself)
        if project is not None:
            mock.get(f"{_SITE}/rest/api/3/project/EPI").mock(return_value=project)
        return jira_client.test_connection(cfg)


def test_test_connection_reports_forbidden_credentials() -> None:
    result = _connection_result(httpx.Response(403))
    assert result.ok is False
    assert "403" in result.message


def test_test_connection_reports_other_credential_check_errors() -> None:
    result = _connection_result(httpx.Response(500))
    assert result.ok is False
    assert "HTTP 500" in result.message
    assert "verifying credentials" in result.message


@pytest.mark.parametrize("status_code", [403, 500])
def test_test_connection_reports_project_check_errors_other_than_404(status_code: int) -> None:
    result = _connection_result(
        httpx.Response(200, json={"accountId": "acc-1"}), httpx.Response(status_code)
    )
    assert result.ok is False
    assert f"HTTP {status_code}" in result.message
    assert "'EPI'" in result.message


def test_test_connection_reports_a_non_json_project_answer() -> None:
    result = _connection_result(
        httpx.Response(200, json={"accountId": "acc-1"}), httpx.Response(200, text="<html>")
    )
    assert result.ok is False
    assert "non-JSON" in result.message


def test_test_connection_accepts_a_project_without_an_issue_type_list() -> None:
    result = _test_against({"key": "EPI", "issueTypes": "not-a-list"}, _sample_config())
    assert result.ok is True
    assert result.issue_types == []


def test_search_users_reports_a_network_error() -> None:
    with respx.mock() as mock:
        mock.get(f"{_SITE}/rest/api/3/user/assignable/search").mock(
            side_effect=httpx.ConnectError("DNS lookup failed")
        )
        with pytest.raises(JiraClientError, match="ConnectError"):
            jira_client.search_users(_sample_config(), "alice")


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(200, text="<html>"), "non-JSON"),
        (httpx.Response(200, json={"users": []}), "unexpected user search payload"),
    ],
)
def test_search_users_rejects_unexpected_answers(response: httpx.Response, message: str) -> None:
    with respx.mock() as mock:
        mock.get(f"{_SITE}/rest/api/3/user/assignable/search").mock(return_value=response)
        with pytest.raises(JiraClientError, match=message):
            jira_client.search_users(_sample_config(), "alice")


def test_search_users_skips_malformed_entries() -> None:
    with respx.mock() as mock:
        mock.get(f"{_SITE}/rest/api/3/user/assignable/search").mock(
            return_value=httpx.Response(
                200,
                json=["not-a-dict", {"displayName": "No Id"}, {"accountId": "acc-1"}],
            )
        )
        users = jira_client.search_users(_sample_config(), "a")
    assert users == [JiraUser(account_id="acc-1", display_name="acc-1", email=None)]


def test_search_users_stub_returns_every_stub_user_for_an_empty_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    get_settings.cache_clear()
    try:
        users = jira_client.search_users(_sample_config(), "  ")
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        get_settings.cache_clear()
    assert [u.account_id for u in users] == ["stub-user-1", "stub-user-2"]


def _no_existing_issue(mock: respx.MockRouter) -> None:
    mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
        return_value=httpx.Response(200, json={"issues": []})
    )


def test_create_issue_retries_a_post_that_could_not_reach_jira_fr36(
    _cloud_mode: list[float],
) -> None:
    with respx.mock() as mock:
        _no_existing_issue(mock)
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            side_effect=[httpx.ConnectError("reset"), httpx.Response(201, json={"key": "EPI-20"})]
        )
        key = _create(_sample_config())
    assert key == "EPI-20"
    assert create_route.call_count == 2
    assert len(_cloud_mode) == 1


def test_create_issue_gives_up_when_jira_stays_unreachable_fr36(
    _cloud_mode: list[float],
) -> None:
    with respx.mock() as mock:
        _no_existing_issue(mock)
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            side_effect=httpx.ConnectError("reset")
        )
        with pytest.raises(JiraClientError, match="Could not reach Jira site"):
            _create(_sample_config())
    assert create_route.call_count == jira_client.MAX_CREATE_RETRIES + 1
    assert len(_cloud_mode) == jira_client.MAX_CREATE_RETRIES


def test_rejected_create_names_the_fields_but_not_their_values(
    _cloud_mode: list[float],
) -> None:
    errors = {"priority": "Priority 'Urgent-Secret' is invalid", "assignee": "acc-secret"}
    with respx.mock() as mock:
        _no_existing_issue(mock)
        mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(400, json={"errors": errors})
        )
        with pytest.raises(JiraClientError) as exc_info:
            _create(_sample_config())
    message = str(exc_info.value)
    assert message.endswith("(HTTP 400). Fields: assignee, priority.")
    assert "Urgent-Secret" not in message and "acc-secret" not in message
    assert _cloud_mode == []


@pytest.mark.parametrize(
    "response",
    [httpx.Response(400, text="Bad Request"), httpx.Response(400, json={"errors": {}})],
)
def test_rejected_create_without_field_errors_has_no_field_hint(
    _cloud_mode: list[float], response: httpx.Response
) -> None:
    with respx.mock() as mock:
        _no_existing_issue(mock)
        mock.post(f"{_SITE}/rest/api/3/issue").mock(return_value=response)
        with pytest.raises(JiraClientError) as exc_info:
            _create(_sample_config())
    assert str(exc_info.value) == "Jira rejected issue creation (HTTP 400)."


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(201, text="created"), "non-JSON"),
        (httpx.Response(201, json={"id": "10001"}), "did not include an issue key"),
    ],
)
def test_create_issue_rejects_an_answer_without_a_key(
    _cloud_mode: list[float], response: httpx.Response, message: str
) -> None:
    with respx.mock() as mock:
        _no_existing_issue(mock)
        mock.post(f"{_SITE}/rest/api/3/issue").mock(return_value=response)
        with pytest.raises(JiraClientError, match=message):
            _create(_sample_config())


def test_duplicate_check_network_error_is_retried_before_creating_fr35(
    _cloud_mode: list[float],
) -> None:
    with respx.mock() as mock:
        search_route = mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            side_effect=[httpx.ConnectError("reset"), httpx.Response(200, json={"issues": []})]
        )
        mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-21"})
        )
        key = _create(_sample_config())
    assert key == "EPI-21"
    assert search_route.call_count == 2


def test_non_json_duplicate_check_never_creates_an_issue_fr35(
    _cloud_mode: list[float],
) -> None:
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{_SITE}/rest/api/3/search/jql").mock(
            return_value=httpx.Response(200, text="<html>")
        )
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-22"})
        )
        with pytest.raises(JiraClientError, match="non-JSON"):
            _create(_sample_config())
    assert not create_route.called


@pytest.mark.parametrize(
    ("project", "expected"),
    [
        (httpx.ConnectError("reset"), {"name": "Sub-task"}),
        (httpx.Response(200, text="<html>"), {"name": "Sub-task"}),
        (httpx.Response(200, json={"issueTypes": "none"}), {"name": "Sub-task"}),
        (
            httpx.Response(200, json={"issueTypes": [{"name": "Task", "subtask": False}]}),
            {"name": "Sub-task"},
        ),
        (
            httpx.Response(200, json={"issueTypes": [{"name": "Alt görev", "subtask": True}]}),
            {"name": "Alt görev"},
        ),
        (
            httpx.Response(200, json={"issueTypes": [{"id": "10003", "subtask": True}]}),
            {"id": "10003"},
        ),
    ],
)
def test_subtask_issue_type_lookup_and_its_fallbacks_ac47(
    _cloud_mode: list[float], project: object, expected: dict[str, str]
) -> None:
    import json

    with respx.mock() as mock:
        _no_existing_issue(mock)
        route = mock.get(f"{_SITE}/rest/api/3/project/EPI")
        if isinstance(project, Exception):
            route.mock(side_effect=project)
        else:
            route.mock(return_value=project)
        create_route = mock.post(f"{_SITE}/rest/api/3/issue").mock(
            return_value=httpx.Response(201, json={"key": "EPI-23"})
        )
        _create(_sample_config(), parent_key="EPI-12")
    body = json.loads(create_route.calls[0].request.content)["fields"]
    assert body["issuetype"] == expected


@pytest.mark.parametrize(
    ("parent_key", "expected"),
    [(None, {"name": "Task"}), ("EPI-12", {"name": "Sub-task"})],
)
def test_issue_payload_picks_the_issue_type_when_none_is_given(
    parent_key: str | None, expected: dict[str, str]
) -> None:
    payload = jira_client._build_issue_payload(
        _sample_config(),
        summary="S",
        description="",
        priority="High",
        assignee_account_id=" acc-1 ",
        parent_key=parent_key,
        label="epilogos-x",
    )
    fields = payload["fields"]
    assert fields["issuetype"] == expected
    assert fields["assignee"] == {"accountId": "acc-1"}
    assert fields["description"]["content"] == [{"type": "paragraph", "content": []}]


def test_backoff_ignores_a_retry_after_header_that_is_not_a_number() -> None:
    response = httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
    assert jira_client._compute_backoff_seconds(0, response) == jira_client._compute_backoff_seconds(
        0, None
    )
