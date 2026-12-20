"""Simple load test for NFR-06 (Enes, WBS-12.3).

NFR-06: API requests that do not start processing respond in under 500 ms for 95 % of requests.
Sends a fixed number of GET requests to each path with bounded concurrency, then reports p50, p95
and the maximum per path and overall. Exit code 0 = NFR-06 met, 1 = not met.

    python scripts/load_test.py --base-url http://localhost:8000 --path /health --path /login

API mode (``--api``) measures the main endpoints behind authentication:

    python scripts/load_test.py --api --out-md nfr06.md --out-json nfr06.json

It registers a new Member account with a random password (never printed or written) and times
``--logins`` logins (bcrypt, in the NFR-06 scope). Then it uploads a one-second WAV as the set-up
meeting (``--no-meeting`` skips it), so the meeting paths have an id. The upload and its
processing are set-up only and are not measured. Every path is tried once first: one that answers
404 or 405 is not built yet and is listed as not available instead of failing the run. The
set-up meeting is deleted at the end. The account stays: there is no endpoint to delete it.

Only use paths that do not start processing (no uploads, no re-submits).
"""

import argparse
import asyncio
import io
import json
import math
import secrets
import sys
import time
import wave
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

DEFAULT_BASE_URL = "http://localhost:8000"
DEFAULT_PATHS = ("/health",)
LIMIT_MS = 500.0
LOGIN = "POST /api/auth/login"
NOT_BUILT = (404, 405)  # the path is not built yet (or not merged): not measured
API_PATHS = ("/api/auth/me", "/api/meetings")  # a Member account: no Admin-only paths
MEETING_PATHS = (
    "/api/meetings/{id}",
    "/api/meetings/{id}/job",
    "/api/meetings/{id}/transcript",
    "/api/meetings/{id}/shares",
    "/api/meetings/{id}/items",
    "/api/meetings/{id}/decisions",
)


@dataclass(frozen=True)
class Account:
    email: str
    password: str

    def __repr__(self) -> str:  # never show the password
        return f"Account(email={self.email!r})"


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


def api_paths(meeting_id: str | None) -> list[str]:
    """The GET paths of API mode; the meeting paths only when there is a meeting."""
    paths = list(API_PATHS)
    if meeting_id is not None:
        paths += [p.format(id=meeting_id) for p in MEETING_PATHS]
    return paths


async def probe(client: httpx.AsyncClient, paths: Sequence[str]) -> tuple[list[str], list[str]]:
    """Try every path once: (paths to measure, paths not available yet)."""
    available: list[str] = []
    missing: list[str] = []
    for path in paths:
        try:
            status = (await client.get(path)).status_code
        except httpx.HTTPError:
            status = None
        (missing if status in NOT_BUILT else available).append(path)
    return available, missing


async def create_account(client: httpx.AsyncClient) -> Account:
    """A new Member account for this run (FR-01: registration always gives a Member)."""
    account = Account(
        email=f"load-test-{secrets.token_hex(6)}@example.com",
        password=secrets.token_urlsafe(18),
    )
    response = await client.post(
        "/api/auth/register", json={"email": account.email, "password": account.password}
    )
    response.raise_for_status()
    return account


async def _timed_login(
    client: httpx.AsyncClient, account: Account, gate: asyncio.Semaphore
) -> tuple[Sample, str | None]:
    async with gate:
        start = time.perf_counter()
        token: str | None = None
        try:
            response = await client.post(
                "/api/auth/login", json={"email": account.email, "password": account.password}
            )
            status: int | None = response.status_code
            if status == 200:
                token = response.json().get("access_token")
        except httpx.HTTPError:
            status = None
        return Sample(path=LOGIN, status=status, ms=(time.perf_counter() - start) * 1000), token


async def time_logins(
    client: httpx.AsyncClient, account: Account, *, count: int, concurrency: int
) -> tuple[list[Sample], str | None]:
    """`count` logins, at most `concurrency` at a time: their samples and one access token."""
    gate = asyncio.Semaphore(concurrency)
    results = await asyncio.gather(*(_timed_login(client, account, gate) for _ in range(count)))
    token = next((t for _, t in results if t), None)
    return [s for s, _ in results], token


def _one_second_wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(b"\x00\x00" * 16_000)
    return buffer.getvalue()


async def create_meeting(client: httpx.AsyncClient) -> str:
    """Upload a one-second WAV (set-up, not measured); returns the meeting id."""
    response = await client.post(
        "/api/meetings",
        files={"file": ("load-test.wav", _one_second_wav(), "audio/wav")},
        data={"title": "NFR-06 load test"},
    )
    response.raise_for_status()
    return response.json()["id"]


def _row(name: str, summary: Summary) -> str:
    return (
        f"{name:<40} {summary.count:>6} {summary.errors:>6} "
        f"{summary.p50_ms:>9.1f} {summary.p95_ms:>9.1f} {summary.max_ms:>9.1f}"
    )


def _groups(samples: Sequence[Sample], paths: Sequence[str]) -> dict[str, Summary]:
    names = [p for p in paths if any(s.path == p for s in samples)]
    return {p: summarize([s for s in samples if s.path == p]) for p in names}


