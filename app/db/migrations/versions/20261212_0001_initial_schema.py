"""initial schema: all tables from CONTRACTS §1, seeded roles (WBS-1.1)

Generated with --autogenerate, then completed by hand: the `jobs_queue_seq` sequence (autogenerate
does not track sequences) and the three roles.

Revision ID: 0001
Revises:
Create Date: 2026-12-12 05:14:05.726718+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Fixed ids: code and fixtures may rely on them; names are what the API uses.
ROLES = [
    {"id": 1, "name": "Admin"},
    {"id": 2, "name": "Member"},
    {"id": 3, "name": "Viewer"},
]


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(sa.Sequence("jobs_queue_seq")))
    op.create_table(
        "jira_connection",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("site_url", sa.String(length=255), nullable=False),
        sa.Column("account_email", sa.String(length=320), nullable=False),
        sa.Column("api_token_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("project_key", sa.String(length=32), nullable=False),
        sa.Column("issue_type", sa.String(length=32), server_default="Task", nullable=False),
        sa.Column("last_test_result", sa.Text(), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jira_connection")),
    )
    op.create_index(
        "uq_jira_connection_single_row",
        "jira_connection",
        [sa.literal_column("(true)")],
        unique=True,
    )
    op.create_table(
        "roles",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("name", sa.String(length=20), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_roles")),
        sa.UniqueConstraint("name", name=op.f("uq_roles_name")),
    )
    op.bulk_insert(sa.table("roles", sa.column("id"), sa.column("name")), ROLES)
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role_id", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["roles.id"], name=op.f("fk_users_role_id_roles"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "meetings",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("meeting_date", sa.Date(), nullable=True),
        sa.Column("speaker_count_hint", sa.SmallInteger(), nullable=True),
        sa.Column("inference_mode", sa.String(length=10), nullable=False),
        sa.CheckConstraint(
            "inference_mode IN ('cloud', 'local', 'stub')", name=op.f("ck_meetings_inference_mode")
        ),
        sa.CheckConstraint(
            "speaker_count_hint IS NULL OR speaker_count_hint >= 1",
            name=op.f("ck_meetings_speaker_count_hint"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_meetings_owner_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meetings")),
    )
    op.create_index(op.f("ix_meetings_owner_id"), "meetings", ["owner_id"], unique=False)
    op.create_table(
        "action_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("priority", sa.String(length=10), server_default="Medium", nullable=False),
        sa.Column("assignee_name", sa.String(length=255), nullable=True),
        sa.Column("jira_account_id", sa.String(length=128), nullable=True),
        sa.Column("parent_issue_key", sa.String(length=32), nullable=True),
        sa.Column("state", sa.String(length=10), server_default="pending", nullable=False),
        sa.Column(
            "export_ref", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("jira_issue_key", sa.String(length=32), nullable=True),
        sa.Column(
            "llm_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(state = 'exported') = (jira_issue_key IS NOT NULL)",
            name=op.f("ck_action_items_exported_has_key"),
        ),
        sa.CheckConstraint(
            "priority IN ('High', 'Medium', 'Low')", name=op.f("ck_action_items_priority")
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'approved', 'rejected', 'exported')",
            name=op.f("ck_action_items_state"),
        ),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_action_items_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_action_items")),
        sa.UniqueConstraint("export_ref", name=op.f("uq_action_items_export_ref")),
        sa.UniqueConstraint("jira_issue_key", name=op.f("uq_action_items_jira_issue_key")),
    )
    op.create_index(
        op.f("ix_action_items_meeting_id"), "action_items", ["meeting_id"], unique=False
    )
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column(
            "llm_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_decisions_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
    )
    op.create_index(op.f("ix_decisions_meeting_id"), "decisions", ["meeting_id"], unique=False)
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="queued", nullable=False),
        sa.Column("failed_stage", sa.String(length=20), nullable=True),
        sa.Column(
            "stage_attempts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "queue_seq",
            sa.BigInteger(),
            server_default=sa.text("nextval('jobs_queue_seq')"),
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "pipeline_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "failed_stage IS NULL OR failed_stage IN ('preprocessing', 'transcribing', "
            "'diarizing', 'masking', 'extracting')",
            name=op.f("ck_jobs_failed_stage"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'preprocessing', 'transcribing', 'diarizing', 'masking', "
            "'extracting', 'completed', 'failed')",
            name=op.f("ck_jobs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_jobs_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("meeting_id", name=op.f("uq_jobs_meeting_id")),
    )
    # Dropping the jobs table now drops the sequence with it.
    op.execute("ALTER SEQUENCE jobs_queue_seq OWNED BY jobs.queue_seq")
    op.create_table(
        "media_files",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("storage_path", sa.Text(), nullable=False),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('original', 'extracted_audio')", name=op.f("ck_media_files_kind")
        ),
        sa.CheckConstraint("size_bytes >= 0", name=op.f("ck_media_files_size_bytes")),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_media_files_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_files")),
        sa.UniqueConstraint("meeting_id", "kind", name=op.f("uq_media_files_meeting_id")),
    )
    op.create_table(
        "meeting_shares",
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_meeting_shares_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_meeting_shares_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("meeting_id", "user_id", name=op.f("pk_meeting_shares")),
    )
    op.create_index(op.f("ix_meeting_shares_user_id"), "meeting_shares", ["user_id"], unique=False)
    op.create_table(
        "speakers",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("generated_label", sa.String(length=50), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_speakers_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_speakers")),
        sa.UniqueConstraint("id", "meeting_id", name=op.f("uq_speakers_id")),
        sa.UniqueConstraint("meeting_id", "generated_label", name=op.f("uq_speakers_meeting_id")),
    )
    op.create_table(
        "checkpoints",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=20), nullable=False),
        sa.Column("output_ref", sa.Text(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "stage IN ('preprocessing', 'transcribing', 'diarizing', 'masking', 'extracting')",
            name=op.f("ck_checkpoints_stage"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_checkpoints_job_id_jobs"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checkpoints")),
        sa.UniqueConstraint("job_id", "stage", name=op.f("uq_checkpoints_job_id")),
    )
    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("meeting_id", sa.Uuid(), nullable=False),
        sa.Column("speaker_id", sa.Uuid(), nullable=True),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("masked_text", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "start_ms >= 0 AND start_ms < end_ms", name=op.f("ck_transcript_segments_time_order")
        ),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_transcript_segments_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["speaker_id", "meeting_id"],
            ["speakers.id", "speakers.meeting_id"],
            name="fk_transcript_segments_speaker_same_meeting",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcript_segments")),
        sa.UniqueConstraint("meeting_id", "seq", name=op.f("uq_transcript_segments_meeting_id")),
    )


def downgrade() -> None:
    op.drop_table("transcript_segments")
    op.drop_table("checkpoints")
    op.drop_table("speakers")
    op.drop_index(op.f("ix_meeting_shares_user_id"), table_name="meeting_shares")
    op.drop_table("meeting_shares")
    op.drop_table("media_files")
    op.drop_table("jobs")  # also drops jobs_queue_seq (OWNED BY)
    op.drop_index(op.f("ix_decisions_meeting_id"), table_name="decisions")
    op.drop_table("decisions")
    op.drop_index(op.f("ix_action_items_meeting_id"), table_name="action_items")
    op.drop_table("action_items")
    op.drop_index(op.f("ix_meetings_owner_id"), table_name="meetings")
    op.drop_table("meetings")
    op.drop_table("users")
    op.drop_table("roles")
    op.drop_index("uq_jira_connection_single_row", table_name="jira_connection")
    op.drop_table("jira_connection")
