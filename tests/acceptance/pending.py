"""Scenarios that wait for a feature not yet merged into project-template (WBS-12.3).

tests/acceptance/conftest.py skips each one with its reason. Remove an entry once the feature
lands and its steps are written; tests/unit/test_acceptance_features.py keeps this list honest.
"""

# Every scenario runs against the merged endpoints, worker and pipeline stages.
PENDING: dict[str, str] = {}
