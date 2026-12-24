"""The real stages of the processing chain (Yunus, WBS-3.4; CONTRACTS §2.7).

``PIPELINE_RUNNERS`` plugs the pipeline modules into Enes's chain (``tasks.run_job``) in place of
``STUB_RUNNERS``. Each runner takes a ``StageContext`` and returns a ``StageResult``: the
checkpoint (stored, never unmasked text, FR-45) and what it hands to the next stage in memory.

| stage         | calls                                   | checkpoint (stored)          | database rows written           |
|---------------|-----------------------------------------|------------------------------|---------------------------------|
| preprocessing | ``preprocess.extract_audio``            | audio and chunk paths        | ``media_files`` extracted_audio |
| transcribing  | ``transcribe.transcribe``               | nothing (raw text)           | —                               |
| diarizing     | ``diarize.diarize`` + ``assign_speakers`` | speaker turns (times, labels) | —                             |
| masking       | ``masking.mask_texts`` (all segments)   | masked segments, mask counts | ``speakers``, ``transcript_segments`` |
| extracting    | ``extract.extract`` (masked input)      | the extraction result        | ``action_items``, ``decisions`` |

Resume (AC-53, AC-54): a stage reads what an earlier stage of the same run handed on, or else
that stage's checkpoint. Only preprocessing, masking and extracting are resume points
(``stages.RESUME_POINTS``), so transcribing always runs in the same run as diarizing and masking:
raw text never has to be read back from the database.

The pipeline functions block (FFmpeg, HTTP, model inference), so they run in a worker thread.
Which backend they use (cloud, local, stub) comes from ``INFERENCE_MODE`` in the settings; the
meeting's ``inference_mode`` decides only whether diarizing runs (``stages.stages_for_mode``).
Rows a stage writes are committed together with its checkpoint; a failed attempt rolls them back.
A stage that runs again replaces what it wrote before.
"""

import asyncio
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import ActionItem, Decision, ItemState, MediaFile, MediaKind, Meeting
from app.db.models.transcript import Speaker, TranscriptSegment
from app.pipeline.align import assign_speakers
from app.pipeline.diarize import diarize
from app.pipeline.extract import extract
from app.pipeline.masking import mask_text, mask_texts
from app.pipeline.preprocess import AUDIO_FILENAME, extract_audio
from app.pipeline.transcribe import merge_short_segments, transcribe
from app.pipeline.types import AudioChunk, RawSegment, SpeakerTurn
from app.schemas.extraction import ExtractionResult
from app.workers.tasks import Runner, StageContext, StageResult

AUDIO_DIR = "audio"  # beside the recording: <MEDIA_DIR>/<meeting id>/audio/
ASSIGNEE_MAX = 255  # action_items.assignee_name is VARCHAR(255)


# --- checkpoint helpers (pure) ---------------------------------------------------------------


def audio_checkpoint(audio: Path, chunks: list[AudioChunk]) -> dict[str, Any]:
    """Preprocessing checkpoint: file paths and offsets only."""
    return {
        "audio": str(audio),
        "chunks": [{"path": str(c.path), "offset_ms": c.offset_ms} for c in chunks],
    }


def _audio_state(saved: Any) -> dict[str, Any]:
    if not isinstance(saved, dict) or "audio" not in saved or "chunks" not in saved:
        raise RuntimeError("the preprocessing checkpoint has no audio paths")
    return saved


def chunks_from_checkpoint(saved: Any) -> list[AudioChunk]:
    try:
        chunks = [AudioChunk.model_validate(c) for c in _audio_state(saved)["chunks"]]
    except (TypeError, ValidationError) as exc:
        raise RuntimeError("the preprocessing checkpoint has unreadable chunks") from exc
    if not chunks:
        raise RuntimeError("the preprocessing checkpoint has no audio chunks")
    return chunks


def audio_from_checkpoint(saved: Any) -> Path:
    audio = _audio_state(saved)["audio"]
    if not isinstance(audio, str) or not audio.strip():
        raise RuntimeError("the preprocessing checkpoint has no audio path")
    return Path(audio)


def turns_checkpoint(turns: list[SpeakerTurn]) -> dict[str, Any]:
    """Diarizing checkpoint: speaker turns, times and labels only (no text)."""
    return {"turns": [t.model_dump() for t in turns]}


def mask_segments(segments: list[RawSegment]) -> tuple[list[RawSegment], dict[str, int]]:
    """FR-19–FR-21: all segments' texts through ``mask_texts``, together, because a secret and the
    words that announce it can be in two segments ("The password is" / "hunter2"). Returns the
    masked segments, with unchanged times and speakers, and the number of masked values per kind."""
    texts, counts = mask_texts([segment.text for segment in segments])
    masked = [
        segment.model_copy(update={"text": text})
        for segment, text in zip(segments, texts, strict=True)
    ]
    return masked, counts


