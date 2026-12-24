# AI log — wbs-11.1-notify-review
Member: Muhammed Yunus Doğru · WBS: 11.1 · PR: #101

**Roles in this work**
- Yunus: directed the work and gave the design reference; reviewed every result; approves every
  push, PR, review and merge.
- Claude Code agent: wrote the change and the tests, ran the checks, the browser check and the
  contrast check, wrote descriptive commit messages and presented each step to Yunus for approval.
- Gemini (Antigravity CLI, read-only): second review of the diff.

## Prompts

### P1 — 2026-12-24 · Claude Code (claude-opus-5-5)

Part C of the UI redesign prompt logged in `wbs-11.1-ui-polish.md` (P1). The parts that apply here,
word for word:

> ## PR C: feat/wbs-11.1-notify-review (notifications, "needs review")
> Branch from PR A's branch. PR base project-template; say in the PR that it depends on PR A.
> Reviewers: Enes, Furkan.
>
> 13. Toast helper in ui.js
>     - bottom-right, role="status", with a close button (see ProgressEnd.png)
>     - meetings.js and progress.js already poll. When a meeting changes to completed or failed, show
>       the toast with a link to the meeting.
>     - progress page: a "Notify me when it's done" button calls Notification.requestPermission(),
>       and from then on a browser notification is shown too
>     - say in the PR that both work only while an Epilogos tab is open
> 14. Meeting list "needs review" (Meetings.png)
>     - for each completed meeting with action_item_count > 0, load GET /api/meetings/{id}/items once
>       (in parallel, cached per page load) and count the items with state == "pending"
>     - if that count is above 0:
>       - a red dot before the title, a bold title and a light brand row background
>       - a "N to review" badge in the Items cell
>       - the screen-reader text "(needs review)"
>     - a "Needs review" tab with the count
>     - under the heading: "N meetings have items waiting for your review."
>     - no API change. In the PR, note that a pending_count field in MeetingOut would replace the
>       extra requests later.

Start message, word for word:

> yes — but first change one line in the PR description: list the consent as a known limitation,
> not "as decided in the brief": "Known limitation: consent is checked in the browser only and not
> stored. KVKK explicit consent must be provable, so a real deployment needs the consent time and the
> notice version saved with the user (backend change, after the freeze)."
> Then push, open the PR with Enes, Furkan and İlke as reviewers, add the PR number to the AI log,
> and start PR C.

**Result:**
- `ui.js`: pure helpers `endedJobs(before, meetings)` (only jobs that were running at the last load
  and have now ended; nothing on the first load), `toastFor(meeting, job)`, `notifyState(permission,
  supported)`, `needsItemsCheck`, `pendingCount`, `reviewSummary`; `showToast(t)` (bottom-right,
  `role="status"`, close button, built with `el()`, no HTML parsing) and `browserNotify(t)` (only
  when the permission is granted).
- Meeting list: toast and browser notification when a job ends during polling; the pending items
  of each completed meeting with items, loaded in parallel with the job requests and cached for
  the page load; marked rows (red dot, bold title, tinted row, "N to review", "(needs review)"
  for screen readers), the "Needs review" tab with its count, and the summary line. Viewers get no
  "needs review" (they cannot approve or reject).
- Progress page: the "Notify me when it's done" row while the job is queued or running (button, or
  the permission state as text); toast and browser notification when the job ends.
- Tests first: `tests/unit/test_notify_review.py`, 13 tests, and the filter list in
  `test_pages.py` gained "review"; 14 red before the change.

**Kept / changed / rejected:**
- Changed: the toast stays until closed (no timer), so nobody misses it (WCAG 2.2.1).
- Changed: a meeting that is new in the list since the last load is not announced, only a job that
  was seen running.
- Kept: the design's colours for the dot and the tab count (`#D92D4A`, white text 4.75:1) and the row
  tint (`#FDF5F7`).

