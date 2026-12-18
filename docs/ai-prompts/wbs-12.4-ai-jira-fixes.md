# AI log — wbs-12.4-ai-jira-fixes
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `feat/wbs-12.4-ai-jira-fixes` · PR: [#50](https://github.com/ilkebaydar/epilogos/pull/50)

Planned: W9 (2026-12-21) · Delivered: <date of the PR>

## Prompts

### P1 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt:**
> Read wbs-brief.md completely and check the current state of origin/project-template.
>
> Strict Rules for this session:
>
> Do NOT run git commit or git push. Leave all changes uncommitted in the working tree so I can review diffs and commit manually.
>
> Single WBS, Dedicated Branch: Work ONLY on WBS-12.4 on a new branch feat/wbs-12.4-ai-jira-fixes created from origin/project-template.
>
> File Ownership: Edit ONLY the files I own (app/services/llm_client.py, app/schemas/extraction.py, app/pipeline/prompts/, app/pipeline/extract.py, app/services/jira_client.py, app/api/jira.py, app/services/export_service.py, app/templates/admin_jira.html, app/static/js/admin_jira.js, and their unit tests). Do NOT touch teammates' files.
>
> Token/Prompt Logging: Before stopping, remind me to log the exact prompts and token usage in docs/ai-prompts/wbs-12.4-ai-jira-fixes.md.
>
> Task (WBS-12.4 — Inference / Extraction / Jira Audit, Fixes & Demo Script):
>
> Run git fetch --all --prune, verify git status is clean, and create branch feat/wbs-12.4-ai-jira-fixes from origin/project-template.
>
> Run ruff check . and pytest tests/unit to establish the baseline.
>
> Audit all my files listed above against docs/CONTRACTS.md (in the current branch) and RequirementsSpec.md (read directly via git show origin/docs/requirement-analysis:docs/RequirementsSpec.md — check FR-21–FR-24, FR-29–FR-36, NFR-04, NFR-19). Fix any bugs, contract mismatches, edge cases, or lint/test issues found in my files.
>
> Create a concise, step-by-step demo script (docs/demo-script.md) detailing who clicks what from login → upload → progress → transcript → review → Jira sandbox export (including fallback steps if a cloud API or Jira rate limit hits).
>
> Re-run ruff check . and pytest and stop immediately for my review, summarizing every modified/created file.

**Result:** Baseline green (ruff clean, 402 passed / 25 skipped). The audit found these problems in my files:
- `jira_client`: if the duplicate check (JQL label search) hit a 429, a 5xx or a network error, it went on and created the issue anyway, so a retry could make a duplicate (FR-35).
- `jira_client`: it called the removed `/rest/api/3/search` endpoint first.
- `jira_client`: the sub-task type was hard-coded to `"Sub-task"`. Team-managed projects call it `"Subtask"`, so AC-47 would fail in the sandbox.
- `jira_client`: multi-line or long titles broke Jira's 255-character, single-line summary.
- `llm_client`: provider 5xx and connection errors were not retried.
- `api/jira.py`: a missing `JIRA_ENCRYPTION_KEY` gave an unhandled 500. The dead crypto fallback also derived a key from `SECRET_KEY`.
- `extract` and `export_service`: dead masking fallbacks, and the LLM input was not re-masked as a second safety layer (NFR-04).
- Prompt: transcript-tag escaping missed variants such as `</transcript >` (NFR-19).
- `export_service`: one unexpected error stopped the whole export (FR-36).

The AI wrote failing tests first, then the fixes, and ruff and the tests passed. It also drafted a demo script.
**Kept / changed / rejected:** Kept all code and test changes after review. Rejected writing `docs/demo-script.md` into the repo: I saved the demo script locally to share with the team first.

### P2 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt:**
> I saved the demo script locally to share with the team first, so skip creating docs/demo-scripts.md in the repo for now. Continue with the remaining steps:
>
> Re-run ruff check . and pytest tests/unit.
>
> Create docs/ai-prompts/wbs-12.4-ai-jira-fixes.md with a summary of the key prompts used in this session, the modified/created files, and a placeholder line for token usage / estimated time saved so I can fill it in manually.
>
> Do NOT commit or push. Summarize all modified/created files and stop for my review.

**Result:** Re-ran checks (ruff clean, 417 passed / 25 skipped in `tests/unit`); created this log.
**Kept / changed / rejected:** Kept.

### P3 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt:**
> Docker is now running. Run pytest tests/integration tests/security (especially tests/security/test_jira_token_storage.py), fix any issue only if it is in my files, and update docs/ai-prompts/wbs-12.4-ai-jira-fixes.md with the test results (removing the "Not run locally" note). Do NOT commit or push.

**Result:** Started the compose Postgres service and ran the database tests: all passed, no fixes needed. Added the results below.
**Kept / changed / rejected:** Kept.

### P4 — 2026-12-19 · Claude Code (claude-opus-5-5) · PR #50 review follow-up
**Prompts:**
> pr#50 ile ilgili gelen comment'i incele

> A'yı yapalım commit ve push yapmadan.

(Option A, as proposed by the AI: fix only the reviewer's second note.)

**Result:** The review on #50 approved the PR with two non-blocking notes:
1. The sub-task type lookup fetches the project once per sub-task.
2. A 401/403 on the duplicate check fails the item without telling the user to check the token.

The AI recommended fixing note 2 now and leaving note 1 for later. It wrote a failing test for 401 and 403 first. Then it added `_auth_hint()` in `jira_client.py`: a 401 or 403 on the duplicate check, and also on issue creation, now tells the Admin to check the API token (and, for 403, the account's access to the project) in `/admin/jira` and run Test connection. These errors are still not retried, no issue is created, and the token is never in the message. The first 403 message did not mention the token and failed the test, so it was reworded.
**Kept / changed / rejected:** Kept the fix for note 2. Note 1 (caching the sub-task type lookup) left for later: it costs one extra GET per sub-task, and `create_issue`'s signature is fixed by CONTRACTS.

## Files changed in this branch

| File | Change |
|---|---|
| `app/services/llm_client.py` | Retry 429 **and** 500/502/503/504 and connection/timeout errors with backoff (Retry-After honoured). Other provider errors such as 400 are raised at once as the OpenAI SDK error. |
| `app/pipeline/extract.py` | Removed the dead `mask_text` fallback (WBS-7.1 is merged). Each transcript line is re-masked before the LLM call (NFR-04, idempotent). |
| `app/pipeline/prompts/extraction.py` | Escapes every variant of the transcript tag (spaces, upper case, attributes, newlines), so speech cannot close the delimiter (NFR-19). |
| `app/services/jira_client.py` | Before creating, the duplicate check must succeed: 429/5xx/network → back off and retry; other errors → `JiraClientError`, never a blind create (FR-35/36). Calls `/search/jql` first and falls back to legacy `/search` on 404/405/410. Looks up the sub-task type by its `subtask` flag (falls back to `"Sub-task"`). Summary is one line of ≤ 255 characters. The description becomes one ADF paragraph per line. A 400 error names the rejected fields (no values). A 401/403 on the duplicate check or on creation tells the Admin to check the token and access in `/admin/jira` (review of #50). |
| `app/services/export_service.py` | Removed the dead masking and model fallbacks. An unexpected error on one item is reported as `failed` with a generic message (only the type is logged). The other items still export. |
| `app/api/jira.py` | Removed the dead crypto, auth, access and model fallbacks, including the key derived from `SECRET_KEY`. Now imports Abdul's merged modules directly. A missing or invalid `JIRA_ENCRYPTION_KEY` gives a clear 500 message (token never echoed). The in-memory stores stay as unit-test seams. |
| `app/templates/admin_jira.html` | Clearer help text: items with a parent issue become sub-tasks of that issue. |
| `tests/unit/test_llm_client.py` | New tests: 503 and connection errors are retried; 400 is not retried. |
| `tests/unit/test_extract.py` | New test: a seeded API key or e-mail never reaches the LLM. The mask-spy test also expects the input line now. |
| `tests/unit/test_extraction.py` | New parametrized test for tag variants. |
| `tests/unit/test_jira_client.py` | Existing tests mock `/search/jql` and the project lookup. New tests: legacy-search fallback, a rate-limited duplicate check, a failing check never creates, sub-task fallback, summary/description format, and the 401/403 hint on the duplicate check (review of #50). |
| `tests/unit/test_export_service.py` | New test: an unexpected per-item error is reported and the export continues. |
| `tests/unit/test_jira.py` | New test: missing encryption key → clear 500; the dropped `_MeetingShareModel` seam is removed from the fixture. |
| `docs/ai-prompts/wbs-12.4-ai-jira-fixes.md` | This log. |

## Test results (2026-12-19, local, PostgreSQL 16 from `docker compose up -d postgres`)

| Command | Result |
|---|---|
| `ruff check .` | All checks passed |
| `pytest tests/unit` | 417 passed, 25 skipped (baseline before the fixes: 402 passed, 25 skipped); 419 passed, 25 skipped after the review fix (P4) |
| `pytest tests/integration tests/security` | 62 passed |
| `pytest tests/security/test_jira_token_storage.py -v` | 3 passed (stored row has no plain token; API responses never return it; no log record contains it) |
| `pytest` (whole suite) | 479 passed, 25 skipped |

No integration or security failures, so no further fixes were needed. The review fix (P4) touched only `jira_client.py` and its unit tests; `ruff check .` still passes.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 194 | 66,599 | 14,117,894 / 193,247 | $5.70 (<% of 5h limit, % weekly from `/usage`>) | `npx ccusage@latest session` (session `bac4d8c3`) & `/usage` | #50 |

The row is the whole session up to P4. At P3 the same session stood at 120 input / 49,950 output / 7,966,335 cache read / 171,572 cache write / $3.97 (14% of 5h limit, 4% weekly). So P4 (the review fix and this log update) added 74 input / 16,649 output / 6,151,559 cache read / 21,675 cache write tokens, $1.73.
