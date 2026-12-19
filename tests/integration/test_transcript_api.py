"""WBS-11.2: transcript, speaker rename and media stream on PostgreSQL (CONTRACTS §2.6, §2.8).

FR-19 (AC-13), FR-38 (AC-28, AC-34), FR-39, FR-44, NFR-18 (access check on playback).
"""

from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.models import MediaFile, Meeting, User
from app.db.models.transcript import Speaker, TranscriptSegment
from tests.auth_helpers import bearer, make_meeting, make_user, use_test_secret


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_secret(monkeypatch)


async def _speakers(db: AsyncSession, meeting: Meeting, *labels: str) -> list[Speaker]:
    speakers = [Speaker(meeting_id=meeting.id, generated_label=label) for label in labels]
    db.add_all(speakers)
    await db.flush()
    return speakers


async def _segments(
    db: AsyncSession, meeting: Meeting, rows: list[tuple[int, int, Speaker | None, str]]
) -> list[TranscriptSegment]:
    segments = [
        TranscriptSegment(
            meeting_id=meeting.id,
            speaker_id=speaker.id if speaker else None,
            seq=seq,
            start_ms=start,
            end_ms=end,
            masked_text=text,
        )
        for seq, (start, end, speaker, text) in enumerate(rows)
    ]
    db.add_all(segments)
    await db.flush()
    return segments


async def _recording(
    db: AsyncSession,
    meeting: Meeting,
    tmp_path: Path,
    *,
    fmt: str = "mp4",
    data: bytes | None = None,
) -> Path:
    path = tmp_path / str(meeting.id) / f"original.{fmt}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if data is not None else bytes(range(256)) * 4)
    db.add(
        MediaFile(
            meeting_id=meeting.id,
            kind="original",
            storage_path=str(path),
            format=fmt,
            size_bytes=path.stat().st_size,
            duration_s=1.0,
        )
    )
    await db.flush()
    return path


async def _get(client: AsyncClient, user: User, path: str, **kwargs: Any):  # type: ignore[no-untyped-def]
    return await client.get(path, headers={**bearer(user), **kwargs.pop("headers", {})}, **kwargs)


# --- transcript ------------------------------------------------------------------------------


async def test_the_transcript_needs_a_login(db: AsyncSession, db_client: AsyncClient) -> None:
    meeting = await make_meeting(db, await make_user(db))
    assert (await db_client.get(f"/api/meetings/{meeting.id}/transcript")).status_code == 401


async def test_the_transcript_is_in_order_with_speaker_names(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    first, second = await _speakers(db, meeting, "Speaker 1", "Speaker 2")
    first.display_name = "Elif Yılmaz"
    rows = [
        (0, 4_000, first, "Good morning."),
        (4_000, 9_000, second, "Send it to [e-mail masked]."),
        (9_000, 12_000, None, "Okay."),
    ]
    segments = await _segments(db, meeting, rows)

    response = await _get(db_client, owner, f"/api/meetings/{meeting.id}/transcript")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": str(segments[0].id),
            "seq": 0,
            "start_ms": 0,
            "end_ms": 4_000,
            "speaker_id": str(first.id),
            "speaker_name": "Elif Yılmaz",
            "masked_text": "Good morning.",
        },
        {
            "id": str(segments[1].id),
            "seq": 1,
            "start_ms": 4_000,
            "end_ms": 9_000,
            "speaker_id": str(second.id),
            "speaker_name": "Speaker 2",
            "masked_text": "Send it to [e-mail masked].",
        },
        {
            "id": str(segments[2].id),
            "seq": 2,
            "start_ms": 9_000,
            "end_ms": 12_000,
            "speaker_id": None,
            "speaker_name": None,
            "masked_text": "Okay.",
        },
    ]


