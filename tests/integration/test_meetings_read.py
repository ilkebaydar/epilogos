"""WBS-3.3: `GET /api/meetings`, `GET /api/meetings/{id}` and `GET /api/meetings/{id}/job` on
PostgreSQL (CONTRACTS §2.6–§2.8).

FR-11, FR-37, FR-44, NFR-18. AC-07 (job status), AC-08 (queue positions 1 and 2), AC-27 (list
shows upload date and status), AC-30 (someone else's meeting is 404 and not listed), AC-31 (a
shared meeting is listed), AC-33 (an Admin sees every meeting).
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import meetings as meetings_api
from app.core.config import get_settings
from app.db.models import (
    ActionItem,
    Checkpoint,
    Decision,
    Job,
    MediaFile,
    Meeting,
    MeetingShare,
    User,
)
from tests.auth_helpers import bearer, make_user, use_test_secret

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _secret(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    use_test_secret(monkeypatch)
    yield
    get_settings.cache_clear()


async def add_meeting(
    db: AsyncSession,
    owner: User,
    *,
    title: str = "Sprint review",
    uploaded_at: datetime = T0,
    meeting_date: date | None = None,
    shared_with: tuple[User, ...] = (),
    media: tuple[str, ...] = ("original",),
    items: int = 0,
    decisions: int = 0,
    job: dict[str, Any] | None = None,
    mode: str = "stub",
) -> Meeting:
    """A meeting with its job (``job`` = column values; ``{}`` = a fresh queued job)."""
    meeting = Meeting(
        owner_id=owner.id,
        title=title,
        uploaded_at=uploaded_at,
        meeting_date=meeting_date,
        inference_mode=mode,
    )
    db.add(meeting)
    await db.flush()
    db.add(Job(meeting_id=meeting.id, **({"status": "completed"} if job is None else job)))
    db.add_all(MeetingShare(meeting_id=meeting.id, user_id=u.id) for u in shared_with)
    db.add_all(
        MediaFile(
            meeting_id=meeting.id,
            kind=kind,
            storage_path=f"/media/{meeting.id}/{kind}.wav",
            format="wav",
            size_bytes=1000,
        )
        for kind in media
    )
    db.add_all(ActionItem(meeting_id=meeting.id, title=f"Item {i}") for i in range(items))
    db.add_all(Decision(meeting_id=meeting.id, statement=f"Decision {i}") for i in range(decisions))
    await db.flush()  # one meeting at a time, so jobs get their queue_seq in creation order
    return meeting


async def get(client: AsyncClient, path: str, user: User | None) -> Any:
    return await client.get(path, headers=bearer(user) if user else {})


def ids(response: Any) -> list[str]:
    assert response.status_code == 200, response.text
    return [m["id"] for m in response.json()]


# --- GET /api/meetings -----------------------------------------------------------------------


async def test_list_needs_login(db_client: AsyncClient) -> None:
    assert (await get(db_client, "/api/meetings", None)).status_code == 401


async def test_member_sees_own_and_shared_meetings_only_ac30_ac31(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    a = await make_user(db)
    b = await make_user(db)
    own = await add_meeting(db, a, uploaded_at=T0)
    shared = await add_meeting(db, b, uploaded_at=T0 + timedelta(hours=1), shared_with=(a,))
    await add_meeting(db, b, uploaded_at=T0 + timedelta(hours=2))  # not shared with a

    # Newest upload first, like the UI-02 list.
    assert ids(await get(db_client, "/api/meetings", a)) == [str(shared.id), str(own.id)]


async def test_a_meeting_shared_with_several_users_is_listed_once(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    readers = (await make_user(db), await make_user(db, "Viewer"))
    meeting = await add_meeting(db, owner, shared_with=readers, items=2)

    for user in (owner, *readers, await make_user(db, "Admin")):
        rows = (await get(db_client, "/api/meetings", user)).json()
        assert [(r["id"], r["action_item_count"]) for r in rows] == [(str(meeting.id), 2)]


async def test_user_without_meetings_gets_an_empty_list(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    await add_meeting(db, await make_user(db))
    assert ids(await get(db_client, "/api/meetings", await make_user(db))) == []


async def test_viewer_sees_meetings_shared_with_them_ac31(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    shared = await add_meeting(db, owner, shared_with=(viewer,))
    await add_meeting(db, owner)

    assert ids(await get(db_client, "/api/meetings", viewer)) == [str(shared.id)]


async def test_admin_sees_every_meeting_ac33(db: AsyncSession, db_client: AsyncClient) -> None:
    admin = await make_user(db, "Admin")
    first = await add_meeting(db, await make_user(db), uploaded_at=T0)
    second = await add_meeting(db, await make_user(db), uploaded_at=T0 + timedelta(minutes=5))

    assert ids(await get(db_client, "/api/meetings", admin)) == [str(second.id), str(first.id)]


async def test_list_shows_upload_date_and_status_ac27(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    await add_meeting(db, member, title="Done", uploaded_at=T0)
    await add_meeting(db, member, title="Waiting", uploaded_at=T0 + timedelta(hours=1), job={})

    rows = (await get(db_client, "/api/meetings", member)).json()
    assert [(r["title"], r["job_status"], r["uploaded_at"]) for r in rows] == [
        ("Waiting", "queued", "2026-12-01T10:00:00Z"),
        ("Done", "completed", "2026-12-01T09:00:00Z"),
    ]


async def test_list_row_is_the_contracts_meeting_out(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    reader = await make_user(db)
    meeting = await add_meeting(
        db,
        owner,
        title="Sprint 12 planning",
        meeting_date=date(2026, 11, 30),
        shared_with=(reader,),
        media=("original", "extracted_audio"),
        items=3,
        decisions=2,
    )

    rows = (await get(db_client, "/api/meetings", reader)).json()
    assert rows == [
        {
            "id": str(meeting.id),
            "title": "Sprint 12 planning",
            "meeting_date": "2026-11-30",
            "uploaded_at": "2026-12-01T09:00:00Z",
            "owner_email": owner.email,  # the owner's, also when someone else reads it
            "inference_mode": "stub",
            "job_status": "completed",
            "has_recording": True,
            "action_item_count": 3,
            "decision_count": 2,
        }
    ]


async def test_counts_belong_to_each_meeting(db: AsyncSession, db_client: AsyncClient) -> None:
    member = await make_user(db)
    await add_meeting(db, member, uploaded_at=T0, items=2, decisions=0)
    await add_meeting(db, member, uploaded_at=T0 + timedelta(hours=1), items=0, decisions=4)

    rows = (await get(db_client, "/api/meetings", member)).json()
    assert [(r["action_item_count"], r["decision_count"]) for r in rows] == [(0, 4), (2, 0)]


@pytest.mark.parametrize(
    ("media", "has"),
    [
        (("original",), True),
        # FR-42 deletes the recording and the audio extracted from it; only the original plays.
        (("extracted_audio",), False),
        ((), False),
    ],
)
async def test_has_recording_means_the_original_file_is_kept(
    db: AsyncSession, db_client: AsyncClient, media: tuple[str, ...], has: bool
) -> None:
    member = await make_user(db)
    await add_meeting(db, member, media=media)

    [row] = (await get(db_client, "/api/meetings", member)).json()
    assert row["has_recording"] is has


# --- GET /api/meetings/{id} ------------------------------------------------------------------


async def test_detail_is_the_same_meeting_out_as_in_the_list(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(db, member, items=1, decisions=1)

    detail = await get(db_client, f"/api/meetings/{meeting.id}", member)
    assert detail.status_code == 200
    [row] = (await get(db_client, "/api/meetings", member)).json()
    assert detail.json() == row


async def test_shared_user_and_admin_can_open_the_detail(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    admin = await make_user(db, "Admin")
    meeting = await add_meeting(db, owner, shared_with=(viewer,))

    for user in (viewer, admin):
        response = await get(db_client, f"/api/meetings/{meeting.id}", user)
        assert response.status_code == 200
        assert response.json()["owner_email"] == owner.email


async def test_someone_elses_meeting_looks_like_a_missing_one_ac30(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    a = await make_user(db)
    meeting = await add_meeting(db, await make_user(db))

    other = await get(db_client, f"/api/meetings/{meeting.id}", a)
    missing = await get(db_client, f"/api/meetings/{uuid4()}", a)
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()  # FR-44: no way to probe ids
    assert (await get(db_client, f"/api/meetings/{meeting.id}", None)).status_code == 401


async def test_detail_is_404_when_the_meeting_is_deleted_meanwhile(
    db: AsyncSession, db_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Deleted by its owner between the access check and the detail query: 404, not a 500.
    member = await make_user(db)
    meeting = await add_meeting(db, member)

    async def deleted_after_the_check(*args: Any, **kwargs: Any) -> Meeting:
        await db.delete(meeting)
        await db.flush()
        return meeting

    monkeypatch.setattr(meetings_api, "get_meeting_for_user", deleted_after_the_check)
    response = await get(db_client, f"/api/meetings/{meeting.id}", member)
    assert response.status_code == 404
    assert response.json() == {"detail": "Meeting not found"}


# --- GET /api/meetings/{id}/job --------------------------------------------------------------


async def test_queue_positions_while_one_job_is_processed_ac08(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    running = await add_meeting(
        db, member, job={"status": "transcribing", "stage_attempts": {"preprocessing": 1,
                                                                      "transcribing": 1}}
    )
    first = await add_meeting(db, member, job={})
    second = await add_meeting(db, member, job={})

    statuses = [
        (await get(db_client, f"/api/meetings/{m.id}/job", member)).json()
        for m in (running, first, second)
    ]
    assert [(s["status"], s["queue_position"]) for s in statuses] == [
        ("transcribing", None),
        ("queued", 1),
        ("queued", 2),
    ]
    assert statuses[0]["stage_attempts"] == {"preprocessing": 1, "transcribing": 1}


async def test_job_status_is_the_contracts_job_status_out_ac07(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(
        db,
        member,
        job={
            "status": "failed",
            "failed_stage": "transcribing",
            "stage_attempts": {"preprocessing": 1, "transcribing": 4},
            "error_message": "transcribing failed after 4 attempts (TimeoutError).",
        },
    )

    response = await get(db_client, f"/api/meetings/{meeting.id}/job", member)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "status", "failed_stage", "stage_attempts", "queue_position", "error_message",
        "updated_at", "checkpoints", "stages",
    }
    assert body["status"] == "failed"
    assert body["failed_stage"] == "transcribing"
    assert body["stage_attempts"] == {"preprocessing": 1, "transcribing": 4}
    assert body["queue_position"] is None
    assert body["error_message"] == "transcribing failed after 4 attempts (TimeoutError)."
    assert body["updated_at"].endswith("Z")


async def test_checkpoints_are_saved_stages_in_stage_order(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = await add_meeting(db, member, job={"status": "extracting"})
    job_id = await db.scalar(select(Job.id).where(Job.meeting_id == meeting.id))
    db.add_all(
        [
            Checkpoint(job_id=job_id, stage="masking", output={"segments": []}),
            Checkpoint(job_id=job_id, stage="preprocessing", output={"audio": ["a.wav"]}),
            # transcribing saves no text (FR-45): an empty row is not a resume point.
            Checkpoint(job_id=job_id, stage="transcribing", output=None),
        ]
    )
    await db.flush()

    body = (await get(db_client, f"/api/meetings/{meeting.id}/job", member)).json()
    assert body["checkpoints"] == ["preprocessing", "masking"]


ALL_STAGES = ["preprocessing", "transcribing", "diarizing", "masking", "extracting"]
WITHOUT_DIARIZING = ["preprocessing", "transcribing", "masking", "extracting"]


@pytest.mark.parametrize(
    ("server_mode", "diarization_url", "meeting_mode", "stages"),
    [
        ("stub", "", "stub", ALL_STAGES),
        ("local", "", "local", ALL_STAGES),
        ("cloud", "", "cloud", WITHOUT_DIARIZING),  # FR-18: no speakers in cloud mode
        ("cloud", "https://gpu.example.org", "cloud", ALL_STAGES),  # remote speakers (WBS-12.4)
    ],
)
async def test_job_status_lists_the_stages_the_job_runs(
    db: AsyncSession,
    db_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    server_mode: str,
    diarization_url: str,
    meeting_mode: str,
    stages: list[str],
) -> None:
    # The progress bar counts these, so it no longer guesses from the mode (Enes, #88).
    monkeypatch.setenv("INFERENCE_MODE", server_mode)
    monkeypatch.setenv("DIARIZATION_URL", diarization_url)
    monkeypatch.setenv("DIARIZATION_TOKEN", "test-token" if diarization_url else "")
    get_settings.cache_clear()
    member = await make_user(db)
    meeting = await add_meeting(db, member, mode=meeting_mode, job={"status": "transcribing"})

    body = (await get(db_client, f"/api/meetings/{meeting.id}/job", member)).json()
    assert body["stages"] == stages


async def test_job_of_someone_elses_meeting_is_404_but_a_shared_viewer_can_read_it(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    owner = await make_user(db)
    viewer = await make_user(db, "Viewer")
    admin = await make_user(db, "Admin")
    stranger = await make_user(db)
    meeting = await add_meeting(db, owner, shared_with=(viewer,), job={})

    path = f"/api/meetings/{meeting.id}/job"
    assert (await get(db_client, path, viewer)).status_code == 200
    assert (await get(db_client, path, admin)).status_code == 200
    other = await get(db_client, path, stranger)
    missing = await get(db_client, f"/api/meetings/{uuid4()}/job", stranger)
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()  # FR-44: the job route cannot be used to probe ids
    assert (await get(db_client, path, None)).status_code == 401


async def test_meeting_without_a_job_answers_404(
    db: AsyncSession, db_client: AsyncClient
) -> None:
    member = await make_user(db)
    meeting = Meeting(owner_id=member.id, title="No job", inference_mode="stub")
    db.add(meeting)
    await db.flush()

    response = await get(db_client, f"/api/meetings/{meeting.id}/job", member)
    assert response.status_code == 404
    assert response.json() == {"detail": "This meeting has no processing job."}
    # A stranger gets the meeting's 404, not this one (access is checked first, FR-44).
    stranger = await get(db_client, f"/api/meetings/{meeting.id}/job", await make_user(db))
    assert stranger.json() == {"detail": "Meeting not found"}
    # Nothing will ever process it, so the list and the detail show it as failed.
    [row] = (await get(db_client, "/api/meetings", member)).json()
    detail = (await get(db_client, f"/api/meetings/{meeting.id}", member)).json()
    assert row["job_status"] == detail["job_status"] == "failed"
