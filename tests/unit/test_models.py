"""WBS-1.1: SQLAlchemy models match docs/CONTRACTS.md §1 (no database needed)."""

from uuid import UUID

import pytest
from sqlalchemy import CheckConstraint, Table, UniqueConstraint
from sqlalchemy.dialects import postgresql

from app.db.base import Base

CONTRACT_COLUMNS: dict[str, set[str]] = {
    "roles": {"id", "name"},
    "users": {"id", "email", "password_hash", "role_id", "created_at"},
    "meetings": {
        "id", "owner_id", "title", "uploaded_at", "meeting_date", "speaker_count_hint",
        "inference_mode",
    },
    "meeting_shares": {"meeting_id", "user_id"},
    "media_files": {
        "id", "meeting_id", "kind", "storage_path", "format", "size_bytes", "duration_s",
    },
    "jobs": {
        "id", "meeting_id", "status", "failed_stage", "stage_attempts", "queue_seq",
        "error_message", "pipeline_config", "updated_at",
    },
    "checkpoints": {"id", "job_id", "stage", "output_ref", "output"},
    "speakers": {"id", "meeting_id", "generated_label", "display_name"},
    "transcript_segments": {
        "id", "meeting_id", "speaker_id", "seq", "start_ms", "end_ms", "masked_text",
    },
    "action_items": {
        "id", "meeting_id", "title", "description", "priority", "assignee_name",
        "jira_account_id", "parent_issue_key", "state", "export_ref", "jira_issue_key",
        "llm_metadata",
    },
    "decisions": {"id", "meeting_id", "statement", "rationale", "llm_metadata"},
    "jira_connection": {
        "id", "site_url", "account_email", "api_token_encrypted", "project_key", "issue_type",
        "last_test_result", "last_tested_at",
    },
}

# Every table that hangs off a meeting must disappear with it (FR-43).
MEETING_CHILDREN = [
    "meeting_shares", "media_files", "jobs", "speakers", "transcript_segments",
    "action_items", "decisions",
]


@pytest.fixture(scope="module")
def tables() -> dict[str, Table]:
    import app.db.models  # noqa: F401  (registers every model on Base.metadata)

    return dict(Base.metadata.tables)


def _unique_column_sets(table: Table) -> set[frozenset[str]]:
    sets = {
        frozenset(c.name for c in con.columns)
        for con in table.constraints
        if isinstance(con, UniqueConstraint)
    }
    sets |= {frozenset(c.name for c in ix.columns) for ix in table.indexes if ix.unique}
    sets |= {frozenset([c.name]) for c in table.columns if c.unique}
    return sets


def _check_names(table: Table) -> set[str]:
    return {str(con.name) for con in table.constraints if isinstance(con, CheckConstraint)}


def test_models_package_exports_the_names_teammates_import() -> None:
    from app.db import models

    for name in [
        "Role", "User", "Meeting", "MeetingShare", "MediaFile", "Job", "Checkpoint", "Speaker",
        "TranscriptSegment", "ActionItem", "Decision", "JiraConnection",
    ]:
        assert hasattr(models, name), name


def test_every_contract_table_exists_with_its_columns(tables: dict[str, Table]) -> None:
    assert set(CONTRACT_COLUMNS) <= set(tables)
    for name, columns in CONTRACT_COLUMNS.items():
        missing = columns - set(tables[name].columns.keys())
        assert not missing, f"{name} is missing {missing}"


@pytest.mark.parametrize("name", sorted(set(CONTRACT_COLUMNS) - {"roles", "meeting_shares"}))
def test_primary_key_is_a_uuid_named_id(tables: dict[str, Table], name: str) -> None:
    pk = list(tables[name].primary_key.columns)
    assert [c.name for c in pk] == ["id"]
    assert pk[0].type.python_type is UUID


def test_roles_primary_key_is_smallint(tables: dict[str, Table]) -> None:
    pk = tables["roles"].c.id
    assert pk.primary_key
    assert pk.type.compile(dialect=postgresql.dialect()) == "SMALLINT"


def test_meeting_shares_primary_key_is_meeting_and_user(tables: dict[str, Table]) -> None:
    pk = {c.name for c in tables["meeting_shares"].primary_key.columns}
    assert pk == {"meeting_id", "user_id"}


