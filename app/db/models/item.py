"""Extracted action items and decisions (FR-24–FR-28, FR-34, FR-35)."""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import CheckConstraint, String, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._columns import meeting_fk, uuid_pk
from app.db.models.enums import ItemState, Priority, sql_in

if TYPE_CHECKING:
    from app.db.models.meeting import Meeting


class ActionItem(Base):
    __tablename__ = "action_items"
    __table_args__ = (
        CheckConstraint(sql_in("state", ItemState), name="state"),
        CheckConstraint(sql_in("priority", Priority), name="priority"),
        # SRS §5.1 rule 1: jira_issue_key is set exactly when the item is exported.
        CheckConstraint(
            "(state = 'exported') = (jira_issue_key IS NOT NULL)", name="exported_has_key"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk(index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    priority: Mapped[str] = mapped_column(
        String(10), nullable=False, default=Priority.MEDIUM.value,
        server_default=Priority.MEDIUM.value,
    )
    assignee_name: Mapped[str | None] = mapped_column(String(255))
    jira_account_id: Mapped[str | None] = mapped_column(String(128))
    parent_issue_key: Mapped[str | None] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(
        String(10), nullable=False, default=ItemState.PENDING.value,
        server_default=ItemState.PENDING.value,
    )
    # Idempotency key for Jira (FR-35): exists from the start, so a retry after a crash
    # between "issue created" and "key saved" finds the issue by its label.
    export_ref: Mapped[uuid.UUID] = mapped_column(
        Uuid, unique=True, nullable=False, default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    jira_issue_key: Mapped[str | None] = mapped_column(String(32), unique=True)
    llm_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    meeting: Mapped["Meeting"] = relationship(back_populates="action_items")


class Decision(Base):
    """Shown on the review page; never exported (FR-28)."""

    __tablename__ = "decisions"

    id: Mapped[uuid.UUID] = uuid_pk()
    meeting_id: Mapped[uuid.UUID] = meeting_fk(index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str | None] = mapped_column(Text)
    llm_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    meeting: Mapped["Meeting"] = relationship(back_populates="decisions")
