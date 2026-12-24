"""WBS-1.1: constraints from docs/CONTRACTS.md §1 and SRS §5.1 hold in PostgreSQL."""

from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ActionItem,
    Checkpoint,
    Decision,
    JiraConnection,
    Job,
    MediaFile,
    Meeting,
    MeetingShare,
    Role,
    Speaker,
    TranscriptSegment,
    User,
)


async def _role(db: AsyncSession, name: str) -> Role:
    return (await db.execute(select(Role).where(Role.name == name))).scalar_one()


async def _user(db: AsyncSession, role: str = "Member") -> User:
    user = User(
        email=f"{uuid4().hex[:10]}@example.com",
        password_hash="x",
        role_id=(await _role(db, role)).id,
    )
    db.add(user)
    await db.flush()
    return user


async def _meeting(db: AsyncSession, owner: User | None = None) -> Meeting:
    owner = owner or await _user(db)
    meeting = Meeting(owner_id=owner.id, title="Sprint review", inference_mode="stub")
    db.add(meeting)
    await db.flush()
    return meeting


async def _violates(db: AsyncSession, *rows: object) -> None:
    db.add_all(rows)
    with pytest.raises(IntegrityError):
        await db.flush()
    await db.rollback()


# --- defaults -------------------------------------------------------------------------------


async def test_roles_are_seeded(db: AsyncSession) -> None:
    names = (await db.execute(select(Role.name).order_by(Role.id))).scalars().all()
    assert names == ["Admin", "Member", "Viewer"]


async def test_user_role_is_loaded_with_the_user(db: AsyncSession) -> None:
    user = await _user(db, "Viewer")
    db.expunge_all()
    loaded = (await db.execute(select(User).where(User.id == user.id))).scalar_one()
    assert loaded.role.name == "Viewer"  # no lazy load needed in async code
    assert loaded.created_at.tzinfo is not None


