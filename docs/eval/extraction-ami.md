# Extraction quality on AMI meetings

İlke Başak Baydar · WBS-8.2 (Plan D-03, §1.4 "AI quality") · measured 2026-12-20; faithfulness
and 6 more local meetings 2026-12-22; second judge, cloud cross-judge and the #87 prompt
2026-12-23

How well do the extracted action items and decisions match what people wrote down after the same
meeting, and does the transcript support them? This compares three versions of the extraction
prompt: before #67, after #67, and after #87, in cloud mode and in local mode.

## Setup

| | |
|---|---|
| Meetings | AMI ES2004d, IS1009a, IS1009c, IS1009d, TS3003b, TS3003c (manual annotations 1.6.2, CC BY 4.0); local mode also ES2008b, ES2016b, IS1005c, IS1008d, TS3011b, TS3012b (new and #87 prompts) |
| Input | AMI's manual transcript, speakers A–D shown as "Speaker 1…4" in order of first speech, sent through the app's own `extract()` (chunking, masking of the output, merging) |
| Expected items | the `<actions>` and `<decisions>` sentences of AMI's human-written summary of each meeting |
| Prompts | **old**: `app/pipeline/prompts/extraction.py` on `project-template` (`611f6d9`); **new**: #67 (`a03b084`); **#87**: `a6298a3` (in-meeting work, a definition of a decision, item wording, unclear assignees) |
| Cloud extraction | Groq `openai/gpt-oss-120b`, JSON-schema output (#68) |
| Local extraction | Ollama `qwen2.5:7b`, tool calls |
| Judge | a hosted model matches extracted items to expected items, one to one, list against list; it never sees the transcript. Main judge, from another family than the extractor: cloud `qwen/qwen3.8-27b`, local `openai/gpt-oss-20b`. Second judge: the other model, from the same family as the extractor (see Limits) |
| Script | `scripts/eval_extraction.py` (steps `extract`, `judge`, `faithfulness`, `report`) |

**Recall** = expected items that were found. **Precision** = extracted items that match an expected
item. AMI summaries are short, so a real task the summary leaves out counts against precision:
read precision as "agreement with the summary", not as a hallucination rate. That is what
faithfulness measures (below).

## Results

### Cloud, `gpt-oss-120b`, 3 meetings (9 actions, 13 decisions), judge `qwen3.8-27b`

| Prompt | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|
| Old | 1/9 (11%) | 1/3 (33%) | 4/13 (31%) | 4/14 (29%) |
| New | 5/9 (56%) | 5/10 (50%) | 10/13 (77%) | 10/31 (32%) |
| **#87** | 4/9 (44%) | **4/7 (57%)** | 9/13 (69%) | **9/24 (38%)** |

Only ES2004d, IS1009a and IS1009c: the free daily token limit of Groq for `gpt-oss-120b`
(200k tokens) ran out before the other three.

### Local, `qwen2.5:7b`, 6 meetings (15 actions, 39 decisions)

| Prompt | Judge | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|---|
| Old | gpt-oss-20b | 7/15 (47%) | 7/40 (18%) | 14/39 (36%) | 14/34 (41%) |
| New | gpt-oss-20b | 8/15 (53%) | 8/23 (35%) | 11/39 (28%) | 11/29 (38%) |
| Old | qwen3.8-27b | 5/15 (33%) | 5/40 (12%) | 15/39 (38%) | 15/34 (44%) |
| New | qwen3.8-27b | 4/15 (27%) | 4/23 (17%) | 13/39 (33%) | 13/29 (45%) |
| **#87** | qwen3.8-27b | 5/15 (33%) | **5/15 (33%)** | 14/39 (36%) | **14/29 (48%)** |

### Local, `qwen2.5:7b`, 6 more meetings (31 actions, 53 decisions)

The first six meetings are the AMI test-set meetings with the most expected items; the other
test-set meetings have only 0–3 expected actions each. These six come from the rest of AMI, two per
scenario series (ES, IS, TS), chosen for the most expected actions. No AMI text is in the prompt,
so it does not matter that they are outside the test set.

| Prompt | Judge | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|---|
| New | gpt-oss-20b | 17/31 (55%) | 17/46 (37%) | 18/53 (34%) | 18/47 (38%) |
| New | qwen3.8-27b | 17/31 (55%) | 17/46 (37%) | 15/53 (28%) | 15/47 (32%) |
| **#87** | qwen3.8-27b | 18/31 (58%) | **18/36 (50%)** | 14/53 (26%) | **14/34 (41%)** |

All 12 local meetings:

| Prompt | Judge | Actions recall | Actions precision | Decisions recall | Decisions precision |
|---|---|---|---|---|---|
| New | gpt-oss-20b | 25/46 (54%) | 25/69 (36%) | 29/92 (32%) | 29/76 (38%) |
| New | qwen3.8-27b | 21/46 (46%) | 21/69 (30%) | 28/92 (30%) | 28/76 (37%) |
| **#87** | qwen3.8-27b | 23/46 (50%) | **23/51 (45%)** | 28/92 (30%) | **28/63 (44%)** |

The 6 more meetings give almost the same action recall and precision as the first six with the
new prompt (53% / 35% with `gpt-oss-20b`), so those numbers were not luck of the sample.

## Findings

- **Cloud, #67:** the new prompt finds five times as many of the expected action items (1 → 5 of
  9) and more than twice as many decisions (4 → 10 of 13), on meetings unlike the sprint planning
  the rules came from. So the rules are not tuned to one recording.
- **Cloud, #67:** the old prompt copied a few-shot example: in ES2004d it returned "Send test
  checklist – Ayse", the second example's output word for word. A rule of the new prompt forbids
  this.
- **Local, #67:** the new prompt cuts the noise. Action items drop from 40 to 23, so action
  precision roughly doubles with both judges. Recall stays about the same.
- **Both modes, #87:** after #67 the main weakness was decision precision (21 decisions in
  ES2004d in cloud mode, 6 expected). #87 defines what a decision is and that work done in the
  meeting itself is not an action item. Precision goes up in both modes and for both item kinds
  (local actions 30% → 45%, local decisions 37% → 44%, cloud decisions 32% → 38%). Local recall
  does not drop (actions +2 matches, decisions equal).