**Checks:** `ruff check .` clean; full suite 1819 passed, 45 skipped (one Windows-only test
deselected, it also fails on project-template). Browser check in Edge and Firefox at 1280 and
768 px, 52 of 52 in each: only the meeting with a pending item is marked (dot, bold, tint, badge,
screen-reader text), summary and tab count, the Needs review tab filters, the items are loaded once
for the 2 completed meetings with items and not again on the next poll, a toast and one browser
notification when a job finishes on the list and when a job fails on the progress page, the toast
links to the meeting and closes, the notify row follows the permission and hides when the job
ends, a Member without pending items sees no marks, axe `color-contrast` on every new state, no
page errors. A job "ended" by updating its row in a scratch database while the page was open
(no worker). Before/after screenshots: `docs/ui-polish/wbs-11.1-notify-review/`.

### P2 — 2026-12-24 · Antigravity CLI (Gemini, default model), read-only review

Prompt, word for word (followed by the diff of the first two commits, not repeated here):

> You are reviewing a frontend-only change to a FastAPI + Jinja2 + Tailwind (CDN) + vanilla JS web app.
> The change adds (1) a toast helper (bottom-right, role="status", close button): the meeting list and
> the job progress page already poll the API; when a job changes from running/queued to completed or
> failed while the page is open, a toast with a link to the meeting is shown; a "Notify me when it's
> done" button on the progress page calls Notification.requestPermission(), and once granted a browser
> notification is shown too. (2) "Needs review" in the meeting list: for each completed meeting with
> action_item_count > 0, GET /api/meetings/{id}/items is loaded once per page load (in parallel, cached),
> and meetings with pending items get a red dot, bold title, tinted row, an "N to review" badge, a
> screen-reader text "(needs review)", a "Needs review" tab with a count and a summary line.
> Rules: no backend/API change; no XSS (texts never parsed as HTML); text contrast >= 4.5:1; keyboard and
> screen-reader access; the existing polling, filters and re-submit must keep working.
>
> Review ONLY the diff below. Do not read other files. Report concrete bugs or regressions (JS errors,
> toasts shown twice or for old results, stale or wrong counts, request storms, broken filters, focus or
> screen-reader problems, things that break at narrow widths). For each: file, snippet, what goes wrong,
> and a fix. Skip style nitpicks. If you find nothing serious, say so. English, at most 400 words.

**Result:** 5 points.
1. Screen readers can miss a toast when the live region is created and filled in the same step.
2. Closing a toast by keyboard drops focus to `<body>`; long titles can overflow; stacked toasts
   have no height limit on small screens.
3. An item request that fails with a server error is cached as 0 pending until a reload; the list
   waits for the slowest item request; no concurrency limit.
4. The "Needs review" tab is shown to Viewers (always 0); wrapped tabs touch each other.
5. Hiding the focused "Notify me" button drops focus; the progress page counts any non-active
   status as ended.

**Kept / changed / rejected:**
- Kept, changed: (1) the toast region is created empty when the page loads, and each toast's text
  is added a moment after its empty `role="status"` element, so it is announced.
- Kept: (2) Close moves focus to the next toast's Close button, or to the main content; titles and
  texts break long words; the region scrolls above `100vh - 2rem`.
- Kept: (3) a server or network error is not cached (403/404 are); the list renders and announces
  first, the needs-review marks follow. Rejected: the concurrency limit of ~6, because browsers
  already queue requests to one host and the number of completed meetings with items is small.
- Kept: (4) `data-hide-for="Viewer"` on the tab and `gap-y-2` on the tab list.
- Kept: (5) focus moves to the permission text when the button hides; the end check uses
  `FINAL_STATUSES`.
- Tests first for these points: 6 more tests in `tests/unit/test_notify_review.py` (19 in total),
  red before the fix.

**Checks after the fixes:** `ruff check .` clean; full suite 1825 passed, 45 skipped (the same
Windows-only test deselected). Browser check in Edge and Firefox at 1280 and 768 px, 54 of 54 in
each, now also closing a toast by keyboard (focus moves to the main content). One earlier Edge run
timed out waiting for the toast; it most likely came from running both browsers at the same time
against the same scratch database (each run resets the job rows). Run one at a time, Edge passed
three times in a row and Firefox once. Screenshots in `docs/ui-polish/wbs-11.1-notify-review/` are
from the last Edge run.

### P3 — 2026-12-24 · Claude Code (claude-opus-5-5), Furkan's review of #101

