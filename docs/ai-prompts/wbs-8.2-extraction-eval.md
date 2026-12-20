# AI log — wbs-8.2-extraction-eval
Member: İlke Başak Baydar · WBS: 8.2 · Branch: `feat/wbs-8.2-extraction-eval` · PR: #69

Planned: W4–W5 (WBS-8.2, "initial DeepEval checks") · Delivered: 2026-12-20

Measures the extraction prompt of #67 on public AMI meetings, in cloud and local mode, with a
judge model. Results and limits: `docs/eval/extraction-ami.md`. The measurement found the Groq
error fixed in #68.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> bence furkan da AMI kullandıysa biz de öyle deneyelim, bunun için branch ve pr açarız prompt
> kalitesi ve sistem prompt ile ilgili daha genel bir şey çıkarırız daha iyi olmaz mı

**Result:** a plan to measure the prompt on meetings it has never seen: AMI manual transcripts as
input, the action and decision sentences of AMI's human-written summaries as expected items, and a
judge model from another family that matches the two lists (it never sees the transcript).
**Kept / changed / rejected:** <to fill after review>

### P2 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> cloud mode için yapalım, lokal için de sonra yaaprız. ne yapacağız şimdi

**Result:** `scripts/eval_extraction.py` with three steps (`extract`, `judge`, `report`), each
saving its output and skipping finished meetings, so a run stopped by the Groq daily limit goes on
later. The transcript goes through the app's own `extract()`; the prompt version is swapped in
from a copy of `extraction.py`. Tests first in `tests/unit/test_eval_extraction.py`. The first
cloud runs stopped on Groq 400 "Parsing failed", which led to #68.
**Kept / changed / rejected:** <to fill after review>

### P3 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> ölçümle devam edecek miyiz cidden, lokal testlere baksak daha iyi olmaz mı ölçümleri lokalde
> devam ettirelim en azından koya yok

**Result:** after 3 cloud meetings the daily token limit of `gpt-oss-120b` (200k) ran out. All 6
meetings were then extracted in local mode (Ollama `qwen2.5:7b`) with both prompt versions.
**Kept / changed / rejected:** <to fill after review>

### P4 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> evet, iki hakemle de çalıştır

**Result:** the local results judged twice, by `qwen/qwen3.8-27b` and `openai/gpt-oss-20b` (each
has its own Groq quota). Both judges sometimes got Groq 400 "Failed to generate JSON" / "Failed to
validate JSON", which passed on the next try: the script now retries those per chunk (tests
first). The same retry went into the app in #68 (P6 there).
**Kept / changed / rejected:** <to fill after review>

### P5 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> tamam, branch'i aç ve özet raporla başla

**Result:** `docs/eval/extraction-ami.md`: setup, the cloud and local tables, findings, limits
(small sample, judges disagree, manual transcript as input, plan deviation from DeepEval), the
per-meeting tables and how to run it again. The raw JSON results stay in the git-ignored `tmp/`.
**Kept / changed / rejected:** <to fill after review>

## Files changed in this branch

| File | Change |
|---|---|
| `scripts/eval_extraction.py` | New: the measurement script (not part of the app). |
| `tests/unit/test_eval_extraction.py` | New: 16 tests for its readers, prompt swap, judge, score, report, resume and retries. |
| `docs/eval/extraction-ami.md` | New: the result report. |
| `docs/ai-prompts/wbs-8.2-extraction-eval.md` | This log. |

## Test results (2026-12-20, local)

| Command | Result |
|---|---|
| `pytest tests/unit/test_eval_extraction.py` | 16 passed |
| `ruff check .` | All checks passed |
| `pytest tests/unit` | 878 passed, 1 skipped, 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only, not related to this change |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | İlke Başak Baydar | 8.2 | Claude Code / claude-opus-5-5 | 348 | 121,676 | 32,635,406 / 182,874 | n/a (see below) | Claude Code session file (session `bac4d8c3`): `usage` of the 138 responses from 2026-12-20T11:13:04Z to 11:44:10Z (35) and from 12:02:49Z to 13:13:28Z (103, up to writing this log) | #69 |

**Shared with #67 and #68.** This measurement, the prompt change of #67 and the fix of #68 ran in
one long session and fed each other: the measurement checked #67's prompt, found the Groq error
that #68 fixes, and #68's retry came from the same measurement runs. The session totals from
`ccusage` cannot be split, so the row sums the `usage` Claude Code recorded for each response in
the session file (deduplicated by message id), over the time ranges that the #67 row
(01:53:18Z–02:20:15Z) and the #68 row (11:44:42Z–12:02:12Z) do not already count. So nothing is
counted twice, but this row also holds work for the other two PRs that came after their own rows
were written: opening #68, its acceptance-test fix (P5 there) and retry (P6 there), and the result
comments on #67 and #68. Read the three rows together as the cost of the whole work. Cost: n/a,
because `ccusage` reports cost only per session.
