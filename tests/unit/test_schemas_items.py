"""WBS-9.1: ActionItemOut, ActionItemUpdate and DecisionOut (CONTRACTS §2.8), without a database.

The endpoints are tested on PostgreSQL in tests/integration/test_items_api.py.
"""

import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.items import ActionItemOut, ActionItemUpdate, DecisionOut


def test_fields_match_the_contract() -> None:
    assert list(ActionItemOut.model_fields) == [
        "id", "title", "description", "priority", "assignee_name", "jira_account_id",
        "parent_issue_key", "state", "jira_issue_key",
    ]
    assert list(ActionItemUpdate.model_fields) == [
        "title", "description", "priority", "assignee_name", "jira_account_id",
        "parent_issue_key",
    ]
    assert list(DecisionOut.model_fields) == ["id", "statement", "rationale"]


def test_out_models_are_read_from_rows() -> None:
    row: dict[str, Any] = {
        "id": uuid.uuid4(), "title": "Write the release notes", "description": "",
        "priority": "High", "assignee_name": None, "jira_account_id": None,
        "parent_issue_key": None, "state": "pending", "jira_issue_key": None,
        "export_ref": uuid.uuid4(), "llm_metadata": {"model": "x"},  # internal, never sent
    }
    body = ActionItemOut.model_validate(SimpleNamespace(**row)).model_dump(mode="json")
    assert "export_ref" not in body and "llm_metadata" not in body
    decision = DecisionOut.model_validate(
        SimpleNamespace(id=uuid.uuid4(), statement="Ship on Friday", rationale=None, meeting_id=1)
    )
    assert decision.rationale is None


def test_only_sent_fields_count_as_changes() -> None:
    # PATCH changes only what the client sent; an explicit null is a change (it clears the field).
    update = ActionItemUpdate.model_validate({"assignee_name": None, "priority": "Low"})
    assert update.changes() == {"assignee_name": None, "priority": "Low"}
    assert ActionItemUpdate.model_validate({}).changes() == {}


@pytest.mark.parametrize("field", ["title", "description", "priority"])
def test_required_columns_cannot_be_cleared(field: str) -> None:
    with pytest.raises(ValidationError, match="cannot be empty"):
        ActionItemUpdate.model_validate({field: None})


def test_title_is_trimmed_and_must_not_be_blank() -> None:
    assert ActionItemUpdate.model_validate({"title": "  Fix login  "}).changes() == {
        "title": "Fix login"
    }
    with pytest.raises(ValidationError, match="cannot be empty"):
        ActionItemUpdate.model_validate({"title": "   "})


def test_description_may_be_empty() -> None:
    assert ActionItemUpdate.model_validate({"description": ""}).changes() == {"description": ""}


def test_blank_optional_text_clears_the_field() -> None:
    assert ActionItemUpdate.model_validate({"assignee_name": "  "}).changes() == {
        "assignee_name": None
    }


@pytest.mark.parametrize(
    "body",
    [
        {"priority": "Urgent"},  # High, Medium or Low (CONTRACTS §1)
        {"parent_issue_key": "not a key"},
        {"parent_issue_key": "EPI-0"},
        {"parent_issue_key": "A" * 30 + "-1"},  # longer than the 32-character column
        {"jira_account_id": "id with spaces"},
        {"jira_account_id": "x" * 129},
        {"assignee_name": "x" * 256},
        {"state": "exported"},  # the state changes only through approve / reject / export
        {"jira_issue_key": "EPI-1"},
    ],
)
def test_invalid_updates_are_rejected(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ActionItemUpdate.model_validate(body)


@pytest.mark.parametrize(
    ("key", "stored"), [("EPI-12", "EPI-12"), ("epi-12", "EPI-12"), (" EPI-7 ", "EPI-7")]
)
def test_parent_issue_key_is_normalised(key: str, stored: str) -> None:
    assert ActionItemUpdate.model_validate({"parent_issue_key": key}).changes() == {
        "parent_issue_key": stored
    }


def test_jira_account_ids_keep_their_format() -> None:
    for account_id in ("5b10ac8d82e05b22cc7d4ef5", "557058:f58131cb-b67d-43c7-b30d-6b58d40bd077"):
        update = ActionItemUpdate.model_validate({"jira_account_id": account_id})
        assert update.changes() == {"jira_account_id": account_id}
