# AI log — wbs-1.2-auth
Member: Abdul Akhundzada · WBS: 1.2 · PR: https://github.com/ilkebaydar/epilogos/pull/25

**Roles in this work**
- Abdul: directed the work and its order; reviewed every result; approved every commit, push and
  PR.
- Claude Code agent: read the pages that call these endpoints, wrote the tests and the
  implementation, and presented each step to Abdul for approval.

## Prompts

### P1 — 2026-12-12 · Claude Code (claude-opus-5-5)
**Prompt:**
> Finish #4 and PR #2 and #4. They should have no AI-related logs or prompt markdown files. After that, do #3.

**Result:** (#2 and #4 are WBS-7.1 and WBS-1.3, see their logs.) For WBS-1.2: read
`app/static/js/{api,login,admin_users,share_dialog,ui}.js` to match the status codes and shapes the
pages expect (one generic login error, `detail` shown for register/role/share errors, 404 for an
unknown share e-mail). Branch `feat/wbs-1.2-auth` from `project-template` after #17 was merged.
**Kept / changed / rejected:** The "no AI logs" part was withdrawn later: a reviewer confirmed that
the per-branch log is required and fine (see P2).

### P2 — 2026-12-12 · Claude Code (claude-opus-5-5)
**Prompt:**
> Now, finish everything you can do right off with the current state, then tell me what's ready for PR.

**Result:** Test-first (commit `test(WBS-1.2)`): JWT unit tests, API tests for register / login /
refresh / logout / me and the Admin user API, and cross-user security tests for
`get_meeting_for_user` and sharing (NFR-18). Then `security.py` (HS256 tokens with `type`, `jti`;
strict `SECRET_KEY` of at least 32 characters), `schemas/auth.py`, `deps.py`
(`get_current_user` from Bearer header or cookie, role read from the DB on every request;
`require_role`; `get_meeting_for_user` answering 404 for every meeting the user cannot see and 403
only to Viewers who can see it; `require_owner_or_admin`), `auth.py` (httpOnly SameSite=Lax
cookies, refresh cookie limited to `/api/auth`, Secure in production, dummy bcrypt check for
unknown e-mails), `users.py` (the last Admin cannot be demoted), `shares.py`.
**Kept / changed / rejected:** Kept. A `MissingGreenlet` error came from a test helper reading an
expired ORM object; fixed in the helper with a plain query. A `ruff format tests` run reformatted
teammates' files by mistake; reverted before any commit.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | Abdul Akhundzada | 1.2 | Claude Code / claude-opus-5-5 | ≈0 (7.0k → 7.0k) | ≈36.4k | ≈9.3m / ≈46.5k | ≈$2.97 (est.) | ≈ difference of rounded `/usage` readings (start of WBS-1.2 → PR) | #25 |
| 2026-12-12 | Abdul Akhundzada | 1.2 | Claude Code / claude-haiku-5-5 | 0 | 0 | 0 / 0 | $0 | ≈ difference of rounded `/usage` readings | #25 |
