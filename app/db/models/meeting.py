"""Meetings, sharing and media files (FR-07–FR-09, FR-41–FR-43)."""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._columns import meeting_fk, uuid_pk
from app.db.models.enums import InferenceMode, MediaKind, sql_in

if TYPE_CHECKING:
    from app.db.models.item import ActionItem, Decision
    from app.db.models.job import Job
    from app.db.models.transcript import Speaker, TranscriptSegment

# ORM side of ON DELETE CASCADE: `await db.delete(meeting)` lets PostgreSQL remove the children
# instead of loading every row first (passive_deletes).
_CHILDREN = {"cascade": "all, delete-orphan", "passive_deletes": True, "lazy": "raise"}


class Meeting(Base):
    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(sql_in("inference_mode", InferenceMode), name="inference_mode"),
        CheckConstraint(
            "speaker_count_hint IS NULL OR speaker_count_hint >= 1", name="speaker_count_hint"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # RESTRICT: a user who still owns meetings cannot be deleted by accident.
    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    meeting_date: Mapped[date | None] = mapped_column(Date)
    speaker_count_hint: Mapped[int | None] = mapped_column(SmallInteger)
    inference_mode: Mapped[str] = mapped_column(String(10), nullable=False)

    shares: Mapped[list["MeetingShare"]] = relationship(back_populates="meeting", **_CHILDREN)
    media_files: Mapped[list["MediaFile"]] = relationship(back_populates="meeting", **_CHILDREN)
    job: Mapped["Job | None"] = relationship(back_populates="meeting", **_CHILDREN)
    speakers: Mapped[list["Speaker"]] = relationship(back_populates="meeting", **_CHILDREN)
    segments: Mapped[list["TranscriptSegment"]] = relationship(
        back_populates="meeting", order_by="TranscriptSegment.seq", **_CHILDREN
    )
    action_items: Mapped[list["ActionItem"]] = relationship(back_populates="meeting", **_CHILDREN)
    decisions: Mapped[list["Decision"]] = relationship(back_populates="meeting", **_CHILDREN)


class MeetingShare(Base):
    """A meeting shared with another user (FR-41). The owner is never in this table."""

    __tablename__ = "meeting_shares"

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("meetings.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )

    meeting: Mapped[Meeting] = relationship(back_populates="shares")


class MediaFile(Base):
    """Uploaded original or extracted audio; rows are removed by FR-42 deletion."""

    __tablename__ = "media_files"
    __table_args__ = (
        UniqueConstraint("meeting_id", "kind"),
        CheckConstraint(sql_in("kind", MediaKind), name="kind"),
        CheckConstraint("size_bytes >= 0", name="size_bytes"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_s: Mapped[float | None] = mapped_column(Float)

    meeting: Mapped[Meeting] = relationship(back_populates="media_files")
