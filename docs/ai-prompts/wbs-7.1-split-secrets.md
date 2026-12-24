# AI log — wbs-7.1-split-secrets
Member: Abdul Akhundzada · WBS: 7.1 · PR: https://github.com/ilkebaydar/epilogos/pull/82

**Roles in this work**
- Abdul: asked for the fix, questioned the design before approving it, decided how to handle the
  change in Yunus's file; reviews the result; approves every commit, push and PR.
- Claude Code agent: measured a prototype, wrote the plan, the tests and the change.

## Prompts

### P1 — 2026-12-22 · Claude Code (claude-opus-5-6)
**Prompts** (from one session; the parts about other tasks are left out):
> Figure how we could fix the masking gap.

> Now, think of the best solution here.

> If what we need to do is update the worker's code so it also masks joined text, then what are we changing about masking exactly? Isn't the same masking function enough?

> All right, implement everything and stage, but don't commit yet.

**Result:** The gap: speech-to-text cuts a sentence at a pause, the masking stage masked every
segment alone, and so "The password is" / "hunter2" reached the database and the LLM request.
- `mask_texts` in `app/pipeline/masking.py` searches every segment alone, as before, and then all of
  them joined, and writes the placeholders back into the segments they came from.
- `mask_segments` in `app/workers/runners.py` (Yunus's file) calls it once for all segments.
- Tests first, seen failing: `test_masking.py`, `test_runners.py`, and a split password in
  `tests/security/test_full_run_leaks.py`.

**Kept / changed / rejected:**
- The rules that recognise a secret are unchanged; `mask_text` and its other callers too.
- Rejected: joining the segments with a marker, masking once and splitting again. A spoken e-mail
  that covers the border swallows the marker, and all later lines would get the wrong time.
- A password at the start of a segment has to pass the stricter check used after a comma, because
  segments often start with a capital letter ("The password is" / "Okay, let's move on").
- A full stop after a closing "is" or "was" is ignored in the search: speech-to-text may write it
  only because the segment ends there.
- Changed in Abdul's review: the strict password check was called `_looks_like_password_after_comma`,
  which no longer fitted; it is `_looks_like_password_strict` now (moved to PR #72, where the
  function was added).
- Not covered, and pinned by a test: a filler between cue and value ("uh"), a question and its
  answer ("What's the password?" / "hunter2"), an ordinary word as the password ("Winter").

### P2 — 2026-12-22 · Claude Code (claude-opus-5-6)
**Prompts** (from one session; the parts about other tasks are left out):
> Let's deal with PR#82. Why did it fail? What exactly failed? Let's think about the problem here.

> Show me the diff between old approach and new.

> All right, you can commit this and push.

**Result:** CI had failed once in `test_a_long_transcript_is_masked_quickly`: 2.09 s, the limit is 2.0 s.
- Cause: `_resolve_overlaps` compared every span with every span already kept, so twice as many
  secrets took four times as long. It was like this since the first masking PR; the coverage tracing
  in CI makes it about four times slower still.
- Fix: the kept spans stay in text order, and a binary search finds the two neighbours to check.
  The test now takes about 0.5 s with coverage, on the member's computer.
- Tests: 20,000 spans in under 2 s (98 s before the fix), and 3,000 random span lists that must give
  the same result as comparing every pair.

**Kept / changed / rejected:**
- The order in which spans are chosen is unchanged, so the masking results are the same.
- Rejected: a higher time limit, which would only hide the cause.
- Changed in Abdul's review: the comment on `kept` now says why the list is in text order.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-22 | Abdul Akhundzada | 7.1 + 12.4 (shared session) | Claude Code / claude-opus-5-6 | 266 | 142,451 | 32,477,354 / 492,732 | n/a | local Claude Code session log, 133 replies summed (13:17–18:45) | #82, #84 |

PR #82 (WBS-7.1) and PR #84 (WBS-12.4, upload guard) were done in one session, so their usage is
recorded once here (the `wbs-12.4-upload-guard` log points to this row; count it only once).
