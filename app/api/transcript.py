"""Transcript, speaker rename and media stream with HTTP 206 Range.

Owner: Yunus (WBS-11.2). Mounted under `/api` by `app/main.py`: write paths relative to it,
e.g. `@router.get("/meetings/{id}/transcript")` serves `/api/meetings/{id}/transcript`.
Contract: docs/CONTRACTS.md §2.6, §2.8.

- ``GET /meetings/{id}/transcript`` (FR-16–FR-18): the masked segments in order, each with its
  speaker's current name. Anyone who can open the meeting may read it (FR-41).
- ``PATCH /meetings/{id}/speakers/{speaker_id}`` (FR-19, AC-13): rename one speaker of this
  meeting; every segment of that speaker shows the new name, other meetings are not touched.
  Viewers get 403 (FR-05). The name is user-entered text, so it goes through ``mask_text``
  (FR-21) and must still fit the column afterwards.
- ``GET /meetings/{id}/media`` (FR-38, FR-39, NFR-18): the original recording, with HTTP 206 for
  Range requests so the player can seek without downloading the file. ``<video src>`` cannot
  send a header, so the ``access_token`` cookie is accepted (``get_current_user`` reads both).
  After the recording is deleted (FR-42) the answer is 404 and the page shows a notice (AC-34).

A meeting the user may not open answers the same 404 as a missing one (FR-44, through
``get_meeting_for_user``).
"""

import os
import stat
from pathlib import Path
from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, get_meeting_for_user
from app.db.models import MediaFile, MediaKind, User
from app.db.models.transcript import Speaker, TranscriptSegment
from app.pipeline.masking import mask_text
from app.schemas.transcript import DISPLAY_NAME_MAX, SegmentOut, SpeakerOut, SpeakerUpdate

router = APIRouter(tags=["transcript"])

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]

NO_RECORDING = "This meeting has no recording."
MEDIA_TYPES = {"mp4": "video/mp4", "mkv": "video/x-matroska", "wav": "audio/wav"}


@router.get("/meetings/{meeting_id}/transcript", response_model=list[SegmentOut])
async def get_transcript(meeting_id: UUID, user: CurrentUser, db: Db) -> list[SegmentOut]:
    await get_meeting_for_user(db, meeting_id, user)
    query = (
        select(
            TranscriptSegment,
            func.coalesce(Speaker.display_name, Speaker.generated_label).label("speaker_name"),
        )
        .outerjoin(Speaker, Speaker.id == TranscriptSegment.speaker_id)
        .where(TranscriptSegment.meeting_id == meeting_id)
        .order_by(TranscriptSegment.seq)
    )
    return [
        SegmentOut(
            id=segment.id,
            seq=segment.seq,
            start_ms=segment.start_ms,
            end_ms=segment.end_ms,
            speaker_id=segment.speaker_id,
            speaker_name=speaker_name,
            masked_text=segment.masked_text,
        )
        for segment, speaker_name in (await db.execute(query)).all()
    ]


@router.patch("/meetings/{meeting_id}/speakers/{speaker_id}", response_model=SpeakerOut)
async def rename_speaker(
    meeting_id: UUID, speaker_id: UUID, body: SpeakerUpdate, user: CurrentUser, db: Db
) -> SpeakerOut:
    await get_meeting_for_user(db, meeting_id, user, write=True)
    speaker = await db.scalar(
        select(Speaker).where(Speaker.id == speaker_id, Speaker.meeting_id == meeting_id)
    )
    if speaker is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Speaker not found")
    name = None if body.display_name is None else mask_text(body.display_name).text
    if name is not None and len(name) > DISPLAY_NAME_MAX:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"The name is longer than {DISPLAY_NAME_MAX} characters after masking.",
        )
    speaker.display_name = name
    await db.flush()
    out = SpeakerOut.model_validate(speaker)
    await db.commit()
    return out


# HEAD is registered as its own route, left out of the API schema, so the schema keeps one
# operation with one unique id (one route with both methods gives a duplicate id).
@router.head("/meetings/{meeting_id}/media", include_in_schema=False)
@router.get("/meetings/{meeting_id}/media")
async def stream_media(meeting_id: UUID, user: CurrentUser, db: Db) -> FileResponse:
    await get_meeting_for_user(db, meeting_id, user)
    original = await db.scalar(
        select(MediaFile).where(
            MediaFile.meeting_id == meeting_id, MediaFile.kind == MediaKind.ORIGINAL
        )
    )
    file_stat = await _file_stat(original.storage_path) if original is not None else None
    if original is None or file_stat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NO_RECORDING)
    # The stat is handed over so FileResponse does not look at the file a second time: a
    # recording deleted in between would otherwise give a 500 instead of this 404 (AC-34).
    return FileResponse(
        Path(original.storage_path),
        stat_result=file_stat,
        media_type=MEDIA_TYPES.get(original.format.lower(), "application/octet-stream"),
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


async def _file_stat(path: str) -> os.stat_result | None:
    """The file's stat, read off the event loop; None when it is missing or not a regular file."""
    try:
        result = await anyio.to_thread.run_sync(os.stat, path)
    except OSError:
        return None
    return result if stat.S_ISREG(result.st_mode) else None
