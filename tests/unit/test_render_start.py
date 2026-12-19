"""WBS-12.2: scripts/render-start.sh runs the API and the embedded worker in one Render service.

`celery`, `uvicorn` and `alembic` are replaced by small fakes on PATH that record how they were
called, so the script runs here without a database, a broker or the network.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "render-start.sh"
# Looked up on PATH: on Windows a bare "bash" starts System32's WSL launcher, which fails
# without a WSL distribution; the lookup finds Git Bash instead (PR #20 review).
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash is not installed")


def normalize(url: str) -> str:
    out = subprocess.run(
        [BASH, "-c", f'source "{SCRIPT.as_posix()}"; normalize_database_url "$1"', "_", url],
        capture_output=True, text=True, check=True,
    )
    return out.stdout.strip()


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
        ("postgresql+asyncpg://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
    ],
)
def test_render_database_url_gets_the_async_driver(given: str, expected: str) -> None:
    assert normalize(given) == expected


def test_bash_is_found_on_path_not_by_bare_name() -> None:
    """On Windows a bare "bash" starts System32's WSL launcher; the PATH lookup finds Git Bash."""
    import shutil
    import sys

    module = sys.modules[__name__]
    assert module.BASH == shutil.which("bash")


def test_script_is_valid_bash() -> None:
    subprocess.run([BASH, "-n", str(SCRIPT)], check=True)


def _fake(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/usr/bin/env bash\n{body}\n")
    path.chmod(0o755)


@pytest.fixture
def fakes(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_dir = tmp_path / "log"
    log_dir.mkdir()
    log = log_dir.as_posix()  # written into bash scripts: forward slashes on Windows too
    # The worker keeps running; the web server exits at once, as if it crashed. `exec` keeps the
    # worker one process, like the real Celery solo pool, so stopping it closes its output too.
    _fake(
        bin_dir, "celery",
        f'echo $$ > {log}/celery.pid; echo "$@" > {log}/celery.args; exec sleep 30',
    )
    _fake(bin_dir, "uvicorn", f'echo "$@" > {log}/uvicorn.args; echo "$DATABASE_URL" > {log}/db')
    _fake(bin_dir, "alembic", f'echo "$@" > {log}/alembic.args')
    return tmp_path


def run_script(workdir: Path) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "PATH": f"{workdir / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "PORT": "1234",
        "DATABASE_URL": "postgres://u:p@h/db",
    }
    return subprocess.run(
        [BASH, str(SCRIPT)], check=False, cwd=workdir, env=environment,
        capture_output=True, text=True, timeout=20,
    )


def test_starts_worker_on_heavy_queue_and_api_on_render_port(fakes: Path) -> None:
    run_script(fakes)
    celery = (fakes / "log" / "celery.args").read_text()
    assert "-A app.workers.celery_app worker" in celery
    assert "-Q heavy" in celery and "-c 1" in celery
    assert "--port 1234" in (fakes / "log" / "uvicorn.args").read_text()


def test_children_get_the_async_database_url(fakes: Path) -> None:
    run_script(fakes)
    assert (fakes / "log" / "db").read_text().strip() == "postgresql+asyncpg://u:p@h/db"


def test_when_one_process_stops_the_other_is_stopped_and_the_script_fails(fakes: Path) -> None:
    result = run_script(fakes)
    assert result.returncode != 0  # Render restarts the service
    pid = int((fakes / "log" / "celery.pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_migrations_run_only_when_alembic_is_set_up(fakes: Path) -> None:
    run_script(fakes)
    assert not (fakes / "log" / "alembic.args").exists()
    (fakes / "alembic.ini").write_text("")
    run_script(fakes)
    assert (fakes / "log" / "alembic.args").read_text().strip() == "upgrade head"
