"""WBS-1.1: `python -m app.db.create_admin <email>` input checks (FR-01, NFR-17), no database."""

import pytest

from app.db import create_admin


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Replace the DB step so these tests only exercise argument and password handling."""
    calls: list[tuple[str, str]] = []

    async def _fake_run(email: str, password: str) -> str:
        calls.append((email, password))
        return "created"

    monkeypatch.setattr(create_admin, "_run", _fake_run)
    return calls


def _answers(monkeypatch: pytest.MonkeyPatch, *answers: str) -> None:
    it = iter(answers)
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": next(it))


def test_valid_input_creates_admin_with_normalised_email(
    monkeypatch: pytest.MonkeyPatch, no_db: list, capsys: pytest.CaptureFixture[str]
) -> None:
    _answers(monkeypatch, "s3cret-pass", "s3cret-pass")
    assert create_admin.main(["Admin@Example.com"]) == 0
    assert no_db == [("admin@example.com", "s3cret-pass")]
    out = capsys.readouterr()
    assert "s3cret-pass" not in out.out + out.err  # never echo the password


def test_password_shorter_than_8_is_refused(monkeypatch: pytest.MonkeyPatch, no_db: list) -> None:
    _answers(monkeypatch, "1234567", "1234567")
    assert create_admin.main(["admin@example.com"]) != 0
    assert no_db == []


def test_mismatched_confirmation_is_refused(monkeypatch: pytest.MonkeyPatch, no_db: list) -> None:
    _answers(monkeypatch, "s3cret-pass", "s3cret-pasS")
    assert create_admin.main(["admin@example.com"]) != 0
    assert no_db == []


def test_invalid_email_is_refused(monkeypatch: pytest.MonkeyPatch, no_db: list) -> None:
    _answers(monkeypatch, "s3cret-pass", "s3cret-pass")
    assert create_admin.main(["not-an-email"]) != 0
    assert no_db == []
