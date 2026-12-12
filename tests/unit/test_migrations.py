"""WBS-1.1: Alembic is set up in app/db/migrations with one linear history (no database)."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[2]


def _script() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))


def test_alembic_ini_points_to_app_db_migrations() -> None:
    script = _script()
    assert Path(script.dir).resolve() == ROOT / "app" / "db" / "migrations"


def test_history_has_exactly_one_head_and_one_base() -> None:
    script = _script()
    assert len(script.get_heads()) == 1
    assert len(script.get_bases()) == 1


def test_env_targets_the_shared_metadata() -> None:
    env = (ROOT / "app" / "db" / "migrations" / "env.py").read_text(encoding="utf-8")
    assert "Base.metadata" in env
    assert "get_settings()" in env  # URL comes from settings, never from alembic.ini
    assert "os.environ" not in env


def test_alembic_ini_holds_no_database_url() -> None:
    ini = (ROOT / "alembic.ini").read_text(encoding="utf-8")
    assert "postgresql" not in ini  # credentials stay in .env (NFR-02)