@pytest.mark.parametrize(
    ("table", "columns"),
    [
        ("roles", {"name"}),
        ("users", {"email"}),
        ("jobs", {"meeting_id"}),
        ("media_files", {"meeting_id", "kind"}),
        ("checkpoints", {"job_id", "stage"}),
        ("action_items", {"export_ref"}),
        ("action_items", {"jira_issue_key"}),
    ],
)
def test_unique_constraints_from_srs(tables: dict[str, Table], table: str, columns: set) -> None:
    assert frozenset(columns) in _unique_column_sets(tables[table])


@pytest.mark.parametrize("child", MEETING_CHILDREN)
def test_meeting_children_cascade_on_delete(tables: dict[str, Table], child: str) -> None:
    fks = [fk for fk in tables[child].foreign_keys if fk.column.table.name == "meetings"]
    assert fks, f"{child} has no FK to meetings"
    assert all(fk.ondelete == "CASCADE" for fk in fks)


def test_checkpoints_cascade_with_their_job(tables: dict[str, Table]) -> None:
    (fk,) = [fk for fk in tables["checkpoints"].foreign_keys if fk.column.table.name == "jobs"]
    assert fk.ondelete == "CASCADE"


def test_timestamps_are_timezone_aware(tables: dict[str, Table]) -> None:
    for table, column in [
        ("users", "created_at"),
        ("meetings", "uploaded_at"),
        ("jobs", "updated_at"),
        ("jira_connection", "last_tested_at"),
    ]:
        assert tables[table].c[column].type.timezone is True, f"{table}.{column}"


def test_json_columns_are_jsonb(tables: dict[str, Table]) -> None:
    for table, column in [
        ("jobs", "stage_attempts"),
        ("jobs", "pipeline_config"),
        ("checkpoints", "output"),
        ("action_items", "llm_metadata"),
        ("decisions", "llm_metadata"),
    ]:
        assert isinstance(tables[table].c[column].type, postgresql.JSONB), f"{table}.{column}"


def test_jira_token_is_stored_as_bytes(tables: dict[str, Table]) -> None:
    compiled = tables["jira_connection"].c.api_token_encrypted.type.compile(
        dialect=postgresql.dialect()
    )
    assert compiled == "BYTEA"


def test_speaker_on_a_segment_is_optional(tables: dict[str, Table]) -> None:
    assert tables["transcript_segments"].c.speaker_id.nullable  # cloud mode has no speakers


@pytest.mark.parametrize(
    ("table", "check"),
    [
        ("jobs", "ck_jobs_status"),
        ("jobs", "ck_jobs_failed_stage"),
        ("checkpoints", "ck_checkpoints_stage"),
        ("action_items", "ck_action_items_state"),
        ("action_items", "ck_action_items_priority"),
        ("action_items", "ck_action_items_exported_has_key"),
        ("media_files", "ck_media_files_kind"),
        ("meetings", "ck_meetings_inference_mode"),
        ("transcript_segments", "ck_transcript_segments_time_order"),
    ],
)
def test_enumerations_and_rules_are_check_constraints(
    tables: dict[str, Table], table: str, check: str
) -> None:
    assert check in _check_names(tables[table])


def test_enumeration_values_match_the_contract() -> None:
    from app.db.models import ItemState, JobStatus, MediaKind, Priority, RoleName

    assert [s.value for s in JobStatus] == [
        "queued", "preprocessing", "transcribing", "diarizing", "masking", "extracting",
        "completed", "failed",
    ]
    assert [s.value for s in ItemState] == ["pending", "approved", "rejected", "exported"]
    assert [p.value for p in Priority] == ["High", "Medium", "Low"]
    assert [r.value for r in RoleName] == ["Admin", "Member", "Viewer"]
    assert [k.value for k in MediaKind] == ["original", "extracted_audio"]


def test_python_defaults_match_the_contract() -> None:
    from app.db.models import ActionItem, Job

    item_cols = ActionItem.__table__.c
    assert item_cols.priority.default.arg == "Medium"
    assert item_cols.state.default.arg == "pending"
    assert Job.__table__.c.status.default.arg == "queued"
