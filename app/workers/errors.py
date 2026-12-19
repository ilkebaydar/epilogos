"""The error message stored when a stage fails for the last time (Yunus, WBS-3.4; FR-13, AC-10).

``jobs.error_message`` is shown on the progress page and helps the team find the cause, so it
carries the exception's text, not only its type. An exception may quote meeting text (an LLM or
STT answer, a parse error), so the text goes through ``mask_text`` (FR-21) and is cut to one
short line. Pydantic validation errors are reduced to field names and error types: their text
repeats the rejected input.
"""

import re

from pydantic import ValidationError

from app.pipeline.masking import mask_text

MAX_DETAIL = 200  # characters of exception text kept in the message
_WHITESPACE = re.compile(r"\s+")


def _detail(exc: BaseException) -> str:
    if isinstance(exc, ValidationError):
        problems = [
            f"{'.'.join(str(part) for part in error['loc']) or '(root)'} ({error['type']})"
            for error in exc.errors(include_input=False, include_url=False)
        ]
        return f"{len(problems)} validation error(s): {', '.join(problems)}"
    return str(exc)


def failure_message(stage: str, exc: BaseException, *, attempts: int) -> str:
    """``<stage> failed after <n> attempts (<Type>: <masked, shortened text>).``"""
    detail = _WHITESPACE.sub(" ", mask_text(_detail(exc)).text).strip()
    if len(detail) > MAX_DETAIL:
        detail = detail[: MAX_DETAIL - 1].rstrip() + "…"
    kind = type(exc).__name__
    return (
        f"{stage} failed after {attempts} attempts ({kind}: {detail})."
        if detail
        else (f"{stage} failed after {attempts} attempts ({kind}).")
    )
