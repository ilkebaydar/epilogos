"""WBS-3.2: the Celery task wrapper, without broker or database (CONTRACTS §2.7)."""

import uuid

import pytest

from app.workers import tasks
from app.workers.celery_app import HEAVY_QUEUE, celery_app, kick_worker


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


def test_process_next_is_registered() -> None:
    assert "app.workers.tasks.process_next" in celery_app.tasks


def test_process_next_drains_the_queue(monkeypatch: pytest.MonkeyPatch) -> None:
    job_ids = [uuid.uuid4(), uuid.uuid4()]

    async def fake_drain() -> list[uuid.UUID]:
        return job_ids

    monkeypatch.setattr(tasks, "_drain", fake_drain)
    assert tasks.process_next.run() == [str(j) for j in job_ids]


def test_kick_worker_sends_process_next_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    # By name: the API can wake the worker without importing the pipeline code.
    sent: list[str] = []
    monkeypatch.setattr(celery_app, "send_task", lambda name: sent.append(name))
    kick_worker()
    assert sent == [tasks.process_next.name]


def test_on_worker_ready_recovers_jobs_then_drains(monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []

    async def fake_recover() -> list[uuid.UUID]:
        order.append("recover")
        return []

    monkeypatch.setattr(tasks, "_recover", fake_recover)
    monkeypatch.setattr(tasks.process_next, "delay", lambda: order.append("process_next"))
    tasks.on_worker_ready()
    assert order == ["recover", "process_next"]
