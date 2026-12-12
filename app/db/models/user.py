"""Accounts and roles (FR-01, FR-03, NFR-01)."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.models._columns import created_now, uuid_pk


class Role(Base):
    """Seeded by the first migration: 1 Admin, 2 Member, 3 Viewer."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)


class User(Base):
    """E-mails are stored lower-case by the code that writes them (register, create_admin)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = created_now()

    # Joined eagerly: every request checks user.role.name, and async sessions cannot lazy-load.
    role: Mapped[Role] = relationship(lazy="joined")

    def __repr__(self) -> str:  # no password hash in logs or tracebacks
        return f"User(id={self.id!s})"
