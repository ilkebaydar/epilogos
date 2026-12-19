"""Transcript and speaker schemas (Yunus, WBS-11.2; CONTRACTS §2.8).

- ``SegmentOut``: one line of ``GET /api/meetings/{id}/transcript``. ``speaker_name`` is the
  speaker's new name if it was renamed, else its generated label ("Speaker 1"); both speaker
  fields are null in cloud mode (FR-18).
- ``SpeakerUpdate``: body of ``PATCH /api/meetings/{id}/speakers/{speaker_id}`` (FR-19). The name
  is trimmed; an empty name or ``null`` restores the generated label. ``SpeakerOut`` is the answer.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DISPLAY_NAME_MAX = 100  # speakers.display_name is VARCHAR(100)


class SegmentOut(BaseModel):
    id: UUID
    seq: int
    start_ms: int
    end_ms: int
    speaker_id: UUID | None
    speaker_name: str | None
    masked_text: str


class SpeakerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    generated_label: str
    display_name: str | None


class SpeakerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Required, so a typo in the field name is a 422 instead of silently restoring the label.
    display_name: str | None = Field(..., max_length=DISPLAY_NAME_MAX)

    @field_validator("display_name", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("display_name")
    @classmethod
    def _no_nul(cls, value: str | None) -> str | None:
        if value is not None and "\x00" in value:
            raise ValueError("must not contain a NUL character")
        return value
