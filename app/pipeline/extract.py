"""LLM action-item and decision extraction (docs/CONTRACTS.md §2.2, WBS-8.2).

``extract(segments)`` takes already-masked ``RawSegment`` items, re-masks each line (NFR-04,
defence in depth), formats and chunks long transcripts at segment boundaries, invokes
``structured_completion`` with the WBS-8.1 prompts, merges/deduplicates items across chunks,
ensures ``priority`` defaults to ``"Medium"``, and passes every returned text field through
``mask_text`` before returning (FR-21).
"""

import json
import logging
import re

from app.pipeline.masking import mask_text
from app.pipeline.prompts import build_extraction_messages
from app.pipeline.prompts import extraction as prompt_module
from app.pipeline.types import RawSegment
from app.schemas.extraction import (
    ActionItemDraft,
    DecisionDraft,
    ExtractionResult,
    Priority,
)
from app.services.llm_client import structured_completion

logger = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 8000
CHUNK_OVERLAP_SEGMENTS = 2

_WHITESPACE_RE = re.compile(r"\s+")
_WORD_RE = re.compile(r"[a-z0-9]+")


def extract(segments: list[RawSegment]) -> ExtractionResult:
    """Extract schema-validated action items and decisions from masked transcript segments."""
    lines = _format_segments(segments)
    if not lines:
        return ExtractionResult(action_items=[], decisions=[])

    chunks = _chunk_lines(lines, max_chars=MAX_CHUNK_CHARS, overlap=CHUNK_OVERLAP_SEGMENTS)
    chunk_results = []
    dropped = 0
    for chunk in chunks:
        answer = structured_completion(build_extraction_messages(chunk), ExtractionResult)
        kept = _drop_copied_examples(answer, chunk)
        dropped += _count(answer) - _count(kept)
        chunk_results.append(kept)
    if dropped:
        # The count only: the items themselves could quote the transcript.
        logger.info("Dropped %d item(s) copied from the prompt examples", dropped)
    merged = _merge_results(chunk_results)
    final_result = _mask_extraction_result(merged)
    logger.debug(
        "Extraction finished: chunks=%d action_items=%d decisions=%d",
        len(chunks),
        len(final_result.action_items),
        len(final_result.decisions),
    )
    return final_result


def _format_segments(segments: list[RawSegment]) -> list[str]:
    ordered = sorted(segments, key=lambda seg: (seg.start_ms, seg.end_ms))
    lines: list[str] = []
    for seg in ordered:
        # Input is already masked (contract); masking again is idempotent and keeps any
        # secret that slipped past the masking stage out of the LLM request (NFR-04).
        text = mask_text(seg.text).text.strip()
        if not text:
            continue
        speaker = seg.speaker.strip() if seg.speaker else ""
        lines.append(f"{speaker}: {text}" if speaker else text)
    return lines


def _chunk_lines(lines: list[str], *, max_chars: int, overlap: int) -> list[str]:
    if not lines:
        return []

    chunks: list[str] = []
    start = 0
    total_lines = len(lines)
    safe_max = max(1, max_chars)
    safe_overlap = max(0, overlap)

    while start < total_lines:
        end = start
        char_count = 0
        while end < total_lines:
            addition = len(lines[end]) + (1 if end > start else 0)
            if end > start and char_count + addition > safe_max:
                break
            char_count += addition
            end += 1

        chunks.append("\n".join(lines[start:end]))
        if end >= total_lines:
            break
        start = max(start + 1, end - safe_overlap)

    return chunks


def _count(result: ExtractionResult) -> int:
    return len(result.action_items) + len(result.decisions)


def _example_keys() -> tuple[set[str], set[str]]:
    """Normalised action titles and decision statements of the few-shot examples' outputs.

    Read at call time, so a swapped prompt module (scripts/eval_extraction.py) is honoured.
    """
    titles: set[str] = set()
    statements: set[str] = set()
    for example in prompt_module.FEW_SHOT_EXAMPLES:
        output = json.loads(example.output_json)
        titles.update(_normalize_key(item["title"]) for item in output.get("action_items", []))
        statements.update(
            _normalize_key(decision["statement"]) for decision in output.get("decisions", [])
        )
    return titles, statements


def _said_in(text: str, chunk_words: set[str]) -> bool:
    """Every content word of ``text`` (three letters or more) occurs in the chunk."""
    words = {word for word in _WORD_RE.findall(text.lower()) if len(word) >= 3}
    return words <= chunk_words


def _drop_copied_examples(result: ExtractionResult, chunk: str) -> ExtractionResult:
    """Drop items equal to a few-shot example's item that the chunk itself does not mention.

    A small model (qwen2.5:7b) sometimes returns an example's item for a meeting that never said
    it, despite the prompt rule against it. An example item the meeting really says is kept.
    """
    titles, statements = _example_keys()
    chunk_words = set(_WORD_RE.findall(chunk.lower()))
    return ExtractionResult(
        action_items=[
            item
            for item in result.action_items
            if _normalize_key(item.title) not in titles or _said_in(item.title, chunk_words)
        ],
        decisions=[
            decision
            for decision in result.decisions
            if _normalize_key(decision.statement) not in statements
            or _said_in(decision.statement, chunk_words)
        ],
    )


