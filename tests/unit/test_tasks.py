"""WBS-3.2: the Celery task wrapper, without broker or database (CONTRACTS §2.7)."""

import uuid

import pytest

from app.workers import tasks
from app.workers.celery_app import HEAVY_QUEUE, celery_app


def test_process_job_is_registered_on_the_heavy_queue() -> None:
    assert "app.workers.tasks.process_job" in celery_app.tasks
    assert celery_app.conf.task_default_queue == HEAVY_QUEUE


def test_the_worker_loads_the_tasks_module() -> None:
    # compose starts `celery -A app.workers.celery_app worker`, which imports only celery_app;
    # without `include` the worker would not know process_job.
    assert "app.workers.tasks" in celery_app.conf.include


def test_process_job_runs_the_chain_for_that_job(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[uuid.UUID] = []

    async def fake_process(job_id: uuid.UUID) -> str:
        seen.append(job_id)
        return "completed"

    monkeypatch.setattr(tasks, "_process", fake_process)
    job_id = uuid.uuid4()
    assert tasks.process_job.run(str(job_id)) == "completed"
    assert seen == [job_id]
