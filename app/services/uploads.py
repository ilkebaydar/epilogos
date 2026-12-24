"""Upload rules and media files for the upload and delete endpoints (Enes, WBS-2.1).

No database here: `app/api/meetings.py` calls these helpers and creates the meeting, media_file
and job rows. Every rejection names the violated rule (FR-08, FR-09, AC-06, AC-49):
`format`, `file size`, `duration`, `audio` or `title`.

`probe` is Furkan's `app/pipeline/preprocess.probe` (CONTRACTS §2.2). It is passed in, so this
module only depends on its contract: it returns a MediaInfo (format, duration_s, size_bytes) or
raises ValueError for a file that is not a valid MP4/MKV/WAV.
"""

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID

from starlette.datastructures import UploadFile

from app.core.config import Settings

SUPPORTED_FORMATS = ("mp4", "mkv", "wav")
MAX_TITLE_LENGTH = 255  # meetings.title is String(255)
CHUNK_SIZE = 1024 * 1024  # 1 MiB per read while streaming to disk
FORM_OVERHEAD_BYTES = 1024 * 1024  # room for the form around the file: title, date, boundaries

Rule = Literal["format", "file size", "duration", "audio", "title"]

logger = logging.getLogger(__name__)


class MediaInfoLike(Protocol):
    """Shape of `app.pipeline.types.MediaInfo` (CONTRACTS §2.1)."""

    format: str
    duration_s: float
    size_bytes: int


Probe = Callable[[Path], MediaInfoLike]


class UploadRejected(Exception):
    """An upload broke a rule. The endpoint returns `status_code` with `message` as detail."""

    def __init__(self, rule: Rule, message: str, status_code: int) -> None:
        super().__init__(message)
        self.rule = rule
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class UploadLimits:
    max_bytes: int
    max_duration_s: float

    @classmethod
    def from_settings(cls, settings: Settings) -> "UploadLimits":
        return cls(
            max_bytes=settings.max_upload_mb * 1024 * 1024,
            max_duration_s=settings.max_duration_min * 60,
        )

    @property
    def size_text(self) -> str:
        mb = self.max_bytes // (1024 * 1024)
        return f"{mb // 1024} GB" if mb % 1024 == 0 else f"{mb} MB"


def _format_rejected() -> UploadRejected:
    return UploadRejected(
        "format", "Rejected by the format rule: only MP4, MKV or WAV recordings are accepted.", 415
    )


def size_rejected(max_bytes: int) -> UploadRejected:
    limit = UploadLimits(max_bytes=max_bytes, max_duration_s=0).size_text
    return UploadRejected(
        "file size", f"Rejected by the file size rule: at most {limit} is accepted.", 413
    )


def upload_body_limit(limits: UploadLimits) -> int:
    """The largest request body of an upload. `save_upload` applies the exact limit of the file."""
    return limits.max_bytes + FORM_OVERHEAD_BYTES


def check_title(title: str | None) -> str:
    """FR-09: the title is required; surrounding spaces are removed. It must fit the column
    (255 characters) and hold no NUL character, which PostgreSQL cannot store."""
    cleaned = (title or "").strip()
    if not cleaned:
        raise UploadRejected("title", "A title is required: enter a title for the meeting.", 422)
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise UploadRejected(
            "title", f"The title is too long: use at most {MAX_TITLE_LENGTH} characters.", 422
        )
    if "\x00" in cleaned:
        raise UploadRejected("title", "The title contains a character that cannot be stored.", 422)
    return cleaned


def resolve_meeting_date(meeting_date: date | None, uploaded_at: datetime) -> date:
    """FR-09: an empty meeting date is stored as the upload date."""
    return meeting_date or uploaded_at.date()


def check_extension(filename: str | None) -> str:
    """FR-08: reject other formats by name before anything is stored. Returns the format."""
    suffix = Path(filename or "").suffix.lower().lstrip(".")
    if suffix not in SUPPORTED_FORMATS:
        raise _format_rejected()
    return suffix


def check_media(info: MediaInfoLike, limits: UploadLimits) -> None:
    """FR-08: format, file size and duration of the probed recording (limits are inclusive)."""
    if info.format.lower() not in SUPPORTED_FORMATS:
        raise _format_rejected()
    if info.size_bytes > limits.max_bytes:
        raise size_rejected(limits.max_bytes)
    if info.duration_s > limits.max_duration_s:
        minutes = int(limits.max_duration_s // 60)
        raise UploadRejected(
            "duration",
            f"Rejected by the duration rule: recordings of at most {minutes} minutes are accepted.",
            422,
        )


def probe_and_check(path: Path, limits: UploadLimits, *, probe: Probe) -> MediaInfoLike:
    """Run `probe` on the stored file and apply `check_media`. A file probe cannot read is a
    format violation, except the two cases probe names itself: no audio track, and a duration
    it cannot read. Matched on probe's message (CONTRACTS §2.2 has no error types yet)."""
    try:
        info = probe(path)
    except ValueError as error:
        reason = str(error).lower()
        if "no audio" in reason:
            raise UploadRejected(
                "audio", "Rejected: the recording has no audio track, so there is nothing to transcribe.", 422
            ) from error
        if "duration" in reason:
            raise UploadRejected(
                "duration", "Rejected by the duration rule: the recording's duration could not be read.", 422
            ) from error
        raise _format_rejected() from error
    check_media(info, limits)
    return info


def media_path(media_dir: Path, meeting_id: UUID, fmt: str) -> Path:
    """Where the original recording of a meeting is stored: `<MEDIA_DIR>/<meeting id>/original.<fmt>`."""
    return media_dir / str(meeting_id) / f"original.{fmt}"


async def save_upload(
    upload: UploadFile, dest: Path, *, max_bytes: int, chunk_size: int = CHUNK_SIZE
) -> int:
    """Stream the upload to `dest` without holding it in memory. Stops as soon as the file is
    larger than `max_bytes`, removes the partial file and rejects it. Returns the size in bytes."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await upload.read(chunk_size):
                size += len(chunk)
                if size > max_bytes:
                    raise size_rejected(max_bytes)
                out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return size


def remove_media_files(paths: Iterable[Path]) -> list[Path]:
    """FR-42, FR-43, NFR-20: delete the stored files for real. Missing files are ignored, and a
    meeting folder that is left empty is removed too. A file that cannot be removed is logged
    and skipped, so the others still go; the ones left are returned."""
    folders = set()
    failed: list[Path] = []
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            logger.error("Could not remove media file %s: %s", path, error)
            failed.append(path)
        folders.add(path.parent)
    for folder in folders:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    return failed
