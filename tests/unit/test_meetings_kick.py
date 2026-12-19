"""WBS-2.1: after an upload the API tells the worker by task name (no broker, no database)."""

import pytest

from app.api import meetings


def test_kick_worker_sends_process_next_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(meetings.celery_app, "send_task", lambda name, *a, **kw: sent.append(name))
    meetings.kick_worker()
    assert sent == ["app.workers.tasks.process_next"]
