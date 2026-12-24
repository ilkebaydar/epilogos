"""Celery application (CONTRACTS §2.7).

One queue, `heavy`: the pipeline stages run one at a time (`-c 1`, prefetch 1). Jira export does
not use Celery. WBS-12.1 sets up the app so the compose `worker` starts; WBS-3.2 adds the tasks.
`include` makes the worker load them (compose imports only this module).
"""

from celery import Celery
from kombu import Exchange, Queue

from app.core.config import get_settings

HEAVY_QUEUE = "heavy"
PROCESS_NEXT_TASK = "app.workers.tasks.process_next"

celery_app = Celery(
    "epilogos", broker=get_settings().redis_url, include=["app.workers.tasks"]
)
celery_app.conf.update(
    task_queues=(Queue(HEAVY_QUEUE, Exchange(HEAVY_QUEUE, type="direct"), routing_key=HEAVY_QUEUE),),
    task_default_queue=HEAVY_QUEUE,
    task_default_exchange=HEAVY_QUEUE,
    task_default_routing_key=HEAVY_QUEUE,
    worker_prefetch_multiplier=1,
    # The API sends `process_next` on upload: an unresponsive Redis must fail fast, not hang.
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
)


def kick_worker() -> None:
    """Tell the worker a job waits (upload, re-submit). Sent by task name, so the API does not
    import the pipeline; the order comes from the database (`queue_seq`), not from this message."""
    celery_app.send_task(PROCESS_NEXT_TASK)
