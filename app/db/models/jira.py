"""System-wide Jira Cloud connection (FR-29, FR-30). At most one row."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, LargeBinary, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models._columns import uuid_pk


class JiraConnection(Base):
    __tablename__ = "jira_connection"
    __table_args__ = (
        # A unique index on a constant: every row has the same key, so a second row is refused.
        Index("uq_jira_connection_single_row", text("(true)"), unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    site_url: Mapped[str] = mapped_column(String(255), nullable=False)
    account_email: Mapped[str] = mapped_column(String(320), nullable=False)
    # Fernet ciphertext from app/core/crypto.py (WBS-1.3); never the plain token (NFR-02).
    api_token_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    project_key: Mapped[str] = mapped_column(String(32), nullable=False)
    issue_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Task", server_default="Task"
    )
    last_test_result: Mapped[str | None] = mapped_column(Text)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:  # no token, not even encrypted, in logs
        return f"JiraConnection(id={self.id!s}, project_key={self.project_key!r})"
