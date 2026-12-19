"""Celery application (CONTRACTS §2.7).

One queue, `heavy`: the pipeline stages run one at a time (`-c 1`, prefetch 1). Jira export does
not use Celery. WBS-12.1 sets up the app so the compose `worker` starts; WBS-3.2 adds the tasks.
"""

from celery import Celery
from kombu import Exchange, Queue

from app.core.config import get_settings

HEAVY_QUEUE = "heavy"

celery_app = Celery("epilogos", broker=get_settings().redis_url)
celery_app.conf.update(
    task_queues=(Queue(HEAVY_QUEUE, Exchange(HEAVY_QUEUE, type="direct"), routing_key=HEAVY_QUEUE),),
    task_default_queue=HEAVY_QUEUE,
    task_default_exchange=HEAVY_QUEUE,
    task_default_routing_key=HEAVY_QUEUE,
    worker_prefetch_multiplier=1,
    # The API sends `process_next` on upload: an unresponsive Redis must fail fast, not hang.
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 2},
)
