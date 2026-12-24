"""Job state rules of the processing chain, without database (Enes, WBS-3.2; CONTRACTS §2.7).

`tasks.py::process_job` and `queueing.py` apply these rules to the `jobs` and `checkpoints`
tables. Keeping them pure makes FR-13, FR-45 and FR-46 testable without a worker or a database.

- Stage order: preprocessing → transcribing → diarizing (local and stub; in cloud only with
  remote diarization, WBS-12.4) → masking → extracting.
- Attempts: `stage_attempts[stage]` counts attempts made, starting at 1; at most 4 per stage
  (first try + 3 retries). A failed or interrupted 4th attempt fails the job.
- Resume (FR-45): only checkpoints without unmasked text are resume points: `preprocessing`
  (audio paths), `masking` (masked segments) and `extracting` (result). A job stopped during
  `transcribing` or `diarizing` therefore runs transcription again (AC-54).
- Order (FR-46): interrupted jobs first, then `queued` jobs; both by `queue_seq`.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

STAGES: tuple[str, ...] = ("preprocessing", "transcribing", "diarizing", "masking", "extracting")
RUNNING_STATUSES = STAGES  # a job is running while its status is one of the stages
CLOUD_SKIPPED_STAGES = frozenset({"diarizing"})  # cloud STT has no speaker labels (FR-18)
RESUME_POINTS: tuple[str, ...] = ("preprocessing", "masking", "extracting")
MODES = ("cloud", "local", "stub")
MAX_ATTEMPTS = 4


@dataclass(frozen=True)
class JobRef:
    """The fields of a `jobs` row that decide processing order."""

    id: object
    status: str
    queue_seq: int


def stages_for_mode(mode: str, *, remote_diarization: bool = False) -> list[str]:
    """The stages a job runs in this inference mode.

    Cloud mode skips diarizing, unless the speakers come from the remote service
    (``Settings.remote_diarization``, WBS-12.4).
    """
    if mode not in MODES:
        raise ValueError(f"unknown inference mode: {mode!r}")
    skipped = CLOUD_SKIPPED_STAGES if mode == "cloud" and not remote_diarization else frozenset()
    return [s for s in STAGES if s not in skipped]


def start_attempt(stage_attempts: Mapping[str, int], stage: str) -> dict[str, int]:
    """Count a new attempt of `stage` (the first attempt is 1). Returns a new mapping."""
    updated = dict(stage_attempts)
    updated[stage] = updated.get(stage, 0) + 1
    return updated


def _attempts_left(stage_attempts: Mapping[str, int], stage: str) -> bool:
    return stage_attempts.get(stage, 0) < MAX_ATTEMPTS


def after_failure(stage_attempts: Mapping[str, int], stage: str) -> Literal["retry", "failed"]:
    """FR-13: retry the stage while it has attempts left, otherwise fail the job."""
    return "retry" if _attempts_left(stage_attempts, stage) else "failed"


def resume_stage(saved_checkpoints: Iterable[str], stages: list[str]) -> str:
    """FR-45: the stage to run next, given the stages whose checkpoint is saved.
    Returns "completed" when nothing is left to run."""
    saved = set(saved_checkpoints)
    last = -1
    for index, stage in enumerate(stages):
        if stage in RESUME_POINTS and stage in saved:
            last = index
    return stages[last + 1] if last + 1 < len(stages) else "completed"


def is_interrupted(status: str) -> bool:
    """At worker start, a job still in a running status was interrupted (FR-45)."""
    return status in RUNNING_STATUSES


def on_worker_start(
    status: str, stage_attempts: Mapping[str, int]
) -> Literal["resume", "failed", "ignore"]:
    """FR-45: the interrupted attempt already counts; if it was the 4th, the job fails."""
    if not is_interrupted(status):
        return "ignore"
    return "resume" if _attempts_left(stage_attempts, status) else "failed"


def processing_order(jobs: Iterable[JobRef]) -> list[object]:
    """FR-46: ids in the order the worker picks them: interrupted jobs first, then `queued`
    jobs, each group by `queue_seq`. Finished jobs are left out."""
    interrupted = sorted((j for j in jobs if is_interrupted(j.status)), key=lambda j: j.queue_seq)
    queued = sorted((j for j in jobs if j.status == "queued"), key=lambda j: j.queue_seq)
    return [j.id for j in interrupted + queued]
