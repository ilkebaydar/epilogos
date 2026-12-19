"""Review lists and actions (CONTRACTS §2.8). Owner: Yunus (WBS-9.1).

`ActionItemOut` and `DecisionOut` are read straight from the rows; internal columns
(`export_ref`, `llm_metadata`) are never sent. `ActionItemUpdate` is the body of
`PATCH /api/items/{id}`: every field is optional, only the fields sent are changed, and an explicit
null clears an optional field. The state is not part of it: it changes only through approve,
reject and the Jira export.
"""

from typing import Any, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.db.models import Priority

# Jira issue keys ("EPI-12") and account ids ("5b10…", "557058:f581…"): checked instead of masked,
# because masking could change an id (FR-21 applies to the free text fields).
ISSUE_KEY = r"^[A-Z][A-Z0-9_]*-[1-9][0-9]*$"
ACCOUNT_ID = r"^[A-Za-z0-9:_-]+$"
REQUIRED = ("title", "description", "priority")  # NOT NULL columns


class ActionItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str
    priority: str
    assignee_name: str | None
    jira_account_id: str | None
    parent_issue_key: str | None
    state: str
    jira_issue_key: str | None


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    statement: str
    rationale: str | None


class ActionItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None
    priority: Priority | None = None
    assignee_name: str | None = Field(default=None, max_length=255)
    jira_account_id: str | None = Field(default=None, max_length=128, pattern=ACCOUNT_ID)
    parent_issue_key: str | None = Field(default=None, max_length=32, pattern=ISSUE_KEY)

    @field_validator("title", mode="before")
    @classmethod
    def _trim(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("assignee_name", "jira_account_id", "parent_issue_key", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any, info: ValidationInfo) -> Any:
        """Optional fields: trimmed, and blank clears them. Issue keys are upper-cased."""
        if not isinstance(value, str):
            return value
        value = value.strip()
        if info.field_name == "parent_issue_key":
            value = value.upper()
        return value or None

    @model_validator(mode="after")
    def _required_not_cleared(self) -> Self:
        for name in REQUIRED:
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        if "title" in self.model_fields_set and not self.title:
            raise ValueError("title cannot be empty")
        return self

    def changes(self) -> dict[str, Any]:
        """The fields the client sent, with their new values (None = clear the field)."""
        return {
            name: (value.value if isinstance(value, Priority) else value)
            for name, value in self.model_dump(exclude_unset=True).items()
        }
