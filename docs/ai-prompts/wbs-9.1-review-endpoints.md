# AI log — wbs-9.1-review-endpoints
Member: Muhammed Yunus Doğru · WBS: 9.1 · PR: <link when opened>

**Roles in this work**
- Yunus: directed the work; reviewed every result; approved every commit, push, PR, review and merge.
- Claude Code agent: wrote the code and the tests, ran the checks, wrote descriptive commit
  messages and presented each step to Yunus for approval.
- Gemini (Antigravity CLI): second-opinion code review.

## Prompts

### P1 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt (the part for this branch; steps 0–2 were PR #22 and WBS-3.3):**
> 3. WBS-9.1: new branch feat/wbs-9.1-review-endpoints from project-template. The review and
>    approval endpoints from CONTRACTS, test-first. Check what Abdul's PR #48 page calls and
>    make sure every call matches. Push and open the PR, reviewers drakhundov and ilkebaydar.
>
> For this session: you may commit locally as Yunus Doğru without asking me each time. Ask me
> only before every push, PR, approve or merge, and show me the commit list then. No AI lines in
> commits or PRs. Keep the AI logs and token rows as before (read ccusage yourself).

**Result:** The agent read CONTRACTS §2.6/§2.8, FR-21 and FR-25–FR-28, AC-18–AC-20, AC-39, AC-51
and AC-52, and what `review.js` in #48 sends and expects: only changed fields, `null` clears a
field, all three actions answer `ActionItemOut`, 409 for an exported item, approve on a rejected
item, a stable order. Test-first (19 integration tests red, then green; one unit test had a wrong
length and was corrected in the feat commit): `app/schemas/items.py` (`ActionItemOut`,
`DecisionOut`, `ActionItemUpdate` with `changes()`) and `app/api/items.py` (lists by id; PATCH,
approve, reject with a row lock; Viewers 403; someone else's item is the same 404 as a missing
one; `exported` → 409; an edit that changes an approved item sets it to pending). Title,
description and assignee name go through `mask_text`; Jira account ids and issue keys are checked
against their format instead, because masking could change an id. Then #48 was merged with this
branch and WBS-3.3 in a throwaway worktree: Abdul's 43 page tests pass, and the review tab was
clicked through in headless Edge against the real API on PostgreSQL (load, priority PATCH,
approve, edit an approved item → pending with the e-mail masked, reject then approve, reload).
**Kept / changed / rejected:** Kept.

### P2 — 2026-12-19 · Antigravity CLI (Gemini), second-opinion code review
**Prompt (command):**
> `agy -p "Read the whole file <scratchpad>\gemini\review-9.1.md with your file-reading tool and carry out the task it describes. Do not read any other file." --add-dir <scratchpad>\gemini --mode plan --output-format json --print-timeout 10m`

**Prompt (task file, word for word, the diff of `app/` and `tests/` omitted):**
> You are reviewing a pull request for a FastAPI + SQLAlchemy 2.0 async + PostgreSQL 16 project (Python 3.11).
> Review ONLY the code in this file. Do not read any other file.
>
> Context (contract, fixed by the team):
> - GET /api/meetings/{id}/items -> list[ActionItemOut]; GET /api/meetings/{id}/decisions -> list[DecisionOut]. Anyone who can open the meeting (owner, shared user, Admin) may read.
> - PATCH /api/items/{id} (body ActionItemUpdate, every field optional, only sent fields change, explicit null clears an optional field), POST /api/items/{id}/approve, POST /api/items/{id}/reject; all three answer the updated ActionItemOut.
> - Rules: Viewers get 403 on changes (FR-05); an item of a meeting the user may not open answers the same 404 as a missing item (FR-44); an "exported" item is final (409); approve also works on a "rejected" item; editing an "approved" item resets it to "pending" (FR-27); every edited free-text field passes mask_text before it is saved (FR-21); decisions are never approved or exported (FR-28).
> - get_meeting_for_user(db, meeting_id, user, write=True) returns the meeting, raises 404 if the user may not open it, and 403 for Viewers.
> - The Jira export (another module) sets state "exported" and jira_issue_key on approved items.
> - The UI (review.js) sends only changed fields, null to clear assignee/parent, serialises requests per item, reloads on 404/409.
> - Tests: tests/integration run on PostgreSQL with a per-test rolled-back transaction (savepoints); tests/unit use no DB.
>
> Find real problems only: correctness bugs, authorization leaks, race conditions, wrong state transitions, masking gaps (unmasked text stored), validation gaps or over-strict validation that would break the UI, contract mismatches, missing test cases for important behaviour. For each finding give: file, line or snippet, why it is wrong, and a concrete fix. If something is fine, do not list it. Answer in English, at most 15 findings, most severe first.

**Result:** 5 findings. (1) The row was locked before the access check, so anyone could hold a
lock on someone else's item (and a waiting request hints that the id exists). (2) Masking can make
`assignee_name` longer than its 255-character column → 500. (3) A new assignee name sent without a
Jira user kept the old Jira user, so the export would assign the previous person. (4) A blank
parent key or Jira user gave 422 instead of clearing the field. (5) Missing tests: Viewers who
cannot open the meeting, access before the exported check, Admin reads, editing a rejected item,
401 on PATCH and reject, the pending state after a reload.
**Kept / changed / rejected:** All five accepted, tests first (3 red, then green). (2): only
`assignee_name` has a length limit (`title` and `description` are `text` columns), so the check is
on that field after masking (422). (3): only a new name without a Jira user drops the old one; a
Jira user without a name stays allowed, because the page shows it as "Jira user".

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | Muhammed Yunus Doğru | 9.1 | Claude Code / claude-opus-5-5 | 70 | 29187 | 11464496 / 50284 | $3.28 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-19 09:24 (UTC+3) minus the 09:15 reading (total 86321578 − 74777541 = 11544037); the 9.1 work before 09:15 is counted in wbs-3.3-job-status.md | #54 |
| 2026-12-19 | Muhammed Yunus Doğru | 9.1 | Antigravity CLI / Gemini (default model) | 25614 | 44024 (thinking_tokens 40771; total_tokens 69638) | 15701 / n/a | Google AI Pro plan | `usage` field of the `agy` JSON output (P2) | #54 |
