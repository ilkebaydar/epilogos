"""SQLAlchemy models (WBS-1.1, Abdul). Names and columns are the contract in docs/CONTRACTS.md §1.

Import from here: ``from app.db.models import Meeting, ActionItem``. Importing this package
registers every table on ``Base.metadata`` (Alembic's env.py relies on that).
"""

from app.db.models.enums import (
    STAGES,
    InferenceMode,
    ItemState,
    JobStatus,
    MediaKind,
    Priority,
    RoleName,
)
from app.db.models.item import ActionItem, Decision
from app.db.models.jira import JiraConnection
from app.db.models.job import JOB_QUEUE_SEQ, Checkpoint, Job
from app.db.models.meeting import MediaFile, Meeting, MeetingShare
from app.db.models.transcript import Speaker, TranscriptSegment
from app.db.models.user import Role, User

__all__ = [
    "JOB_QUEUE_SEQ",
    "STAGES",
    "ActionItem",
    "Checkpoint",
    "Decision",
    "InferenceMode",
    "ItemState",
    "JiraConnection",
    "Job",
    "JobStatus",
    "MediaFile",
    "MediaKind",
    "Meeting",
    "MeetingShare",
    "Priority",
    "Role",
    "RoleName",
    "Speaker",
    "TranscriptSegment",
    "User",
]
