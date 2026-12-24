# AI log — wbs-12.4-upload-guard
Member: Abdul Akhundzada · WBS: 12.4 · PR: https://github.com/ilkebaydar/epilogos/pull/84

**Roles in this work**
- Abdul: found the problem in the review of PR #26 (18 Dec) and took it on; approved the plan;
  reviews the result; approves every commit, push and PR.
- Claude Code agent: confirmed the problem on the app, wrote the plan, the tests and the change.

## Prompts

### P1 — 2026-12-22 · Claude Code (claude-opus-5-6)
**Prompts:**
> Do I need to implement upload protection?

> I think it was mentioned in some PR and they might have referenced me.

> OK, then, fix it. What was the issue?

**Result:** The problem: FastAPI reads the whole body before the endpoint checks the login and the
size. An 8 MB upload without a login was written to a temporary file in full before the 401, and an
8 MB login request was held in memory.
- New `app/api/upload_guard.py`: `POST /api/meetings` without a valid token gets 401, and a declared
  size over the limit gets 413, both before the body is read.
- `max_body_size` on the routes counts the bytes that arrive: the upload limit plus 1 MiB for the
  form on the upload route, 1 MiB on all other API routes (`app/main.py`, `app/api/meetings.py`).
- Tests first, seen failing: `tests/unit/test_upload_guard.py` counts the bytes the app takes.
- Checked with uvicorn and curl (limit 1 MB): 30 MB without a login → 401, nothing written; 30 MB
  with a login → 413, nothing written; the same without a declared size → 413 after about 2 MB.

**Kept / changed / rejected:**
- An earlier AI-written draft from 21 Dec, never committed, had the same idea with its own byte
  counting and covered only the upload. Its test cases were reused; the counting was replaced by
  FastAPI's own setting, which needs `fastapi>=0.164.0`.
- Rejected: one limit for the whole app. It turned the 401 of a large upload into a 413.
- Not covered: a Viewer or a just-deleted user with a valid token is refused only after the upload;
  the number of uploads per user is not limited; an accepted file briefly needs twice its size.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-22 | Abdul Akhundzada | 12.4 | Claude Code / claude-opus-5-6 | see `wbs-7.1-split-secrets.md` | — | — | — | shared session with #82, recorded once there | #84 |
