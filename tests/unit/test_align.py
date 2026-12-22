"""WBS-6.2: segment ↔ speaker alignment by maximum time overlap (FR-17, AC-12)."""

from itertools import pairwise

import pytest

from app.pipeline import align
from app.pipeline.align import assign_speakers
from app.pipeline.types import RawSegment, SpeakerTurn, TimedSegment, WordTime


def seg(start: int, end: int, text: str = "x", speaker: str | None = None) -> RawSegment:
    return RawSegment(start_ms=start, end_ms=end, text=text, speaker=speaker)


def turn(start: int, end: int, label: str) -> SpeakerTurn:
    return SpeakerTurn(start_ms=start, end_ms=end, label=label)


def speakers(segments: list[RawSegment]) -> list[str | None]:
    return [s.speaker for s in segments]


# --------------------------------------------------------------------------- basics


def test_alternating_speakers() -> None:
    turns = [
        turn(0, 4000, "Speaker 1"), turn(4000, 9000, "Speaker 2"), turn(9000, 12000, "Speaker 1")
    ]
    segments = [seg(100, 3900), seg(4100, 8800), seg(9200, 11000)]

    assert speakers(assign_speakers(segments, turns)) == ["Speaker 1", "Speaker 2", "Speaker 1"]


def test_every_segment_gets_a_label_like_speaker_n() -> None:
    # AC-12: every segment has a speaker label such as "Speaker 1" or "Speaker 2".
    turns = [turn(0, 5000, "Speaker 1"), turn(5000, 10_000, "Speaker 2")]
    segments = [seg(i * 1000, i * 1000 + 900) for i in range(10)]

    result = assign_speakers(segments, turns)

    assert {s.speaker for s in result} == {"Speaker 1", "Speaker 2"}


def test_single_speaker() -> None:
    turns = [turn(0, 60_000, "Speaker 1")]
    segments = [seg(0, 5000), seg(5000, 20_000), seg(59_000, 61_000)]

    assert speakers(assign_speakers(segments, turns)) == ["Speaker 1"] * 3


# --------------------------------------------------------------------------- overlaps


def test_segment_spanning_two_turns_takes_the_larger_overlap() -> None:
    turns = [turn(0, 3000, "Speaker 1"), turn(3000, 10_000, "Speaker 2")]
    anchor_1 = seg(0, 1000)
    tested = seg(2000, 7000)  # 1 s with Speaker 1, 4 s with Speaker 2
    assert speakers(assign_speakers([anchor_1, tested], turns)) == ["Speaker 1", "Speaker 2"]


def test_overlap_is_summed_over_turns_of_the_same_speaker() -> None:
    # Speaker 1: 0-2 s and 5-8 s (5 s in total); Speaker 2: 2-5 s (3 s, the longest single turn).
    turns = [turn(0, 2000, "A"), turn(2000, 5000, "B"), turn(5000, 8000, "A")]
    anchor_b = seg(2500, 4500)
    result = assign_speakers([seg(0, 8000), anchor_b], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]  # A (heard first), then B


