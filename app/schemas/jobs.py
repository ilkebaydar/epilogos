"""Job status response (CONTRACTS §2.7, §2.8). Owner: Yunus (WBS-3.3).

``GET /api/meetings/{id}/job`` returns it; Enes's re-submit endpoint returns it too (202).
"""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Protocol, Self

from pydantic import BaseModel, field_validator, model_validator

# The stages in the order the chain runs them; diarizing runs in local mode only (CONTRACTS §2.7).
PIPELINE_STAGES = ("preprocessing", "transcribing", "diarizing", "masking", "extracting")
JOB_STATUSES = ("queued", *PIPELINE_STAGES, "completed", "failed")


class JobRow(Protocol):
    """The columns of a ``jobs`` row that the response needs (CONTRACTS §1)."""

    status: str
    failed_stage: str | None
    stage_attempts: dict[str, int] | None
    error_message: str | None
    updated_at: datetime


def to_utc(value: datetime) -> datetime:
    """Times are sent in UTC (CONTRACTS §2.8). timestamptz values always carry a time zone."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime without a time zone; timestamptz values must be aware")
    return value.astimezone(UTC)


def check_job_status(value: str) -> str:
    if value not in JOB_STATUSES:
        raise ValueError(f"unknown job status {value!r}")
    return value


class JobStatusOut(BaseModel):
    status: str
    failed_stage: str | None
    stage_attempts: dict[str, int]
    queue_position: int | None
    error_message: str | None
    updated_at: datetime
    checkpoints: list[str]  # stages whose checkpoint is saved, in pipeline order

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: str) -> str:
        return check_job_status(value)

    @field_validator("updated_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @field_validator("checkpoints")
    @classmethod
    def _pipeline_order(cls, stages: list[str]) -> list[str]:
        unknown = sorted(set(stages) - set(PIPELINE_STAGES))
        if unknown:
            raise ValueError(f"unknown stage in checkpoints: {', '.join(unknown)}")
        return [s for s in PIPELINE_STAGES if s in stages]

    @model_validator(mode="after")
    def _position_only_when_queued(self) -> Self:
        # queue_position(db, job) is None for jobs that are not queued (CONTRACTS §2.7).
        if self.status != "queued":
            self.queue_position = None
        return self

    @classmethod
    def from_job(
        cls, job: JobRow, *, queue_position: int | None, checkpoint_stages: Iterable[str]
    ) -> Self:
        """Build the response from a job row, Enes's ``queue_position`` and its checkpoints."""
        return cls(
            status=job.status,
            failed_stage=job.failed_stage,
            stage_attempts=dict(job.stage_attempts or {}),
            queue_position=queue_position,
            error_message=job.error_message,
            updated_at=job.updated_at,
            checkpoints=list(checkpoint_stages),
        )
