"""WBS-2.1: upload rules and media files, without database (FR-07–FR-09, FR-42, NFR-20).

The real `probe` (Furkan, WBS-4.1) is not merged yet; `FakeProbe` follows its contract
(CONTRACTS §2.2): returns MediaInfo(format, duration_s, size_bytes) or raises ValueError.
"""

import io
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from starlette.datastructures import UploadFile

from app.services.uploads import (
    UploadLimits,
    UploadRejected,
    check_extension,
    check_media,
    check_title,
    media_path,
    probe_and_check,
    remove_media_files,
    resolve_meeting_date,
    save_upload,
)

GB = 1024**3
MB = 1024**2
LIMITS = UploadLimits(max_bytes=GB, max_duration_s=90 * 60)


@dataclass
class FakeMediaInfo:
    format: str
    duration_s: float
    size_bytes: int


def fake_probe(info: FakeMediaInfo):
    return lambda _path: info


def invalid_probe(_path: Path):
    raise ValueError("not a media file")


# --- title (FR-09, AC-49) ---


def test_title_is_trimmed() -> None:
    assert check_title("  Sprint 12 planning ") == "Sprint 12 planning"


@pytest.mark.parametrize("title", [None, "", "   "])
def test_missing_title_is_rejected_naming_the_title(title: str | None) -> None:
    with pytest.raises(UploadRejected) as exc:
        check_title(title)
    assert exc.value.rule == "title"
    assert exc.value.status_code == 422
    assert "title" in exc.value.message.lower()


# --- meeting date (FR-09) ---


def test_empty_meeting_date_becomes_the_upload_date() -> None:
    uploaded_at = datetime(2026, 12, 11, 23, 30, tzinfo=UTC)
    assert resolve_meeting_date(None, uploaded_at) == date(2026, 12, 11)


def test_given_meeting_date_is_kept() -> None:
    uploaded_at = datetime(2026, 12, 11, tzinfo=UTC)
    assert resolve_meeting_date(date(2026, 12, 1), uploaded_at) == date(2026, 12, 1)


# --- format by file name, before anything is stored (FR-08, AC-06) ---


@pytest.mark.parametrize(("name", "fmt"), [("a.mp4", "mp4"), ("b.MKV", "mkv"), ("c.Wav", "wav")])
def test_supported_extensions_are_accepted(name: str, fmt: str) -> None:
    assert check_extension(name) == fmt


@pytest.mark.parametrize("name", ["notes.pdf", "talk.mov", "no_extension", "", None])
def test_other_files_are_rejected_naming_the_format_rule(name: str | None) -> None:
    with pytest.raises(UploadRejected) as exc:
        check_extension(name)
    assert exc.value.rule == "format"
    assert exc.value.status_code == 415
    assert "format" in exc.value.message


# --- checks on the probed media (FR-08, AC-05, AC-06) ---


def test_twenty_minute_300_mb_mp4_is_accepted() -> None:
    check_media(FakeMediaInfo("mp4", 20 * 60, 300 * MB), LIMITS)


def test_limits_are_inclusive() -> None:
    check_media(FakeMediaInfo("wav", 90 * 60, GB), LIMITS)


def test_95_minute_wav_is_rejected_naming_the_duration_rule() -> None:
    with pytest.raises(UploadRejected) as exc:
        check_media(FakeMediaInfo("wav", 95 * 60, 500 * MB), LIMITS)
    assert exc.value.rule == "duration"
    assert exc.value.status_code == 422
    assert "duration" in exc.value.message


def test_file_over_1_gb_is_rejected_naming_the_file_size_rule() -> None:
    with pytest.raises(UploadRejected) as exc:
        check_media(FakeMediaInfo("mkv", 30 * 60, int(1.2 * GB)), LIMITS)
    assert exc.value.rule == "file size"
    assert exc.value.status_code == 413
    assert "file size" in exc.value.message


def test_probed_format_must_be_supported() -> None:
    with pytest.raises(UploadRejected) as exc:
        check_media(FakeMediaInfo("mov", 60, MB), LIMITS)
    assert exc.value.rule == "format"


def test_probe_result_is_returned_when_valid(tmp_path: Path) -> None:
    info = FakeMediaInfo("mp4", 60, MB)
    assert probe_and_check(tmp_path / "x.mp4", LIMITS, probe=fake_probe(info)) is info


def test_unreadable_media_is_rejected_naming_the_format_rule(tmp_path: Path) -> None:
    with pytest.raises(UploadRejected) as exc:
        probe_and_check(tmp_path / "fake.mp4", LIMITS, probe=invalid_probe)
    assert exc.value.rule == "format"


# --- limits come from settings ---


