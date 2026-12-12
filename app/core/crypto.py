"""Encryption of the Jira API token at rest (WBS-1.3, FR-30, NFR-02). Used by app/api/jira.py.

Fernet (AES-128-CBC + HMAC-SHA256, random IV) with the key ``JIRA_ENCRYPTION_KEY``, read only
through ``get_settings()``. Generate one with:

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Strict by design (Abdul): without a valid key nothing is encrypted or decrypted, in every
environment. There is no fallback key derived from another secret or a fixed seed, so a stored
token can never be read with a guessable key. Error messages never contain the key, the token or
the ciphertext, and this module logs nothing.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class CryptoConfigError(RuntimeError):
    """JIRA_ENCRYPTION_KEY is missing or is not a valid Fernet key."""


class DecryptionError(ValueError):
    """The stored token cannot be decrypted with the current key (other key, or damaged)."""


def _fernet() -> Fernet:
    key = get_settings().jira_encryption_key.get_secret_value().strip()
    if not key:
        raise CryptoConfigError(
            "JIRA_ENCRYPTION_KEY is not set; generate one with Fernet.generate_key() "
            "(see .env.example)"
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        # `from None`: the original exception must not carry the key into a traceback.
        raise CryptoConfigError(
            "JIRA_ENCRYPTION_KEY is not a valid Fernet key (32 url-safe base64-encoded bytes)"
        ) from None


def encrypt(plain: str) -> bytes:
    return _fernet().encrypt(plain.encode("utf-8"))


def decrypt(token: bytes) -> str:
    fernet = _fernet()
    try:
        return fernet.decrypt(token).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        raise DecryptionError(
            "The stored Jira token cannot be decrypted with the current JIRA_ENCRYPTION_KEY "
            "(the key changed or the data is damaged); an Admin must re-enter the Jira token."
        ) from None
