# AI log — wbs-3.2-job-chain
Member: Mehmet Enes Tekgöz · WBS: 3.2 · PR: <link when opened>

## Prompts

### P1 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt:**
> Evet, başla

(Answer to the agent's proposal to start the database-free part of WBS-3.2 — stage order, the
4-attempt rule and resuming from checkpoints — while WBS-1.1 is not merged.)

**Result:** `app/workers/stages.py` with the job state rules of CONTRACTS §2.7 as pure functions:
stage order per mode (diarizing in `local` only), attempts counted per stage from 1 with at most 4
(FR-13, AC-09), resume points that hold no unmasked text (`preprocessing`, `masking`, `extracting`;
FR-45, AC-53, AC-54), worker-start handling of interrupted jobs (AC-56) and processing order with
interrupted jobs first (FR-46, AC-55). Tests written first and seen failing.
**Kept / changed / rejected:** Kept. `queue_position` is not implemented yet: CONTRACTS says
0-based, AC-08 says 1-based; raised on PR #6 and waiting for the answer.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
