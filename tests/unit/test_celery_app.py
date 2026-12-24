"""WBS-12.1: the worker listens on one queue, `heavy`, one task at a time (CONTRACTS §2.7)."""

from app.core.config import get_settings
from app.workers.celery_app import HEAVY_QUEUE, celery_app


def test_only_queue_is_heavy() -> None:
    assert HEAVY_QUEUE == "heavy"
    assert [queue.name for queue in celery_app.conf.task_queues] == ["heavy"]


def test_heavy_queue_has_its_own_exchange_and_routing_key() -> None:
    (queue,) = celery_app.conf.task_queues
    assert queue.exchange.name == "heavy"
    assert queue.routing_key == "heavy"


def test_default_queue_is_heavy() -> None:
    assert celery_app.conf.task_default_queue == HEAVY_QUEUE


def test_worker_prefetches_one_task_at_a_time() -> None:
    assert celery_app.conf.worker_prefetch_multiplier == 1


def test_broker_comes_from_settings() -> None:
    assert celery_app.conf.broker_url == get_settings().redis_url


def test_broker_calls_time_out_instead_of_hanging() -> None:
    """PR #26 review: an unresponsive Redis must not block the API forever."""
    options = celery_app.conf.broker_transport_options
    assert 0 < options["socket_connect_timeout"] <= 5
    assert 0 < options["socket_timeout"] <= 5
