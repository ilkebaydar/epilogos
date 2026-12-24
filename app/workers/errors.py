"""What is kept when a stage fails (Yunus, WBS-3.4; FR-13, AC-10).

``jobs.error_message`` is shown on the progress page. It names only the stage, the attempts and
the exception type: an exception's text may quote meeting text (an LLM or STT answer, a parse
error), and masking has known gaps, so none of that text is stored or shown (team decision).

The detail (the exception's text and the traceback) goes to the worker log, for every failed
attempt. AGENTS.md allows no unmasked transcript text in logs, so it goes through ``mask_text``
(FR-21), and Pydantic validation errors are reduced to field names and error types, because their
text repeats the rejected input.
"""

import logging
import traceback
from uuid import UUID

from pydantic import ValidationError

from app.pipeline.masking import mask_text

logger = logging.getLogger(__name__)


def failure_message(stage: str, exc: BaseException, *, attempts: int) -> str:
    """``<stage> failed after <n> attempts (<Type>).``"""
    return f"{stage} failed after {attempts} attempts ({type(exc).__name__})."


def _detail(exc: BaseException) -> str:
    if isinstance(exc, ValidationError):
        problems = [
            f"{'.'.join(str(part) for part in error['loc']) or '(root)'} ({error['type']})"
            for error in exc.errors(include_input=False, include_url=False)
        ]
        return f"{type(exc).__name__}: {len(problems)} validation error(s): {', '.join(problems)}"
    return "".join(traceback.format_exception(exc)).rstrip()


def log_failed_attempt(
    job_id: UUID, stage: str, exc: BaseException, *, attempt: int, final: bool
) -> None:
    """Log one failed attempt with its masked detail: a warning, or an error when it was the last.

    The text is passed already formatted and without ``exc_info``, so no log handler prints the
    unmasked exception a second time.
    """
    outcome = "the job fails" if final else "it will be retried"
    logger.log(
        logging.ERROR if final else logging.WARNING,
        "Job %s: %s failed on attempt %d, %s.\n%s",
        job_id,
        stage,
        attempt,
        outcome,
        mask_text(_detail(exc)).text,
    )
