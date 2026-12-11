"""WBS-3.3: MeetingOut (CONTRACTS §2.8) and how it is built from a meeting row.

The Meeting model is Abdul's (WBS-1.1) and not merged yet, so a plain object with the contract's
column names stands in for it. The query that collects owner e-mail, job status, media kinds and
counts comes with the routers, once the models are on project-template.
"""

import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from app.schemas.meetings import MeetingOut

MID = uuid.uuid4()


def meeting(**overrides: Any) -> SimpleNamespace:
    row: dict[str, Any] = {
        "id": MID,
        "title": "Sprint 12 planning",
        "meeting_date": date(2026, 11, 24),
        "uploaded_at": datetime(2026, 11, 24, 15, 2, tzinfo=timezone(timedelta(hours=3))),
        "inference_mode": "cloud",
    }
    row.update(overrides)
    return SimpleNamespace(**row)


def build(m: SimpleNamespace | None = None, **overrides: Any) -> MeetingOut:
    kwargs: dict[str, Any] = {
        "owner_email": "member@example.com",
        "job_status": "completed",
        "media_kinds": ["original", "extracted_audio"],
        "action_item_count": 6,
        "decision_count": 3,
    }
    kwargs.update(overrides)
    return MeetingOut.from_meeting(m or meeting(), **kwargs)


def test_fields_match_the_contract() -> None:
    assert list(MeetingOut.model_fields) == [
        "id", "title", "meeting_date", "uploaded_at", "owner_email", "inference_mode",
        "job_status", "has_recording", "action_item_count", "decision_count",
    ]


def test_completed_meeting_json() -> None:
    body = build().model_dump(mode="json")
    assert body == {
        "id": str(MID),
        "title": "Sprint 12 planning",
        "meeting_date": "2026-11-24",
        "uploaded_at": "2026-11-24T12:02:00Z",
        "owner_email": "member@example.com",
        "inference_mode": "cloud",
        "job_status": "completed",
        "has_recording": True,
        "action_item_count": 6,
        "decision_count": 3,
    }


def test_meeting_date_is_optional() -> None:
    assert build(meeting(meeting_date=None)).meeting_date is None


@pytest.mark.parametrize(
    ("kinds", "has"),
    [
        (["original", "extracted_audio"], True),
        (["original"], True),
        # FR-42 removes both files; only the original is the playable recording.
        (["extracted_audio"], False),
        ([], False),
    ],
)
def test_has_recording_means_the_original_file_is_kept(kinds: list[str], has: bool) -> None:
    assert build(media_kinds=kinds).has_recording is has


def test_unknown_job_status_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown job status"):
        build(job_status="paused")


def test_negative_count_is_rejected() -> None:
    with pytest.raises(ValueError):
        build(action_item_count=-1)


def test_naive_uploaded_at_is_rejected() -> None:
    with pytest.raises(ValueError, match="time zone"):
        build(meeting(uploaded_at=datetime(2026, 11, 24, 12, 2)))


def test_utc_uploaded_at_is_unchanged() -> None:
    at = datetime(2026, 11, 24, 12, 2, tzinfo=UTC)
    assert build(meeting(uploaded_at=at)).uploaded_at == at