def report(
    samples: Sequence[Sample],
    paths: Sequence[str],
    limit_ms: float,
    missing: Sequence[str] = (),
) -> bool:
    print(f"{'path':<40} {'count':>6} {'errors':>6} {'p50 ms':>9} {'p95 ms':>9} {'max ms':>9}")
    for path, summary in _groups(samples, paths).items():
        print(_row(path, summary))
    overall = summarize(samples)
    print(_row("all", overall))
    ok = meets_nfr06(overall, limit_ms)
    verdict = "PASS" if ok else "FAIL"
    print(f"NFR-06 {verdict}: p95 {overall.p95_ms:.1f} ms (limit < {limit_ms:.0f} ms), "
          f"{overall.errors} failed request(s)")
    for path in missing:
        print(f"not available yet (404/405, not measured): {path}")
    return ok


def markdown(
    samples: Sequence[Sample], paths: Sequence[str], limit_ms: float, missing: Sequence[str]
) -> str:
    overall = summarize(samples)
    lines = [
        f"NFR-06: p95 under {limit_ms:.0f} ms and no failed request.",
        "",
        "| path | requests | errors | p50 ms | p95 ms | max ms | result |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    groups = {**_groups(samples, paths), "all": overall}
    for name, s in groups.items():
        verdict = "PASS" if meets_nfr06(s, limit_ms) else "FAIL"
        lines.append(
            f"| {name} | {s.count} | {s.errors} | {s.p50_ms:.1f} | {s.p95_ms:.1f} "
            f"| {s.max_ms:.1f} | {verdict} |"
        )
    if missing:
        lines += ["", "Not available yet (404/405, not measured): " + ", ".join(missing)]
    return "\n".join(lines) + "\n"


def as_json(
    samples: Sequence[Sample], paths: Sequence[str], limit_ms: float, missing: Sequence[str]
) -> str:
    overall = summarize(samples)
    data = {
        "limit_ms": limit_ms,
        "passed": meets_nfr06(overall, limit_ms),
        "overall": asdict(overall),
        "paths": {p: asdict(s) for p, s in _groups(samples, paths).items()},
        "not_available": list(missing),
    }
    return json.dumps(data, indent=2) + "\n"


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="NFR-06 load test (p95 under 500 ms).")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--path", action="append", dest="paths",
                        help="GET path to test; repeat for several (default: /health)")
    parser.add_argument("--requests", type=int, default=200, help="requests per path")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--limit-ms", type=float, default=LIMIT_MS)
    parser.add_argument("--timeout", type=float, default=10.0, help="seconds per request")
    parser.add_argument("--api", action="store_true",
                        help="register an account, log in and measure the main API paths")
    parser.add_argument("--logins", type=int, default=20, help="timed logins in API mode")
    parser.add_argument("--no-meeting", action="store_true",
                        help="API mode without the set-up meeting (no meeting paths)")
    parser.add_argument("--out-md", type=Path, help="also write the report as Markdown")
    parser.add_argument("--out-json", type=Path, help="also write the report as JSON")
    args = parser.parse_args(argv)
    if args.requests < 1 or args.concurrency < 1 or args.logins < 1:
        parser.error("--requests, --concurrency and --logins must be at least 1")
    args.paths = args.paths or list(DEFAULT_PATHS)
    return args


async def _api_load(
    client: httpx.AsyncClient, args: argparse.Namespace
) -> tuple[list[Sample], list[str], list[str]]:
    """API mode: (samples, measured paths in order, paths not available)."""
    account = await create_account(client)
    login_samples, token = await time_logins(
        client, account, count=args.logins, concurrency=args.concurrency
    )
    if token is None:
        raise SystemExit("no login succeeded: cannot measure the API paths")
    client.headers["Authorization"] = f"Bearer {token}"
    meeting_id = None if args.no_meeting else await create_meeting(client)
    try:
        available, missing = await probe(client, api_paths(meeting_id))
        samples = await run_load(
            client, available, requests_per_path=args.requests, concurrency=args.concurrency
        )
    finally:
        if meeting_id is not None:
            try:
                (await client.delete(f"/api/meetings/{meeting_id}")).raise_for_status()
            except httpx.HTTPError:
                print(f"could not delete the set-up meeting {meeting_id}; delete it by hand")
    return login_samples + samples, [LOGIN, *available], missing


async def _main(args: argparse.Namespace, transport: httpx.AsyncBaseTransport | None) -> bool:
    async with httpx.AsyncClient(
        base_url=args.base_url, timeout=args.timeout, transport=transport
    ) as client:
        if args.api:
            samples, paths, missing = await _api_load(client, args)
        else:
            paths, missing = list(args.paths), []
            samples = await run_load(
                client, paths, requests_per_path=args.requests, concurrency=args.concurrency
            )
    if args.out_md:
        args.out_md.write_text(markdown(samples, paths, args.limit_ms, missing))
    if args.out_json:
        args.out_json.write_text(as_json(samples, paths, args.limit_ms, missing))
    return report(samples, paths, args.limit_ms, missing)


def main(
    argv: Sequence[str] | None = None, *, transport: httpx.AsyncBaseTransport | None = None
) -> int:
    args = parse_args(argv)
    return 0 if asyncio.run(_main(args, transport)) else 1


if __name__ == "__main__":
    sys.exit(main())
