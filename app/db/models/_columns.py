"""Column helpers shared by the models (CONTRACTS §1: UUID `id`, timestamptz in UTC)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column


def uuid_pk() -> Mapped[uuid.UUID]:
    # Python default for the ORM; server default so raw SQL inserts (scripts, tests) work too.
    return mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid()
    )


def meeting_fk(**kwargs: Any) -> Mapped[uuid.UUID]:
    """FK to meetings that disappears with its meeting (FR-43)."""
    return mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, **kwargs)


def created_now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
