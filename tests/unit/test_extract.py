"""WBS-8.2: unit tests for app/pipeline/extract.py."""

import logging
from collections.abc import Iterator
from typing import Any

import openai
import pytest

from app.core.config import get_settings
from app.pipeline.types import RawSegment
from app.schemas.extraction import ActionItemDraft, DecisionDraft, ExtractionResult


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_extract_empty_or_blank_segments_returns_empty_without_llm_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    called = False

    def _unexpected_call(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("structured_completion should not be called for empty transcript")

    monkeypatch.setattr(extract_mod, "structured_completion", _unexpected_call)

    assert extract_mod.extract([]) == ExtractionResult(action_items=[], decisions=[])
    assert extract_mod.extract(
        [
            RawSegment(start_ms=0, end_ms=1000, text="   \n\t "),
            RawSegment(start_ms=1000, end_ms=2000, text=""),
        ]
    ) == ExtractionResult(action_items=[], decisions=[])
    assert called is False


def test_extract_stub_mode_is_deterministic_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setenv("INFERENCE_MODE", "stub")
    get_settings.cache_clear()

    def _fail_if_network(*args: object, **kwargs: object) -> object:
        raise AssertionError("OpenAI client must not be constructed in stub mode")

    monkeypatch.setattr(openai, "OpenAI", _fail_if_network)

    segments = [
        RawSegment(start_ms=0, end_ms=3000, text="Let's use PostgreSQL 16.", speaker="Speaker 1"),
        RawSegment(
            start_ms=3000,
            end_ms=7000,
            text="Mehmet will update the CI pipeline by Friday.",
            speaker="Speaker 2",
        ),
    ]
    first = extract_mod.extract(segments)
    second = extract_mod.extract(segments)

    assert isinstance(first, ExtractionResult)
    assert first == second
    assert len(first.action_items) >= 1
    assert first.action_items[0].priority == "Medium"


def test_extract_formats_chronological_transcript_and_defaults_priority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    captured_messages: list[list[dict[str, Any]]] = []

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        assert response_model is ExtractionResult
        captured_messages.append(messages)
        return ExtractionResult.model_validate(
            {
                "action_items": [
                    {
                        "title": "Update CI pipeline",
                        "description": "Mehmet will update the CI pipeline by Friday.",
                        "priority": None,
                        "assignee_name": "Mehmet",
                    }
                ],
                "decisions": [
                    {
                        "statement": "Use PostgreSQL 16",
                        "rationale": None,
                    }
                ],
            }
        )

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    # Out-of-order segments, including cloud mode (speaker=None) and blank segment.
    segments = [
        RawSegment(start_ms=5000, end_ms=9000, text="We will use PostgreSQL 16.", speaker=None),
        RawSegment(start_ms=2000, end_ms=3000, text="   ", speaker="Speaker 1"),
        RawSegment(
            start_ms=0,
            end_ms=2000,
            text="Mehmet will update the CI pipeline by Friday.",
            speaker="Speaker 1",
        ),
    ]

    result = extract_mod.extract(segments)

    assert len(captured_messages) == 1
    user_prompt = captured_messages[0][-1]["content"]
    first_pos = user_prompt.index("Speaker 1: Mehmet will update the CI pipeline by Friday.")
    second_pos = user_prompt.index("We will use PostgreSQL 16.")
    assert first_pos < second_pos

    assert len(result.action_items) == 1
    assert result.action_items[0].priority == "Medium"
    assert result.action_items[0].assignee_name == "Mehmet"
    assert len(result.decisions) == 1
    assert result.decisions[0].statement == "Use PostgreSQL 16"


def test_extract_chunks_long_transcripts_without_splitting_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(extract_mod, "MAX_CHUNK_CHARS", 120)
    monkeypatch.setattr(extract_mod, "CHUNK_OVERLAP_SEGMENTS", 1)

    prompts_seen: list[str] = []

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        prompts_seen.append(messages[-1]["content"])
        return ExtractionResult(action_items=[], decisions=[])

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    segments = [
        RawSegment(
            start_ms=i * 1000,
            end_ms=(i + 1) * 1000,
            text=f"UNIQUE_SEG_{i:02d} " + ("discussion " * 6),
            speaker=f"Speaker {(i % 2) + 1}",
        )
        for i in range(6)
    ]

    extract_mod.extract(segments)

    assert len(prompts_seen) >= 3
    joined = "\n".join(prompts_seen)
    for i in range(6):
        marker = f"UNIQUE_SEG_{i:02d} " + ("discussion " * 6)
        assert marker.strip() in joined


def test_extract_handles_single_oversized_segment_without_looping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(extract_mod, "MAX_CHUNK_CHARS", 50)
    monkeypatch.setattr(extract_mod, "CHUNK_OVERLAP_SEGMENTS", 2)

    calls = 0

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        nonlocal calls
        calls += 1
        return ExtractionResult(action_items=[], decisions=[])

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    segments = [
        RawSegment(start_ms=0, end_ms=5000, text="word " * 40, speaker="Speaker 1"),
        RawSegment(start_ms=5000, end_ms=6000, text="short follow-up.", speaker="Speaker 2"),
    ]

    extract_mod.extract(segments)
    assert calls == 2


def test_extract_merges_and_deduplicates_across_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(extract_mod, "MAX_CHUNK_CHARS", 80)
    monkeypatch.setattr(extract_mod, "CHUNK_OVERLAP_SEGMENTS", 1)

    chunk_responses = iter(
        [
            ExtractionResult(
                action_items=[
                    ActionItemDraft(
                        title="Update CI pipeline",
                        description="Update CI pipeline.",
                        priority="Medium",
                        assignee_name=None,
                    ),
                    ActionItemDraft(
                        title="Review PR",
                        description="Ali reviews backend PR.",
                        priority="Low",
                        assignee_name="Ali",
                    ),
                ],
                decisions=[
                    DecisionDraft(
                        statement="Use PostgreSQL 16",
                        rationale=None,
                    )
                ],
            ),
            ExtractionResult(
                action_items=[
                    ActionItemDraft(
                        title="  update   ci pipeline. ",
                        description="Update the CI pipeline with ruff and pytest by Friday.",
                        priority="High",
                        assignee_name="Mehmet",
                    ),
                    ActionItemDraft(
                        title="Review PR",
                        description="Ayse reviews frontend PR.",
                        priority="Medium",
                        assignee_name="Ayse",
                    ),
                ],
                decisions=[
                    DecisionDraft(
                        statement="use postgresql 16.",
                        rationale="Needed for JSONB and UUID columns.",
                    )
                ],
            ),
        ]
    )

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        return next(chunk_responses)

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    # Each segment is its own chunk. Both name the CI pipeline and PostgreSQL 16, which are also
    # in the prompt examples: items a meeting really says must not be dropped as copies.
    segments = [
        RawSegment(
            start_ms=0,
            end_ms=2000,
            text="Update CI pipeline, use PostgreSQL 16.",
            speaker="Speaker 1",
        ),
        RawSegment(
            start_ms=2000,
            end_ms=4000,
            text="Update CI pipeline, use PostgreSQL 16!",
            speaker="Speaker 2",
        ),
    ]

    result = extract_mod.extract(segments)

    assert len(result.action_items) == 3
    ci_item = result.action_items[0]
    assert ci_item.title == "Update CI pipeline"
    assert ci_item.description == "Update the CI pipeline with ruff and pytest by Friday."
    assert ci_item.priority == "High"
    assert ci_item.assignee_name == "Mehmet"

    # Distinct assignees with the same title must remain separate action items.
    review_assignees = {item.assignee_name for item in result.action_items[1:]}
    assert review_assignees == {"Ali", "Ayse"}

    assert len(result.decisions) == 1
    assert result.decisions[0].statement == "Use PostgreSQL 16"
    assert result.decisions[0].rationale == "Needed for JSONB and UUID columns."


def test_extract_masks_all_returned_text_fields_per_fr21(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    leaked_email = "alice@example.com"
    leaked_key = "sk-test1234567890abcdef"
    leaked_token = "eyJhbGciOiJIUzI1NiJ9.payload123.sig456"
    leaked_pw = "SuperSecret99"

    def _leaky_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        return ExtractionResult(
            action_items=[
                ActionItemDraft(
                    title=f"Email {leaked_email}",
                    description=f"Use key {leaked_key} and password is {leaked_pw}",
                    priority="High",
                    assignee_name=leaked_email,
                )
            ],
            decisions=[
                DecisionDraft(
                    statement=f"Rotate token {leaked_token}",
                    rationale=f"Sent to [e-mail masked] and {leaked_email}",
                )
            ],
        )

    monkeypatch.setattr(extract_mod, "structured_completion", _leaky_completion)

    segments = [
        RawSegment(
            start_ms=0,
            end_ms=3000,
            text="Speaker 1: Email [e-mail masked] and rotate [token masked].",
        )
    ]
    result = extract_mod.extract(segments)

    serialized = result.model_dump_json()
    for secret in (leaked_email, leaked_key, leaked_token, leaked_pw):
        assert secret not in serialized

    assert "[e-mail masked]" in result.action_items[0].title
    assert "[API key masked]" in result.action_items[0].description
    assert "[password masked]" in result.action_items[0].description
    assert result.action_items[0].assignee_name == "[e-mail masked]"
    assert "[token masked]" in result.decisions[0].statement
    assert result.decisions[0].rationale is not None
    assert "[e-mail masked]" in result.decisions[0].rationale


def test_extract_calls_mask_text_on_every_non_none_text_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    seen_inputs: list[str] = []

    def _spy_mask(text: str) -> Any:
        seen_inputs.append(text)
        from app.pipeline.masking import MaskResult

        return MaskResult(
            text=f"masked:{text}",
            counts={"email": 0, "api_key": 0, "token": 0, "password": 0},
        )

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        return ExtractionResult(
            action_items=[
                ActionItemDraft(
                    title="T1",
                    description="D1",
                    priority="Low",
                    assignee_name="Ayse",
                ),
                ActionItemDraft(
                    title="T2",
                    description="D2",
                    priority="Medium",
                    assignee_name=None,
                ),
            ],
            decisions=[
                DecisionDraft(statement="S1", rationale="R1"),
                DecisionDraft(statement="S2", rationale=None),
            ],
        )

    monkeypatch.setattr(extract_mod, "mask_text", _spy_mask)
    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    result = extract_mod.extract([RawSegment(start_ms=0, end_ms=1000, text="Discuss release.")])

    # The transcript line is masked again before the LLM call (NFR-04), then every output field.
    assert seen_inputs == [
        "Discuss release.", "T1", "D1", "Ayse", "T2", "D2", "S1", "R1", "S2"
    ]
    assert result.action_items[0].title == "masked:T1"
    assert result.action_items[0].description == "masked:D1"
    assert result.action_items[0].assignee_name == "masked:Ayse"
    assert result.action_items[0].priority == "Low"
    assert result.action_items[1].assignee_name is None
    assert result.decisions[0].statement == "masked:S1"
    assert result.decisions[0].rationale == "masked:R1"
    assert result.decisions[1].rationale is None


def test_extract_does_not_log_transcript_or_extracted_text(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import app.pipeline.extract as extract_mod

    sentinel_transcript = "SECRET_TRANSCRIPT_PHRASE_XYZ"
    sentinel_output = "SECRET_OUTPUT_PHRASE_ABC"

    def _fake_completion(
        messages: list[dict[str, Any]],
        response_model: type[ExtractionResult],
    ) -> ExtractionResult:
        return ExtractionResult(
            action_items=[
                ActionItemDraft(
                    title=sentinel_output,
                    description=sentinel_output,
                )
            ],
            decisions=[],
        )

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    with caplog.at_level(logging.DEBUG, logger="app.pipeline.extract"):
        extract_mod.extract([RawSegment(start_ms=0, end_ms=1000, text=sentinel_transcript)])

    assert sentinel_transcript not in caplog.text
    assert sentinel_output not in caplog.text


def test_extract_masks_transcript_again_before_the_llm_call_nfr04_ac15(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defence in depth: a secret that slipped past the masking stage never reaches the LLM."""
    import app.pipeline.extract as extract_mod

    seeded_key = "sk-abcdef1234567890abcdef"
    seeded_mail = "alice.secret@example.com"
    captured: list[str] = []

    def _fake_completion(
        messages: list[dict[str, Any]], response_model: type[ExtractionResult]
    ) -> ExtractionResult:
        captured.append("\n".join(m["content"] for m in messages))
        return ExtractionResult(action_items=[], decisions=[])

    monkeypatch.setattr(extract_mod, "structured_completion", _fake_completion)

    extract_mod.extract(
        [
            RawSegment(
                start_ms=0,
                end_ms=1000,
                text=f"Use key {seeded_key} and mail {seeded_mail}.",
                speaker="Speaker 1",
            )
        ]
    )

    assert len(captured) == 1
    assert seeded_key not in captured[0]
    assert seeded_mail not in captured[0]
    assert "[API key masked]" in captured[0]
    assert "[e-mail masked]" in captured[0]


# --------------------------------------------------------------------------- copied examples


def _answer_with(actions: list[dict[str, Any]], decisions: list[dict[str, Any]]) -> Any:
    def _fake_completion(
        messages: list[dict[str, Any]], response_model: type[ExtractionResult]
    ) -> ExtractionResult:
        return ExtractionResult.model_validate({"action_items": actions, "decisions": decisions})

    return _fake_completion


_COPIED_ACTION = {
    "title": "Share the e-mail template",
    "description": "Share the password reset e-mail template with Can.",
    "priority": "Medium",
    "assignee_name": "Zeynep",
}
_COPIED_DECISION = {"statement": "Use PostgreSQL 16", "rationale": "Needed for JSONB and UUID."}
_REAL_ACTION = {
    "title": "Survey employees for tablets",
    "description": "Ask every employee whether they need a tablet.",
    "priority": "Medium",
    "assignee_name": "Speaker 2",
}


def test_extract_drops_items_copied_from_the_prompt_examples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A small model may return an example's item for a meeting that never said it."""
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(
        extract_mod,
        "structured_completion",
        _answer_with([_REAL_ACTION, _COPIED_ACTION], [_COPIED_DECISION]),
    )

    result = extract_mod.extract(
        [
            RawSegment(
                start_ms=0,
                end_ms=4000,
                text="Please survey the employees about tablets.",
                speaker="Speaker 1",
            )
        ]
    )

    assert [item.title for item in result.action_items] == ["Survey employees for tablets"]
    assert result.decisions == []


def test_extract_keeps_an_example_item_when_the_meeting_really_says_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(
        extract_mod, "structured_completion", _answer_with([_COPIED_ACTION], [_COPIED_DECISION])
    )

    result = extract_mod.extract(
        [
            RawSegment(
                start_ms=0,
                end_ms=4000,
                text="We use PostgreSQL 16. Can you share the e-mail template with the team?",
                speaker="Speaker 1",
            )
        ]
    )

    assert [item.title for item in result.action_items] == ["Share the e-mail template"]
    assert [d.statement for d in result.decisions] == ["Use PostgreSQL 16"]


def test_extract_checks_copied_examples_against_the_chunk_the_item_came_from(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The words must be in the same chunk: another part of the meeting does not count."""
    import app.pipeline.extract as extract_mod

    calls: list[int] = []

    def _first_chunk_copies(
        messages: list[dict[str, Any]], response_model: type[ExtractionResult]
    ) -> ExtractionResult:
        calls.append(1)
        actions = [_COPIED_ACTION] if len(calls) == 1 else []
        return ExtractionResult.model_validate({"action_items": actions, "decisions": []})

    monkeypatch.setattr(extract_mod, "structured_completion", _first_chunk_copies)
    monkeypatch.setattr(extract_mod, "MAX_CHUNK_CHARS", 60)
    monkeypatch.setattr(extract_mod, "CHUNK_OVERLAP_SEGMENTS", 0)

    result = extract_mod.extract(
        [
            RawSegment(start_ms=0, end_ms=1000, text="We talked about tablets.", speaker="S1"),
            RawSegment(start_ms=1000, end_ms=2000, text="Wi-Fi for everyone.", speaker="S2"),
            RawSegment(start_ms=2000, end_ms=3000, text="Share the e-mail template.", speaker="S1"),
        ]
    )

    # The item came from the first chunk; its words are only in the second one.
    assert len(calls) == 2
    assert result.action_items == []


def test_extract_logs_how_many_copied_items_were_dropped_without_their_text(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(
        extract_mod, "structured_completion", _answer_with([_COPIED_ACTION], [_COPIED_DECISION])
    )

    with caplog.at_level(logging.INFO, logger="app.pipeline.extract"):
        extract_mod.extract([RawSegment(start_ms=0, end_ms=1000, text="Hello team.")])

    assert "2 item(s) copied from the prompt examples" in caplog.text
    assert "e-mail template" not in caplog.text
    assert "PostgreSQL" not in caplog.text


def _item(title: str, assignee: str | None, priority: str = "Medium") -> ActionItemDraft:
    return ActionItemDraft(
        title=title, description=f"{title}.", priority=priority, assignee_name=assignee
    )


def _extract_two_chunks(
    monkeypatch: pytest.MonkeyPatch,
    first: list[ActionItemDraft],
    second: list[ActionItemDraft],
) -> ExtractionResult:
    """Run extract() over two one-segment chunks whose LLM answers are ``first`` and ``second``."""
    import app.pipeline.extract as extract_mod

    monkeypatch.setattr(extract_mod, "MAX_CHUNK_CHARS", 40)
    monkeypatch.setattr(extract_mod, "CHUNK_OVERLAP_SEGMENTS", 0)
    answers = iter(
        [
            ExtractionResult(action_items=first, decisions=[]),
            ExtractionResult(action_items=second, decisions=[]),
        ]
    )
    monkeypatch.setattr(extract_mod, "structured_completion", lambda *_a, **_k: next(answers))
    segments = [
        RawSegment(start_ms=0, end_ms=1000, text="First part of the meeting talk."),
        RawSegment(start_ms=1000, end_ms=2000, text="Second part of the meeting talk."),
    ]
    return extract_mod.extract(segments)


def test_extract_merges_reworded_duplicates_from_overlapping_chunks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Cloud-mode meeting (2026-12-23): one commitment came back twice, worded differently.
    result = _extract_two_chunks(
        monkeypatch,
        [_item("Work with Max to make transition", "Lily")],
        [_item("Work with Max on transition", "Lily")],
    )

    assert [item.title for item in result.action_items] == ["Work with Max to make transition"]


def test_extract_merging_a_duplicate_does_not_raise_its_priority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Being said twice (or seen by two chunks) is not urgency: the priority stays as extracted.
    result = _extract_two_chunks(
        monkeypatch,
        [_item("Work with Max to make transition", "Lily")],
        [_item("Work with Max on transition", None)],
    )

    assert len(result.action_items) == 1
    assert result.action_items[0].priority == "Medium"
    assert result.action_items[0].assignee_name == "Lily"


def test_extract_keeps_similar_titles_with_different_assignees_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _extract_two_chunks(
        monkeypatch,
        [_item("Work with Max to make transition", "Lily")],
        [_item("Work with Max on transition", "Speaker 5")],
    )

    assert len(result.action_items) == 2


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Review frontend PR", "Review backend PR"),
        ("Fix bug", "Fix login bug"),
        ("Add replication lag update to M4K review", "Own replication lag escalations"),
        # PR #96 review: same assignee, one word swapped, Jaccard 0.75 or more.
        (
            "Send the weekly sales report to the finance team by Monday",
            "Send the weekly sales report to the marketing team by Monday",
        ),
        (
            "Write integration tests for the user login API endpoint",
            "Write integration tests for the user signup API endpoint",
        ),
        ("Schedule customer demo meeting for team A", "Schedule customer demo meeting for team B"),
        # No Latin letters or digits: no words to compare.
        ("Проверить отчёт", "Написать тесты"),
    ],
)
def test_extract_keeps_different_tasks_that_share_some_words_apart(
    monkeypatch: pytest.MonkeyPatch, first: str, second: str
) -> None:
    result = _extract_two_chunks(monkeypatch, [_item(first, "Ali")], [_item(second, "Ali")])

    assert [item.title for item in result.action_items] == [first, second]


def test_extract_merges_the_same_title_without_latin_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = _extract_two_chunks(
        monkeypatch, [_item("Проверить отчёт", "Ali")], [_item("проверить  отчёт.", "Ali")]
    )

    assert [item.title for item in result.action_items] == ["Проверить отчёт"]
