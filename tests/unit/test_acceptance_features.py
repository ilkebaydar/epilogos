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