def test_limits_from_settings_use_megabytes_and_minutes() -> None:
    from app.core.config import Settings

    limits = UploadLimits.from_settings(Settings(_env_file=None))
    assert limits == UploadLimits(max_bytes=1024 * MB, max_duration_s=90 * 60)


# --- storage (FR-07, streamed to MEDIA_DIR) ---


def test_media_path_is_per_meeting(tmp_path: Path) -> None:
    meeting_id = uuid.UUID("00000000-0000-0000-0000-000000000001")
    assert media_path(tmp_path, meeting_id, "mp4") == tmp_path / str(meeting_id) / "original.mp4"


async def test_upload_is_streamed_to_disk(tmp_path: Path) -> None:
    data = b"x" * (3 * 1024 + 5)
    upload = UploadFile(file=io.BytesIO(data), filename="a.mp4")
    dest = tmp_path / "m1" / "original.mp4"
    size = await save_upload(upload, dest, max_bytes=10 * 1024, chunk_size=1024)
    assert size == len(data)
    assert dest.read_bytes() == data


async def test_too_large_upload_is_stopped_and_the_partial_file_removed(tmp_path: Path) -> None:
    upload = UploadFile(file=io.BytesIO(b"x" * 5000), filename="a.mp4")
    dest = tmp_path / "m1" / "original.mp4"
    with pytest.raises(UploadRejected) as exc:
        await save_upload(upload, dest, max_bytes=4096, chunk_size=1024)
    assert exc.value.rule == "file size"
    assert exc.value.status_code == 413
    assert not dest.exists()


# --- deletion removes the files (FR-42, FR-43, NFR-20, AC-34) ---


def test_remove_media_files_deletes_files_and_the_empty_meeting_folder(tmp_path: Path) -> None:
    folder = tmp_path / "meeting"
    folder.mkdir()
    original, audio = folder / "original.mp4", folder / "audio.wav"
    original.write_bytes(b"v")
    audio.write_bytes(b"a")
    remove_media_files([original, audio])
    assert not original.exists() and not audio.exists()
    assert not folder.exists()


def test_remove_media_files_ignores_files_that_are_already_gone(tmp_path: Path) -> None:
    remove_media_files([tmp_path / "missing.mp4"])


def test_remove_media_files_keeps_a_folder_that_still_has_files(tmp_path: Path) -> None:
    folder = tmp_path / "meeting"
    folder.mkdir()
    (folder / "original.mp4").write_bytes(b"v")
    (folder / "keep.txt").write_bytes(b"k")
    remove_media_files([folder / "original.mp4"])
    assert (folder / "keep.txt").exists()


# --- review of PR #26 (Abdul) ---


def test_a_title_of_255_characters_is_accepted() -> None:
    assert check_title("x" * 255) == "x" * 255


def test_a_title_over_255_characters_is_rejected_naming_the_title_rule() -> None:
    with pytest.raises(UploadRejected) as exc:
        check_title("x" * 256)
    assert exc.value.rule == "title"
    assert exc.value.status_code == 422
    assert "255" in exc.value.message


def test_a_title_with_a_nul_character_is_rejected() -> None:
    with pytest.raises(UploadRejected) as exc:
        check_title("Sprint\x00review")
    assert exc.value.rule == "title"
    assert exc.value.status_code == 422


def _probe_raising(message: str):
    def probe(_path: Path):
        raise ValueError(message)

    return probe


def test_a_recording_without_audio_gets_its_own_message(tmp_path: Path) -> None:
    with pytest.raises(UploadRejected) as exc:
        probe_and_check(tmp_path / "x.mp4", LIMITS, probe=_probe_raising("the recording has no audio track"))
    assert exc.value.rule == "audio"
    assert exc.value.status_code == 422
    assert "no audio" in exc.value.message
    assert "MP4, MKV or WAV" not in exc.value.message


def test_an_unreadable_duration_is_a_duration_rejection(tmp_path: Path) -> None:
    with pytest.raises(UploadRejected) as exc:
        probe_and_check(
            tmp_path / "x.mp4", LIMITS, probe=_probe_raising("could not read the recording duration")
        )
    assert exc.value.rule == "duration"
    assert exc.value.status_code == 422
    assert "MP4, MKV or WAV" not in exc.value.message


def test_remove_media_files_keeps_going_when_a_file_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    locked, other = tmp_path / "locked.mp4", tmp_path / "audio.wav"
    locked.write_bytes(b"v")
    other.write_bytes(b"a")
    real_unlink = Path.unlink

    def unlink(self: Path, missing_ok: bool = False) -> None:
        if self == locked:
            raise PermissionError("locked")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)

    failed = remove_media_files([locked, other])

    assert failed == [locked]
    assert not other.exists()
    assert "locked.mp4" in caplog.text
