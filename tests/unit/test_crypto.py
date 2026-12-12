"""WBS-1.3: Fernet encryption of the Jira API token (FR-30, NFR-02, AC-22). No DB."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from app.core import crypto
from app.core.config import get_settings

TOKEN = "ATATT3xFakeJiraToken-0123456789"


@pytest.fixture
def key(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    value = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("JIRA_ENCRYPTION_KEY", value)
    get_settings.cache_clear()
    yield value
    get_settings.cache_clear()


def _set_key(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv("JIRA_ENCRYPTION_KEY", raising=False)
    else:
        monkeypatch.setenv("JIRA_ENCRYPTION_KEY", value)
    get_settings.cache_clear()


# --- round trip -------------------------------------------------------------------------------


@pytest.mark.usefixtures("key")
def test_encrypt_then_decrypt_returns_the_original() -> None:
    assert crypto.decrypt(crypto.encrypt(TOKEN)) == TOKEN


@pytest.mark.usefixtures("key")
def test_ciphertext_is_bytes_without_the_plain_token() -> None:
    ciphertext = crypto.encrypt(TOKEN)
    assert isinstance(ciphertext, bytes)
    assert TOKEN.encode() not in ciphertext
    assert b"ATATT3x" not in ciphertext


@pytest.mark.usefixtures("key")
def test_same_token_encrypts_differently_each_time() -> None:
    assert crypto.encrypt(TOKEN) != crypto.encrypt(TOKEN)  # random IV: rows don't reveal equality


@pytest.mark.usefixtures("key")
def test_unicode_survives_the_round_trip() -> None:
    assert crypto.decrypt(crypto.encrypt("şifre-ğüİ-🔑")) == "şifre-ğüİ-🔑"


# --- strict key handling (Abdul: never a guessable fallback key) ------------------------------


@pytest.mark.parametrize("app_env", ["development", "test"])
def test_missing_key_is_an_error_in_every_environment(
    monkeypatch: pytest.MonkeyPatch, app_env: str
) -> None:
    monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("SECRET_KEY", "some-jwt-secret")  # must NOT be used to derive a key
    _set_key(monkeypatch, None)
    with pytest.raises(crypto.CryptoConfigError, match="JIRA_ENCRYPTION_KEY"):
        crypto.encrypt(TOKEN)
    with pytest.raises(crypto.CryptoConfigError, match="JIRA_ENCRYPTION_KEY"):
        crypto.decrypt(b"anything")
    get_settings.cache_clear()


def test_blank_key_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_key(monkeypatch, "   ")
    with pytest.raises(crypto.CryptoConfigError):
        crypto.encrypt(TOKEN)
    get_settings.cache_clear()


def test_malformed_key_is_an_error_that_does_not_echo_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bad = "not-a-fernet-key-but-a-secret-value"
    _set_key(monkeypatch, bad)
    with pytest.raises(crypto.CryptoConfigError) as exc:
        crypto.encrypt(TOKEN)
    assert bad not in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__suppress_context__
    get_settings.cache_clear()


# --- decryption failures ----------------------------------------------------------------------


def test_token_from_another_key_raises_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_key(monkeypatch, Fernet.generate_key().decode())
    ciphertext = crypto.encrypt(TOKEN)
    _set_key(monkeypatch, Fernet.generate_key().decode())  # key rotated / changed
    with pytest.raises(crypto.DecryptionError, match="re-enter") as exc:
        crypto.decrypt(ciphertext)
    assert TOKEN not in str(exc.value)
    get_settings.cache_clear()


@pytest.mark.usefixtures("key")
def test_tampered_ciphertext_is_rejected() -> None:
    ciphertext = bytearray(crypto.encrypt(TOKEN))
    ciphertext[-5] ^= 0x01
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(bytes(ciphertext))


@pytest.mark.usefixtures("key")
def test_garbage_is_rejected() -> None:
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(b"definitely not fernet")


# --- NFR-02: nothing leaks through logs or other channels -------------------------------------


@pytest.mark.usefixtures("key")
def test_nothing_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        crypto.decrypt(crypto.encrypt(TOKEN))
        with pytest.raises(crypto.DecryptionError):
            crypto.decrypt(b"broken")
    assert caplog.records == []


def test_key_comes_only_from_settings() -> None:
    source = (Path(crypto.__file__)).read_text(encoding="utf-8")
    assert "os.environ" not in source and "getenv" not in source  # AGENTS.md §3
    assert "get_settings()" in source
