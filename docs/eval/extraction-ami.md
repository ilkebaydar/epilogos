# Extraction quality on AMI meetings

İlke Başak Baydar · WBS-8.2 (Plan D-03, §1.4 "AI quality") · measured 2026-12-20; faithfulness
and 6 more local meetings 2026-12-22

How well do the extracted action items and decisions match what people wrote down after the same
meeting? This compares the extraction prompt before and after #67, in cloud mode and in local mode.

## Setup

| | |
|---|---|
| Meetings | AMI ES2004d, IS1009a, IS1009c, IS1009d, TS3003b, TS3003c (manual annotations 1.6.2, CC BY 4.0); local mode also ES2008b, ES2016b, IS1005c, IS1008d, TS3011b, TS3012b (new prompt only) |
| Input | AMI's manual transcript, speakers A–D shown as "Speaker 1…4" in order of first speech, sent through the app's own `extract()` (chunking, masking of the output, merging) |
| Expected items | the `<actions>` and `<decisions>` sentences of AMI's human-written summary of each meeting |
| Prompts | **old**: `app/pipeline/prompts/extraction.py` on `project-template` (`611f6d9`); **new**: #67 (`a03b084`) |
| Cloud extraction | Groq `openai/gpt-oss-120b`, JSON-schema output (#68) |
| Local extraction | Ollama `qwen2.5:7b`, tool calls |
| Judge | a model from another family matches extracted items to expected items, one to one, list against list; it never sees the transcript. Cloud: `qwen/qwen3.8-27b`. Local: `qwen/qwen3.8-27b` and `openai/gpt-oss-20b` |
| Script | `scripts/eval_extraction.py` (steps `extract`, `judge`, `faithfulness`, `report`) |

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

### Local, `qwen2.5:7b`, 6 more meetings (31 actions, 53 decisions), new prompt, judge `gpt-oss-20b`

The first six meetings are the AMI test-set meetings with the most expected items; the other
test-set meetings have only 0–3 expected actions each. These six come from the rest of AMI, two per
scenario series (ES, IS, TS), chosen for the most expected actions. No AMI text is in the prompt,
so it does not matter that they are outside the test set.

| Meetings | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|
| 6 more | 17/31 (55%) | 17/46 (37%) | 18/53 (34%) | 18/47 (38%) |
| All 12 | 25/46 (54%) | 25/69 (36%) | 29/92 (32%) | 29/76 (38%) |

The new meetings give almost the same action recall and precision as the first six (53% / 35%),
so those numbers were not luck of the sample.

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

- Small sample: 3 meetings in cloud mode, 12 in local mode (6 with the old prompt). The direction
  is clear, the percentages are not precise. Results vary a lot per meeting (action recall 25–100%
  in the six added meetings).
- The two local judges disagree by a few items per meeting, even on whether action recall goes up
  (`gpt-oss-20b`) or down (`qwen3.8-27b`). Only the precision gain is the same with both.
- The judge's matches were spot-checked by hand (IS1009a, cloud), not checked one by one.
- The input is AMI's manual transcript, so STT and diarization errors are not part of this
  measurement (WER/DER: WBS-6.3).
- **Plan deviation:** the plan names DeepEval with a free hosted judge. DeepEval sends judge calls per metric
  and per test case, often with the transcript as context, which the Groq free tier (200k tokens
  a day per model) does not allow for more than a few meetings. The script instead asks the judge
  once per meeting and list, with a judge from another model family than the extractor.

## Faithfulness (NFR-15)

NFR-15 asks for a faithfulness score of at least 0.80: the share of extracted items that the
transcript supports. The tables above do not show this. They compare the items with the AMI
summary, so an item the meeting really contains but the summary leaves out counts against
precision and not against faithfulness.

How the `faithfulness` step works:

- The judge gets one transcript excerpt at a time and the extracted items, as the user sees them
  (with assignee and rationale), and returns the items that excerpt supports.
- An item counts as supported when any excerpt supports it. Supported items are not sent again,
  and the step stops when every item is supported.
- Excerpts have the same size as in `extract()` (8,000 characters), so one request stays within
  the free tier's tokens per minute.
- Score = supported items / all items, counted over items. New prompt only.
- Limit: an item whose parts are said in two different excerpts (the task in one, the person in
  another) may count as not supported, so the score is a lower bound.

| Mode | Meetings | Judge | Actions supported | Decisions supported | Faithfulness |
|---|---|---|---|---|---|
| Cloud | 3 | `qwen3.8-27b` | 10/10 | 31/31 | **1.00** (41/41) |
| Local | first 6 | `gpt-oss-20b` | 18/23 | 24/29 | **0.81** (42/52) |
| Local | 4 of the 6 more | `gpt-oss-20b` | 24/25 | 21/23 | **0.94** (45/48) |
| Local | 10 | `gpt-oss-20b` | 42/48 | 45/52 | **0.87** (87/100) |

Both modes reach the 0.80 target. Per meeting, local mode ranges from 0.00 (IS1009d, 0 of 2
items) to 1.00 (TS3003b, 19 of 19).

**Not finished yet:**
- TS3011b and TS3012b (local): the daily token limit of `gpt-oss-20b` (200k) ran out.
- The cloud meetings with judge `gpt-oss-20b` as well. The two modes were judged by different
  models, and `qwen3.8-27b` supported every cloud item, including the 21 decisions of ES2004d (6
  expected), so it may be a lenient judge. With the same judge for both modes, the gap between
  them can be put down to the extraction model.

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

Local, 6 more meetings (new prompt, judge `gpt-oss-20b`; faithfulness = supported / extracted):

| Meeting | Actions expected | extracted | matched | Decisions expected | extracted | matched | Faithfulness |
|---|---|---|---|---|---|---|---|
| ES2008b | 7 | 7 | 5 | 10 | 2 | 0 | 8/9 |
| ES2016b | 4 | 7 | 1 | 12 | 4 | 3 | 11/11 |
| IS1005c | 4 | 5 | 4 | 8 | 14 | 7 | 17/19 |
| IS1008d | 4 | 6 | 1 | 5 | 3 | 0 | 9/9 |
| TS3012b | 7 | 13 | 4 | 10 | 15 | 6 | not run yet |
| TS3011b | 5 | 8 | 2 | 8 | 9 | 2 | not run yet |

## How to run it again

Unpack the AMI manual annotations (`ami_public_manual_1.6.2.zip`) to `tmp/ami/manual`, and save the
two prompt versions as `tmp/eval/prompts_old.py` and `tmp/eval/prompts_new.py`. The API key comes
from `INFERENCE_API_KEY` in `.env`. Each step skips the meetings it has already done, so a run
stopped by the daily limit continues the next day. On Windows, set `PYTHONIOENCODING=utf-8`:
the report contains "≥", which the console cannot print otherwise.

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
# 3. report (also written to tmp/eval/report.md); pass --meetings for other meetings than the default
python -m scripts.eval_extraction report --out tmp/eval
# 4. faithfulness (NFR-15) of one prompt version (also written to tmp/eval/faithfulness.md)
INFERENCE_MODE=cloud INFERENCE_API_BASE=https://api.groq.com/openai/v1 \
LLM_MODEL=qwen/qwen3.8-27b \
python -m scripts.eval_extraction faithfulness --ami tmp/ami/manual --out tmp/eval --variant new
```
