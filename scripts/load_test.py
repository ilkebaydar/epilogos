"""Simple load test for NFR-06 (Enes, WBS-12.3).

NFR-06: API requests that do not start processing respond in under 500 ms for 95 % of requests.
Sends a fixed number of GET requests to each path with bounded concurrency, then reports p50, p95
and the maximum per path and overall. Exit code 0 = NFR-06 met, 1 = not met.

    python scripts/load_test.py --base-url http://localhost:8000 --path /health --path /login

Only use paths that do not start processing (no uploads, no re-submits).
"""

import argparse
import asyncio
import math
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass

import httpx

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_PATHS = ("/health",)
LIMIT_MS = 500.0


@dataclass(frozen=True)
class Sample:
    path: str
    status: int | None  # None = no response (connection error, timeout)
    ms: float


@dataclass(frozen=True)
class Summary:
    count: int
    errors: int
    p50_ms: float
    p95_ms: float
    max_ms: float


def percentile(values: Sequence[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value with at least p % of the values at or below."""
    if not values:
        raise ValueError("percentile of no values")
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def is_error(sample: Sample) -> bool:
    return sample.status is None or sample.status >= 400


def summarize(samples: Sequence[Sample]) -> Summary:
    times = [s.ms for s in samples]
    return Summary(
        count=len(samples),
        errors=sum(1 for s in samples if is_error(s)),
        p50_ms=percentile(times, 50),
        p95_ms=percentile(times, 95),
        max_ms=max(times),
    )


def meets_nfr06(summary: Summary, limit_ms: float = LIMIT_MS) -> bool:
    """95 % of requests strictly under the limit, and no failed request."""
    return summary.errors == 0 and summary.p95_ms < limit_ms


async def _timed_get(client: httpx.AsyncClient, path: str, gate: asyncio.Semaphore) -> Sample:
    async with gate:
        start = time.perf_counter()
        try:
            response = await client.get(path)
            status: int | None = response.status_code
        except httpx.HTTPError:
            status = None
        return Sample(path=path, status=status, ms=(time.perf_counter() - start) * 1000)


async def run_load(
    client: httpx.AsyncClient,
    paths: Sequence[str],
    *,
    requests_per_path: int,
    concurrency: int,
) -> list[Sample]:
    """Send `requests_per_path` GETs to every path, at most `concurrency` at a time."""
    gate = asyncio.Semaphore(concurrency)
    jobs = [_timed_get(client, path, gate) for path in paths for _ in range(requests_per_path)]
    return list(await asyncio.gather(*jobs))


def _row(name: str, summary: Summary) -> str:
    return (
        f"{name:<32} {summary.count:>6} {summary.errors:>6} "
        f"{summary.p50_ms:>9.1f} {summary.p95_ms:>9.1f} {summary.max_ms:>9.1f}"
    )


def report(samples: Sequence[Sample], paths: Sequence[str], limit_ms: float) -> bool:
    print(f"{'path':<32} {'count':>6} {'errors':>6} {'p50 ms':>9} {'p95 ms':>9} {'max ms':>9}")
    for path in paths:
        print(_row(path, summarize([s for s in samples if s.path == path])))
    overall = summarize(samples)
    print(_row("all", overall))
    ok = meets_nfr06(overall, limit_ms)
    verdict = "PASS" if ok else "FAIL"
    print(f"NFR-06 {verdict}: p95 {overall.p95_ms:.1f} ms (limit < {limit_ms:.0f} ms), "
          f"{overall.errors} failed request(s)")
    return ok


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NFR-06 load test (p95 under 500 ms).")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--path", action="append", dest="paths",
                        help="GET path to test; repeat for several (default: /health)")
    parser.add_argument("--requests", type=int, default=200, help="requests per path")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--limit-ms", type=float, default=LIMIT_MS)
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds per request")
    args = parser.parse_args(argv)
    if args.requests < 1 or args.concurrency < 1:
        parser.error("--requests and --concurrency must be at least 1")
    args.paths = args.paths or list(DEFAULT_PATHS)
    return args


async def _main(args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None) -> bool:
    async with httpx.AsyncClient(
        base_url=args.base_url, timeout=args.timeout, transport=transport
    ) as client:
        samples = await run_load(
            client, args.paths, requests_per_path=args.requests, concurrency=args.concurrency
        )
    return report(samples, args.paths, args.limit_ms)


def main(
    argv: Sequence[str] | None = None, *, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    args = parse_args(argv)
    return 0 if asyncio.run(_main(args, transport)) else 1


if __name__ == "__main__":
    sys.exit(main())