async def test_defaults_for_job_and_item(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    job = Job(meeting_id=meeting.id)
    item = ActionItem(meeting_id=meeting.id, title="Write tests", description="")
    db.add_all([job, item])
    await db.flush()
    await db.refresh(job)
    await db.refresh(item)
    assert job.status == "queued"
    assert job.stage_attempts == {}
    assert job.queue_seq is not None
    assert item.state == "pending"
    assert item.priority == "Medium"
    assert item.export_ref is not None
    assert item.jira_issue_key is None


async def test_queue_seq_grows_with_each_job(db: AsyncSession) -> None:
    first, second = Job(meeting_id=(await _meeting(db)).id), Job(meeting_id=(await _meeting(db)).id)
    db.add(first)
    await db.flush()
    db.add(second)
    await db.flush()
    assert second.queue_seq > first.queue_seq


# --- unique constraints ---------------------------------------------------------------------


async def test_email_is_unique(db: AsyncSession) -> None:
    user = await _user(db)
    await _violates(db, User(email=user.email, password_hash="y", role_id=user.role_id))


async def test_one_job_per_meeting(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    await _violates(db, Job(meeting_id=meeting.id), Job(meeting_id=meeting.id))


async def test_one_media_file_per_meeting_and_kind(db: AsyncSession) -> None:
    meeting = await _meeting(db)

    def media() -> MediaFile:
        return MediaFile(
            meeting_id=meeting.id, kind="original", storage_path="a.mp4", format="mp4",
            size_bytes=10,
        )

    await _violates(db, media(), media())


async def test_one_checkpoint_per_job_and_stage(db: AsyncSession) -> None:
    job = Job(meeting_id=(await _meeting(db)).id)
    db.add(job)
    await db.flush()
    await _violates(
        db,
        Checkpoint(job_id=job.id, stage="masking", output={}),
        Checkpoint(job_id=job.id, stage="masking", output={}),
    )


async def test_jira_issue_key_is_unique(db: AsyncSession) -> None:
    meeting = await _meeting(db)

    def exported() -> ActionItem:
        return ActionItem(
            meeting_id=meeting.id, title="t", description="", state="exported",
            jira_issue_key="EPI-1",
        )

    await _violates(db, exported(), exported())


async def test_export_ref_is_unique(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    ref = uuid4()
    await _violates(
        db,
        ActionItem(meeting_id=meeting.id, title="a", description="", export_ref=ref),
        ActionItem(meeting_id=meeting.id, title="b", description="", export_ref=ref),
    )


async def test_a_meeting_is_shared_once_per_user(db: AsyncSession) -> None:
    meeting, viewer = await _meeting(db), await _user(db, "Viewer")
    db.add(MeetingShare(meeting_id=meeting.id, user_id=viewer.id))
    await db.flush()
    db.expunge_all()
    await _violates(db, MeetingShare(meeting_id=meeting.id, user_id=viewer.id))


async def test_at_most_one_jira_connection(db: AsyncSession) -> None:
    def conn() -> JiraConnection:
        return JiraConnection(
            site_url="https://x.atlassian.net", account_email="a@example.com",
            api_token_encrypted=b"gAAAA", project_key="EPI",
        )

    await _violates(db, conn(), conn())


# --- check constraints (enumerations and business rules) -------------------------------------


async def test_unknown_job_status_is_rejected(db: AsyncSession) -> None:
    await _violates(db, Job(meeting_id=(await _meeting(db)).id, status="sleeping"))


async def test_unknown_item_state_and_priority_are_rejected(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    await _violates(db, ActionItem(meeting_id=meeting.id, title="t", description="", state="done"))
    meeting = await _meeting(db)
    await _violates(
        db, ActionItem(meeting_id=meeting.id, title="t", description="", priority="Urgent")
    )


@pytest.mark.parametrize(
    ("state", "key"),
    [("exported", None), ("approved", "EPI-7")],
)
async def test_issue_key_is_set_exactly_when_exported(
    db: AsyncSession, state: str, key: str | None
) -> None:
    # SRS §5.1 rule 1: jira_issue_key is set iff state = exported.
    meeting = await _meeting(db)
    await _violates(
        db,
        ActionItem(meeting_id=meeting.id, title="t", description="", state=state, jira_issue_key=key),
    )


async def test_segment_must_end_after_it_starts(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    await _violates(
        db,
        TranscriptSegment(meeting_id=meeting.id, seq=0, start_ms=500, end_ms=500, masked_text="hi"),
    )


async def test_segment_cannot_use_a_speaker_from_another_meeting(db: AsyncSession) -> None:
    owner = await _user(db)
    mine, other = await _meeting(db, owner), await _meeting(db, owner)
    foreign = Speaker(meeting_id=other.id, generated_label="Speaker 1")
    db.add(foreign)
    await db.flush()
    await _violates(
        db,
        TranscriptSegment(
            meeting_id=mine.id, speaker_id=foreign.id, seq=0, start_ms=0, end_ms=10,
            masked_text="hi",
        ),
    )


async def test_unknown_media_kind_is_rejected(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    await _violates(
        db,
        MediaFile(
            meeting_id=meeting.id, kind="thumbnail", storage_path="x", format="png", size_bytes=1
        ),
    )


# --- cascade delete (FR-43) ------------------------------------------------------------------


async def test_deleting_a_meeting_removes_every_child_row(db: AsyncSession) -> None:
    viewer = await _user(db, "Viewer")
    meeting = await _meeting(db)
    job = Job(meeting_id=meeting.id)
    speaker = Speaker(meeting_id=meeting.id, generated_label="Speaker 1")
    db.add_all([job, speaker])
    await db.flush()
    db.add_all(
        [
            MeetingShare(meeting_id=meeting.id, user_id=viewer.id),
            MediaFile(
                meeting_id=meeting.id, kind="original", storage_path="a.mp4", format="mp4",
                size_bytes=1,
            ),
            Checkpoint(job_id=job.id, stage="masking", output={"segments": []}),
            TranscriptSegment(
                meeting_id=meeting.id, speaker_id=speaker.id, seq=0, start_ms=0, end_ms=10,
                masked_text="[e-mail masked]",
            ),
            ActionItem(meeting_id=meeting.id, title="t", description=""),
            Decision(meeting_id=meeting.id, statement="Ship it"),
        ]
    )
    await db.flush()

    # Raw SQL, as Enes's delete endpoint may do: the database itself must cascade.
    await db.execute(text("delete from meetings where id = :id"), {"id": meeting.id})

    for model in [
        MeetingShare, MediaFile, Job, Checkpoint, Speaker, TranscriptSegment, ActionItem, Decision,
    ]:
        assert await db.scalar(select(func.count()).select_from(model)) == 0, model.__name__
    assert await db.get(User, viewer.id) is not None  # users are not touched


async def test_orm_delete_of_a_meeting_also_cascades(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    db.add(ActionItem(meeting_id=meeting.id, title="t", description=""))
    await db.flush()
    await db.delete(meeting)
    await db.flush()
    assert await db.scalar(select(func.count()).select_from(ActionItem)) == 0


async def test_a_user_who_owns_meetings_cannot_be_deleted(db: AsyncSession) -> None:
    meeting = await _meeting(db)
    with pytest.raises(IntegrityError):
        await db.execute(text("delete from users where id = :id"), {"id": meeting.owner_id})
    await db.rollback()
