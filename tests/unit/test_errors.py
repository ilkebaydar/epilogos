"""WBS-3.4: the error message stored when a stage fails for the last time (FR-13, AC-10).

The message tells the user and the team what went wrong, so it carries the exception's text,
but masked (FR-21) and short: an exception may quote meeting text.
"""

from pydantic import BaseModel, ValidationError

from app.workers.errors import MAX_DETAIL, failure_message


def test_the_message_names_the_stage_the_attempts_the_type_and_the_text() -> None:
    exc = RuntimeError("STT request failed with HTTP 503: service unavailable")

    assert failure_message("transcribing", exc, attempts=4) == (
        "transcribing failed after 4 attempts "
        "(RuntimeError: STT request failed with HTTP 503: service unavailable)."
    )


def test_the_text_is_masked() -> None:
    exc = RuntimeError("could not parse: send it to alice@example.com, my password is hunter2")

    message = failure_message("extracting", exc, attempts=4)

    assert "alice@example.com" not in message
    assert "hunter2" not in message
    assert "[e-mail masked]" in message and "[password masked]" in message


def test_a_long_text_is_cut_and_put_on_one_line() -> None:
    exc = RuntimeError("line one\nline two\t" + "x" * 1_000)

    message = failure_message("masking", exc, attempts=4)

    assert "\n" not in message and "\t" not in message
    assert "line one line two" in message
    detail = message.removeprefix("masking failed after 4 attempts (RuntimeError: ")
    assert len(detail.removesuffix(").")) <= MAX_DETAIL
    assert message.endswith("…).")


def test_an_exception_without_text_gives_only_its_type() -> None:
    assert failure_message("preprocessing", FileNotFoundError(), attempts=4) == (
        "preprocessing failed after 4 attempts (FileNotFoundError)."
    )


class _Draft(BaseModel):
    title: str
    count: int


def test_a_validation_error_lists_fields_and_problems_but_never_the_input() -> None:
    try:
        _Draft.model_validate({"title": None, "count": "my password is hunter2"})
    except ValidationError as exc:
        message = failure_message("extracting", exc, attempts=4)
    else:  # pragma: no cover
        raise AssertionError("expected a ValidationError")

    assert "hunter2" not in message and "password" not in message
    assert "ValidationError" in message
    assert "title" in message and "count" in message
