"""Segment ↔ speaker alignment (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-6.2. Local mode only.

``assign_speakers(segments, turns)`` gives each transcript segment the speaker of the diarization
turns it overlaps most (FR-17):

- overlap is summed per speaker, so a segment split over two turns of the same person counts both;
- a segment with word times (``TimedSegment``) is split where the speaker changes, because one
  segment can hold a question and another person's answer. Fewer than MIN_SPLIT_WORDS words in a
  row stay with the words before them: that is mostly a small timing error. On three AMI meetings
  this gave 354 instead of 549 of 8,959 words to the wrong person;
- a segment that overlaps no turn (a gap, or before/after all speech) takes the nearest turn;
- ties go to the earlier turn, so the result is deterministic;
- labels are renumbered "Speaker 1", "Speaker 2", … in the order the speakers first talk in the
  transcript. They are unique within the meeting and have no holes: a speaker whose turns got no
  segment does not take a number.

Pure function: inputs are not changed; segments come back in the caller's order, and apart from
the splitting with times and text untouched. With no turns at all, ``speaker`` stays ``None``.
"""

from itertools import groupby

from app.pipeline.types import RawSegment, SpeakerTurn, TimedSegment

MIN_SPLIT_WORDS = 2


def assign_speakers(segments: list[RawSegment], turns: list[SpeakerTurn]) -> list[RawSegment]:
    if not turns:
        return [_plain(s) for s in segments]

    ordered = sorted(turns, key=lambda t: (t.start_ms, t.end_ms))
    parts = [part for s in segments for part in _by_speaker(s, ordered)]
    segments = [segment for segment, _label in parts]
    raw_labels = [label for _segment, label in parts]

    # Renumber by who speaks first in time (list position breaks ties).
    first_heard: dict[str, tuple[int, int]] = {}
    for index, (segment, label) in enumerate(zip(segments, raw_labels, strict=True)):
        key = (segment.start_ms, index)
        if label not in first_heard or key < first_heard[label]:
            first_heard[label] = key
    names = {
        label: f"Speaker {number}"
        for number, label in enumerate(sorted(first_heard, key=first_heard.__getitem__), start=1)
    }

    return [
        s.model_copy(update={"speaker": names[label]})
        for s, label in zip(segments, raw_labels, strict=True)
    ]


def _plain(segment: RawSegment) -> RawSegment:
    """A copy without word times."""
    return RawSegment(**segment.model_dump())


def _by_speaker(
    segment: RawSegment, turns: list[SpeakerTurn]
) -> list[tuple[RawSegment, str]]:
    """The segment with its speaker, or its parts if several people talk in it."""
    whole = _best_label(segment, turns)
    if not isinstance(segment, TimedSegment) or not segment.words:
        return [(_plain(segment), whole)]

    near = _turns_near(segment, turns)
    heard = [
        _best_label(RawSegment(start_ms=w.start_ms, end_ms=w.end_ms, text=""), near)
        for w in segment.words
    ]
    runs = [(label, len(list(group))) for label, group in groupby(heard)]
    current = next((label for label, count in runs if count >= MIN_SPLIT_WORDS), whole)
    labels: list[str] = []
    for label, count in runs:
        if count >= MIN_SPLIT_WORDS:
            current = label
        labels += [current] * count

    parts: list[tuple[RawSegment, str]] = []
    first = 0
    for label, group in groupby(labels):
        last = first + len(list(group)) - 1
        from_char = segment.words[first - 1].end_char if first else 0
        start_ms = segment.words[first].start_ms if first else segment.start_ms
        end_ms = segment.words[last].end_ms if last < len(labels) - 1 else segment.end_ms
        part = RawSegment(
            start_ms=start_ms,
            end_ms=max(start_ms, end_ms),
            text=segment.text[from_char : segment.words[last].end_char].strip(),
        )
        parts.append((part, label))
        first = last + 1
    return parts if len(parts) > 1 else [(_plain(segment), labels[0] if labels else whole)]


def _turns_near(segment: TimedSegment, turns: list[SpeakerTurn]) -> list[SpeakerTurn]:
    """The turns one of the segment's words can belong to: those it overlaps and the nearest one
    on each side. Looking through all turns for every word is slow in a long meeting."""
    start = min(segment.start_ms, *(w.start_ms for w in segment.words))
    end = max(segment.end_ms, *(w.end_ms for w in segment.words))
    before = max((t for t in turns if t.end_ms <= start), key=lambda t: t.end_ms, default=None)
    after = next((t for t in turns if t.start_ms >= end), None)
    return [
        t for t in turns
        if (t.start_ms < end and t.end_ms > start) or t is before or t is after
    ]


def _best_label(segment: RawSegment, turns: list[SpeakerTurn]) -> str:
    """Label with the most overlap; else the nearest turn's label. ``turns`` sorted by start."""
    overlap: dict[str, int] = {}  # insertion order = order of first overlapping turn
    for turn in turns:
        if turn.start_ms >= segment.end_ms:
            break
        ms = min(segment.end_ms, turn.end_ms) - max(segment.start_ms, turn.start_ms)
        if ms > 0:
            overlap[turn.label] = overlap.get(turn.label, 0) + ms
    if overlap:
        return max(overlap, key=overlap.__getitem__)  # first maximum wins ties

    nearest = min(turns, key=lambda t: _distance_ms(segment, t))  # first minimum wins ties
    return nearest.label


def _distance_ms(segment: RawSegment, turn: SpeakerTurn) -> int:
    """Gap between a segment and a turn; 0 if they touch or a point segment lies inside."""
    return max(turn.start_ms - segment.end_ms, segment.start_ms - turn.end_ms, 0)
