"""WBS-12.1, issue #52: the image build must not copy secrets or local environments.

``COPY . .`` in the Dockerfile copies the build context. ``.dockerignore`` keeps ``.env`` (keys),
virtual environments and local data out of it, while everything the app runs from stays in:
Render builds the same Dockerfile (``render.yaml``: ``runtime: docker``).

``ignored`` follows Docker's rules: patterns relative to the context root, ``*`` and ``?`` within
one path element, ``**`` across elements, a matched directory takes its contents, and the last
matching line wins (``!`` re-includes).
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKERIGNORE = ROOT / ".dockerignore"


def _regex(pattern: str) -> re.Pattern[str]:
    out = ""
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + "(?:/.*)?")  # a matched directory takes its contents


def _rules() -> list[tuple[bool, re.Pattern[str]]]:
    rules = []
    for line in DOCKERIGNORE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        keep = line.startswith("!")
        rules.append((keep, _regex(line.lstrip("!").strip("/"))))
    return rules


def ignored(path: str) -> bool:
    result = False
    for keep, rule in _rules():
        if rule.fullmatch(path):
            result = not keep
    return result


def test_the_build_context_has_a_dockerignore() -> None:
    assert DOCKERIGNORE.is_file()


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        ".env.production",
        ".venv/bin/python",
        "venv/lib/site.py",
        ".git/HEAD",
        "app/__pycache__/main.cpython-311.pyc",
        ".pytest_cache/v/cache",
        ".ruff_cache/x",
        ".coverage",
        "htmlcov/index.html",
        "media/0b6c/original.mp4",
        "sample.wav",
    ],
)
def test_secrets_environments_and_local_data_stay_out_of_the_image(path: str) -> None:
    assert ignored(path), path


def test_the_example_env_stays_in() -> None:
    assert not ignored(".env.example")


def _tracked() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available")
    return [p for p in out.splitlines() if p]


def test_everything_the_app_runs_from_stays_in() -> None:
    needed = [
        p for p in _tracked()
        if p.startswith(("app/", "alembic/", "scripts/"))
        or p in {"pyproject.toml", "alembic.ini", "Dockerfile"}
    ]
    assert needed
    assert [p for p in needed if ignored(p)] == []
