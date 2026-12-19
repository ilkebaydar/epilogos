"""WBS-12.3: the Gherkin acceptance criteria AC-01…AC-56 live in tests/acceptance (SRS Appendix A).

Every feature file must parse with pytest-bdd, and every AC must appear exactly once, so the
step definitions written later can bind to them with `scenarios(...)`.
"""

from collections import Counter
from pathlib import Path

from pytest_bdd.parser import FeatureParser

ACCEPTANCE_DIR = Path(__file__).resolve().parent.parent / "acceptance"
EXPECTED_ACS = {f"AC-{n:02d}" for n in range(1, 57)}


def _features():
    return [
        FeatureParser(str(ACCEPTANCE_DIR), path.name).parse()
        for path in sorted(ACCEPTANCE_DIR.glob("*.feature"))
    ]


def _ac_tags() -> Counter[str]:
    return Counter(
        tag
        for feature in _features()
        for scenario in feature.scenarios.values()
        for tag in scenario.tags
        if tag.startswith("AC-")
    )


def test_there_is_one_feature_file_per_srs_feature() -> None:
    assert len(list(ACCEPTANCE_DIR.glob("*.feature"))) == 10


def test_every_acceptance_criterion_is_present() -> None:
    assert set(_ac_tags()) == EXPECTED_ACS


def test_no_acceptance_criterion_appears_twice() -> None:
    assert [ac for ac, count in _ac_tags().items() if count > 1] == []


def test_every_scenario_traces_to_a_requirement() -> None:
    untraced = [
        scenario.name
        for feature in _features()
        for scenario in feature.scenarios.values()
        if not any(tag.startswith(("FR-", "NFR-")) for tag in scenario.tags)
    ]
    assert untraced == []


def test_pending_scenarios_are_real_acs_with_a_reason() -> None:
    from tests.acceptance.pending import PENDING

    assert set(PENDING) <= EXPECTED_ACS
    assert all(reason.strip() for reason in PENDING.values())


def test_phase_one_scenarios_are_not_pending() -> None:
    """Accounts (01) and Jira (08) run against merged code; they must not be skipped."""
    from tests.acceptance.pending import PENDING

    phase_one = {"AC-01", "AC-04", "AC-37", "AC-38", "AC-44", "AC-45", "AC-50"} | {
        "AC-21", "AC-22", "AC-23", "AC-24", "AC-25", "AC-26", "AC-41", "AC-42", "AC-46", "AC-47"
    }
    assert phase_one <= _ac_tags().keys()
    assert not phase_one & set(PENDING)


def test_meeting_list_and_job_status_scenarios_are_not_pending() -> None:
    """The list, detail and job status endpoints (WBS-3.3, PR #53) are merged."""
    from tests.acceptance.pending import PENDING

    listed = {"AC-02", "AC-07", "AC-30", "AC-32", "AC-33"}
    assert listed <= _ac_tags().keys()
    assert not listed & set(PENDING)


def test_a_shared_meeting_waits_for_its_transcript_and_items() -> None:
    """AC-31 also reads the transcript (WBS-11.2) and the items (WBS-9.1)."""
    from tests.acceptance.pending import PENDING

    assert "WBS-11.2" in PENDING["AC-31"]
    assert "WBS-9.1" in PENDING["AC-31"]


def test_upload_and_delete_scenarios_are_not_pending() -> None:
    """Upload (02) and the delete scenarios of 10 run against the WBS-2.1 endpoints."""
    from tests.acceptance.pending import PENDING

    upload = {"AC-05", "AC-06", "AC-49", "AC-35", "AC-36"}
    assert upload <= _ac_tags().keys()
    assert not upload & set(PENDING)


def test_queue_and_recovery_scenarios_are_not_pending() -> None:
    """Background processing (03) runs against the worker (WBS-3.2)."""
    from tests.acceptance.pending import PENDING

    worker = {"AC-08", "AC-09", "AC-10", "AC-53", "AC-54", "AC-55", "AC-56"}
    assert worker <= _ac_tags().keys()
    assert not worker & set(PENDING)


def test_review_scenarios_are_not_pending() -> None:
    """The review endpoints (WBS-9.1, PR #54) are merged: AC-03 and 07 run."""
    from tests.acceptance.pending import PENDING

    review = {"AC-03", "AC-18", "AC-19", "AC-20", "AC-51", "AC-52"}
    assert review <= _ac_tags().keys()
    assert not review & set(PENDING)


def test_the_assignee_and_approval_of_ac41_go_through_the_api() -> None:
    """AC-41 no longer writes the chosen Jira user and the approval into the database."""
    import inspect

    from tests.acceptance.steps import jira

    source = inspect.getsource(jira.choose_assignee) + inspect.getsource(jira.approve_and_export)
    assert ".jira_account_id =" not in source
    assert ".state =" not in source
    assert "/api/items/" in source


def test_dashboard_playback_and_recording_scenarios_are_not_pending() -> None:
    """The player and transcript (WBS-11.2, PR #57) are merged: 09, AC-31 and AC-34 run."""
    from tests.acceptance.pending import PENDING

    page = {"AC-27", "AC-28", "AC-29", "AC-31", "AC-34"}
    assert page <= _ac_tags().keys()
    assert not page & set(PENDING)


def test_only_the_pipeline_scenarios_still_wait() -> None:
    """After PR #55 and #57 every feature is merged; 04–06 wait only for their steps."""
    from tests.acceptance.pending import PENDING

    pipeline = {"AC-11", "AC-12", "AC-13", "AC-43", "AC-14", "AC-15", "AC-39", "AC-40",
                "AC-16", "AC-17", "AC-48"}
    assert set(PENDING) == pipeline