- **Cloud, #87, caveat:** recall is one match lower for actions (5 → 4 of 9) and for decisions
  (10 → 9 of 13). With 3 meetings this is within run-to-run noise, and faithfulness stays 1.00,
  but the demo runs in cloud mode, so this should be watched on more cloud meetings.
- **Local:** the 7B model is the limit more than the prompt. Improving the model is not a goal of
  this project.

## Limits

- Small sample: 3 meetings in cloud mode, 12 in local mode (6 with the old prompt). The direction
  is clear, the percentages are not precise. Results vary a lot per meeting (action recall 0–100%
  in the six added meetings).
- The two local judges disagree by a few items per meeting, most on decisions (`qwen3.8-27b` is a
  little stricter). They give the same action totals on the 6 more meetings (not the same per meeting), and the
  same direction for precision.
- #87 was judged with `qwen3.8-27b` only: when it was measured, the daily limit of `gpt-oss-20b`
  was still used up by the previous day's runs. Each comparison above uses the same judge for both
  prompts.
- In local mode the main judge is `gpt-oss-20b`, from another family than `qwen2.5:7b`.
  `qwen3.8-27b` was added as a second judge for the old/new comparison; it is from the same family
  as the local extractor, so it is not an independent judge there. Every local #87 result
  (including faithfulness 0.98) has only this judge, so the independent local number is the
  `gpt-oss-20b` one (faithfulness 0.91 over 12 meetings). In cloud mode the main judge is
  `qwen3.8-27b`; the `gpt-oss-20b` cross-check is from the same family as `gpt-oss-120b` and agrees
  with it item by item.
- The judge's matches were spot-checked by hand (IS1009a, cloud), not checked one by one.
- The input is AMI's manual transcript, so STT and diarization errors are not part of this
  measurement (WER/DER: WBS-6.3).
- **Plan deviation:** the plan names DeepEval with a free hosted judge. DeepEval sends judge calls
  per metric and per test case, often with the transcript as context, which the Groq free tier
  (200k tokens a day per model) does not allow for more than a few meetings. The script instead
  asks the judge once per meeting and list. The main judge of each mode is from another model
  family than the extractor; the second judges are not (see above).

## Faithfulness (NFR-15)

NFR-15 asks for a faithfulness score of at least 0.80: the share of extracted items that the
transcript supports. The recall and precision tables do not show this. They compare the items with
the AMI summary, so an item the meeting really contains but the summary leaves out counts against
precision and not against faithfulness.

How the `faithfulness` step works:

- The judge gets one transcript excerpt at a time and the extracted items, as the user sees them
  (with assignee and rationale), and returns the items that excerpt supports.
- An item counts as supported when any excerpt supports it. Supported items are not sent again,
  and the step stops when every item is supported.
- Excerpts have the same size as in `extract()` (8,000 characters), so one request stays within
  the free tier's tokens per minute.
- Score = supported items / all items, counted over items.
- Limit: an item whose parts are said in two different excerpts (the task in one, the person in
  another) may count as not supported, so the score is a lower bound.

