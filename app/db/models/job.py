"""Processing job and stage checkpoints (FR-10–FR-14, FR-45, FR-46; CONTRACTS §2.7)."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Sequence,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._columns import meeting_fk, uuid_pk
from app.db.models.enums import STAGES, JobStatus, sql_in

if TYPE_CHECKING:
    from app.db.models.meeting import Meeting

# FIFO order of the queue. A sequence never hands out the same number twice, even for two
# uploads in the same millisecond. Re-submit (FR-14) puts a job at the back of the queue with
# `job.queue_seq = await db.scalar(JOB_QUEUE_SEQ.next_value())`.
JOB_QUEUE_SEQ = Sequence("jobs_queue_seq", metadata=Base.metadata)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(sql_in("status", JobStatus), name="status"),
        CheckConstraint(f"failed_stage IS NULL OR {sql_in('failed_stage', STAGES)}",
                        name="failed_stage"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk(unique=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=JobStatus.QUEUED.value,
        server_default=JobStatus.QUEUED.value,
    )
    failed_stage: Mapped[str | None] = mapped_column(String(20))
    # {"transcribing": 2, ...}: attempts made per stage, starting at 1.
    stage_attempts: Mapped[dict[str, int]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    queue_seq: Mapped[int] = mapped_column(
        BigInteger, JOB_QUEUE_SEQ, nullable=False, server_default=JOB_QUEUE_SEQ.next_value()
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    pipeline_config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    meeting: Mapped["Meeting"] = relationship(back_populates="job")
    checkpoints: Mapped[list["Checkpoint"]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True, lazy="raise"
    )


class Checkpoint(Base):
    """Output of one finished stage. Never holds unmasked text (FR-45)."""

    __tablename__ = "checkpoints"
    __table_args__ = (
        UniqueConstraint("job_id", "stage"),
        CheckConstraint(sql_in("stage", STAGES), name="stage"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    output_ref: Mapped[str | None] = mapped_column(Text)  # e.g. audio file paths
    output: Mapped[Any | None] = mapped_column(JSONB)

    job: Mapped[Job] = relationship(back_populates="checkpoints")
