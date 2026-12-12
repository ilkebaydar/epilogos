"""WBS-1.1 (used by create_admin) / WBS-1.2: password hashing (NFR-01)."""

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
