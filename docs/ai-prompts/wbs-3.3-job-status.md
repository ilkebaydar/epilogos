# AI log — wbs-3.3-job-status
Member: Muhammed Yunus Doğru · WBS: 3.3 · PR: <link when opened>

## Prompts

### P1 — 2026-12-11 · Claude Code (claude-opus-5-5)
**Prompt:**
> Start WBS-3.3 on a new branch feat/wbs-3.3-job-status from origin/project-template, test-first. Don't push or open the PR until PR #6 is merged; then rebase and ask me.

**Result:** The agent checked the dependencies first. Nothing it needs from teammates was pushed yet:
the models (Abdul, WBS-1.1), `get_current_user` / `get_meeting_for_user` (Abdul, WBS-1.2) and
`queue_position` (Enes). It stopped and asked how to go on. Answer: "Pure parts now", so the routers
and DB queries are not written until the models land, and there are no stubs in files other people own.
Built test-first: `JobStatusOut` (`app/schemas/jobs.py`) and `MeetingOut` (`app/schemas/meetings.py`)
with the fields of the updated CONTRACTS §2.8. `from_job` / `from_meeting` build the responses from a
row plus the values the queries will join in.
- Times are sent in UTC. A naive datetime is rejected.
- The status must be one of the contract's job statuses.
- `checkpoints` are listed in pipeline order. An unknown stage is rejected.
- `queue_position` is None unless the job is queued. Changed later (CONTRACTS now says it is
  1-based and counts only waiting jobs): the value from `queue_position(db, job)` is passed through,
  so an interrupted job that waits after a restart keeps its position, and values below 1 are rejected.
- `has_recording` means the `original` media file is still stored.
- The counts cannot be negative.

The tests use plain objects with the contract's column names in place of the missing models.
**Kept / changed / rejected:** Kept.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-11 | Muhammed Yunus Doğru | 3.3 | Claude Code / claude-opus-5-5 | … | … | … | … | `npx ccusage@latest session` (same session `35f57e4d` as WBS-3.1 and 11.1: write only the usage after the 11.1 reading) | #… |
