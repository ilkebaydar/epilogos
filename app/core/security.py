"""Password hashing (NFR-01). JWT helpers follow in WBS-1.2 (CONTRACTS §2.4).

bcrypt only reads the first 72 bytes of its input, so two long passphrases that share them would
hash the same. The password is therefore first reduced with SHA-256 (base64, 44 bytes): every
byte counts, and NFR-17's "no other composition rules" holds for any length.
"""

import base64
import hashlib

import bcrypt


def _prehash(password: str) -> bytes:
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(p: str) -> str:
    return bcrypt.hashpw(_prehash(p), bcrypt.gensalt()).decode("ascii")


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(p), h.encode("ascii"))
    except ValueError:  # not a bcrypt hash
        return False