def masking_checkpoint(masked: list[RawSegment], counts: Mapping[str, int]) -> dict[str, Any]:
    """Masking checkpoint: the masked segments (the resume point for extracting, AC-53)."""
    return {"segments": [s.model_dump() for s in masked], "mask_counts": dict(counts)}


def segments_from_checkpoint(saved: Any) -> list[RawSegment]:
    try:
        return [RawSegment.model_validate(s) for s in saved["segments"]]
    except (TypeError, KeyError, ValidationError) as exc:
        raise RuntimeError("the masking checkpoint has no readable masked segments") from exc


def extraction_checkpoint(result: ExtractionResult) -> dict[str, Any]:
    return result.model_dump()


def speaker_labels(segments: list[RawSegment]) -> list[str]:
    """The speaker labels in order of first appearance, each once."""
    return list(dict.fromkeys(s.speaker for s in segments if s.speaker))


def segment_times(segment: RawSegment) -> tuple[int, int]:
    """``transcript_segments`` requires start_ms < end_ms; a zero-length (or reversed) segment
    from the STT gets 1 ms instead of failing the job."""
    return segment.start_ms, max(segment.end_ms, segment.start_ms + 1)


def assignee_for_column(name: str | None) -> str | None:
    if name is None or not name.strip():
        return None
    return name.strip()[:ASSIGNEE_MAX]


def _masked(text: str) -> str:
    return mask_text(text).text


def _masked_optional(text: str | None) -> str | None:
    return None if text is None else _masked(text)


def masked_extraction(result: ExtractionResult) -> ExtractionResult:
    """Every text field through ``mask_text`` (FR-21). ``extract()`` already does this
    (CONTRACTS §2.2); doing it again costs nothing and keeps the rows and the checkpoint masked
    even if that changes."""
    return ExtractionResult(
        action_items=[
            item.model_copy(
                update={
                    "title": _masked(item.title),
                    "description": _masked(item.description),
                    "assignee_name": _masked_optional(item.assignee_name),
                }
            )
            for item in result.action_items
        ],
        decisions=[
            d.model_copy(
                update={
                    "statement": _masked(d.statement),
                    "rationale": _masked_optional(d.rationale),
                }
            )
            for d in result.decisions
        ],
    )


def _require_files(paths: list[Path]) -> None:
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)


async def _meeting(ctx: StageContext) -> Meeting:
    """The meeting, reloaded. After a failed attempt the chain rolls the session back, which
    expires every row it loaded; reading an expired attribute would need lazy IO, which an async
    session refuses (MissingGreenlet), so the retry would fail too."""
    await ctx.db.refresh(ctx.meeting)
    return ctx.meeting


async def _end_read_transaction(ctx: StageContext) -> None:
    """Close the transaction the stage opened by reading, before a call that can take minutes
    (FFmpeg, diarization), so the connection does not sit "idle in transaction". Safe: nothing
    was written yet in this stage, and the chain committed just before calling it."""
    await ctx.db.commit()


def _from_this_run_or_checkpoint(ctx: StageContext, stage: str) -> Any:
    if stage in ctx.carried:
        return ctx.carried[stage]
    return ctx.checkpoints.get(stage)


# --- runners ---------------------------------------------------------------------------------


async def run_preprocessing(ctx: StageContext) -> StageResult:
    """FR-15: the recording's audio as 16 kHz mono WAV (chunked for the cloud STT)."""
    meeting = await _meeting(ctx)
    original = (
        await ctx.db.execute(
            select(MediaFile).where(
                MediaFile.meeting_id == meeting.id, MediaFile.kind == MediaKind.ORIGINAL
            )
        )
    ).scalar_one_or_none()
    if original is None:  # deleted (FR-42): only a job with a masked transcript can go on
        raise FileNotFoundError("the meeting has no recording")
    meeting_id, cloud = meeting.id, meeting.inference_mode == "cloud"
    recording, duration_s = Path(original.storage_path), original.duration_s
    await _end_read_transaction(ctx)

    work_dir = recording.parent / AUDIO_DIR
    chunks = await asyncio.to_thread(extract_audio, recording, work_dir, chunk_for_cloud=cloud)
    if not chunks:
        raise RuntimeError("no audio chunks were extracted")
    audio = work_dir / AUDIO_FILENAME

    values = {
        "meeting_id": meeting_id,
        "kind": MediaKind.EXTRACTED_AUDIO.value,
        "storage_path": str(audio),
        "format": "wav",
        "size_bytes": audio.stat().st_size,
        "duration_s": duration_s,
    }
    upsert = insert(MediaFile).values(**values)
    upsert = upsert.on_conflict_do_update(
        index_elements=[MediaFile.meeting_id, MediaFile.kind],
        set_={
            k: upsert.excluded[k] for k in ("storage_path", "format", "size_bytes", "duration_s")
        },
    )
    await ctx.db.execute(upsert)

    saved = audio_checkpoint(audio, chunks)
    return StageResult(checkpoint=saved, carry=saved)


