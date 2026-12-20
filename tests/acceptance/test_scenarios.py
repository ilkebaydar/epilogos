"""WBS-12.3: binds every scenario in tests/acceptance/*.feature to pytest-bdd.

Steps live in tests/acceptance/steps/. A scenario whose feature is not merged yet is skipped
with the reason listed in tests/acceptance/pending.py.
"""

from pytest_bdd import scenarios

scenarios(".")
