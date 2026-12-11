"""Extraction Pydantic schemas (CONTRACTS §2.3, WBS-8.1)."""

from typing import Literal

from pydantic import BaseModel, field_validator

Priority = Literal["High", "Medium", "Low"]

_PRIORITY_BY_LOWER: dict[str, Priority] = {
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}


def _strip_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be empty or whitespace")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class ActionItemDraft(BaseModel):
    """Structured action item produced by LLM extraction before DB persistence."""

    title: str
    description: str
    priority: Priority = "Medium"
    assignee_name: str | None = None

    @field_validator("title", "description")
    @classmethod
    def _validate_required_text(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("priority", mode="before")
    @classmethod
    def _normalize_priority(cls, value: object) -> object:
        if value is None:
            return "Medium"
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return "Medium"
            return _PRIORITY_BY_LOWER.get(cleaned.lower(), cleaned)
        return value

    @field_validator("assignee_name")
    @classmethod
    def _normalize_assignee(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class DecisionDraft(BaseModel):
    """Structured meeting decision produced by LLM extraction before DB persistence."""

    statement: str
    rationale: str | None = None

    @field_validator("statement")
    @classmethod
    def _validate_statement(cls, value: str) -> str:
        return _strip_required(value)

    @field_validator("rationale")
    @classmethod
    def _normalize_rationale(cls, value: str | None) -> str | None:
        return _strip_optional(value)


class ExtractionResult(BaseModel):
    """Validated container of action items and decisions extracted from a transcript."""

    action_items: list[ActionItemDraft]
    decisions: list[DecisionDraft]
