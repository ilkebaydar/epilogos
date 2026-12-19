"""WBS-11.2: transcript and speaker schemas (CONTRACTS §2.8), no database."""

import uuid

import pytest
from pydantic import ValidationError

from app.schemas.transcript import SegmentOut, SpeakerOut, SpeakerUpdate


def test_segment_out_has_the_contract_fields() -> None:
    assert list(SegmentOut.model_fields) == [
        "id",
        "seq",
        "start_ms",
        "end_ms",
        "speaker_id",
        "speaker_name",
        "masked_text",
    ]


def test_speaker_out_fields() -> None:
    assert list(SpeakerOut.model_fields) == ["id", "generated_label", "display_name"]
    out = SpeakerOut(id=uuid.uuid4(), generated_label="Speaker 1", display_name=None)
    assert out.display_name is None


@pytest.mark.parametrize(
    ("sent", "saved"),
    [("Ayşe", "Ayşe"), ("  Elif Yılmaz  ", "Elif Yılmaz"), ("", None), ("   ", None), (None, None)],
)
def test_a_name_is_trimmed_and_a_blank_name_restores_the_label(sent: object, saved: object) -> None:
    assert SpeakerUpdate.model_validate({"display_name": sent}).display_name == saved


@pytest.mark.parametrize(
    "body",
    [
        {},  # display_name must be sent (null restores the generated label)
        {"display_name": "x" * 101},  # speakers.display_name is VARCHAR(100)
        {"display_name": "Ay\x00şe"},  # PostgreSQL cannot store NUL
        {"display_name": 5},
        {"display_name": "Ayşe", "generated_label": "Speaker 9"},  # the label is not editable
    ],
)
def test_invalid_rename_bodies_are_refused(body: dict) -> None:
    with pytest.raises(ValidationError):
        SpeakerUpdate.model_validate(body)


def test_a_name_of_exactly_100_characters_is_accepted() -> None:
    assert SpeakerUpdate(display_name="x" * 100).display_name == "x" * 100
