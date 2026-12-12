"""Meeting response model (CONTRACTS §2.8).

`MeetingOut` is returned by `POST /api/meetings` (Enes, WBS-2.1) and by `GET /api/meetings` and
`GET /api/meetings/{id}` (Yunus, WBS-3.3). The fields are the contract's; change them only
through CONTRACTS.
"""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel


class MeetingOut(BaseModel):
    id: UUID
    title: str
    meeting_date: date | None
    uploaded_at: datetime
    owner_email: str
    inference_mode: str
    job_status: str
    has_recording: bool
    action_item_count: int
    decision_count: int
