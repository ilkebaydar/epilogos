# AI log — wbs-12.4-extraction-prompt
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `fix/wbs-12.4-extraction-prompt` · PR: <#>

Planned: W9 (2026-12-21) · Delivered: 2026-12-20

Found while running the whole pipeline in local mode (faster-whisper `medium`, pyannote, Ollama
`qwen2.5:7b`) on a 5-minute sample sprint-planning recording (not committed: `sample-videos/` is
git-ignored). Transcript and speakers were right, but the action items were not: the model turned
in-meeting talk into tasks (a question that was answered in the meeting became "Provide rationale
for story points"; an estimate one person accepted became "Align story points") and missed the
story that will actually be built.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> evet, prompt'u güçlendirmek için branch aç ve başla

(Answer to the AI's proposal: only work someone commits to or is given for after the meeting is
an action item; questions answered in the meeting and estimates already given are not; add short
examples.)

**Result:** Test first: 8 new tests in `tests/unit/test_extraction.py` (the system prompt defines
what is and is not an action item, says how to name an assignee without a name, and a few-shot
example keeps an in-meeting Q&A, an agreed estimate and finished work out of the action items).
All 8 failed. Then new rules 2–5 in `EXTRACTION_SYSTEM_PROMPT` and two new examples: a sprint
planning conversation and a short one without speaker labels (cloud mode).
**Kept / changed / rejected:** <to fill after review>

### P2 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> videoyu yükledim, worker loglarına bak

**Result:** The first version failed on the real meeting: the 7B model returned the output of the
last few-shot example word for word ("Investigate large file upload failures") and no decision.
The AI then ran the extraction directly in the worker container on the stored, masked segments of
that meeting (2 runs per variant; same output both times) to compare variants:

| Variant | Action items | Decision |
|---|---|---|
| Old prompt, old examples | "Provide rationale for story points", "Align story points" (both wrong) | right |
| New rules, old examples | empty, or copied from the old examples | none |
| New rules, no examples | "Provide detailed explanation…", "Estimate task completion" (both wrong) | right |
| **New rules, old examples + planning example last** | **"Build the profile photo upload functionality"** | **"Assign three story points to the profile photo upload functionality"** |

Kept the last variant: removed the short unlabelled example (it was the one being copied), kept
the planning example as the last one before the real transcript (new test), added rule 9 ("the
examples only show the format; never copy an item from them"), and one example line showing that
"I will align with five" is not a task. Checked again through the website after a worker restart:
same result as the direct run.
**Kept / changed / rejected:** <to fill after review>

### P3 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> önce few-shot sızıntısını çözelim sonra diğerine bakalım

**Result:** A local test with a public 22-minute meeting recording (8 speakers detected, 193
segments) returned "Share the e-mail template" (assignee "Zeynep"), the output of the new planning
example, although the meeting never mentions it. Rule 9 alone does not stop `qwen2.5:7b`. New
filter in `app/pipeline/extract.py`: per chunk, an item equal to a few-shot example's action title
or decision statement is dropped unless every content word of it occurs in that chunk, so an
example item a meeting really says is kept. Only the number of dropped items is logged. Tests
first: 3 of 4 new tests failed before the change. One existing test
(`test_extract_merges_and_deduplicates_across_chunks`) answered with the examples' items for a
dummy transcript of "A"s and "B"s; its transcript now names those items, its checks are unchanged.
Re-run on the stored, masked segments of the same meeting: the copy came back in both of 2 runs
and was dropped both times.
**Kept / changed / rejected:** <to fill after review>

### P4 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> pushlamadan önce şuna bakamıyor muyuz, bizim transkriptimizle youtube'dan aldığımız altyazı
> transkripti ne kadar uyuşuyor diye

**Result:** The local transcript of the 22-minute recording (faster-whisper `medium`) compared
with YouTube's automatic English captions, with the text normalisation of `scripts/benchmark.py`
(WBS-6.3): 3,187 vs 3,227 words, WER 16.8% (299 substitutions, 98 deletions, 138 insertions). The
six longest differences: in four, the captions dropped or garbled a sentence that the local
transcript has; in one, the local transcript skipped a sentence of about 25 words (a 20-second gap
at 09:59–10:19). Both sides are automatic, so this is agreement between two speech recognisers,
not the NFR-14 WER, which needs a human reference (AMI, WBS-6.3).
**Kept / changed / rejected:** <to fill after review>

### P5 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> commit ve push'dan önce, peki çıkarılan görev tasklarını da o zaman transkript ile
> karşılaştırıp tasklar doğru mu diye bakamaz mıyız

**Result:** With no Groq quota left, the AI read the whole transcript and judged the items of the
first run (as shown on the website, before the P3 filter) against it, with a timestamp for each.
`qwen2.5:7b` was not used as the judge because it extracted the items. A manual check, not the
NFR-15 measurement (that is the `faithfulness` step of WBS-8.2, PR #69).

| Check | Result |
|---|---|
| Speakers | 8 people introduce themselves; pyannote found 8, and the labels stay consistent |
| Action items supported by the transcript | 8 of 10 |
| Decisions supported by the transcript | 4 of 5 |
| Faithfulness (supported / all items) | 12/15 = 0.80; 12/14 = 0.86 without the copied item the P3 filter drops |
| Not supported | the copied example item; a note-taking task given to the wrong person (the secretary said it); a service-priority "decision" that the meeting put on a later agenda |
| Item type | 3 of the 10 action items are decisions (IT helpline, flexible hours, floating status) |
| Assignees | 3 named: 2 right, 1 wrong; the other 7 have none |
| Missed | the next meeting's topic (tablet policies), the three-month internet sponsorship, the chief executive's regular progress checks, informing all employees about the new scheme |

The P3 filter fixes the only invented item. The remaining errors (wrong person, wrong type, a
deferred topic read as a decision) are within what the review page is for.
**Kept / changed / rejected:** <to fill after review>

## Known limits
- The assignee of the extracted story stays empty: the meeting does not say clearly who builds it.
  The reviewer picks it on the review page.
- On the same transcript without speaker labels, `qwen2.5:7b` still returns "Align story points".
  Local mode always has speaker labels, and cloud mode uses `openai/gpt-oss-120b`; the cloud run
  with the new prompt is still to be checked once a Groq key is available again.
- `qwen2.5:7b` is not fully deterministic at temperature 0.1: two runs on the same 22-minute
  meeting gave 4 and 7 action items. The review page is where such differences are corrected.

## Files changed in this branch

| File | Change |
|---|---|
| `app/pipeline/prompts/extraction.py` | Rules on what is and is not an action item, assignee rule, "never copy the examples" rule; new sprint-planning few-shot example, kept last. |
| `tests/unit/test_extraction.py` | 8 new tests for the rules and the planning example. |
| `app/pipeline/extract.py` | Drops items copied from the few-shot examples that the chunk does not mention (P3). |
| `tests/unit/test_extract.py` | 4 new tests for that filter; the merge test's dummy transcript names its items (P3). |
| `docs/ai-prompts/wbs-12.4-extraction-prompt.md` | This log. |

## Test results (2026-12-20, local)

| Command | Result |
|---|---|
| new tests before the change | 8 failed |
| `pytest tests/unit/test_extraction.py tests/unit/test_extract.py` | all passed |
| `ruff check .` | All checks passed |
| `pytest tests/unit` | 810 passed, 22 skipped, 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only (`os.kill(pid, 0)`), not related to this change |
| Local pipeline, sample recording, 4 speakers | 51 segments, 4 speakers; 1 action item and 1 decision as in the table above |
| P3, new filter tests before the change | 3 of 4 failed (the fourth checks a kept item and passed already) |
| P3: `pytest tests/unit/test_extract.py tests/unit/test_extraction.py` | 47 passed |
| P3: `ruff check .` | All checks passed |
| P3: `pytest tests/unit` | 835 passed, 1 skipped, 1 failed (the same Windows-only test) |
| P3: extraction re-run on the 22-minute meeting, local `qwen2.5:7b`, 2 runs | 1 copied item dropped in each run; the meeting's own items kept |
| P4: local transcript vs YouTube automatic captions, same meeting | WER 16.8% (agreement of two automatic transcripts) |
| P5: items of the first run judged by the AI against the transcript | 12 of 15 supported (0.80); 12 of 14 (0.86) with the P3 filter |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 112 | 28,050 | 3,944,804 / 75,408 | n/a (see below) | Claude Code session file (session `bac4d8c3`): `usage` of the 50 responses from 2026-12-20T01:53:18Z (start of this work) to 02:20:15Z (writing this log) | <#> |
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 30 | 14,402 | 3,646,470 / 26,416 | n/a | Claude Code session file (session `bac4d8c3`): `usage` of the 14 responses from 2026-12-20T14:19:25Z to 14:25:30Z (P3) | <#> |
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 30 | 13,906 | 3,353,803 / 22,377 | n/a | Claude Code session file (session `bac4d8c3`): `usage` of the 12 responses from 2026-12-20T14:25:51Z to 14:31:23Z (P4, P5) | <#> |

This work ran in the same long session as PR reviews and the local-mode setup, so the session
totals from `ccusage` cannot be split. The row sums the `usage` Claude Code recorded for each
response of this work in the session file (deduplicated by message id). It includes checking the
results of the three uploads and answering two side questions (where the delete button is, why the
Windows test fails). Not included: the local-mode setup before this work, and the responses after
02:20:15Z (writing this file and the commit commands). Cost: n/a, because `ccusage` reports cost
only per session.