def _normalize_key(text: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", text.strip().lower())
    return collapsed.rstrip(".!?,;:").strip()


# Words that only glue a title together: "Work with Max on transition" and "Work with Max to make
# transition" share every word but these. "a" is not one: it can name something ("team A").
_TITLE_FILLER_WORDS = frozenset(
    {"an", "the", "to", "on", "in", "of", "for", "with", "at", "by", "and", "into", "about"}
)
# Share of content words two titles must have in common (Jaccard) to count as the same task.
# 0.75 merges a reworded title but keeps "Fix bug" / "Fix login bug" (0.67) apart.
TITLE_SIMILARITY_THRESHOLD = 0.75


def _title_words(title: str) -> frozenset[str]:
    return frozenset(w for w in _WORD_RE.findall(title.lower()) if w not in _TITLE_FILLER_WORDS)


def _same_task_title(a: frozenset[str], b: frozenset[str], key_a: str, key_b: str) -> bool:
    """Same task: one title's content words contain all of the other's, and they share 75%.

    Containment keeps a swapped word apart ("finance team" / "marketing team"), which the share
    alone would merge. A title without Latin words has nothing to compare: only the same
    normalised title (``key_a`` / ``key_b``) is the same task.
    """
    if not a or not b:
        return key_a == key_b
    contained = a <= b or b <= a
    return contained and len(a & b) / len(a | b) >= TITLE_SIMILARITY_THRESHOLD


def _assignees_compatible(a: str | None, b: str | None) -> bool:
    return a is None or b is None or _normalize_key(a) == _normalize_key(b)


def _merge_priority(existing: Priority, incoming: Priority) -> Priority:
    if existing == incoming:
        return existing
    if existing == "Medium":
        return incoming
    if incoming == "Medium":
        return existing
    return "High"


def _merge_action_items(existing: ActionItemDraft, incoming: ActionItemDraft) -> ActionItemDraft:
    description = (
        incoming.description
        if len(incoming.description) > len(existing.description)
        else existing.description
    )
    return ActionItemDraft(
        title=existing.title,
        description=description,
        priority=_merge_priority(existing.priority, incoming.priority),
        assignee_name=existing.assignee_name or incoming.assignee_name,
    )


def _merge_decisions(existing: DecisionDraft, incoming: DecisionDraft) -> DecisionDraft:
    rationale = existing.rationale
    if incoming.rationale is not None and (
        rationale is None or len(incoming.rationale) > len(rationale)
    ):
        rationale = incoming.rationale
    return DecisionDraft(statement=existing.statement, rationale=rationale)


def _merge_results(results: list[ExtractionResult]) -> ExtractionResult:
    merged_items: list[ActionItemDraft] = []
    # Content words and normalised key of each merged item's first title; the kept title never
    # changes on a merge.
    title_words: list[frozenset[str]] = []
    title_keys: list[str] = []

    merged_decisions: list[DecisionDraft] = []
    decision_index_by_statement: dict[str, int] = {}

    for result in results:
        for item in result.action_items:
            words = _title_words(item.title)
            key = _normalize_key(item.title)
            matched_idx = next(
                (
                    idx
                    for idx, existing in enumerate(merged_items)
                    if _same_task_title(words, title_words[idx], key, title_keys[idx])
                    and _assignees_compatible(item.assignee_name, existing.assignee_name)
                ),
                None,
            )

            if matched_idx is not None:
                merged_items[matched_idx] = _merge_action_items(merged_items[matched_idx], item)
            else:
                title_words.append(words)
                title_keys.append(key)
                merged_items.append(item)

        for decision in result.decisions:
            s_key = _normalize_key(decision.statement)
            if s_key in decision_index_by_statement:
                idx = decision_index_by_statement[s_key]
                merged_decisions[idx] = _merge_decisions(merged_decisions[idx], decision)
            else:
                decision_index_by_statement[s_key] = len(merged_decisions)
                merged_decisions.append(decision)

    return ExtractionResult(action_items=merged_items, decisions=merged_decisions)


def _mask_optional(value: str | None) -> str | None:
    if value is None:
        return None
    return mask_text(value).text


def _mask_extraction_result(result: ExtractionResult) -> ExtractionResult:
    masked_items = [
        ActionItemDraft(
            title=mask_text(item.title).text,
            description=mask_text(item.description).text,
            priority=item.priority or "Medium",
            assignee_name=_mask_optional(item.assignee_name),
        )
        for item in result.action_items
    ]
    masked_decisions = [
        DecisionDraft(
            statement=mask_text(decision.statement).text,
            rationale=_mask_optional(decision.rationale),
        )
        for decision in result.decisions
    ]
    return ExtractionResult(action_items=masked_items, decisions=masked_decisions)
