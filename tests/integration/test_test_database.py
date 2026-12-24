"""WBS-12.1: the `db` fixture uses epilogos_test and rolls every test back."""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

PROBE_TABLE = "wbs_12_1_rollback_probe"


async def test_db_fixture_uses_the_test_database(db: AsyncSession) -> None:
    assert await db.scalar(text("select current_database()")) == "epilogos_test"


@pytest.mark.parametrize("run", [1, 2])
async def test_changes_are_rolled_back_after_each_test(db: AsyncSession, run: int) -> None:
    # Both runs must see no probe table: the other run's table was rolled back.
    assert await db.scalar(text(f"select to_regclass('{PROBE_TABLE}')")) is None
    await db.execute(text(f"create table {PROBE_TABLE} (id int)"))
    await db.commit()  # commit inside the test is only a savepoint; the outer rollback still wins
    assert await db.scalar(text(f"select to_regclass('{PROBE_TABLE}')")) is not None
