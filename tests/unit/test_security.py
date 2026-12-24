"""WBS-1.1 / WBS-1.2: password hashing (NFR-01) and JWT access/refresh tokens (FR-02)."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core import security
from app.core.config import get_settings
from app.core.security import hash_password, verify_password


def test_hash_is_salted_and_one_way() -> None:
    first, second = hash_password("correct horse"), hash_password("correct horse")
    assert first != second  # random salt per hash
    assert "correct horse" not in first
    assert first.startswith("$2")  # bcrypt


def test_verify_accepts_right_and_rejects_wrong_password() -> None:
    hashed = hash_password("correct horse")
    assert verify_password("correct horse", hashed)
    assert not verify_password("wrong horse", hashed)


def test_long_passwords_are_not_truncated() -> None:
    # bcrypt alone only reads 72 bytes; two passwords sharing them must still differ.
    base = "x" * 80
    hashed = hash_password(base + "A")
    assert verify_password(base + "A", hashed)
    assert not verify_password(base + "B", hashed)


def test_verify_rejects_a_malformed_hash() -> None:
    assert not verify_password("anything", "not-a-bcrypt-hash")


# --- WBS-1.2: JWT access and refresh tokens (FR-02, AC-02, AC-50) -----------------------------


SECRET = "unit-test-secret-key-0123456789abcdefghij"


@pytest.fixture
def secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("SECRET_KEY", SECRET)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _at(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    monkeypatch.setattr(security, "_now", lambda: moment)


@pytest.mark.usefixtures("secret")
def test_access_token_round_trip_gives_the_user_id() -> None:
    user_id = uuid4()
    token = security.create_access_token(user_id)
    assert security.decode_token(token, expected_type="access") == user_id


@pytest.mark.usefixtures("secret")
def test_lifetimes_are_30_minutes_and_7_days() -> None:
    for create, minutes in [
        (security.create_access_token, 30),
        (security.create_refresh_token, 7 * 24 * 60),
    ]:
        claims = jwt.decode(create(uuid4()), SECRET, algorithms=["HS256"])
        assert claims["exp"] - claims["iat"] == minutes * 60


@pytest.mark.usefixtures("secret")
def test_expired_access_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC)
    _at(monkeypatch, now - timedelta(minutes=31))
    token = security.create_access_token(uuid4())
    monkeypatch.undo()
    with pytest.raises(security.TokenError):
        security.decode_token(token, expected_type="access")


@pytest.mark.usefixtures("secret")
def test_refresh_token_issued_two_days_ago_is_still_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = uuid4()
    _at(monkeypatch, datetime.now(UTC) - timedelta(days=2))
    token = security.create_refresh_token(user_id)
    monkeypatch.setattr(security, "_now", lambda: datetime.now(UTC))
    assert security.decode_token(token, expected_type="refresh") == user_id


@pytest.mark.usefixtures("secret")
def test_a_token_cannot_be_used_as_the_other_type() -> None:
    user_id = uuid4()
    with pytest.raises(security.TokenError):
        security.decode_token(security.create_refresh_token(user_id), expected_type="access")
    with pytest.raises(security.TokenError):
        security.decode_token(security.create_access_token(user_id), expected_type="refresh")


@pytest.mark.usefixtures("secret")
def test_forged_tampered_and_garbage_tokens_are_rejected() -> None:
    forged = jwt.encode(
        {"sub": str(uuid4()), "type": "access", "exp": 9_999_999_999, "iat": 0},
        "another-secret-key-of-enough-length-000000",
        algorithm="HS256",
    )
    unsigned = jwt.encode({"sub": str(uuid4()), "type": "access"}, None, algorithm="none")
    good = security.create_access_token(uuid4())
    tampered = good[:-3] + ("aaa" if not good.endswith("aaa") else "bbb")
    for bad in [forged, unsigned, tampered, "garbage", ""]:
        with pytest.raises(security.TokenError):
            security.decode_token(bad, expected_type="access")


@pytest.mark.parametrize("value", ["", "too-short-secret"])
def test_missing_or_short_secret_key_is_an_error(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SECRET_KEY", value)
    get_settings.cache_clear()
    with pytest.raises(security.TokenConfigError, match="SECRET_KEY"):
        security.create_access_token(uuid4())
    get_settings.cache_clear()
