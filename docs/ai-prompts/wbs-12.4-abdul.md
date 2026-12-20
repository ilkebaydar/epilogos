# AI log — wbs-12.4-abdul
Member: Abdul Akhundzada · WBS: 12.4 · PR: (added when opened)

**Roles in this work**
- Abdul: directed the work; reviews the result; approves every commit, push and PR.
- Claude Code agent: reviewed the auth, sharing, crypto and masking code and wrote the two tests.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt** (the first sentence is WBS-7.1, see `wbs-7.1-spoken-secrets.md`):
> There's an issue regarding WBS-7.1. Fix that issue and commit accordingly.
> Then, check if there's anything I should do according to the plan and do it if that so.

**Result:** The open activity was WBS-12.4, "Security checks and data fixes". Two new checks:
- `tests/security/test_full_run_leaks.py`: processing (with one failed attempt whose error quotes a
  secret), review, Jira connection and export on PostgreSQL; then every row of every table, every
  log record, the LLM request and the Jira issue are scanned for the spoken secrets and the token.
- `tests/security/test_route_access.py`: every API route, read from the app: 401 without a login,
  403 for Admin routes, the same 404 for a stranger's meeting and a missing one, 403 for a
  Viewer's write.

`tests/security/`: 93 passed. The review found no access bug.
**Kept / changed / rejected:**
- Both tests were checked against broken code: the leak scan fails with the masking from before
  issue #58, the route test fails when an endpoint loses its `get_meeting_for_user` call.
- The first version read `app.routes`, which lists no included routes in this FastAPI version, so
  nothing was tested; a guard assertion caught it. It reads the OpenAPI paths now.
- Found, not fixed here (`app/workers/runners.py` is Yunus's): masking runs per segment, so a cue
  at the end of one segment and its value at the start of the next ("The password is" / "hunter2")
  are not masked.

## Token usage

(One row per session, copied from `/usage` before the PR is opened.)

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
