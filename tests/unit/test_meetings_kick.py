"""WBS-3.2: the upload and the re-submit tell the worker through one `kick_worker`.

The function itself (send `process_next` by task name) is tested in `tests/unit/test_tasks.py`.
"""

from app.api import jobs, meetings
from app.workers import celery_app


def test_upload_and_resubmit_use_the_one_kick_worker() -> None:
    assert meetings.kick_worker is celery_app.kick_worker
    assert jobs.kick_worker is celery_app.kick_worker


def test_the_task_name_is_defined_once() -> None:
    assert not hasattr(meetings, "PROCESS_NEXT_TASK")
