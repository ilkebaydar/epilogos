"""Job status response (CONTRACTS §2.8), shared by re-submit (Enes, WBS-3.2) and
`GET /api/meetings/{id}/job` (Yunus, WBS-3.3)."""

from datetime import datetime

from pydantic import BaseModel


class JobStatusOut(BaseModel):
    status: str
    failed_stage: str | None
    stage_attempts: dict[str, int]
    queue_position: int | None
    error_message: str | None
    updated_at: datetime
    checkpoints: list[str]  # stages whose checkpoint is saved, in stage order
