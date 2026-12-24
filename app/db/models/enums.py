"""String enumerations from docs/CONTRACTS.md §1. Stored as plain strings, checked in the DB.

``StrEnum`` members compare equal to their value, so ``job.status == JobStatus.QUEUED`` and
``job.status == "queued"`` both work.
"""

from enum import StrEnum


class RoleName(StrEnum):
    ADMIN = "Admin"
    MEMBER = "Member"
    VIEWER = "Viewer"


class JobStatus(StrEnum):
    QUEUED = "queued"
    PREPROCESSING = "preprocessing"
    TRANSCRIBING = "transcribing"
    DIARIZING = "diarizing"
    MASKING = "masking"
    EXTRACTING = "extracting"
    COMPLETED = "completed"
    FAILED = "failed"


# The running stages: the only values allowed in failed_stage, checkpoints.stage and
# jobs.stage_attempts keys (CONTRACTS §2.7).
STAGES: tuple[str, ...] = (
    JobStatus.PREPROCESSING,
    JobStatus.TRANSCRIBING,
    JobStatus.DIARIZING,
    JobStatus.MASKING,
    JobStatus.EXTRACTING,
)


class ItemState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPORTED = "exported"


class Priority(StrEnum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class MediaKind(StrEnum):
    ORIGINAL = "original"
    EXTRACTED_AUDIO = "extracted_audio"


class InferenceMode(StrEnum):
    CLOUD = "cloud"
    LOCAL = "local"
    STUB = "stub"


def sql_in(column: str, values: type[StrEnum] | tuple[str, ...]) -> str:
    """SQL text for a CHECK constraint: ``column IN ('a', 'b', ...)``."""
    quoted = ", ".join(f"'{v!s}'" for v in values)
    return f"{column} IN ({quoted})"
