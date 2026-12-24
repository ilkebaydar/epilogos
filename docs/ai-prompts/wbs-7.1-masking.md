# AI log — wbs-7.1-masking
Member: Abdul Akhundzada · WBS: 7.1 · PR: https://github.com/ilkebaydar/epilogos/pull/23

**Roles in this work**
- Abdul: directed the work; chose the password-detection rule (C); reviewed every result;
  approved every commit, push and PR.
- Claude Code agent: wrote the seeded-secret set, the tests and `masking.py`, measured the rule
  options, and presented each step to Abdul for approval.

## Prompts

### P1 — 2026-12-12 · Claude Code (claude-opus-5-5)
**Prompt:**
> Let's move on.

**Result:** Started WBS-7.1 on `feat/wbs-7.1-masking` from `origin/project-template`. Checked the
callers that will switch from their fallback to the real `mask_text` (`app/pipeline/extract.py`,
`app/services/export_service.py`) and took their test strings as compatibility tests. Test-first:
a fake seeded-secret set (`tests/unit/data/masking_seeded.json`: 48 sentences with 54 secrets,
31 clean sentences) and `tests/unit/test_masking.py`. Then `app/pipeline/masking.py`: detectors
for known formats (e-mail, `sk-`, Stripe test keys, `gsk_`, AWS, Google, Hugging Face, JWT,
GitHub, Slack, webhook secrets), spoken cues ("the password/API key/token is …", `Bearer`), and
generic long hex/base64; all detectors run on the original text, overlaps are resolved by
priority (format > cue > generic), and the text is rebuilt in one pass, so counts are exact and
masking is idempotent (FR-21 re-masks text that already holds placeholders).
**Kept / changed / rejected:** Kept. The fake values avoid formats GitHub push protection treats as
live credentials.

### P2 — 2026-12-12 · Claude Code (claude-opus-5-5)
Context: three rules for the word after "the password is" were measured on the seeded set
(A strict 98.1 % recall; B stop-list 100 % but tuned to the test sentences; C strict or ≥ 12
characters 100 % recall and precision).
**Prompt:**
> C: strict or long (Recommended)

**Result:** `_looks_like_password`: a digit, a symbol or MixedCase, or ≥ 12 characters. Tests pin
the rule (passwords masked; "wrong", "pending", "somewhere" stay readable).
NFR-03 on the seeded set: recall 100 % (54/54), precision 100 % (0 false positives).
**Kept / changed / rejected:** Kept rule C; rejected B (a word list over-masks unknown words).

### P3 — 2026-12-12 · Claude Code (claude-opus-5-5)
**Prompt:**
> Wouldn't that lead to ordinary long phrases being masked? Words like gentrification.

**Result:** Probed rule C: words elsewhere in a transcript are never examined, but long or
hyphenated words right after the cue that only describe a password were masked (10 of 11 probes,
e.g. "automatically", "case-sensitive"). Measured a refinement C′ (hyphens between letters are not
symbols; long words ending in -ly/-able/-ible/-ed/-ive/-ing are not passphrases): 1 of 11 masked,
no password missed.
**Kept / changed / rejected:** Abdul's answer:
> Let's move on with C. Full strictness is vital.

C′ rejected: recall first. The descriptive sentences were added to the seeded set so the reported
precision is realistic: recall 100 %, precision 85.7 % (was 100 % on the smaller set).

## Token usage

No `/usage` reading was taken between WBS-7.1 and WBS-1.3, so their usage is recorded once here
for both (the WBS-1.3 log points to this row; count it only once).

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | Abdul Akhundzada | 7.1 + 1.3 (shared interval) | Claude Code / claude-opus-5-5 | ≈4.9k | ≈117.5k | ≈30.3m / ≈160.2k | ≈$9.71 (est.) | ≈ difference of rounded `/usage` readings (end of WBS-1.1 → start of WBS-1.2) | #23, #24 |
| 2026-12-12 | Abdul Akhundzada | 7.1 + 1.3 (shared interval) | Claude Code / claude-haiku-5-5 | ≈1.5k | ≈20 | 0 / 0 | ≈$0.0001 (est.) | ≈ difference of rounded `/usage` readings | #23, #24 |
