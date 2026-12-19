"""WBS-3.4: what is kept when a stage fails (FR-13, AC-10).

The stored message (``jobs.error_message``, shown on the progress page) names only the stage, the
attempts and the exception type: exception text may quote meeting text, and masking has known
gaps, so none of it reaches the database or the UI. The detail goes to the worker log, with the
traceback, masked (AGENTS.md: no unmasked transcript text in logs).
"""

import logging
import uuid

import pytest
from pydantic import BaseModel, ValidationError

from app.workers.errors import failure_message, log_failed_attempt

JOB = uuid.UUID("00000000-0000-4000-8000-000000000042")


def test_the_message_names_only_the_stage_the_attempts_and_the_type() -> None:
    exc = RuntimeError("STT request failed with HTTP 503: service unavailable")

    assert failure_message("transcribing", exc, attempts=4) == (
        "transcribing failed after 4 attempts (RuntimeError)."
    )


def test_no_exception_text_reaches_the_message() -> None:
    exc = RuntimeError("could not parse: send it to team-lead at example.com, hunter2")

    message = failure_message("extracting", exc, attempts=4)

    assert message == "extracting failed after 4 attempts (RuntimeError)."
    assert "example" not in message and "hunter2" not in message


class _Draft(BaseModel):
    title: str
    count: int


def _validation_error() -> ValidationError:
    try:
        _Draft.model_validate({"title": None, "count": "my password is hunter2"})
    except ValidationError as exc:
        return exc
    raise AssertionError("expected a ValidationError")  # pragma: no cover


def test_a_validation_error_gives_only_its_type() -> None:
    assert failure_message("extracting", _validation_error(), attempts=4) == (
        "extracting failed after 4 attempts (ValidationError)."
    )


def _raised(exc: BaseException) -> BaseException:
    try:
        raise exc
    except BaseException as caught:  # noqa: BLE001
        return caught


def test_the_last_failed_attempt_is_logged_as_an_error_with_the_masked_detail(
    caplog: pytest.LogCaptureFixture,
) -> None:
    exc = _raised(RuntimeError("could not parse: send it to alice@example.com"))

    with caplog.at_level(logging.INFO, logger="app.workers.errors"):
        log_failed_attempt(JOB, "extracting", exc, attempt=4, final=True)

    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    text = record.getMessage()
    assert str(JOB) in text and "extracting" in text and "attempt 4" in text
    assert "RuntimeError: could not parse: send it to [e-mail masked]" in text
    assert "Traceback" in text and "_raised" in text  # where it happened
    assert "alice@example.com" not in text
    assert record.exc_info is None  # the handler must not print the unmasked exception again


def test_an_attempt_that_will_be_retried_is_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.workers.errors"):
        log_failed_attempt(
            JOB, "transcribing", _raised(TimeoutError("read timed out")), attempt=2, final=False
        )

    (record,) = caplog.records
    assert record.levelno == logging.WARNING
    assert "TimeoutError: read timed out" in record.getMessage()


def test_a_validation_error_is_logged_without_the_rejected_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="app.workers.errors"):
        log_failed_attempt(JOB, "extracting", _validation_error(), attempt=4, final=True)

    text = caplog.records[0].getMessage()
    assert "hunter2" not in text and "my password" not in text
    assert "title" in text and "count" in text
