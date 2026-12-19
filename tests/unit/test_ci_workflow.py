"""WBS-12.2: CI measures backend coverage over all tests and fails below 70 % (NFR-16)."""

from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"


@pytest.fixture(scope="module")
def steps() -> list[str]:
    job = yaml.safe_load(WORKFLOW.read_text())["jobs"]["test"]
    return [step.get("run", "") for step in job["steps"]]


def _pytest_steps(steps: list[str]) -> list[str]:
    return [run for run in steps if run.startswith("pytest")]


def test_every_test_step_measures_coverage_of_the_app_package(steps: list[str]) -> None:
    runs = _pytest_steps(steps)
    assert runs, "CI runs pytest"
    assert all("--cov=app" in run for run in runs)


def test_later_test_steps_add_to_the_same_coverage(steps: list[str]) -> None:
    assert all("--cov-append" in run for run in _pytest_steps(steps)[1:])


def test_the_last_test_step_fails_below_70_percent(steps: list[str]) -> None:
    last = _pytest_steps(steps)[-1]
    assert "--cov-fail-under=70" in last


def test_only_the_last_step_applies_the_gate(steps: list[str]) -> None:
    # Unit tests alone may cover less; the gate is on the combined result.
    assert not any("--cov-fail-under" in run for run in _pytest_steps(steps)[:-1])


def test_ffmpeg_is_installed_before_the_acceptance_scenarios(steps: list[str]) -> None:
    """The pipeline scenarios (04, 05) run the real preprocessing stage, which calls FFmpeg."""
    install = next(i for i, run in enumerate(steps) if "apt-get install" in run and "ffmpeg" in run)
    acceptance = next(i for i, run in enumerate(steps) if run.startswith("pytest tests/acceptance"))
    assert install < acceptance


def test_the_end_to_end_test_runs_in_ci(steps: list[str]) -> None:
    """tests/e2e (WBS-12.3) runs in a step that measures coverage."""
    (e2e,) = [run for run in _pytest_steps(steps) if "tests/e2e" in run]
    assert "--cov=app" in e2e
