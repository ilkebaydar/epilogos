"""pytest-bdd setup for the acceptance scenarios (WBS-12.3).

- Every scenario gets a test ``SECRET_KEY`` and a fresh ``ctx`` dict that steps share.
- A scenario tagged with an AC listed in pending.py is skipped with that reason.
- Tags such as ``@AC-01`` and ``@FR-01`` become pytest markers; they are registered here.
"""

import pytest

from tests.acceptance.pending import PENDING

# Steps are fixtures: importing them here makes them visible to every scenario.
from tests.acceptance.steps.accounts import *
from tests.acceptance.steps.common import *
from tests.acceptance.steps.extraction import *
from tests.acceptance.steps.jira import *
from tests.acceptance.steps.meetings import *
from tests.acceptance.steps.pipeline import *
from tests.acceptance.steps.playback import *
from tests.acceptance.steps.processing import *
from tests.acceptance.steps.review import *
from tests.acceptance.steps.uploads import *


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "AC-xx, FR-xx, NFR-xx: SRS references of a scenario")


def pytest_bdd_apply_tag(tag: str, function):
    if tag in PENDING:
        pytest.mark.skip(reason=f"{tag} waits for {PENDING[tag]}")(function)
        return True
    if tag.startswith(("AC-", "FR-", "NFR-")):
        return True  # a reference, not a pytest option; filter with -k instead
    return None


@pytest.fixture(autouse=True)
def _secret(test_secret: None) -> None:
    """Tokens are signed in every scenario."""


@pytest.fixture
def ctx() -> dict:
    return {}
