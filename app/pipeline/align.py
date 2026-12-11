"""Segment ↔ speaker alignment (docs/CONTRACTS.md §2.2). Owner: Furkan, WBS-6.2. Local mode only.

``assign_speakers(segments, turns)`` gives each transcript segment the speaker of the diarization
turns it overlaps most (FR-17):

- overlap is summed per speaker, so a segment split over two turns of the same person counts both;
- a segment that overlaps no turn (a gap, or before/after all speech) takes the nearest turn;
- ties go to the earlier turn, so the result is deterministic;
- labels are renumbered "Speaker 1", "Speaker 2", … in the order the speakers first talk in the
  transcript. They are unique within the meeting and have no holes: a speaker whose turns got no
  segment does not take a number.

Pure function: inputs are not changed; segments come back in the caller's order with times and
text untouched. With no turns at all, ``speaker`` stays ``None``.
"""

from app.pipeline.types import RawSegment, SpeakerTurn


def assign_speakers(segments: list[RawSegment], turns: list[SpeakerTurn]) -> list[RawSegment]:
    if not turns:
        return [s.model_copy() for s in segments]

    ordered = sorted(turns, key=lambda t: (t.start_ms, t.end_ms))
    raw_labels = [_best_label(s, ordered) for s in segments]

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
