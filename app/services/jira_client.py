"""Jira Cloud REST v3 client (CONTRACTS §2.4, WBS-10.1).

Uses HTTP Basic auth (account e-mail + API token). Never logs credentials or API tokens.
"""

from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.schemas.jira import JiraConfig, JiraTestResult, JiraUser

REQUEST_TIMEOUT_SECONDS = 15.0


class JiraClientError(RuntimeError):
    """Raised when an upstream Jira REST call fails unexpectedly."""


def _build_client(cfg: JiraConfig) -> httpx.Client:
    return httpx.Client(
        base_url=cfg.site_url.rstrip("/"),
        auth=httpx.BasicAuth(cfg.account_email, cfg.api_token),
        headers={"Accept": "application/json"},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )


def test_connection(cfg: JiraConfig) -> JiraTestResult:
    """Verify Jira Cloud credentials, target project, and configured issue type."""
    if get_settings().inference_mode == "stub" and get_settings().app_env != "test":
        return JiraTestResult(
            ok=True,
            message=f"Connected to {cfg.project_key} ({cfg.issue_type}) [stub].",
        )
    try:
        with _build_client(cfg) as client:
            myself_resp = client.get("/rest/api/3/myself")
            if myself_resp.status_code == 401:
                return JiraTestResult(
                    ok=False,
                    message=(
                        "Jira rejected the API token (401 Unauthorized). "
                        "Check the token and account e-mail."
                    ),
                )
            if myself_resp.status_code == 403:
                return JiraTestResult(
                    ok=False,
                    message="Jira denied access (403 Forbidden). Check account permissions.",
                )
            if myself_resp.status_code >= 400:
                return JiraTestResult(
                    ok=False,
                    message=(
                        f"Jira returned HTTP {myself_resp.status_code} "
                        "while verifying credentials."
                    ),
                )

            project_path = f"/rest/api/3/project/{quote(cfg.project_key, safe='')}"
            project_resp = client.get(project_path)
            if project_resp.status_code == 404:
                return JiraTestResult(
                    ok=False,
                    message=f"Project '{cfg.project_key}' was not found or is inaccessible.",
                )
            if project_resp.status_code >= 400:
                return JiraTestResult(
                    ok=False,
                    message=(
                        f"Jira returned HTTP {project_resp.status_code} "
                        f"while checking project '{cfg.project_key}'."
                    ),
                )

            project_data = project_resp.json()
            if isinstance(project_data, dict):
                issue_types = project_data.get("issueTypes")
                if isinstance(issue_types, list) and issue_types:
                    available = {
                        str(it.get("name", "")).strip().casefold()
                        for it in issue_types
                        if isinstance(it, dict) and it.get("name")
                    }
                    if available and cfg.issue_type.strip().casefold() not in available:
                        return JiraTestResult(
                            ok=False,
                            message=(
                                f"Issue type '{cfg.issue_type}' was not found "
                                f"in project '{cfg.project_key}'."
                            ),
                        )
    except httpx.RequestError as exc:
        return JiraTestResult(
            ok=False,
            message=f"Could not reach Jira site ({exc.__class__.__name__}).",
        )
    except ValueError:
        return JiraTestResult(
            ok=False,
            message="Jira returned an unexpected non-JSON response.",
        )

    return JiraTestResult(
        ok=True,
        message=f"Connected to {cfg.project_key} ({cfg.issue_type}).",
    )


def search_users(cfg: JiraConfig, query: str) -> list[JiraUser]:
    """Search assignable users in the configured Jira project (FR-33)."""
    if get_settings().inference_mode == "stub" and get_settings().app_env != "test":
        q = query.strip()
        stub_users = [
            JiraUser(
                account_id="stub-user-1",
                display_name="Ada Lovelace",
                email="ada@example.com",
            ),
            JiraUser(
                account_id="stub-user-2",
                display_name="Grace Hopper",
                email="grace@example.com",
            ),
        ]
        if not q:
            return stub_users
        return [
            u
            for u in stub_users
            if q.casefold() in u.display_name.casefold()
            or (u.email and q.casefold() in u.email.casefold())
        ]
    try:
        with _build_client(cfg) as client:
            resp = client.get(
                "/rest/api/3/user/assignable/search",
                params={"project": cfg.project_key, "query": query.strip()},
            )
    except httpx.RequestError as exc:
        raise JiraClientError(
            f"Could not reach Jira site ({exc.__class__.__name__})."
        ) from exc

    if resp.status_code >= 400:
        raise JiraClientError(
            f"Jira returned HTTP {resp.status_code} while searching project users."
        )

    try:
        payload = resp.json()
    except ValueError as exc:
        raise JiraClientError("Jira returned an unexpected non-JSON response.") from exc

    if not isinstance(payload, list):
        raise JiraClientError("Jira returned an unexpected user search payload.")

    users: list[JiraUser] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        if entry.get("active") is False:
            continue
        account_id = entry.get("accountId")
        if not account_id:
            continue
        display_name = str(entry.get("displayName") or account_id)
        email = entry.get("emailAddress")
        users.append(
            JiraUser(
                account_id=str(account_id),
                display_name=display_name,
                email=str(email) if email else None,
            )
        )
    return users
