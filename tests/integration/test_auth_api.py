"""WBS-1.2: register, login, refresh, logout, me (FR-01, FR-02, FR-06, NFR-01, NFR-17).

AC-01, AC-02, AC-37, AC-38, AC-44, AC-50.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import get_settings
from app.db.models import Role, User
from tests.auth_helpers import PASSWORD, bearer, make_user, use_test_secret


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


def _cookies(response: httpx.Response) -> dict[str, str]:
    """Set-Cookie header per cookie name (attributes included, lower-cased)."""
    return {h.split("=", 1)[0]: h.lower() for h in response.headers.get_list("set-cookie")}


async def _login(client: httpx.AsyncClient, email: str, password: str = PASSWORD) -> httpx.Response:
    return await client.post("/api/auth/login", json={"email": email, "password": password})


# --- register (FR-01, NFR-17) -----------------------------------------------------------------


async def test_register_creates_a_member_ac44(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    res = await db_client.post(
        "/api/auth/register", json={"email": "New@Example.com", "password": PASSWORD}
    )
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == "new@example.com"
    assert body["role"] == "Member"
    assert set(body) == {"id", "email", "role", "created_at"}  # UserOut, no hash

    user = (await db.execute(select(User).where(User.email == "new@example.com"))).scalar_one()
    assert user.password_hash != PASSWORD and user.password_hash.startswith("$2")


async def test_short_password_is_refused_and_no_account_is_created_ac38(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    res = await db_client.post(
        "/api/auth/register", json={"email": "short@example.com", "password": "1234567"}
    )
    assert res.status_code == 422
    assert "8 characters" in str(res.json()["detail"])
    count = await db.scalar(select(func.count()).where(User.email == "short@example.com"))
    assert count == 0


async def test_registering_an_existing_email_is_refused(db_client: httpx.AsyncClient) -> None:
    first = await db_client.post(
        "/api/auth/register", json={"email": "dup@example.com", "password": PASSWORD}
    )
    again = await db_client.post(
        "/api/auth/register", json={"email": "DUP@example.com", "password": PASSWORD}
    )
    assert first.status_code == 201
    assert again.status_code == 409


async def test_nobody_can_register_as_admin(db_client: httpx.AsyncClient, db: AsyncSession) -> None:
    res = await db_client.post(
        "/api/auth/register",
        json={"email": "sneaky@example.com", "password": PASSWORD, "role": "Admin"},
    )
    assert res.json()["role"] == "Member"
    user = (await db.execute(select(User).where(User.email == "sneaky@example.com"))).scalar_one()
    assert user.role.name == "Member"


# --- login (FR-01, FR-02) ---------------------------------------------------------------------


async def test_login_issues_tokens_and_sets_httponly_cookies_ac01(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await make_user(db, email="dev@example.com")
    res = await _login(db_client, "DEV@example.com")
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert security.decode_token(body["access_token"], expected_type="access") == user.id
    assert security.decode_token(body["refresh_token"], expected_type="refresh") == user.id

    cookies = _cookies(res)
    assert {"access_token", "refresh_token"} <= set(cookies)
    for header in cookies.values():
        assert "httponly" in header
        assert "samesite=lax" in header
        assert "secure" not in header  # only when APP_ENV=production
    assert "path=/api/auth" in cookies["refresh_token"]


async def test_login_cookies_are_secure_in_production(
    db_client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await make_user(db, email="prod@example.com")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", "x" * 44)  # production refuses to start without it
    get_settings.cache_clear()
    res = await _login(db_client, "prod@example.com")
    assert all("secure" in h for h in _cookies(res).values())


async def test_wrong_password_and_unknown_email_get_the_same_answer_ac37(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    await make_user(db, email="dev2@example.com")
    wrong = await _login(db_client, "dev2@example.com", "wrong-password")
    unknown = await _login(db_client, "nobody@example.com")
    for res in (wrong, unknown):
        assert res.status_code == 401
        assert "access_token" not in res.text
        assert not _cookies(res)
    assert wrong.json() == unknown.json()  # does not reveal whether the e-mail exists


# --- current user (FR-06) ---------------------------------------------------------------------


async def test_me_accepts_a_bearer_header_or_the_cookie(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await make_user(db, "Viewer")
    by_header = await db_client.get("/api/auth/me", headers=bearer(user))
    assert by_header.status_code == 200
    assert by_header.json()["email"] == user.email
    assert by_header.json()["role"] == "Viewer"

    await _login(db_client, user.email)  # stores the access_token cookie in the client
    by_cookie = await db_client.get("/api/auth/me")
    assert by_cookie.status_code == 200
    assert by_cookie.json()["id"] == str(user.id)


async def test_requests_without_a_valid_access_token_get_401_ac02(
    db_client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(db)
    monkeypatch.setattr(security, "_now", lambda: datetime.now(UTC) - timedelta(minutes=31))
    expired = security.create_access_token(user.id)
    monkeypatch.setattr(security, "_now", lambda: datetime.now(UTC))
    refresh = security.create_refresh_token(user.id)

    for headers in [
        {},
        {"Authorization": "Bearer garbage"},
        {"Authorization": f"Bearer {expired}"},
        {"Authorization": f"Bearer {refresh}"},  # a refresh token is not an access token
        {"Authorization": f"Basic {expired}"},
    ]:
        res = await db_client.get("/api/auth/me", headers=headers)
        assert res.status_code == 401, headers
        assert res.headers.get("www-authenticate") == "Bearer"


async def test_role_change_applies_to_the_next_request(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await make_user(db, "Member")
    headers = bearer(user)
    viewer_role = (await db.execute(select(Role).where(Role.name == "Viewer"))).scalar_one()
    user.role_id = viewer_role.id
    await db.flush()
    db.expire(user)
    assert (await db_client.get("/api/auth/me", headers=headers)).json()["role"] == "Viewer"


async def test_token_of_a_deleted_user_is_rejected(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await make_user(db)
    headers = bearer(user)
    await db.delete(user)
    await db.flush()
    assert (await db_client.get("/api/auth/me", headers=headers)).status_code == 401


# --- refresh and logout (FR-02) ---------------------------------------------------------------


async def test_refresh_token_from_two_days_ago_gives_a_new_access_token_ac50(
    db_client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(db)
    monkeypatch.setattr(security, "_now", lambda: datetime.now(UTC) - timedelta(days=2))
    old_refresh = security.create_refresh_token(user.id)
    monkeypatch.setattr(security, "_now", lambda: datetime.now(UTC))

    by_body = await db_client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert by_body.status_code == 200
    new_access = by_body.json()["access_token"]
    assert security.decode_token(new_access, expected_type="access") == user.id
    assert "access_token" in _cookies(by_body)

    db_client.cookies.set("refresh_token", old_refresh, path="/api/auth")
    by_cookie = await db_client.post("/api/auth/refresh")
    assert by_cookie.status_code == 200
    me = await db_client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.json()["id"] == str(user.id)


async def test_refresh_needs_a_valid_refresh_token(
    db_client: httpx.AsyncClient, db: AsyncSession
) -> None:
    user = await make_user(db)
    access = security.create_access_token(user.id)
    for body in [None, {"refresh_token": "garbage"}, {"refresh_token": access}]:
        res = await db_client.post("/api/auth/refresh", json=body)
        assert res.status_code == 401, body


async def test_logout_clears_both_cookies(db_client: httpx.AsyncClient, db: AsyncSession) -> None:
    user = await make_user(db)
    await _login(db_client, user.email)
    res = await db_client.post("/api/auth/logout")
    assert res.status_code == 204
    cookies = _cookies(res)
    assert {"access_token", "refresh_token"} <= set(cookies)
    assert all("max-age=0" in h for h in cookies.values())
    assert "path=/api/auth" in cookies["refresh_token"]
    assert (await db_client.get("/api/auth/me")).status_code == 401


# --- bcrypt off the event loop (review of #25: NFR-06) ----------------------------------------


async def test_password_hashing_runs_in_the_thread_pool(
    db_client: httpx.AsyncClient, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api import auth

    calls: list[str] = []
    real = auth.run_in_threadpool

    async def _spy(func, *args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(func.__name__)
        return await real(func, *args, **kwargs)

    monkeypatch.setattr(auth, "run_in_threadpool", _spy)
    await db_client.post(
        "/api/auth/register", json={"email": "pool@example.com", "password": PASSWORD}
    )
    await _login(db_client, "pool@example.com")
    await _login(db_client, "nobody-pool@example.com")
    assert calls == ["hash_password", "verify_password", "verify_password"]
