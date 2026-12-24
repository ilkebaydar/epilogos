# AI log — wbs-11.1-progress-counter
Member: Muhammed Yunus Doğru · WBS: 11.1 · Branch: `fix/wbs-11.1-progress-counter` · PR: #105

Planned: code freeze, 24 Dec · Delivered: 2026-12-24

**Roles in this work**
- Yunus: asked for the fix, chose its scope, reviews every result and approves every push and PR.
- Claude Code agent: read İlke's review, wrote the tests first, changed `progress.js` and
  `progress.html`, and ran the browser check.

## Prompts

### P1 — 2026-12-24 · Claude Code (claude-opus-5-5)
**Prompt:**
> One more small fix before the release, as its own PR: İlke commented on #99 or #100 that the
> "running for X" counter on the progress page looks bad (it counts 0, 1, 2… seconds and restarts at
> each stage). Read her comment first. Then change it so it never shows seconds: "Started just now"
> for the first minute, then "Running for N min", refreshed once a minute. Test first, browser check,
> no other change. Branch fix/wbs-11.1-progress-counter, PR to project-template with İlke as reviewer
> (she asked for it) plus Enes; PR number in the AI log before review. Ask me before the push.

İlke's comment (on #99) was about the other line under the stages, "Status refreshed automatically ·
last update 0 s ago", which restarted on every poll. Asked which line to change, Yunus answered
**"Both"**: the card line as in the prompt, and the refresh line as İlke suggested (only "Status
refreshed automatically" while the polls succeed; the age only once the last answer is older than
two polls, 6 s, e.g. "last update 14 s ago, retrying").

**Result:**
- Tests first in `tests/unit/test_ui_polish.py`: 13 failed before the change.
- `progress.js`: `runningText(ms)` gives "Started just now" under one minute and "Running for N min"
  after it, never seconds; `refreshText(ageMs)` gives "Status refreshed automatically" up to 6 s and
  adds "· last update N s ago, retrying" after that. Both lines are checked every second but written
  only when their text changes, so the card changes at most once a minute.
- `progress.html`: the card starts with "Started just now" (the whole phrase now comes from the
  script).
- The job status has only `updated_at`, so the card still counts from the start of the current
  stage; only its wording changed.

**Checks:**
- `ruff check .` clean; `pytest tests/unit`: 1493 passed, 32 skipped (one Windows-only test
  deselected, as before).
- Browser check on the local demo (stub mode, no worker; the running job's `updated_at` set in the
  database), Edge and Firefox at 1280 and 768 px, 16/16 each: "Started just now" when fresh, neither
  line rewritten for 7 s while the polls succeed, "Running for 5 min" five minutes in, no seconds,
  still calm 5 s after the last answer, "last update 12 s ago, retrying" with the job requests
  blocked, calm again after the next answer. The first run of the check measured the 5 s from the
  moment the requests were blocked instead of from the last answer and failed on that; the check
  was corrected, the code was not changed.

**Kept / changed / rejected:** kept.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 | Muhammed Yunus Doğru | 11.1 | Claude Code / claude-opus-5-5 | 68 | 24633 | 9359324 / 42577 | $2.71 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-24 19:30 (UTC+3) minus the 19:14 reading (total 323447996 − 314021394 = 9426602) | #105 |
