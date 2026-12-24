"""Jira Cloud REST v3 client (CONTRACTS §2.4, WBS-10.1/10.2).

Uses HTTP Basic auth (account e-mail + API token). Never logs credentials or API tokens.
"""

import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.schemas.jira import JiraConfig, JiraTestResult, JiraUser

REQUEST_TIMEOUT_SECONDS = 15.0
MAX_CREATE_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0
MAX_SUMMARY_LENGTH = 255
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_PRIORITY_MAP = {
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}
_sleep: Callable[[float], None] = time.sleep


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
            names = _parent_issue_type_names(project_data)
            if names and cfg.issue_type.strip().casefold() not in {n.casefold() for n in names}:
                return JiraTestResult(
                    ok=False,
                    message=(
                        f"Issue type '{cfg.issue_type}' was not found "
                        f"in project '{cfg.project_key}'. Available: {', '.join(names)}."
                    ),
                    issue_types=names,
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
        issue_types=names,
    )


def _parent_issue_type_names(project_data: object) -> list[str]:
    """The project's issue-type names in Jira's order, without sub-task types.

    Names are whatever the project stores: a team-managed project created in Turkish has "Görev"
    where an English one has "Task", and asking in English does not change them.
    """
    issue_types = project_data.get("issueTypes") if isinstance(project_data, dict) else None
    if not isinstance(issue_types, list):
        return []
    names: list[str] = []
    for issue_type in issue_types:
        if not isinstance(issue_type, dict) or issue_type.get("subtask") is True:
            continue
        name = str(issue_type.get("name") or "").strip()
        if name and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    return names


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


def create_issue(
    cfg: JiraConfig,
    *,
    summary: str,
    description: str,
    priority: str,
    assignee_account_id: str | None,
    parent_key: str | None,
    export_ref: UUID,
) -> str:
    """Create a Jira Task or Sub-task idempotently using ``epilogos-<export_ref>`` (FR-35)."""
    if get_settings().inference_mode == "stub":
        issue_num = int(export_ref.hex[:4], 16) % 900 + 100
        return f"{cfg.project_key}-{issue_num}"

    label = f"epilogos-{export_ref}"

    with _build_client(cfg) as client:
        issue_type = (
            _resolve_subtask_issue_type(client, cfg)
            if parent_key and parent_key.strip()
            else {"name": cfg.issue_type}
        )
        payload = _build_issue_payload(
            cfg,
            summary=summary,
            description=description,
            priority=priority,
            assignee_account_id=assignee_account_id,
            parent_key=parent_key,
            label=label,
            issue_type=issue_type,
        )
        for attempt in range(MAX_CREATE_RETRIES + 1):
            # Duplicate check first (FR-35): it also covers a POST that timed out or got a 5xx
            # after Jira had already created the issue. If the check itself cannot run, never
            # create blindly: back off and retry, or give up and report the item (FR-36).
            try:
                existing_key = _find_existing_issue_key(client, label)
            except _RetryableJiraError as exc:
                if attempt >= MAX_CREATE_RETRIES:
                    raise JiraClientError(
                        f"{exc.message} while checking for an existing issue."
                    ) from None
                _sleep(_compute_backoff_seconds(attempt, exc.response))
                continue
            if existing_key is not None:
                return existing_key

            try:
                resp = client.post("/rest/api/3/issue", json=payload)
            except httpx.RequestError as exc:
                if attempt >= MAX_CREATE_RETRIES:
                    raise JiraClientError(
                        f"Could not reach Jira site ({exc.__class__.__name__})."
                    ) from exc
                _sleep(_compute_backoff_seconds(attempt, None))
                continue

            if resp.status_code in _RETRYABLE_STATUS_CODES:
                if attempt >= MAX_CREATE_RETRIES:
                    raise JiraClientError(
                        f"Jira returned HTTP {resp.status_code} while creating issue."
                    )
                _sleep(_compute_backoff_seconds(attempt, resp))
                continue

            if resp.status_code >= 400:
                raise JiraClientError(
                    f"Jira rejected issue creation (HTTP {resp.status_code})."
                    f"{_auth_hint(resp.status_code) or _jira_error_hint(resp)}"
                )

            try:
                data = resp.json()
            except ValueError as exc:
                raise JiraClientError("Jira returned an unexpected non-JSON response.") from exc

            key = data.get("key") if isinstance(data, dict) else None
            if not key:
                raise JiraClientError("Jira response did not include an issue key.")
            return str(key)

    raise JiraClientError("Exhausted Jira issue creation retries.")