async def run_transcribing(ctx: StageContext) -> StageResult:
    """FR-16: timestamped segments. Raw text: handed on in memory only, never stored (FR-45)."""
    chunks = chunks_from_checkpoint(_from_this_run_or_checkpoint(ctx, "preprocessing"))
    _require_files([c.path for c in chunks])
    segments = await asyncio.to_thread(transcribe, chunks)
    return StageResult(checkpoint=None, carry=segments)


def _raw_segments(ctx: StageContext) -> list[RawSegment]:
    if "transcribing" not in ctx.carried:  # cannot happen: transcribing is not a resume point
        raise RuntimeError("the transcript of this run is missing")
    return ctx.carried["transcribing"]


async def run_diarizing(ctx: StageContext) -> StageResult:
    """FR-17, AC-12: speaker labels on the segments of this run.

    Runs in local and stub mode, and in cloud mode when the speakers come from the remote service
    (``DIARIZATION_URL``, ``stages.stages_for_mode``). In cloud mode the provider's short segments
    are merged here, after the speakers are known, so two people's words are never joined
    (``transcribe.merge_short_segments``). Local and stub segments are not merged.
    """
    audio = audio_from_checkpoint(_from_this_run_or_checkpoint(ctx, "preprocessing"))
    _require_files([audio])
    segments = _raw_segments(ctx)
    meeting = await _meeting(ctx)
    hint, cloud = meeting.speaker_count_hint, meeting.inference_mode == "cloud"
    await _end_read_transaction(ctx)
    turns = await asyncio.to_thread(diarize, audio, hint)
    labelled = assign_speakers(segments, turns)
    if cloud:
        labelled = merge_short_segments(labelled)
    return StageResult(checkpoint=turns_checkpoint(turns), carry=labelled)


async def run_masking(ctx: StageContext) -> StageResult:
    """FR-19–FR-21: mask every segment, then store the transcript (masked only, FR-20)."""
    meeting = await _meeting(ctx)
    if meeting.inference_mode == "cloud":
        # Speakers only if the remote service gave them in this run; else none (FR-18).
        segments = ctx.carried["diarizing"] if "diarizing" in ctx.carried else _raw_segments(ctx)
    elif "diarizing" in ctx.carried:
        segments = ctx.carried["diarizing"]
    else:  # cannot happen: diarizing runs right before masking in local and stub mode
        raise RuntimeError("the diarized transcript of this run is missing")
    masked, counts = mask_segments(segments)

    meeting_id = meeting.id
    await ctx.db.execute(
        delete(TranscriptSegment).where(TranscriptSegment.meeting_id == meeting_id)
    )
    await ctx.db.execute(delete(Speaker).where(Speaker.meeting_id == meeting_id))
    speakers = {
        label: Speaker(meeting_id=meeting_id, generated_label=label)
        for label in speaker_labels(masked)
    }
    ctx.db.add_all(speakers.values())
    await ctx.db.flush()
    for seq, segment in enumerate(masked):
        start_ms, end_ms = segment_times(segment)
        speaker = speakers.get(segment.speaker) if segment.speaker else None
        ctx.db.add(
            TranscriptSegment(
                meeting_id=meeting_id,
                speaker_id=speaker.id if speaker else None,
                seq=seq,
                start_ms=start_ms,
                end_ms=end_ms,
                masked_text=segment.text,
            )
        )
    await ctx.db.flush()
    return StageResult(checkpoint=masking_checkpoint(masked, counts), carry=masked)


async def run_extracting(ctx: StageContext) -> StageResult:
    """FR-22–FR-24: action items and decisions from the masked transcript (never raw text)."""
    carried = ctx.carried.get("masking")
    segments = (
        carried if carried is not None else segments_from_checkpoint(ctx.checkpoints.get("masking"))
    )
    result = masked_extraction(await asyncio.to_thread(extract, segments))

    meeting_id = (await _meeting(ctx)).id
    # A new run replaces the drafts of an earlier one; reviewed items are never touched.
    await ctx.db.execute(
        delete(ActionItem).where(
            ActionItem.meeting_id == meeting_id, ActionItem.state == ItemState.PENDING
        )
    )
    await ctx.db.execute(delete(Decision).where(Decision.meeting_id == meeting_id))
    ctx.db.add_all(
        ActionItem(
            meeting_id=meeting_id,
            title=item.title,
            description=item.description,
            priority=item.priority,
            assignee_name=assignee_for_column(item.assignee_name),
        )
        for item in result.action_items
    )
    ctx.db.add_all(
        Decision(meeting_id=meeting_id, statement=d.statement, rationale=d.rationale)
        for d in result.decisions
    )
    await ctx.db.flush()
    return StageResult(checkpoint=extraction_checkpoint(result), carry=result)


PIPELINE_RUNNERS: Mapping[str, Runner] = {
    "preprocessing": run_preprocessing,
    "transcribing": run_transcribing,
    "diarizing": run_diarizing,
    "masking": run_masking,
    "extracting": run_extracting,
}
