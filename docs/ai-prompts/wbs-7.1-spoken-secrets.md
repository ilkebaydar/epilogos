# AI log — wbs-7.1-spoken-secrets
Member: Abdul Akhundzada · WBS: 7.1 · Issue: https://github.com/ilkebaydar/epilogos/issues/58 · PR: https://github.com/ilkebaydar/epilogos/pull/72

**Roles in this work**
- Abdul: directed the work; reviews the result; approves every push and PR.
- Claude Code agent: wrote the tests and the change to `masking.py`, and probed it with sentences
  that are not in the test set.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> There's an issue regarding WBS-7.1. Fix that issue and commit accordingly.
> Then, check if there's anything I should do according to the plan and do it if that so.

**Result:** Issue #58 (secrets in the form Whisper writes speech). Test-first: every row of the
issue's table is a unit test, and the seeded set got 8 spoken-form sentences and 8 clean ones.
`mask_text` now covers:
- light punctuation after the cue ("the password is, …", "password, …", "the token is, …");
- spoken e-mails ("team lead at example dot com"), only with a known top-level domain;
- a key whose prefix is spelled out ("s k dash demo1234567890abcdef").

NFR-03 on the seeded set: recall 100 % (62/62), precision 86.1 % (10 false positives). Without the
change the same set gives recall 87.1 % (54/62), below the 90 % target.

**Kept / changed / rejected:**
- The first version had two slow regular expressions (58 s on "a dot a dot …", 2.5 s on a long run
  of spaces). Found by probing, fixed by bounding the repetition; now a regression test.
- Two older bugs found on the way and fixed: "ayşe@example.com" was masked only from the first
  ASCII letter on, and masking "password is - [password masked]" again added a second placeholder.
- After a bare comma a capitalised word is not masked ("What was the password, Furkan?"), because
  it is usually a name. After "the password is" the strict rule C is unchanged.
- The clean sentence "Tell the team at example dot com …" is masked now: it cannot be told apart
  from an address. It stays in the clean set, so it counts against the reported precision.
- Not covered, and pinned by a test: a value that is itself spelled out ("h u n t e r 2").

## Token usage

WBS-7.1 (issue #58) and WBS-12.4 were done in one session, so their usage is recorded once here for
both (the `wbs-12.4-abdul` log points to this row; count it only once).

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | Abdul Akhundzada | 7.1 + 12.4 (shared session) | Claude Code / claude-opus-5-5 | n/a | n/a | n/a | 55k tokens in total | total read by Abdul; no split into input, output and cache | #72 |
