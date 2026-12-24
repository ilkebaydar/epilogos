"""WBS-3.1: declarative base shared by all models."""

from sqlalchemy.orm import DeclarativeBase

from app.db.base import Base


def test_base_is_declarative() -> None:
    assert issubclass(Base, DeclarativeBase)


def test_constraint_names_are_deterministic() -> None:
    # Alembic autogenerate needs named constraints to drop/alter them later.
    convention = Base.metadata.naming_convention
    for key in ("ix", "uq", "ck", "fk", "pk"):
        assert key in convention
