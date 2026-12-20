# Extraction quality on AMI meetings

İlke Başak Baydar · WBS-8.2 (Plan D-03, §1.4 "AI quality") · measured 2026-12-20

How well do the extracted action items and decisions match what people wrote down after the same
meeting? This compares the extraction prompt before and after #67, in cloud mode and in local mode.

## Setup

| | |
|---|---|
| Meetings | AMI ES2004d, IS1009a, IS1009c, IS1009d, TS3003b, TS3003c (manual annotations 1.6.2, CC BY 4.0) |
| Input | AMI's manual transcript, speakers A–D shown as "Speaker 1…4" in order of first speech, sent through the app's own `extract()` (chunking, masking of the output, merging) |
| Expected items | the `<actions>` and `<decisions>` sentences of AMI's human-written summary of each meeting |
| Prompts | **old**: `app/pipeline/prompts/extraction.py` on `project-template` (`611f6d9`); **new**: #67 (`a03b084`) |
| Cloud extraction | Groq `openai/gpt-oss-120b`, JSON-schema output (#68) |
| Local extraction | Ollama `qwen2.5:7b`, tool calls |
| Judge | a model from another family matches extracted items to expected items, one to one, list against list; it never sees the transcript. Cloud: `qwen/qwen3.8-27b`. Local: `qwen/qwen3.8-27b` and `openai/gpt-oss-20b` |
| Script | `scripts/eval_extraction.py` (steps `extract`, `judge`, `report`) |

**Recall** = expected items that were found. **Precision** = extracted items that match an expected
item. AMI summaries are short, so a real task the summary leaves out counts against precision:
read precision as "agreement with the summary", not as a hallucination rate.

## Results

### Cloud, `gpt-oss-120b`, 3 meetings (9 actions, 13 decisions), judge `qwen3.8-27b`

| Prompt | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|
| Old | 1/9 (11%) | 1/3 (33%) | 4/13 (31%) | 4/14 (29%) |
| **New** | **5/9 (56%)** | **5/10 (50%)** | **10/13 (77%)** | 10/31 (32%) |

Only ES2004d, IS1009a and IS1009c: the free daily token limit of Groq for `gpt-oss-120b`
(200k tokens) ran out before the other three.

### Local, `qwen2.5:7b`, 6 meetings (15 actions, 39 decisions)

| Prompt | Judge | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|---|
| Old | gpt-oss-20b | 7/15 (47%) | 7/40 (18%) | 14/39 (36%) | 14/34 (41%) |
| **New** | gpt-oss-20b | 8/15 (53%) | **8/23 (35%)** | 11/39 (28%) | 11/29 (38%) |
| Old | qwen3.8-27b | 5/15 (33%) | 5/40 (12%) | 15/39 (38%) | 15/34 (44%) |
| **New** | qwen3.8-27b | 4/15 (27%) | **4/23 (17%)** | 13/39 (33%) | 13/29 (45%) |

## Findings

- **Cloud:** the new prompt finds five times as many of the expected action items (1 → 5 of 9)
  and more than twice as many decisions (4 → 10 of 13), on meetings unlike the sprint planning
  the rules came from. So the rules are not tuned to one recording.
- **Cloud:** the new prompt returns many decisions in some meetings (21 in ES2004d, 6 expected).
  Decision precision is the next thing to improve.
- **Cloud:** the old prompt copied a few-shot example: in ES2004d it returned "Send test checklist
  – Ayse", the second example's output word for word. Rule 9 of the new prompt forbids this.
- **Local:** the new prompt cuts the noise. Action items drop from 40 to 23, so action precision
  roughly doubles with both judges. Recall stays about the same; decision recall is slightly
  lower.
- **Local:** the 7B model is the limit more than the prompt. Improving the model is not a goal of
  this project.

## Limits

- Small sample: 3 meetings in cloud mode, 6 in local mode. The direction is clear, the
  percentages are not precise.
- The two local judges disagree by a few items per meeting, even on whether action recall goes up
  (`gpt-oss-20b`) or down (`qwen3.8-27b`). Only the precision gain is the same with both.
- The judge's matches were spot-checked by hand (IS1009a, cloud), not checked one by one.
- The input is AMI's manual transcript, so STT and diarization errors are not part of this
  measurement (WER/DER: WBS-6.3).
- **Plan deviation:** the plan names DeepEval with a free hosted judge. DeepEval sends judge calls per metric
  and per test case, often with the transcript as context, which the Groq free tier (200k tokens
  a day per model) does not allow for more than a few meetings. The script instead asks the judge
  once per meeting and list, with a judge from another model family than the extractor.

## Faithfulness (NFR-15): not measured yet

NFR-15 asks for a DeepEval faithfulness score of at least 0.80: the share of extracted items that
the transcript supports. The tables above do not show this. They compare the items with the AMI
summary, so an item the meeting really contains but the summary leaves out counts against
precision and not against faithfulness.

The script has a `faithfulness` step for it:

- The judge gets one transcript excerpt at a time and the extracted items, as the user sees them
  (with assignee and rationale), and returns the items that excerpt supports.
- An item counts as supported when any excerpt supports it. Supported items are not sent again,
  and the step stops when every item is supported.
- Excerpts have the same size as in `extract()` (8,000 characters), so one request stays within
  the free tier's tokens per minute.
- Score = supported items / all items, per prompt version, counted over items.
- Limit: an item whose parts are said in two different excerpts (the task in one, the person in
  another) may count as not supported, so the score is a lower bound.

Not run yet: the Groq daily quota was used up by the measurements above. Planned: the new prompt
only, the 3 cloud meetings (41 items) with judge `qwen3.8-27b` and the 6 local meetings (52 items)
with judge `gpt-oss-20b`, so no model judges its own family's output.

## Per meeting

Cloud (judge `qwen3.8-27b`):

| Prompt | Meeting | Actions expected | extracted | matched | Decisions expected | extracted | matched |
|---|---|---|---|---|---|---|---|
| old | ES2004d | 2 | 2 | 0 | 6 | 9 | 2 |
| old | IS1009a | 3 | 0 | 0 | 4 | 2 | 0 |
| old | IS1009c | 4 | 1 | 1 | 3 | 3 | 2 |
| new | ES2004d | 2 | 2 | 0 | 6 | 21 | 6 |
| new | IS1009a | 3 | 3 | 3 | 4 | 6 | 2 |
| new | IS1009c | 4 | 5 | 2 | 3 | 4 | 2 |

Local (matched: judge `gpt-oss-20b` / judge `qwen3.8-27b`):

| Prompt | Meeting | Actions expected | extracted | matched | Decisions expected | extracted | matched |
|---|---|---|---|---|---|---|---|
| old | ES2004d | 2 | 7 | 0 / 0 | 6 | 8 | 1 / 2 |
| old | IS1009a | 3 | 4 | 2 / 2 | 4 | 2 | 1 / 1 |
| old | IS1009c | 4 | 4 | 2 / 2 | 3 | 3 | 1 / 1 |
| old | IS1009d | 1 | 7 | 0 / 0 | 9 | 4 | 2 / 2 |
| old | TS3003b | 2 | 9 | 2 / 0 | 11 | 11 | 7 / 6 |
| old | TS3003c | 3 | 9 | 1 / 1 | 6 | 6 | 2 / 3 |
| new | ES2004d | 2 | 3 | 1 / 0 | 6 | 3 | 0 / 0 |
| new | IS1009a | 3 | 2 | 1 / 0 | 4 | 3 | 0 / 0 |
| new | IS1009c | 4 | 4 | 2 / 2 | 3 | 4 | 2 / 2 |
| new | IS1009d | 1 | 1 | 0 / 0 | 9 | 1 | 0 / 0 |
| new | TS3003b | 2 | 8 | 2 / 2 | 11 | 11 | 6 / 7 |
| new | TS3003c | 3 | 5 | 2 / 0 | 6 | 7 | 3 / 4 |

## How to run it again

Unpack the AMI manual annotations (`ami_public_manual_1.6.2.zip`) to `tmp/ami/manual`, and save the
two prompt versions as `tmp/eval/prompts_old.py` and `tmp/eval/prompts_new.py`. The API key comes
from `INFERENCE_API_KEY` in `.env`. Each step skips the meetings it has already done, so a run
stopped by the daily limit continues the next day.

```bash
# 1. extraction, once per prompt version (local: INFERENCE_MODE=local, the Ollama URL, qwen2.5:7b)
INFERENCE_MODE=cloud INFERENCE_API_BASE=https://api.groq.com/openai/v1 \
LLM_MODEL=openai/gpt-oss-120b \
python -m scripts.eval_extraction extract --ami tmp/ami/manual --out tmp/eval \
    --variant new --prompts tmp/eval/prompts_new.py
# 2. judge, with a model from another family
INFERENCE_MODE=cloud INFERENCE_API_BASE=https://api.groq.com/openai/v1 \
LLM_MODEL=qwen/qwen3.8-27b \
python -m scripts.eval_extraction judge --ami tmp/ami/manual --out tmp/eval
# 3. report (also written to tmp/eval/report.md)
python -m scripts.eval_extraction report --out tmp/eval
# 4. faithfulness (NFR-15) of one prompt version (also written to tmp/eval/faithfulness.md)
INFERENCE_MODE=cloud INFERENCE_API_BASE=https://api.groq.com/openai/v1 \
LLM_MODEL=qwen/qwen3.8-27b \
python -m scripts.eval_extraction faithfulness --ami tmp/ami/manual --out tmp/eval --variant new
```
