# AI log — wbs-12.4-llm-token-log
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `feat/wbs-12.4-llm-token-log` · PR: #90

Planned: W9 (2026-12-21 – 2026-12-24) · Delivered: 2026-12-23

Started from the review of #89 (end-to-end cloud run), whose finding D4 says the LLM token use of a
run cannot be read from the logs. Prompts below are word for word (Turkish, as given).

## Prompts

### P0 — 2026-12-23 07:41 · Claude Code (claude-opus-5-5)
**Prompt:**
> en güncel project-template çekelim ve sonra adımıza reviewer olarak atanan pr'lara bakalım

**Result:** the review of #89 listed its open findings; D4 (no token counts in the logs) is in
İlke's file, D3 (a wrong date) in Yunus's.
**Kept / changed / rejected:** kept; led to P1.

### P1 — 2026-12-23 07:43 · Claude Code (claude-opus-5-5)
**Prompt:**
> token log satırını ekleyelim, D3 için de gerekli değişikliği yapalım

**Result:** tests first (`tests/unit/test_llm_client.py`: usage logged with numbers only, validation
retries added up, a provider without `usage` does not break the call, stub mode logs nothing; three
failed before the change), then `app/services/llm_client.py` switched to Instructor's
`create_with_completion` and logs one line per structured call: model, prompt, completion and total
tokens. No message or answer text is logged (AGENTS.md §3). D3 is a date in Yunus's file, so it
went to #89 as a review comment instead of a change here.
**Kept / changed / rejected:** kept.

### P2 — 2026-12-23 18:43 · Claude Code (claude-opus-5-5)
**Prompt:**
> önce 90'a bakalım yorumla birlikte

**Result:** checked Enes's two review notes. The first is right: when all validation attempts fail,
Instructor returns no completion, so no line is logged; when a 429 follows an invalid answer, the
tokens of the earlier attempt are not counted. The total can therefore be lower than the provider's
console. Added this to the PR description and this AI log (his second note).
**Kept / changed / rejected:** kept as a documented limit; no code change before the freeze.

## Tests

| Date | Command | Result |
|---|---|---|
| 2026-12-23 | `pytest tests/unit/test_llm_client.py` | 27 passed |
| 2026-12-23 | `pytest tests/unit` | 1263 passed, 1 skipped, 1 failed (`test_render_start`, Windows only, also fails on `project-template`) |
| 2026-12-23 | `ruff check .` | clean |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-23 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | n/a | n/a | n/a | n/a | not separable: this PR was opened from the review of #89, inside one long session that also covered #69, #89, the Project Plan and the Requirements review | #90 |