async def test_a_meeting_without_a_transcript_gives_an_empty_list(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    response = await _get(db_client, owner, f"/api/meetings/{meeting.id}/transcript")
    assert (response.status_code, response.json()) == (200, [])


async def test_a_shared_viewer_and_an_admin_read_the_transcript(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    viewer, admin = await make_user(db, "Viewer"), await make_user(db, "Admin")
    meeting = await make_meeting(db, await make_user(db), shared_with=[viewer])
    await _segments(db, meeting, [(0, 1_000, None, "Hello.")])

    for user in (viewer, admin):
        response = await _get(db_client, user, f"/api/meetings/{meeting.id}/transcript")
        assert [s["masked_text"] for s in response.json()] == ["Hello."]


async def test_someone_elses_transcript_is_the_same_404_as_a_missing_meeting_fr44(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    stranger = await make_user(db)
    meeting = await make_meeting(db, await make_user(db))

    hidden = await _get(db_client, stranger, f"/api/meetings/{meeting.id}/transcript")
    missing = await _get(db_client, stranger, f"/api/meetings/{uuid4()}/transcript")

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


# --- speaker rename (FR-19, AC-13) -----------------------------------------------------------


async def _rename(client: AsyncClient, user: User, meeting: Meeting, speaker_id: object, body: Any):  # type: ignore[no-untyped-def]
    return await client.patch(
        f"/api/meetings/{meeting.id}/speakers/{speaker_id}", json=body, headers=bearer(user)
    )


async def test_renaming_a_speaker_changes_every_segment_of_that_speaker_only_ac13(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    first, second = await _speakers(db, meeting, "Speaker 1", "Speaker 2")
    await _segments(
        db,
        meeting,
        [(0, 1_000, first, "a"), (1_000, 2_000, second, "b"), (2_000, 3_000, first, "c")],
    )
    other = await make_meeting(db, owner)
    (other_first,) = await _speakers(db, other, "Speaker 1")
    await _segments(db, other, [(0, 1_000, other_first, "x")])

    response = await _rename(db_client, owner, meeting, first.id, {"display_name": "Ayşe"})

    assert response.status_code == 200
    assert response.json() == {
        "id": str(first.id),
        "generated_label": "Speaker 1",
        "display_name": "Ayşe",
    }
    names = [
        s["speaker_name"]
        for s in (await _get(db_client, owner, f"/api/meetings/{meeting.id}/transcript")).json()
    ]
    assert names == ["Ayşe", "Speaker 2", "Ayşe"]
    other_names = [
        s["speaker_name"]
        for s in (await _get(db_client, owner, f"/api/meetings/{other.id}/transcript")).json()
    ]
    assert other_names == ["Speaker 1"]


async def test_a_blank_name_restores_the_generated_label(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    (speaker,) = await _speakers(db, meeting, "Speaker 1")
    await _segments(db, meeting, [(0, 1_000, speaker, "a")])

    for body in ({"display_name": "  "}, {"display_name": None}):
        speaker.display_name = "Ayşe"
        await db.flush()

        response = await _rename(db_client, owner, meeting, speaker.id, body)

        assert response.status_code == 200, body
        assert response.json()["display_name"] is None
        await db.refresh(speaker)
        assert speaker.display_name is None
        transcript = await _get(db_client, owner, f"/api/meetings/{meeting.id}/transcript")
        assert [s["speaker_name"] for s in transcript.json()] == ["Speaker 1"]


async def test_a_new_name_is_masked_fr21(db: AsyncSession, db_client: AsyncClient) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    (speaker,) = await _speakers(db, meeting, "Speaker 1")

    response = await _rename(
        db_client, owner, meeting, speaker.id, {"display_name": "ayse@example.com"}
    )

    assert response.json()["display_name"] == "[e-mail masked]"


async def test_a_name_that_masking_makes_too_long_is_refused(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    (speaker,) = await _speakers(db, meeting, "Speaker 1")
    name = ("a@b.co " * 14).strip()  # 97 characters; masked: 14 × "[e-mail masked]" = 223

    assert len(name) <= 100
    response = await _rename(db_client, owner, meeting, speaker.id, {"display_name": name})

    assert response.status_code == 422


@pytest.mark.parametrize("body", [{}, {"display_name": "x" * 101}, {"generated_label": "X"}])
async def test_an_invalid_rename_is_422(
    db: AsyncSession, db_client: AsyncClient, body: dict
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    (speaker,) = await _speakers(db, meeting, "Speaker 1")

    assert (await _rename(db_client, owner, meeting, speaker.id, body)).status_code == 422


async def test_a_viewer_may_not_rename_fr05(db: AsyncSession, db_client: AsyncClient) -> None:
    viewer = await make_user(db, "Viewer")
    meeting = await make_meeting(db, await make_user(db), shared_with=[viewer])
    (speaker,) = await _speakers(db, meeting, "Speaker 1")

    response = await _rename(db_client, viewer, meeting, speaker.id, {"display_name": "Ayşe"})

    assert response.status_code == 403
    await db.refresh(speaker)
    assert speaker.display_name is None


async def test_a_shared_member_and_an_admin_may_rename(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member, admin = await make_user(db), await make_user(db, "Admin")
    meeting = await make_meeting(db, await make_user(db), shared_with=[member])
    (speaker,) = await _speakers(db, meeting, "Speaker 1")

    for user, name in ((member, "Ayşe"), (admin, "Elif")):
        response = await _rename(db_client, user, meeting, speaker.id, {"display_name": name})
        assert response.json()["display_name"] == name


async def test_a_speaker_of_another_meeting_is_404(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting, other = await make_meeting(db, owner), await make_meeting(db, owner)
    (foreign,) = await _speakers(db, other, "Speaker 1")

    for speaker_id in (foreign.id, uuid4()):
        response = await _rename(db_client, owner, meeting, speaker_id, {"display_name": "Ayşe"})
        assert (response.status_code, response.json()) == (404, {"detail": "Speaker not found"})
    await db.refresh(foreign)
    assert foreign.display_name is None


async def test_renaming_in_someone_elses_meeting_is_404_and_without_login_401(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    stranger = await make_user(db)
    meeting = await make_meeting(db, await make_user(db))
    (speaker,) = await _speakers(db, meeting, "Speaker 1")

    hidden = await _rename(db_client, stranger, meeting, speaker.id, {"display_name": "Ayşe"})
    anonymous = await db_client.patch(
        f"/api/meetings/{meeting.id}/speakers/{speaker.id}", json={"display_name": "Ayşe"}
    )

    assert hidden.status_code == 404
    assert hidden.json() == {"detail": "Meeting not found"}
    assert anonymous.status_code == 401


async def test_renaming_in_someone_elses_meeting_is_the_same_404_as_a_missing_meeting_fr44(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    stranger = await make_user(db)
    meeting = await make_meeting(db, await make_user(db))
    (speaker,) = await _speakers(db, meeting, "Speaker 1")
    body = {"display_name": "Ayşe"}

    hidden = await _rename(db_client, stranger, meeting, speaker.id, body)
    missing = await db_client.patch(
        f"/api/meetings/{uuid4()}/speakers/{speaker.id}", json=body, headers=bearer(stranger)
    )

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


# --- media stream (FR-38, FR-39, AC-28, AC-34, NFR-18) ----------------------------------------


@pytest.mark.parametrize(
    ("fmt", "content_type"),
    [("mp4", "video/mp4"), ("mkv", "video/x-matroska"), ("wav", "audio/wav")],
)
async def test_the_recording_streams_with_its_type_and_range_support(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path, fmt: str, content_type: str
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    path = await _recording(db, meeting, tmp_path, fmt=fmt)

    response = await _get(db_client, owner, f"/api/meetings/{meeting.id}/media")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(content_type)
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content == path.read_bytes()


async def test_a_head_request_gives_the_size_without_the_bytes(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    path = await _recording(db, meeting, tmp_path)

    response = await db_client.head(f"/api/meetings/{meeting.id}/media", headers=bearer(owner))

    assert response.status_code == 200
    assert response.headers["content-length"] == str(path.stat().st_size)
    assert response.headers["accept-ranges"] == "bytes"
    assert response.content == b""


async def test_a_range_request_gets_206_with_only_those_bytes_fr39(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    path = await _recording(db, meeting, tmp_path)
    data = path.read_bytes()

    response = await _get(
        db_client, owner, f"/api/meetings/{meeting.id}/media", headers={"Range": "bytes=100-199"}
    )
    tail = await _get(
        db_client, owner, f"/api/meetings/{meeting.id}/media", headers={"Range": "bytes=1000-"}
    )

    assert response.status_code == 206
    assert response.headers["content-range"] == f"bytes 100-199/{len(data)}"
    assert response.content == data[100:200]
    assert tail.status_code == 206
    assert tail.content == data[1000:]


async def test_a_range_outside_the_file_is_416(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    await _recording(db, meeting, tmp_path, data=b"x" * 100)

    response = await _get(
        db_client, owner, f"/api/meetings/{meeting.id}/media", headers={"Range": "bytes=500-600"}
    )

    assert response.status_code == 416


async def test_the_player_can_use_the_login_cookie(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    # <video src> cannot send an Authorization header; the access_token cookie is enough.
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    await _recording(db, meeting, tmp_path)

    db_client.cookies.set("access_token", create_access_token(owner.id))
    try:
        response = await db_client.get(
            f"/api/meetings/{meeting.id}/media", headers={"Range": "bytes=0-9"}
        )
    finally:
        db_client.cookies.clear()

    assert response.status_code == 206


async def test_a_shared_viewer_may_play_the_recording(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    viewer = await make_user(db, "Viewer")
    meeting = await make_meeting(db, await make_user(db), shared_with=[viewer])
    await _recording(db, meeting, tmp_path)

    assert (await _get(db_client, viewer, f"/api/meetings/{meeting.id}/media")).status_code == 200


async def test_after_the_recording_is_deleted_the_media_is_404_and_the_transcript_stays_ac34(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    await _segments(db, meeting, [(0, 1_000, None, "Still here.")])

    media = await _get(db_client, owner, f"/api/meetings/{meeting.id}/media")
    transcript = await _get(db_client, owner, f"/api/meetings/{meeting.id}/transcript")

    assert (media.status_code, media.json()) == (404, {"detail": "This meeting has no recording."})
    assert [s["masked_text"] for s in transcript.json()] == ["Still here."]


async def test_a_recording_missing_on_disk_is_404_too(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    path = await _recording(db, meeting, tmp_path)
    path.unlink()

    response = await _get(db_client, owner, f"/api/meetings/{meeting.id}/media")

    assert (response.status_code, response.json()) == (
        404,
        {"detail": "This meeting has no recording."},
    )


async def test_the_extracted_audio_is_never_served_as_the_recording(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"RIFF")
    db.add(
        MediaFile(
            meeting_id=meeting.id,
            kind="extracted_audio",
            storage_path=str(audio),
            format="wav",
            size_bytes=4,
        )
    )
    await db.flush()

    assert (await _get(db_client, owner, f"/api/meetings/{meeting.id}/media")).status_code == 404


async def test_someone_elses_recording_is_404_and_without_login_401(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    stranger = await make_user(db)
    meeting = await make_meeting(db, await make_user(db))
    await _recording(db, meeting, tmp_path)

    hidden = await _get(db_client, stranger, f"/api/meetings/{meeting.id}/media")
    anonymous = await db_client.get(f"/api/meetings/{meeting.id}/media")

    assert (hidden.status_code, hidden.json()) == (404, {"detail": "Meeting not found"})
    assert anonymous.status_code == 401


async def test_someone_elses_recording_is_the_same_404_as_a_missing_meeting_fr44(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    stranger = await make_user(db)
    meeting = await make_meeting(db, await make_user(db))
    await _recording(db, meeting, tmp_path)

    hidden = await _get(db_client, stranger, f"/api/meetings/{meeting.id}/media")
    missing = await _get(db_client, stranger, f"/api/meetings/{uuid4()}/media")

    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


async def test_head_checks_access_and_the_recording_like_get(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    stranger = await make_user(db)
    playable = await make_meeting(db, owner)
    await _recording(db, playable, tmp_path)
    deleted = await make_meeting(db, owner)

    anonymous = await db_client.head(f"/api/meetings/{playable.id}/media")
    hidden = await db_client.head(f"/api/meetings/{playable.id}/media", headers=bearer(stranger))
    gone = await db_client.head(f"/api/meetings/{deleted.id}/media", headers=bearer(owner))

    assert anonymous.status_code == 401
    assert hidden.status_code == 404
    assert gone.status_code == 404


async def test_a_recording_path_that_is_a_folder_is_404(
    db: AsyncSession, db_client: AsyncClient, tmp_path: Path
) -> None:
    owner = await make_user(db)
    meeting = await make_meeting(db, owner)
    path = await _recording(db, meeting, tmp_path)
    path.unlink()
    path.mkdir()

    response = await _get(db_client, owner, f"/api/meetings/{meeting.id}/media")

    assert (response.status_code, response.json()) == (
        404,
        {"detail": "This meeting has no recording."},
    )
