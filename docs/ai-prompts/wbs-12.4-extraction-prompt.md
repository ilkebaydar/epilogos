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

## Known limits
- The assignee of the extracted story stays empty: the meeting does not say clearly who builds it.
  The reviewer picks it on the review page.
- On the same transcript without speaker labels, `qwen2.5:7b` still returns "Align story points".
  Local mode always has speaker labels, and cloud mode uses `openai/gpt-oss-120b`; the cloud run
  with the new prompt is still to be checked once a Groq key is available again.

## Files changed in this branch

| File | Change |
|---|---|
| `app/pipeline/prompts/extraction.py` | Rules on what is and is not an action item, assignee rule, "never copy the examples" rule; new sprint-planning few-shot example, kept last. |
| `tests/unit/test_extraction.py` | 8 new tests for the rules and the planning example. |
| `docs/ai-prompts/wbs-12.4-extraction-prompt.md` | This log. |

## Test results (2026-12-20, local)

| Command | Result |
|---|---|
| new tests before the change | 8 failed |
| `pytest tests/unit/test_extraction.py tests/unit/test_extract.py` | all passed |
| `ruff check .` | All checks passed |
| `pytest tests/unit` | 810 passed, 22 skipped, 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only (`os.kill(pid, 0)`), not related to this change |
| Local pipeline, sample recording, 4 speakers | 51 segments, 4 speakers; 1 action item and 1 decision as in the table above |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 112 | 28,050 | 3,944,804 / 75,408 | n/a (see below) | Claude Code session file (session `bac4d8c3`): `usage` of the 50 responses from 2026-12-20T01:53:18Z (start of this work) to 02:20:15Z (writing this log) | <#> |

This work ran in the same long session as PR reviews and the local-mode setup, so the session
totals from `ccusage` cannot be split. The row sums the `usage` Claude Code recorded for each
response of this work in the session file (deduplicated by message id). It includes checking the
results of the three uploads and answering two side questions (where the delete button is, why the
Windows test fails). Not included: the local-mode setup before this work, and the responses after
02:20:15Z (writing this file and the commit commands). Cost: n/a, because `ccusage` reports cost
only per session.
