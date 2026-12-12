"""Tests for the NFR-06 load test script (Enes, WBS-12.3).

NFR-06: API requests that do not start processing respond in under 500 ms for 95 % of requests.
The script is exercised against in-process ASGI apps, so no test opens a network connection.
"""

import asyncio
import importlib.util
from pathlib import Path

import httpx
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "load_test.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("load_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def lt():
    return _load_script()


# --- small ASGI apps standing in for Epilogos ---


async def _send_status(send, status: int) -> None:
    await send({"type": "http.response.start", "status": status, "headers": []})
    await send({"type": "http.response.body", "body": b""})


async def ok_app(scope, receive, send) -> None:
    await _send_status(send, 200)


async def failing_app(scope, receive, send) -> None:
    await _send_status(send, 500)


class InFlightApp:
    """Answers 200 after a short pause and records the most requests it saw at once."""

    def __init__(self) -> None:
        self.in_flight = 0
        self.most = 0
        self.paths: list[str] = []

    async def __call__(self, scope, receive, send) -> None:
        self.in_flight += 1
        self.most = max(self.most, self.in_flight)
        self.paths.append(scope["path"])
        await asyncio.sleep(0.005)
        self.in_flight -= 1
        await _send_status(send, 200)


# --- percentile ---


def test_p95_of_one_to_hundred_is_95(lt) -> None:
    assert lt.percentile([float(v) for v in range(1, 101)], 95) == 95.0


def test_percentile_is_order_independent(lt) -> None:
    assert lt.percentile([30.0, 10.0, 20.0], 50) == 20.0


def test_percentile_of_one_value_is_that_value(lt) -> None:
    assert lt.percentile([7.5], 95) == 7.5


def test_percentile_of_nothing_is_an_error(lt) -> None:
    with pytest.raises(ValueError):
        lt.percentile([], 95)


# --- summary and the NFR-06 verdict ---


def test_summary_counts_requests_and_errors(lt) -> None:
    samples = [
        lt.Sample(path="/health", status=200, ms=10.0),
        lt.Sample(path="/health", status=500, ms=20.0),
        lt.Sample(path="/health", status=None, ms=30.0),  # connection error
        lt.Sample(path="/health", status=404, ms=40.0),
    ]
    summary = lt.summarize(samples)
    assert summary.count == 4
    assert summary.errors == 3
    assert summary.max_ms == 40.0


def test_p95_under_the_limit_passes(lt) -> None:
    summary = lt.Summary(count=100, errors=0, p50_ms=100.0, p95_ms=499.9, max_ms=800.0)
    assert lt.meets_nfr06(summary, limit_ms=500) is True


def test_p95_at_the_limit_fails(lt) -> None:
    # "under 500 ms" is strict: exactly 500 ms is not under it.
    summary = lt.Summary(count=100, errors=0, p50_ms=100.0, p95_ms=500.0, max_ms=800.0)
    assert lt.meets_nfr06(summary, limit_ms=500) is False


def test_any_error_fails_even_when_fast(lt) -> None:
    summary = lt.Summary(count=100, errors=1, p50_ms=5.0, p95_ms=9.0, max_ms=12.0)
    assert lt.meets_nfr06(summary, limit_ms=500) is False


# --- running the load ---


async def test_every_path_gets_the_requested_number_of_requests(lt) -> None:
    app = InFlightApp()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        samples = await lt.run_load(c, ["/health", "/login"], requests_per_path=7, concurrency=3)
    assert len(samples) == 14
    assert sorted(app.paths) == ["/health"] * 7 + ["/login"] * 7
    assert all(s.status == 200 and s.ms >= 0 for s in samples)


async def test_concurrency_is_never_exceeded(lt) -> None:
    app = InFlightApp()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        await lt.run_load(c, ["/health"], requests_per_path=20, concurrency=4)
    assert 1 < app.most <= 4


async def test_a_transport_error_is_recorded_not_raised(lt) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://t") as c:
        samples = await lt.run_load(c, ["/health"], requests_per_path=2, concurrency=1)
    assert [s.status for s in samples] == [None, None]


# --- command line ---


def test_main_passes_against_a_healthy_app(lt, capsys) -> None:
    code = lt.main(
        ["--path", "/health", "--requests", "5", "--concurrency", "2"],
        transport=httpx.ASGITransport(app=ok_app),
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "p95" in out
    assert "PASS" in out


def test_main_fails_when_requests_error(lt, capsys) -> None:
    code = lt.main(["--path", "/health", "--requests", "3"], transport=httpx.ASGITransport(app=failing_app))
    assert code == 1
    assert "FAIL" in capsys.readouterr().out


def test_main_tests_health_by_default(lt, capsys) -> None:
    app = InFlightApp()
    assert lt.main(["--requests", "2"], transport=httpx.ASGITransport(app=app)) == 0
    assert app.paths == ["/health", "/health"]
