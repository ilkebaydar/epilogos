"""WBS-3.3: JobStatusOut (CONTRACTS §2.7, §2.8) and how it is built from a job row.

Plain objects with the Job model's column names stand in for rows, so these tests need no
database. The endpoint itself is tested on PostgreSQL in tests/integration/test_meetings_read.py.
"""

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from app.db.models import STAGES, JobStatus
from app.schemas.jobs import JobStatusOut

UPDATED = datetime(2026, 12, 11, 20, 0, tzinfo=timezone(timedelta(hours=3)))


def job(**overrides: Any) -> SimpleNamespace:
    row: dict[str, Any] = {
        "status": "transcribing",
        "failed_stage": None,
        "stage_attempts": {"preprocessing": 1, "transcribing": 2},
        "error_message": None,
        "updated_at": UPDATED,
    }
    row.update(overrides)
    return SimpleNamespace(**row)


def test_fields_match_the_contract() -> None:
    assert list(JobStatusOut.model_fields) == [
        "status", "failed_stage", "stage_attempts", "queue_position", "error_message",
        "updated_at", "checkpoints",
    ]


def test_statuses_and_stages_come_from_the_models() -> None:
    # One list of names (app/db/models/enums.py, WBS-1.1), so the schema cannot drift from the table.
    for status in JobStatus:
        out = JobStatusOut.from_job(
            job(status=status.value), queue_position=None, checkpoint_stages=[]
        )
        assert out.status == status.value
    out = JobStatusOut.from_job(
        job(), queue_position=None, checkpoint_stages=list(reversed(STAGES))
    )
    assert out.checkpoints == list(STAGES)


def test_running_job() -> None:
    out = JobStatusOut.from_job(job(), queue_position=None, checkpoint_stages=["preprocessing"])
    assert out.status == "transcribing"
    assert out.stage_attempts == {"preprocessing": 1, "transcribing": 2}
    assert out.checkpoints == ["preprocessing"]
    assert out.queue_position is None


def test_updated_at_is_sent_in_utc() -> None:
    out = JobStatusOut.from_job(job(), queue_position=None, checkpoint_stages=[])
    assert out.updated_at == UPDATED
    assert out.updated_at.utcoffset() == timedelta(0)
    assert out.model_dump(mode="json")["updated_at"] == "2026-12-11T17:00:00Z"


def test_missing_stage_attempts_becomes_empty() -> None:
    out = JobStatusOut.from_job(
        job(status="queued", stage_attempts=None), queue_position=1, checkpoint_stages=[]
    )
    assert out.stage_attempts == {}


def test_queue_position_is_passed_through() -> None:
    # CONTRACTS §2.7: Enes's queue_position(db, job) decides (1 = picked next); the schema passes
    # its value on unchanged.
    queued = JobStatusOut.from_job(job(status="queued", stage_attempts={}), queue_position=2,
                                   checkpoint_stages=[])
    assert queued.queue_position == 2
    running = JobStatusOut.from_job(job(), queue_position=None, checkpoint_stages=[])
    assert running.queue_position is None


@pytest.mark.parametrize("position", [0, -1])
def test_queue_position_is_one_based(position: int) -> None:
    with pytest.raises(ValueError):
        JobStatusOut.from_job(job(status="queued"), queue_position=position, checkpoint_stages=[])


def test_checkpoints_follow_pipeline_order_without_duplicates() -> None:
    out = JobStatusOut.from_job(
        job(status="extracting"),
        queue_position=None,
        checkpoint_stages=["masking", "preprocessing", "diarizing", "masking"],
    )
    assert out.checkpoints == ["preprocessing", "diarizing", "masking"]


def test_unknown_checkpoint_stage_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown stage"):
        JobStatusOut.from_job(job(), queue_position=None, checkpoint_stages=["uploading"])


def test_failed_job_keeps_stage_attempts_and_error() -> None:
    # CONTRACTS §2.7: after the 4th failed attempt the job is failed with failed_stage.
    out = JobStatusOut.from_job(
        job(status="failed", failed_stage="transcribing",
            stage_attempts={"preprocessing": 1, "transcribing": 4},
            error_message="the audio track could not be decoded"),
        queue_position=None,
        checkpoint_stages=["preprocessing"],
    )
    body = out.model_dump(mode="json")
    assert body["status"] == "failed"
    assert body["failed_stage"] == "transcribing"
    assert body["stage_attempts"]["transcribing"] == 4
    assert body["error_message"] == "the audio track could not be decoded"


def test_unknown_status_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown job status"):
        JobStatusOut.from_job(job(status="paused"), queue_position=None, checkpoint_stages=[])


def test_naive_updated_at_is_rejected() -> None:
    # timestamptz columns always come back with a time zone; a naive value is a bug upstream.
    with pytest.raises(ValueError, match="time zone"):
        JobStatusOut.from_job(job(updated_at=datetime(2026, 12, 11, 17, 0)),
                              queue_position=None, checkpoint_stages=[])


def test_utc_input_is_unchanged() -> None:
    at = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)
    out = JobStatusOut.from_job(job(updated_at=at), queue_position=None, checkpoint_stages=[])
    assert out.updated_at == at
