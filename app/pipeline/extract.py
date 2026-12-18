"""LLM action-item and decision extraction (docs/CONTRACTS.md §2.2, WBS-8.2).

``extract(segments)`` takes already-masked ``RawSegment`` items, re-masks each line (NFR-04,
defence in depth), formats and chunks long transcripts at segment boundaries, invokes
``structured_completion`` with the WBS-8.1 prompts, merges/deduplicates items across chunks,
ensures ``priority`` defaults to ``"Medium"``, and passes every returned text field through
``mask_text`` before returning (FR-21).
"""

import logging
import re

from app.pipeline.masking import mask_text
from app.pipeline.prompts import build_extraction_messages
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


def extract(segments: list[RawSegment]) -> ExtractionResult:
    """Extract schema-validated action items and decisions from masked transcript segments."""
    lines = _format_segments(segments)
    if not lines:
        return ExtractionResult(action_items=[], decisions=[])

    chunks = _chunk_lines(lines, max_chars=MAX_CHUNK_CHARS, overlap=CHUNK_OVERLAP_SEGMENTS)
    chunk_results = [
        structured_completion(build_extraction_messages(chunk), ExtractionResult)
        for chunk in chunks
    ]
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


def _normalize_key(text: str) -> str:
    collapsed = _WHITESPACE_RE.sub(" ", text.strip().lower())
    return collapsed.rstrip(".!?,;:").strip()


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
    indices_by_title: dict[str, list[int]] = {}

    merged_decisions: list[DecisionDraft] = []
    decision_index_by_statement: dict[str, int] = {}

    for result in results:
        for item in result.action_items:
            t_key = _normalize_key(item.title)
            a_key = _normalize_key(item.assignee_name) if item.assignee_name else None

            matched_idx: int | None = None
            for idx in indices_by_title.get(t_key, ()):
                existing_assignee = merged_items[idx].assignee_name
                existing_a_key = _normalize_key(existing_assignee) if existing_assignee else None
                if a_key is None or existing_a_key is None or a_key == existing_a_key:
                    matched_idx = idx
                    break

            if matched_idx is not None:
                merged_items[matched_idx] = _merge_action_items(merged_items[matched_idx], item)
            else:
                indices_by_title.setdefault(t_key, []).append(len(merged_items))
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
