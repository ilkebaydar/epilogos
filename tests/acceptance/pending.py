"""Scenarios that wait for a feature not yet merged into project-template (WBS-12.3).

tests/acceptance/conftest.py skips each one with its reason. Remove an entry once the feature
lands and its steps are written; tests/unit/test_acceptance_features.py keeps this list honest.
"""

_PIPELINE = "steps for a run through the real pipeline stages (WBS-3.4, merged in PR #55)"

# Every other scenario runs: 01–03 and 07–10 against the merged endpoints and worker.
PENDING: dict[str, str] = dict.fromkeys(
    # 04 transcript and speakers, 05 masking, 06 extraction
    ["AC-11", "AC-12", "AC-13", "AC-43", "AC-14", "AC-15", "AC-39", "AC-40", "AC-16", "AC-17",
     "AC-48"],
    _PIPELINE,
)
