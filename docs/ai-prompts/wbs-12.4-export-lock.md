# AI log — wbs-12.4-export-lock
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `fix/wbs-12.4-export-lock` · PR: <#>

Planned: W9 (2026-12-21) · Delivered: <date of the PR>

Follow-up to PR #50 and to my review of #54, where I wrote: "the export does not lock the items it
exports... I'll lock the approved rows in `export_service` in a separate PR."

## Prompts

### P1 — 2026-12-19 · Claude Code (claude-opus-5-5) · design choice
**Prompt:**
> önce şimdiye kadarki işler ve yapacağımızı belirten bir mesaj yazalım özelden atacağım arkadaşlara, ardından export lock fix'i için yeni branch açalım

**Result:** The AI created the branch from `origin/project-template` and proposed two designs:
1. Lock the approved rows for the whole export. Every edit on the review page (which takes the same
   row lock since #54) would then wait for all Jira calls, several seconds per item with retries.
2. Hold no lock during the Jira call. Afterwards, read the row again with `SELECT … FOR UPDATE`
   and mark it `exported` only if it is still approved with the text that was sent.

The AI recommended option 2.
**Kept / changed / rejected:** Chose option 2.

### P2 — 2026-12-19 · Claude Code (claude-opus-5-5) · implementation
**Prompt:**
> tamam, önerdiğin yaklaşımla lock fix'e başla

**Result:** Test-first. The AI wrote 6 unit tests and 3 PostgreSQL integration tests, and all 9
failed for the expected reasons. It then changed `export_service.py`. After each Jira call, the
item's row is read again with `FOR UPDATE` and `populate_existing`, so the in-memory object gets
the current values. The lock is held until the commit that marks the item exported.
- **Still approved, same title, description, priority, Jira user and parent:** marked `exported`,
  as before.
- **Edited (now `pending`), or edited and approved again:** not marked exported. The edit is kept.
  The result is `failed`, and the message names the Jira issue that has the old text so the user
  can delete it. The item gets a new `export_ref`, so the next export creates a new issue instead
  of finding the old one by its `epilogos-<export_ref>` label (FR-35).
- **Deleted during the export:** `failed`, naming the created issue.
- **Exported by a parallel export:** `already_exported` with that export's key.

Items passed in through the `items=` test seam of `app/api/jira.py` (not from the DB) skip the
re-read, so the existing tests are unchanged. The review page (#48) needs no change: it already
shows the `error` of each failed item.
**Kept / changed / rejected:** <to fill after review>

## Files changed in this branch

| File | Change |
|---|---|
| `app/services/export_service.py` | Re-reads each exported item under a row lock (`_reload_for_update`, `_recheck_under_lock`). A changed, deleted or already exported item is never overwritten with `exported`. |
| `tests/unit/test_export_service.py` | 6 new tests: unchanged item re-read and exported; set back to pending; edited and approved again; deleted; exported by a parallel export; one changed item does not stop the others. |
| `tests/integration/test_export_service.py` | New, PostgreSQL. The statement log shows `FOR UPDATE` on `action_items`. An edit made during the Jira call (an UPDATE that bypasses the session's objects) is kept, and the item is not exported. |
| `docs/ai-prompts/wbs-12.4-export-lock.md` | This log. |

## Test results (2026-12-19, local, PostgreSQL 16 from `docker compose up -d postgres`)

| Command | Result |
|---|---|
| `ruff check .` | All checks passed |
| new tests before the fix | 9 failed (no `_reload_for_update`, no `FOR UPDATE`, changed items marked exported) |
| `pytest tests/unit/test_export_service.py tests/integration/test_export_service.py tests/unit/test_jira.py` | 25 passed; `export_service.py` coverage 100% |
| `pytest` (whole suite) | 953 passed, 26 skipped, 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only (`bash` resolves to the WSL launcher); passes on Linux CI, not related to this change |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | <input> | <output> | <read> / <write> | <$> (<% of 5h limit, % weekly from `/usage`>) | `npx ccusage@latest session` (session `bac4d8c3`) & `/usage` | <#> |

The same session also covered the #50 review follow-up (logged in `wbs-12.4-ai-jira-fixes.md`)
and the reviews of #20, #26, #54, #55, #56 and issues #51, #52, #58. Subtract the #50 row's figures
so this row counts only the work after it.
