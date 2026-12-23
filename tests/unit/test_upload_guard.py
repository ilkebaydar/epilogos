"""WBS-12.4 (Abdul): a bad upload is refused before its body is read (review of PR #26, point 5).

FastAPI reads the whole body before the endpoint's login and size checks run, so the status code
alone proves nothing: these tests count how many bytes the app takes from the connection.
No database: a request that gets past the guard ends at the form check (422), before any query.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api import meetings
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token, create_refresh_token
from app.main import MAX_JSON_BODY_BYTES, app
from tests.auth_helpers import use_test_secret

MIB = 1024 * 1024
CHUNK = 64 * 1024
UPLOAD = "/api/meetings"
LOGIN = "/api/auth/login"

FORM_START = (
    b"--epilogos\r\n"
    b'Content-Disposition: form-data; name="%s"; filename="a.mp4"\r\n'
    b"Content-Type: video/mp4\r\n\r\n"
)
FORM_END = b"\r\n--epilogos--\r\n"


@pytest.fixture(autouse=True)
def one_mb_limit(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def member(monkeypatch: pytest.MonkeyPatch) -> None:
    """The endpoint gets a Member without asking the database; the guard does not use this."""
    user = SimpleNamespace(id=uuid4(), role="Member")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)


@dataclass
class Answer:
    status: int
    text: str
    headers: dict[str, str]
    read: int  # bytes the app took from the connection


async def _send(
    path: str,
    body: bytes,
    content_type: str,
    *,
    headers: dict[str, str] | None = None,
    declared: str | None = None,
    method: str = "POST",
) -> Answer:
    """One request straight to the app, 64 KiB at a time. ``declared`` is its Content-Length."""
    sent = {"content-type": content_type, **(headers or {})}
    if declared is not None:
        sent["content-length"] = declared
    position = 0
    start: dict = {}
    answer = b""

    async def receive() -> dict:
        nonlocal position
        chunk = body[position : position + CHUNK]
        position += len(chunk)
        return {"type": "http.request", "body": chunk, "more_body": position < len(body)}

    async def send(message: dict) -> None:
        nonlocal answer
        if message["type"] == "http.response.start":
            start.update(message)
        else:
            answer += message.get("body", b"")

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(k.encode(), v.encode("latin-1")) for k, v in sent.items()],
        "client": ("test", 1),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    raw = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    return Answer(start["status"], answer.decode(), raw, position)


async def _upload(size: int, *, field: bytes = b"file", declare: bool = True, **kwargs) -> Answer:
    body = FORM_START % field + b"\0" * size + FORM_END
    if declare:
        kwargs.setdefault("declared", str(len(body)))
    return await _send(UPLOAD, body, "multipart/form-data; boundary=epilogos", **kwargs)


def _bearer(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


# --- login --------------------------------------------------------------------------------------


@pytest.mark.parametrize("declare", [True, False], ids=["declared", "undeclared"])
async def test_an_upload_without_a_login_is_refused_unread(declare: bool) -> None:
    answer = await _upload(8 * MIB, declare=declare)
    assert answer.status == 401
    assert answer.text == '{"detail":"Not authenticated"}'
    assert answer.headers["www-authenticate"] == "Bearer"
    assert answer.read == 0


@pytest.mark.parametrize("kind", ["garbage", "refresh", "garbage cookie", "bad header, good cookie"])
async def test_an_upload_with_an_invalid_token_is_refused_unread(kind: str) -> None:
    headers = {
        "garbage": _bearer("not-a-jwt"),
        "refresh": _bearer(create_refresh_token(uuid4())),
        "garbage cookie": {"cookie": "access_token=not-a-jwt"},
        # An explicit header wins over the cookie, as in get_current_user.
        "bad header, good cookie": {
            **_bearer("not-a-jwt"),
            "cookie": f"access_token={create_access_token(uuid4())}",
        },
    }[kind]
    answer = await _upload(8 * MIB, headers=headers)
    assert answer.status == 401
    assert answer.read == 0


@pytest.mark.parametrize("where", ["header", "cookie"])
async def test_a_valid_login_gets_past_the_guard(member: None, where: str) -> None:
    token = create_access_token(uuid4())
    headers = _bearer(token) if where == "header" else {"cookie": f"access_token={token}"}
    size = MIB // 2
    # The wrong field name: the form is read and refused by the endpoint, without a database.
    answer = await _upload(size, field=b"other", headers=headers)
    assert answer.status == 422
    assert answer.read > size


# --- size ---------------------------------------------------------------------------------------


async def test_a_declared_size_over_the_limit_is_refused_unread_ac06() -> None:
    answer = await _upload(8 * MIB, headers=_bearer(create_access_token(uuid4())))
    assert answer.status == 413
    assert "file size rule: at most 1 MB" in answer.text
    assert answer.read == 0


def test_the_upload_route_counts_the_bytes_that_arrive() -> None:
    """For a missing or false Content-Length. Set when the app starts, so not 1 MB here."""
    route = next(r for r in meetings.router.routes if r.path == "/meetings" and "POST" in r.methods)
    assert route.max_body_size == meetings.UPLOAD_BODY_LIMIT


@pytest.mark.parametrize("declared", ["abc", "-5", "\u00b2"])
async def test_a_malformed_content_length_does_not_crash_the_guard(
    member: None, declared: str
) -> None:
    answer = await _upload(
        100, field=b"other", declared=declared, headers=_bearer(create_access_token(uuid4()))
    )
    assert answer.status == 422


# --- other routes -------------------------------------------------------------------------------


async def test_a_large_json_body_is_refused_unread() -> None:
    body = b'{"email": "' + b"a" * (8 * MIB) + b'", "password": "x"}'
    answer = await _send(LOGIN, body, "application/json", declared=str(len(body)))
    assert answer.status == 413
    assert answer.read == 0


async def test_a_large_json_body_of_undeclared_size_stops_at_the_limit() -> None:
    body = b'{"email": "' + b"a" * (8 * MIB) + b'", "password": "x"}'
    answer = await _send(LOGIN, body, "application/json")
    assert answer.status == 413
    assert answer.read <= MAX_JSON_BODY_BYTES + CHUNK


async def test_a_normal_request_without_a_login_still_reaches_its_route() -> None:
    answer = await _send(LOGIN, b'{"email": "a@example.com"}', "application/json")
    assert answer.status == 422  # the password is missing


async def test_the_meeting_list_is_not_guarded_but_still_needs_a_login() -> None:
    answer = await _send(UPLOAD, b"", "application/json", method="GET")
    assert answer.status == 401
