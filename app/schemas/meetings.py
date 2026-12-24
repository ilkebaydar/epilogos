"""Meeting response (CONTRACTS §2.8). Owner: Yunus (WBS-3.3).

``GET /api/meetings`` and ``GET /api/meetings/{id}`` return it; Enes's upload endpoint returns it
too (201).
"""

from datetime import date, datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, NonNegativeInt, field_validator

from app.db.models import Meeting
from app.schemas.jobs import check_job_status, to_utc


class MeetingOut(BaseModel):
    id: UUID
    title: str
    meeting_date: date | None
    uploaded_at: datetime
    owner_email: str
    inference_mode: str
    job_status: str
    has_recording: bool
    action_item_count: NonNegativeInt
    decision_count: NonNegativeInt

    @field_validator("job_status")
    @classmethod
    def _known_status(cls, value: str) -> str:
        return check_job_status(value)

    @field_validator("uploaded_at")
    @classmethod
    def _utc(cls, value: datetime) -> datetime:
        return to_utc(value)

    @classmethod
    def from_meeting(
        cls,
        meeting: Meeting,
        *,
        owner_email: str,
        job_status: str,
        has_recording: bool,
        action_item_count: int,
        decision_count: int,
    ) -> Self:
        """Build the response from a meeting row and the values the list query adds to it."""
        return cls(
            id=meeting.id,
            title=meeting.title,
            meeting_date=meeting.meeting_date,
            uploaded_at=meeting.uploaded_at,
            owner_email=owner_email,
            inference_mode=meeting.inference_mode,
            job_status=job_status,
            has_recording=has_recording,
            action_item_count=action_item_count,
            decision_count=decision_count,
        )
