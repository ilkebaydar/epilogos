"""Steps for 01_accounts_and_access_control.feature (FR-01…FR-06, NFR-17)."""

from datetime import UTC, datetime, timedelta

import pytest
from pytest_bdd import given, parsers, then, when
from sqlalchemy import select

from app.core import security
from app.core.security import create_refresh_token, decode_token
from app.db.models import User
from tests.auth_helpers import PASSWORD

SHORT_PASSWORD = "short"  # below MIN_PASSWORD_LENGTH (8)


# --- Given ----------------------------------------------------------------------------------


@given(parsers.parse('a user registered with "{email}" and a valid password'))
@given(parsers.parse('a user registered with "{email}"'))
def registered_user(ctx: dict, make_user, run, email: str) -> None:
    ctx["user"] = run(make_user(email=email, password=PASSWORD))


@given(parsers.parse('a logged-in user with role "{role}"'))
def logged_in_user(ctx: dict, make_user, auth_headers, run, role: str) -> None:
    ctx["user"] = run(make_user(role))
    ctx["headers"] = auth_headers(ctx["user"])


@given("a user whose access token expired and whose refresh token was issued 2 days ago")
def refresh_token_two_days_old(
    ctx: dict, make_user, run, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx["user"] = run(make_user())
    two_days_ago = datetime.now(UTC) - timedelta(days=2)
    with monkeypatch.context() as patch:
        patch.setattr(security, "_now", lambda: two_days_ago)
        ctx["refresh_token"] = create_refresh_token(ctx["user"].id)


@given(parsers.parse('no account exists for "{email}"'))
def no_account(db, run, email: str) -> None:
    assert run(db.scalar(select(User).where(User.email == email))) is None


@given(parsers.parse('a Member "{m}" and an Admin "{a}"'))
def member_and_admin(ctx: dict, make_user, run, m: str, a: str) -> None:
    ctx["users"] = {m: run(make_user("Member")), a: run(make_user("Admin"))}


@given("a person registering with a password shorter than the minimum length")
def short_password(ctx: dict) -> None:
    ctx["registration"] = {"email": "short@example.com", "password": SHORT_PASSWORD}


# --- When -----------------------------------------------------------------------------------


def _login(ctx: dict, db_client, run, password: str) -> None:
    body = {"email": ctx["user"].email, "password": password}
    ctx["response"] = run(db_client.post("/api/auth/login", json=body))


@when("the user logs in with the same e-mail and password")
def login(ctx: dict, db_client, run) -> None:
    _login(ctx, db_client, run, PASSWORD)


@when(parsers.parse('someone logs in with "{email}" and a wrong password'))
def login_wrong_password(ctx: dict, db_client, run, email: str) -> None:
    assert ctx["user"].email == email
    _login(ctx, db_client, run, PASSWORD + "-wrong")


@when("the user asks for a new access token with the refresh token")
def refresh(ctx: dict, db_client, run) -> None:
    body = {"refresh_token": ctx["refresh_token"]}
    ctx["response"] = run(db_client.post("/api/auth/refresh", json=body))


@when("the user tries to save a Jira connection")
def save_jira_connection(ctx: dict, db_client, run) -> None:
    body = {
        "site_url": "https://example.atlassian.net",
        "account_email": "admin@example.com",
        "api_token": "token",
        "project_key": "EPI",
    }
    ctx["response"] = run(
        db_client.put("/api/jira/connection", json=body, headers=ctx["headers"])
    )


@when(parsers.parse('a person registers with "{email}" and a valid password'))
def register(ctx: dict, db_client, run, email: str) -> None:
    ctx["email"] = email
    body = {"email": email, "password": PASSWORD}
    ctx["response"] = run(db_client.post("/api/auth/register", json=body))


@when("the person submits the registration")
def submit_registration(ctx: dict, db_client, run) -> None:
    ctx["response"] = run(db_client.post("/api/auth/register", json=ctx["registration"]))


def _change_role(ctx: dict, db_client, auth_headers, run, actor: str, target, role: str):
    ctx["response"] = run(
        db_client.patch(
            f"/api/users/{target.id}/role",
            json={"role": role},
            headers=auth_headers(ctx["users"][actor]),
        )
    )


@when(parsers.parse('"{actor}" tries to change the role of another user to "{role}"'))
def change_other_role(ctx: dict, db_client, auth_headers, run, actor: str, role: str) -> None:
    other = next(u for name, u in ctx["users"].items() if name != actor)
    _change_role(ctx, db_client, auth_headers, run, actor, other, role)


@when(parsers.parse('"{actor}" changes the role of "{target}" to "{role}"'))
def change_role(
    ctx: dict, db_client, auth_headers, run, actor: str, target: str, role: str
) -> None:
    _change_role(ctx, db_client, auth_headers, run, actor, ctx["users"][target], role)
    assert ctx["response"].status_code == 200, ctx["response"].text


# --- Then -----------------------------------------------------------------------------------


def _assert_access_token(ctx: dict) -> None:
    response = ctx["response"]
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    assert decode_token(token, expected_type="access") == ctx["user"].id


@then("the system issues an access token")
@then("the system issues a new access token")
def access_token_issued(ctx: dict) -> None:
    _assert_access_token(ctx)


@then("no access token is issued")
def no_access_token(ctx: dict) -> None:
    response = ctx["response"]
    assert response.status_code == 401
    assert "access_token" not in response.json()
    assert "access_token" not in response.cookies


@then(parsers.parse('an account with the role "{role}" is created'))
def account_created(ctx: dict, db, run, role: str) -> None:
    assert ctx["response"].status_code == 201, ctx["response"].text
    user = run(db.scalar(select(User).where(User.email == ctx["email"])))
    run(db.refresh(user, ["role"]))
    assert user.role.name == role


@then(parsers.parse('"{name}" has the role "{role}"'))
def has_role(ctx: dict, db_client, auth_headers, run, name: str, role: str) -> None:
    me = run(db_client.get("/api/auth/me", headers=auth_headers(ctx["users"][name])))
    assert me.json()["role"] == role


@then("the registration is refused")
def registration_refused(ctx: dict) -> None:
    assert ctx["response"].status_code == 422


@then("no account is created")
def no_account_created(ctx: dict, db, run) -> None:
    email = ctx["registration"]["email"]
    assert run(db.scalar(select(User).where(User.email == email))) is None