def test_overlapping_turns_from_simultaneous_speech() -> None:
    # pyannote can report overlapping turns when two people talk at once.
    turns = [turn(0, 6000, "Speaker 1"), turn(4000, 10_000, "Speaker 2")]
    result = assign_speakers([seg(1000, 5000), seg(5000, 9000)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


def test_equal_overlap_goes_to_the_earlier_turn() -> None:
    turns = [turn(0, 2000, "Speaker 1"), turn(2000, 4000, "Speaker 2")]
    anchors = [seg(0, 500), seg(3500, 4000)]
    result = assign_speakers([*anchors, seg(1000, 3000)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2", "Speaker 1"]


def test_turn_order_in_the_input_does_not_matter() -> None:
    turns = [turn(4000, 9000, "Speaker 2"), turn(0, 4000, "Speaker 1")]
    result = assign_speakers([seg(0, 3000), seg(5000, 8000)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


# --------------------------------------------------------------------------- gaps


def test_segment_in_a_gap_goes_to_the_nearest_turn() -> None:
    turns = [turn(0, 2000, "Speaker 1"), turn(10_000, 12_000, "Speaker 2")]
    # 2.5-3 s is 0.5 s after Speaker 1 and 7 s before Speaker 2.
    # 8.5-9.5 s is 6.5 s after Speaker 1 and 0.5 s before Speaker 2.
    result = assign_speakers([seg(2500, 3000), seg(8500, 9500)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


def test_segment_before_first_and_after_last_turn() -> None:
    turns = [turn(5000, 6000, "Speaker 1"), turn(6000, 7000, "Speaker 2")]
    result = assign_speakers([seg(0, 1000), seg(9000, 9500)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


def test_gap_exactly_in_the_middle_goes_to_the_earlier_turn() -> None:
    turns = [turn(0, 1000, "Speaker 1"), turn(3000, 4000, "Speaker 2")]
    anchors = [seg(0, 500), seg(3500, 4000)]
    result = assign_speakers([*anchors, seg(1500, 2500)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2", "Speaker 1"]


def test_zero_length_segment_inside_a_turn() -> None:
    turns = [turn(0, 2000, "Speaker 1"), turn(2000, 4000, "Speaker 2")]
    result = assign_speakers([seg(0, 1000), seg(3000, 3000)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


# --------------------------------------------------------------------------- labels


def test_labels_are_renumbered_in_order_of_first_appearance() -> None:
    # Raw pyannote-style labels; whoever speaks first in the transcript becomes "Speaker 1".
    turns = [
        turn(0, 3000, "SPEAKER_01"), turn(3000, 6000, "SPEAKER_00"), turn(6000, 9000, "SPEAKER_01")
    ]
    result = assign_speakers([seg(0, 2500), seg(3500, 5500), seg(6500, 8500)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2", "Speaker 1"]


def test_labels_are_contiguous_when_a_speaker_gets_no_segment() -> None:
    # Speaker 2 only coughs between segments: no segment is theirs, so no gap in the numbering.
    turns = [
        turn(0, 3000, "Speaker 1"), turn(3000, 3200, "Speaker 2"), turn(3200, 6000, "Speaker 3")
    ]
    result = assign_speakers([seg(0, 2900), seg(3300, 5900)], turns)
    assert speakers(result) == ["Speaker 1", "Speaker 2"]


def test_existing_speaker_values_are_replaced() -> None:
    result = assign_speakers([seg(0, 1000, speaker="old")], [turn(0, 1000, "Speaker 1")])
    assert speakers(result) == ["Speaker 1"]


# --------------------------------------------------------------------------- edge cases


def test_no_turns_leaves_speakers_unset() -> None:
    segments = [seg(0, 1000, "a"), seg(1000, 2000, "b")]
    assert assign_speakers(segments, []) == segments
    assert speakers(assign_speakers(segments, [])) == [None, None]


def test_no_segments() -> None:
    assert assign_speakers([], [turn(0, 1000, "Speaker 1")]) == []


def test_order_times_and_text_are_kept_and_inputs_not_mutated() -> None:
    segments = [seg(5000, 6000, "second"), seg(0, 1000, "first")]  # caller's order is kept
    turns = [turn(0, 3000, "Speaker 1"), turn(3000, 7000, "Speaker 2")]
    before = [s.model_copy() for s in segments]

    result = assign_speakers(segments, turns)

    assert [(s.start_ms, s.end_ms, s.text) for s in result] == [
        (5000, 6000, "second"),
        (0, 1000, "first"),
    ]
    # Numbered by who speaks first in time, not by list position.
    assert speakers(result) == ["Speaker 2", "Speaker 1"]
    assert segments == before
    assert all(r is not s for r, s in zip(result, segments, strict=True))


# --------------------------------------------------------------------------- word by word


def _timed(text: str, *times: tuple[int, int]) -> TimedSegment:
    """A segment whose words (split at spaces) have these times."""
    words, end = [], 0
    for word, (start_ms, end_ms) in zip(text.split(), times, strict=True):
        end = text.index(word, end) + len(word)
        words.append(WordTime(start_ms=start_ms, end_ms=end_ms, end_char=end))
    return TimedSegment(start_ms=times[0][0], end_ms=times[-1][1], text=text, words=words)


A_THEN_B = [
    SpeakerTurn(start_ms=0, end_ms=2000, label="A"),
    SpeakerTurn(start_ms=2000, end_ms=5000, label="B"),
]


def _lines(segments: list[RawSegment]) -> list[tuple[int, int, str, str | None]]:
    return [(s.start_ms, s.end_ms, s.text, s.speaker) for s in segments]


def test_a_segment_is_split_where_the_speaker_changes() -> None:
    segment = _timed("Is it done? Yes, since Monday.",
                     (0, 500), (500, 900), (900, 1800), (2100, 2500), (2500, 3000), (3000, 4000))
    assert _lines(assign_speakers([segment], A_THEN_B)) == [
        (0, 1800, "Is it done?", "Speaker 1"),
        (2100, 4000, "Yes, since Monday.", "Speaker 2"),
    ]
    assert len(segment.words) == 6  # the input is not changed


def test_one_word_alone_does_not_split_a_segment() -> None:
    # One word at a border is more often a small timing error than another person.
    segment = _timed("Done. I will send it", (1000, 1900), (2000, 2300), (2300, 2600),
                     (2600, 3000), (3000, 3500))
    assert _lines(assign_speakers([segment], A_THEN_B)) == [
        (1000, 3500, "Done. I will send it", "Speaker 1")
    ]


def test_the_words_never_leave_the_alignment() -> None:
    segment = _timed("one two", (0, 500), (500, 900))
    for turns in (A_THEN_B, []):
        assert [type(s) for s in assign_speakers([segment], turns)] == [RawSegment]


def test_no_word_is_lost_or_moved_by_splitting() -> None:
    text = "a b c d e f g h"
    turns = [SpeakerTurn(start_ms=i * 300, end_ms=(i + 1) * 300, label="AB"[i % 2])
             for i in range(8)]
    for shift in (0, 100, 250):
        segment = _timed(text, *((i * 200 + shift, i * 200 + shift + 200) for i in range(8)))
        parts = assign_speakers([segment], turns)
        assert " ".join(p.text for p in parts) == text
        assert parts[0].start_ms == segment.start_ms and parts[-1].end_ms == segment.end_ms
        assert all(a.end_ms <= b.start_ms for a, b in pairwise(parts))
        assert all(a.speaker != b.speaker for a, b in pairwise(parts))


def test_one_word_joins_the_words_before_it() -> None:
    # B says most of the segment, but the single word between C's words is not a line of its own.
    turns = [SpeakerTurn(start_ms=0, end_ms=5000, label="B"),
             SpeakerTurn(start_ms=5000, end_ms=5400, label="C"),
             SpeakerTurn(start_ms=5400, end_ms=5600, label="B"),
             SpeakerTurn(start_ms=5600, end_ms=6000, label="C")]
    segment = _timed("one two c1 c2 x c3 c4", (0, 2500), (2500, 5000), (5000, 5200),
                     (5200, 5400), (5400, 5600), (5600, 5800), (5800, 6000))
    assert [s.text for s in assign_speakers([segment], turns)] == ["one two", "c1 c2 x c3 c4"]


def test_a_word_in_a_gap_takes_the_nearest_turn_even_outside_the_segment() -> None:
    turns = [SpeakerTurn(start_ms=0, end_ms=900, label="A"),
             SpeakerTurn(start_ms=9000, end_ms=9900, label="B")]
    segment = _timed("a b c d", (1000, 1200), (1200, 1400), (8000, 8400), (8400, 8800))
    assert [(s.text, s.speaker) for s in assign_speakers([segment], turns)] == [
        ("a b", "Speaker 1"), ("c d", "Speaker 2"),
    ]


def test_parts_never_end_before_they_start() -> None:
    segment = _timed("a b c d", (0, 500), (500, 900), (2100, 2500), (2500, 2600))
    segment.end_ms = 2000  # word times and segment times can disagree slightly
    assert all(s.start_ms <= s.end_ms for s in assign_speakers([segment], A_THEN_B))


def test_words_look_only_at_the_turns_near_their_segment(monkeypatch: pytest.MonkeyPatch) -> None:
    # A 90-minute meeting has over 10,000 words and hundreds of turns, and the site's CPU is small.
    looked: list[int] = []
    real = align._best_label
    monkeypatch.setattr(
        align, "_best_label", lambda s, turns: (looked.append(len(turns)), real(s, turns))[1]
    )
    turns = [SpeakerTurn(start_ms=i * 1000, end_ms=i * 1000 + 900, label="AB"[i % 2])
             for i in range(500)]
    assign_speakers([_timed("a b", (250_000, 250_400), (250_400, 250_800))], turns)
    assert sorted(looked)[:2] == [3, 3]  # the turn itself and its two neighbours