class _RetryableJiraError(Exception):
    """A transient failure (429/5xx/network) of a read-only Jira call inside ``create_issue``."""

    def __init__(self, message: str, response: httpx.Response | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.response = response


# Jira Cloud removed GET /rest/api/3/search in favour of /search/jql; the legacy path is only
# tried when the new one does not exist on the site.
_SEARCH_PATHS = ("/rest/api/3/search/jql", "/rest/api/3/search")


def _find_existing_issue_key(client: httpx.Client, label: str) -> str | None:
    """Key of the issue carrying ``label``; None when there is none.

    Raises ``_RetryableJiraError`` for 429/5xx/network errors and ``JiraClientError`` for other
    failures, so the caller never creates an issue without a successful duplicate check.
    """
    params = {"jql": f'labels = "{label}"', "fields": "key", "maxResults": 1}
    for index, path in enumerate(_SEARCH_PATHS):
        try:
            resp = client.get(path, params=params)
        except httpx.RequestError as exc:
            raise _RetryableJiraError(f"Could not reach Jira site ({exc.__class__.__name__})") from None
        is_last = index == len(_SEARCH_PATHS) - 1
        if resp.status_code in (404, 405, 410) and not is_last:
            continue
        if resp.status_code in _RETRYABLE_STATUS_CODES:
            raise _RetryableJiraError(f"Jira returned HTTP {resp.status_code}", resp)
        if resp.status_code >= 400:
            raise JiraClientError(
                f"Jira returned HTTP {resp.status_code} while checking for an existing issue."
                f"{_auth_hint(resp.status_code)}"
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise JiraClientError("Jira returned an unexpected non-JSON response.") from exc
        issues = data.get("issues") if isinstance(data, dict) else None
        if isinstance(issues, list) and issues:
            first = issues[0]
            if isinstance(first, dict) and first.get("key"):
                return str(first["key"])
        return None
    return None


def _resolve_subtask_issue_type(client: httpx.Client, cfg: JiraConfig) -> dict[str, str]:
    """The project's sub-task issue type (FR-32, AC-47).

    Company-managed projects call it "Sub-task", team-managed ones "Subtask", so it is looked up
    by its ``subtask`` flag. Falls back to the name "Sub-task" if the lookup fails.
    """
    fallback = {"name": "Sub-task"}
    try:
        resp = client.get(f"/rest/api/3/project/{quote(cfg.project_key, safe='')}")
        if resp.status_code >= 400:
            return fallback
        data = resp.json()
    except (httpx.RequestError, ValueError):
        return fallback
    issue_types = data.get("issueTypes") if isinstance(data, dict) else None
    if not isinstance(issue_types, list):
        return fallback
    for issue_type in issue_types:
        if isinstance(issue_type, dict) and issue_type.get("subtask") is True:
            if issue_type.get("id"):
                return {"id": str(issue_type["id"])}
            if issue_type.get("name"):
                return {"name": str(issue_type["name"])}
    return fallback


def _auth_hint(status_code: int) -> str:
    """What the user can do about a 401/403 (shown in the export result); empty otherwise."""
    if status_code == 401:
        return (
            " Jira rejected the credentials: an Admin should check the API token and account"
            " e-mail in /admin/jira and run Test connection."
        )
    if status_code == 403:
        return (
            " Jira denied access: an Admin should check the API token and the account's access"
            " to the project in /admin/jira and run Test connection."
        )
    return ""


def _jira_error_hint(resp: httpx.Response) -> str:
    """Field names Jira complained about (no values), e.g. " Fields: priority, assignee."."""
    try:
        data = resp.json()
    except ValueError:
        return ""
    errors = data.get("errors") if isinstance(data, dict) else None
    if not isinstance(errors, dict) or not errors:
        return ""
    return " Fields: " + ", ".join(sorted(str(name) for name in errors)) + "."


def _clean_summary(summary: str) -> str:
    """Jira summaries are one line of at most 255 characters."""
    single_line = " ".join(summary.split())
    if len(single_line) <= MAX_SUMMARY_LENGTH:
        return single_line
    return single_line[: MAX_SUMMARY_LENGTH - 1].rstrip() + "…"


def _description_doc(description: str) -> dict[str, Any]:
    """Atlassian Document Format: one paragraph per non-empty line."""
    lines = [line.strip() for line in description.splitlines() if line.strip()]
    content: list[dict[str, Any]] = [
        {"type": "paragraph", "content": [{"type": "text", "text": line}]} for line in lines
    ]
    if not content:
        content = [{"type": "paragraph", "content": []}]
    return {"type": "doc", "version": 1, "content": content}


def _build_issue_payload(
    cfg: JiraConfig,
    *,
    summary: str,
    description: str,
    priority: str,
    assignee_account_id: str | None,
    parent_key: str | None,
    label: str,
    issue_type: dict[str, str] | None = None,
) -> dict[str, Any]:
    cleaned_parent = parent_key.strip() if parent_key else None
    cleaned_assignee = assignee_account_id.strip() if assignee_account_id else None
    mapped_priority = _PRIORITY_MAP.get(priority.strip().lower(), "Medium")
    if issue_type is None:
        issue_type = {"name": "Sub-task"} if cleaned_parent else {"name": cfg.issue_type}

    fields: dict[str, Any] = {
        "project": {"key": cfg.project_key},
        "summary": _clean_summary(summary),
        "description": _description_doc(description),
        "issuetype": issue_type,
        "priority": {"name": mapped_priority},
        "labels": [label],
    }
    if cleaned_parent:
        fields["parent"] = {"key": cleaned_parent}
    if cleaned_assignee:
        fields["assignee"] = {"accountId": cleaned_assignee}
    return {"fields": fields}


def _compute_backoff_seconds(attempt: int, response: httpx.Response | None) -> float:
    delay = min(INITIAL_BACKOFF_SECONDS * (2**attempt), MAX_BACKOFF_SECONDS)
    if response is not None:
        retry_after = response.headers.get("retry-after")
        if retry_after is not None:
            try:
                parsed = float(retry_after)
            except ValueError:
                parsed = 0.0
            if parsed > 0:
                delay = max(delay, min(parsed, MAX_BACKOFF_SECONDS))
    return float(delay)