Prompt, word for word (Turkish, as given):

> #101'de Furkan'ın 4 maddesini düzelt, merge etme:
> 0. Önce branch'i güncel project-template ile eşitle.
> 1. pageshow ve visibilitychange'de review sayılarının cache'ini
>    temizle, yeniden çek. Aynı anda ikinci bir polling döngüsü başlatma.
> 2. Sonraki poll'u /items cevabını beklemeden planla. /items'a timeout
>    koy, önceki istek sürerken yenisini başlatma.
> 3. Sadece bildirim metnini düzelt: bildirimin toplantı listesi veya o
>    toplantının ilerleme sayfası açıkken geleceğini söylesin.
> 4. Başarısız /items isteğini artan aralıkla en fazla 3 kez dene,
>    sonra hata göster.
> 1, 2 ve 4'ü mock API ile önce hatayı üreterek, sonra düzeldiğini
> göstererek test et. Commit'ler yalnızca benim adımla olsun,
> Co-Authored-By ekleme. Push'tan önce diff'i bana göster.
> #103'ü ben onaylamadan merge etme.

**Result:**
- 0: `origin/project-template` (with #100 and #102) merged into the branch, no conflicts.
- 1: on `pageshow` with `persisted` and on `visibilitychange` to visible, `refresh()` forgets the
  known counts and calls `load()`, which stops the waiting timer and outdates older loads, so there
  is still one poll.
- 2: `load()` no longer waits for the items: each answer updates the list when it comes, and the
  next poll is scheduled at once. One `/items` attempt is aborted after 10 s; while a meeting's
  request (with its retries) runs, no second one starts for it.
- 3: the progress page says "Notifications are on. You get one when this job ends, while the meeting
  list or this meeting's progress page is open." (and the two code comments that said "an Epilogos
  tab").
- 4: a network error, a timeout or a 5xx/408/429 is retried after 1, 2 and 4 s (3 retries); then
  the list shows "The review marks of N meeting(s) could not be loaded. Reload the page to try
  again." 403/404 count as 0 and other 4xx are not retried.
- The retry and timeout logic is a pure helper in `ui.js` (`loadPendingCount`), tested in Node.

**Checks:** tests first (`test(WBS-11.1)` commit, red), then the fix. Browser check with a mock API
(a throwaway local server, not in the repo) on the old code and on the fix, in Edge (back/forward
cache allowed; Playwright turns it off by default) and Firefox:
1. Approve, then Back: the old code still shows "2 to review" after the page comes back from the
   back/forward cache (Edge only; Playwright's Firefox does not use that cache); the fix clears it.
   Back to the tab (simulated `visibilitychange`): the same. Coming back four times while a job
   runs: still one list request every 5 s.
2. `/items` hangs 25 s while a job ends at 6 s: the old code makes one list request in 16 s, the job
   stays "Transcribing" and no toast appears; the fix polls on, shows "Completed" and the toast,
   aborts `/items` at 10 s and retries it, never two requests for one meeting at a time.
4. `/items` fails twice, no job running: the old code asks once and never marks the meeting; the fix
   asks at 0, 1 and 3 s and marks it. Always failing: 4 requests, then the error line.

### P4 — 2026-12-24 · Antigravity CLI (Gemini, default model), read-only review

Prompt, word for word (followed by the test diff, the fix diff and the whole `meetings.js`, not
repeated here):

> You are reviewing a frontend-only fix to a FastAPI + Jinja2 + Tailwind (CDN) + vanilla JS web app
> (no build step, no framework). Do not read any other file; everything you need is below.
>
> Context: the meeting list page polls GET /api/meetings every 5 s while any job is active (load() ->
> schedule()). For completed meetings with action items it loads GET /api/meetings/{id}/items to
> count pending items and mark the row "needs review". A teammate reported four problems; the fix
> must do exactly this:
> 1. On pageshow (event.persisted, back/forward cache) and on visibilitychange to visible: forget the
> known review counts and load them again. Must NOT start a second polling loop.
> 2. Schedule the next poll without waiting for /items. Put a timeout on /items; do not start a new
> /items request for a meeting while the previous one (including its retries) is still running.
> 3. Only change the notification text: it must say the notification comes while the meeting list or
> that meeting's progress page is open.
> 4. Retry a failed /items request with increasing waits, at most 3 retries (1 s, 2 s, 4 s), then
> show an error line.
> Helpers in ui.js are loaded as classic scripts before meetings.js. apiFetch(path, opts) spreads opts
> into fetch(), throws Error('Not logged in') after redirecting to the login page on 401.
>
> Review ONLY the diff below. Report concrete bugs or regressions: race conditions between
> overlapping load() calls, stale counts shown, request storms, timers or loops that can double,
> promises never settling, abort/timeout mistakes, error line wrong or stuck, accessibility of the
> new error line, tests that do not test what they claim. For each: file, snippet, what goes wrong (a
> concrete sequence of events), and a fix. Skip style nitpicks. If you find nothing serious, say so.
> English, at most 450 words.

**Result:** 5 points.
1. An `/items` request still running when the user comes back writes its old count and marks it
   known, so the reviewed meeting keeps its mark.
2. Once the retries are used up, every poll starts a new round of four requests (and repeats a 422),
   against the 3-retry limit and the "Reload the page" text; the old mark stays beside the error.
3. The error line has `role="status"` but is `hidden` until its text is set, so screen readers may
   not announce it.
4. Merging `pageshow` and `visibilitychange` within 1 s can drop a real return.
5. The `meetings.js` tests only read the source; no 408/429 case.

**Kept / changed / rejected:**
- Kept: (1) each request remembers the "round" (it goes up in `refresh()`); an answer from an older
  round is dropped and the meeting is asked again once that request ends, so still one at a time.
- Kept: (2) a meeting whose retries are used up is not asked again until the user comes back (or
  reloads); its old mark is removed while the error line shows. A 422 was already not retried; it
  was asked again on the next poll, which this also stops.
- Kept: (3) the error line is always in the page, empty when all is well.
- Kept, changed: (4) the window is 0.3 s, enough for the two events of one return.
- Partly kept: (5) a 429 test added. Rejected: running `meetings.js` in Node with a fake DOM; the
  behaviour is checked in the browser, as for the rest of this page.
- Tests first for these points (second `test(WBS-11.1)` commit, red), then the fix. Two more browser
  scenarios, on the old code, the first fix and the final fix: (1) an answer asked before the user
  came back: the first fix keeps the old mark, the final fix asks again at 4.7 s and clears it;
  (2) `/items` always fails while a job runs, 22 s: the old code asks on every poll and shows no
  error, the first fix makes 10 requests, the final fix 4, then the error line.

**Checks after the fixes:** `ruff check .` clean; full suite 1878 passed, 45 skipped, 1 failed (the
Windows-only `test_render_start.py` test that also fails on `project-template`), against a
temporary PostgreSQL 16 test database. Browser check as above in Edge, all scenarios as expected.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 | Muhammed Yunus Doğru | 11.1 | Antigravity CLI / Gemini (default model) | 19801 | 28395 (thinking_tokens 27304; total_tokens 48196) | 12542 / n/a | Google AI Pro plan | `usage` field of the `agy` JSON output (P2) | #101 |
| 2026-12-24 | Muhammed Yunus Doğru | 11.1 | Claude Code / claude-opus-5-5 | 128 | 60472 | 16255548 / 184802 | $5.94 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-24 05:50 (UTC+3) minus the 04:44 reading (total 269402842 − 252901892 = 16500950). Same session also covered pushing PR #100, its PR-number commit and waiting on PR #89 | #101 |
| 2026-12-24 | Muhammed Yunus Doğru | 11.1 | Antigravity CLI / Gemini (default model) | 23754 | 11327 (thinking_tokens 10101; total_tokens 35081) | 12519 / n/a | Google AI Pro plan | `usage` field of the `agy` JSON output (P4) | #101 |
| 2026-12-24 | Muhammed Yunus Doğru | 11.1 | Claude Code / claude-opus-5-5 | 88 | 53117 | 7651362 / 86291 | $3.28 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session --json`, session `fef264da`, read 2026-12-24 17:22 (UTC+3) minus the 16:33 reading (total 21899796 − 14108938 = 7790858). P3 and P4 | #101 |
