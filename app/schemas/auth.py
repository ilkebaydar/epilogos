"""Auth, users and shares JSON shapes (WBS-1.2, CONTRACTS §2.8)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, field_validator

from app.db.models import User

MIN_PASSWORD_LENGTH = 8  # NFR-17: no other composition rules


def _lower(email: str) -> str:
    return email.strip().lower()


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="ignore")  # a "role" field is ignored: new users are Members

    email: EmailStr
    password: str

    _email = field_validator("email")(_lower)

    @field_validator("password")
    @classmethod
    def _min_length(cls, value: str) -> str:
        if len(value) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must have at least {MIN_PASSWORD_LENGTH} characters")
        return value


class LoginIn(BaseModel):
    email: EmailStr
    password: str

    _email = field_validator("email")(_lower)


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: UUID
    email: str
    role: str
    created_at: datetime

    @classmethod
    def from_user(cls, user: User) -> "UserOut":
        return cls(id=user.id, email=user.email, role=user.role.name, created_at=user.created_at)


class RoleUpdate(BaseModel):
    role: Literal["Admin", "Member", "Viewer"]


class ShareIn(BaseModel):
    email: EmailStr

    _email = field_validator("email")(_lower)


class ShareOut(BaseModel):
    user_id: UUID
    email: str
    role: str

    @classmethod
    def from_user(cls, user: User) -> "ShareOut":
        return cls(user_id=user.id, email=user.email, role=user.role.name)
