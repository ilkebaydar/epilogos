"""Password hashing (NFR-01) and JWT access/refresh tokens (FR-02). CONTRACTS §2.4.

Passwords: bcrypt only reads the first 72 bytes of its input, so two long passphrases that share
them would hash the same. The password is therefore first reduced with SHA-256 (base64, 44
bytes): every byte counts, and NFR-17's "no other composition rules" holds for any length.

Tokens: HS256 signed with SECRET_KEY; claims `sub` (user id), `type` ("access" or "refresh"),
`iat`, `exp`, `jti`. The type is checked, so a refresh token never works as an access token.
The role is NOT in the token: it is read from the database on every request, so a role change
or a deleted account takes effect on the next request. Strict like crypto.py: a missing or short
SECRET_KEY is an error in every environment (RFC 7518 §3.2: HS256 keys have at least 256 bits).
"""

import base64
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

import bcrypt
import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32
TokenType = Literal["access", "refresh"]


class TokenConfigError(RuntimeError):
    """SECRET_KEY is missing or too short to sign tokens."""


class TokenError(ValueError):
    """The token is missing, malformed, forged, expired or of the wrong type."""


# --- passwords --------------------------------------------------------------------------------


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(p: str) -> str:
    return bcrypt.hashpw(_prehash(p), bcrypt.gensalt()).decode("ascii")


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(p), h.encode("ascii"))
    except ValueError:  # not a bcrypt hash
        return False


# A real hash of a random password: login checks it for unknown e-mails, so a wrong e-mail takes
# as long as a wrong password and response times do not reveal which accounts exist.
DUMMY_PASSWORD_HASH = hash_password(uuid4().hex)


# --- tokens -----------------------------------------------------------------------------------


def _now() -> datetime:  # replaced in tests to issue tokens "in the past"
    return datetime.now(UTC)


def _secret() -> str:
    secret = get_settings().secret_key.get_secret_value()
    if len(secret.strip()) < MIN_SECRET_LENGTH:
        raise TokenConfigError(
            f"SECRET_KEY must be set and have at least {MIN_SECRET_LENGTH} characters; generate "
            'one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    return secret


def _create(user_id: UUID, token_type: TokenType, lifetime: timedelta) -> str:
    issued = _now()
    claims = {
        "sub": str(user_id),
        "type": token_type,
        "iat": issued,
        "exp": issued + lifetime,
        "jti": uuid4().hex,
    }
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM)


def create_access_token(user_id: UUID) -> str:
    return _create(user_id, "access", timedelta(minutes=get_settings().access_token_minutes))


def create_refresh_token(user_id: UUID) -> str:
    return _create(user_id, "refresh", timedelta(days=get_settings().refresh_token_days))


def decode_token(token: str, *, expected_type: TokenType) -> UUID:
    """Return the user id of a valid token of ``expected_type``; raise ``TokenError`` otherwise."""
    secret = _secret()
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],  # never "none" or an algorithm chosen by the token
            options={"require": ["sub", "type", "exp", "iat"]},
        )
        if claims["type"] != expected_type:
            raise TokenError(f"not an {expected_type} token")
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise TokenError("invalid or expired token") from exc
