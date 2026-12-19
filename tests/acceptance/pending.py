"""Scenarios that wait for a feature not yet merged into project-template (WBS-12.3).

tests/acceptance/conftest.py skips each one with its reason. Remove an entry once the feature
lands and its steps are written; tests/unit/test_acceptance_features.py keeps this list honest.
"""

_EXTRACTION = "steps with a fake OpenAI-compatible server for the extraction stage (WBS-3.4, WBS-8.1)"

# Every other scenario runs: 01–04, 07–10 and AC-14 against the merged endpoints, worker and
# pipeline stages.
PENDING: dict[str, str] = dict.fromkeys(
    # 05 masking (the LLM side), 06 extraction
    ["AC-15", "AC-39", "AC-40", "AC-16", "AC-17", "AC-48"],
    _EXTRACTION,
)
