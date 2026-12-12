"""Speakers and masked transcript segments (FR-15–FR-20)."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._columns import meeting_fk, uuid_pk

if TYPE_CHECKING:
    from app.db.models.meeting import Meeting


class Speaker(Base):
    """A diarized speaker of one meeting (local mode only, FR-17). Renamed via display_name."""

    __tablename__ = "speakers"
    __table_args__ = (
        UniqueConstraint("meeting_id", "generated_label"),
        # Target of the composite FK below: lets the DB check that a segment's speaker belongs
        # to the same meeting (SRS §5.1), so one meeting can never show another's speaker names.
        UniqueConstraint("id", "meeting_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk()
    generated_label: Mapped[str] = mapped_column(String(50), nullable=False)  # "Speaker 1"
    display_name: Mapped[str | None] = mapped_column(String(100))

    meeting: Mapped["Meeting"] = relationship(back_populates="speakers")


class TranscriptSegment(Base):
    """One timed line of the transcript. Only masked text is stored (FR-20)."""

    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("meeting_id", "seq"),
        CheckConstraint("start_ms >= 0 AND start_ms < end_ms", name="time_order"),
        ForeignKeyConstraint(
            ["speaker_id", "meeting_id"],
            ["speakers.id", "speakers.meeting_id"],
            name="fk_transcript_segments_speaker_same_meeting",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk()
    speaker_id: Mapped[uuid.UUID | None] = mapped_column()  # NULL in cloud mode (FR-18)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    masked_text: Mapped[str] = mapped_column(Text, nullable=False)

    meeting: Mapped["Meeting"] = relationship(back_populates="segments")
    # Read-only: set speaker_id directly. (Writing through it would also overwrite meeting_id,
    # which the composite FK shares.)
    speaker: Mapped[Speaker | None] = relationship(
        primaryjoin="TranscriptSegment.speaker_id == Speaker.id",
        foreign_keys="TranscriptSegment.speaker_id",
        viewonly=True,
    )
