"""Job status response (CONTRACTS §2.7, §2.8). Owner: Yunus (WBS-3.3).

``GET /api/meetings/{id}/job`` returns it; Enes's re-submit endpoint returns it too (202).
"""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Self

from pydantic import BaseModel, PositiveInt, ValidationInfo, field_validator

from app.db.models import STAGES, Job, JobStatus


def to_utc(value: datetime) -> datetime:
    """Times are sent in UTC (CONTRACTS §2.8). timestamptz values always carry a time zone."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime without a time zone; timestamptz values must be aware")
    return value.astimezone(UTC)


def check_job_status(value: str) -> str:
    if value not in set(JobStatus):
        raise ValueError(f"unknown job status {value!r}")
    return value


class JobStatusOut(BaseModel):
    status: str
    failed_stage: str | None
    stage_attempts: dict[str, int]
    queue_position: PositiveInt | None  # 1-based, from queue_position(db, job) (CONTRACTS §2.7)
    error_message: str | None
    updated_at: datetime
    checkpoints: list[str]  # stages whose checkpoint is saved, in stage order
    # The stages this job runs, in order: cloud mode skips diarizing unless the speakers come from
    # the remote service (stages_for_mode, WBS-12.4). The progress bar counts these.
    stages: list[str]

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: str) -> str:
        return check_job_status(value)

    @field_validator("updated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @field_validator("checkpoints", "stages")
    @classmethod
    def _pipeline_order(cls, stages: list[str], info: ValidationInfo) -> list[str]:
        unknown = sorted(set(stages) - set(STAGES))
        if unknown:
            raise ValueError(f"unknown stage in {info.field_name}: {', '.join(unknown)}")
        return [s for s in STAGES if s in stages]

    @classmethod
    def from_job(
        cls,
        job: Job,
        *,
        queue_position: int | None,
        checkpoint_stages: Iterable[str],
        stages: Iterable[str],
    ) -> Self:
        """Build the response from a job row, Enes's ``queue_position``, its checkpoints and the
        stages it runs."""
        return cls(
            status=job.status,
            failed_stage=job.failed_stage,
            stage_attempts=dict(job.stage_attempts or {}),
            queue_position=queue_position,
            error_message=job.error_message,
            updated_at=job.updated_at,
            checkpoints=list(checkpoint_stages),
            stages=list(stages),
        )