| Prompt | Mode | Meetings | Judge | Actions supported | Decisions supported | Faithfulness |
|---|---|---|---|---|---|---|
| New | Cloud | 3 | `qwen3.8-27b` | 10/10 | 31/31 | **1.00** (41/41) |
| New | Cloud | 3 | `gpt-oss-20b` | 10/10 | 31/31 | **1.00** (41/41) |
| New | Local | first 6 | `gpt-oss-20b` | 18/23 | 24/29 | **0.81** (42/52) |
| New | Local | 6 more | `gpt-oss-20b` | 45/46 | 45/47 | **0.97** (90/93) |
| New | Local | 12 | `gpt-oss-20b` | 63/69 | 69/76 | **0.91** (132/145) |
| #87 | Cloud | 3 | `qwen3.8-27b` | 7/7 | 24/24 | **1.00** (31/31) |
| #87 | Local | first 6 | `qwen3.8-27b` | 15/15 | 28/29 | **0.98** (43/44) |

Both modes reach the 0.80 target with every prompt and judge measured. Per meeting, local mode
with the new prompt ranges from 0.00 (IS1009d, 0 of 2 items) to 1.00 (5 of the 12 meetings).

With the same judge (`gpt-oss-20b`) for both modes, cloud mode scores 1.00 and local mode 0.91, so
the gap comes from the extraction model, not from the judge. `qwen3.8-27b` and `gpt-oss-20b` give
the same cloud score item by item, including the 21 decisions of ES2004d, so the cloud 1.00 is not
a lenient judge.

#87 was measured with `qwen3.8-27b` only (see Limits), so its local 0.98 and the new prompt's 0.81
on the same 6 meetings come from different judges and are not a like-for-like comparison; both
are above the target. `qwen3.8-27b` is from the same family as the local extractor, so the local
0.98 is not an independent result; the independent local number is 0.91 (`gpt-oss-20b`).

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
| #87 | ES2004d | 2 | 2 | 0 | 6 | 8 | 3 |
| #87 | IS1009a | 3 | 1 | 1 | 4 | 11 | 4 |
| #87 | IS1009c | 4 | 4 | 3 | 3 | 5 | 2 |

Local, first 6 meetings (matched: judge `gpt-oss-20b` / judge `qwen3.8-27b`; #87 `qwen3.8-27b`
only):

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
| #87 | ES2004d | 2 | 1 | 0 | 6 | 10 | 4 |
| #87 | IS1009a | 3 | 2 | 0 | 4 | 3 | 0 |
| #87 | IS1009c | 4 | 3 | 2 | 3 | 2 | 1 |
| #87 | IS1009d | 1 | 0 | 0 | 9 | 1 | 0 |
| #87 | TS3003b | 2 | 3 | 2 | 11 | 9 | 6 |
| #87 | TS3003c | 3 | 6 | 1 | 6 | 4 | 3 |

Local, 6 more meetings (matched: judge `gpt-oss-20b` / judge `qwen3.8-27b`; #87 `qwen3.8-27b`
only; faithfulness of the new prompt with `gpt-oss-20b` = supported / extracted):

| Prompt | Meeting | Actions expected | extracted | matched | Decisions expected | extracted | matched | Faithfulness |
|---|---|---|---|---|---|---|---|---|
| new | ES2008b | 7 | 7 | 5 / 5 | 10 | 2 | 0 / 0 | 8/9 |
| new | ES2016b | 4 | 7 | 1 / 2 | 12 | 4 | 3 / 2 | 11/11 |
| new | IS1005c | 4 | 5 | 4 / 4 | 8 | 14 | 7 / 7 | 17/19 |
| new | IS1008d | 4 | 6 | 1 / 2 | 5 | 3 | 0 / 1 | 9/9 |
| new | TS3012b | 7 | 13 | 4 / 4 | 10 | 15 | 6 / 5 | 28/28 |
| new | TS3011b | 5 | 8 | 2 / 0 | 8 | 9 | 2 / 0 | 17/17 |
| #87 | ES2008b | 7 | 4 | 4 | 10 | 1 | 1 | – |
| #87 | ES2016b | 4 | 5 | 2 | 12 | 4 | 2 | – |
| #87 | IS1005c | 4 | 5 | 4 | 8 | 8 | 6 | – |
| #87 | IS1008d | 4 | 4 | 2 | 5 | 3 | 1 | – |
| #87 | TS3012b | 7 | 12 | 5 | 10 | 11 | 4 | – |
| #87 | TS3011b | 5 | 6 | 1 | 8 | 7 | 0 | – |

## How to run it again

Unpack the AMI manual annotations (`ami_public_manual_1.6.2.zip`) to `tmp/ami/manual`, and save
each prompt version as a copy of `extraction.py`, e.g. `tmp/eval/prompts_old.py` and
`tmp/eval/prompts_new.py`. The API key comes from `INFERENCE_API_KEY` in `.env`. Each step skips
the meetings it has already done, so a run stopped by the daily limit continues the next day; use
a separate `--out` folder per judge, since the judge's answers are saved per meeting. On Windows,
set `PYTHONIOENCODING=utf-8`: the report contains "≥", which the console cannot print otherwise.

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
