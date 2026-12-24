# AI log — wbs-12.4-llm-base-url
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `fix/wbs-12.4-llm-base-url` · PR: <#>

Planned: W9 (2026-12-21) · Delivered: <date of the PR>

Found while reviewing #60 (Groq defaults): `llm_client` checked the address only in local mode.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> tamam, branch aç ve test-first başla

(Answer to the AI's explanation: in cloud mode an empty `INFERENCE_API_BASE` became `None`, and
the OpenAI SDK then uses its own default address, `api.openai.com`.)

**Result:** Test first: a new parametrized test in `tests/unit/test_llm_client.py` (empty and
whitespace-only address in cloud mode). It failed for the reason the review predicted: the
request really reached the mocked `api.openai.com` and got its 401. Then three lines in
`_resolve_client_config`: cloud mode now raises `ValueError("INFERENCE_API_BASE must be
configured in cloud mode")`, as local mode already did. No request is sent, and the key is not in
the message. No Groq default was added, for the reason given in #60 (local mode must never fall
back to the cloud).
**Kept / changed / rejected:** <to fill after review>

## Why it matters
- With an empty address, the Groq key (in the `Authorization` header) and the masked transcript
  went to OpenAI. The job then failed with a 401, but the key had already left.
- In the pipeline, `transcribe.py` stops first in cloud mode without an address, so the job never
  reached extraction. The client did not rely on that order, though, and since #60 an empty
  `LLM_MODEL` no longer stops a forgotten setup early.
- On Render, `INFERENCE_API_BASE` is typed by hand in the dashboard (`sync: false`).

## Files changed in this branch

| File | Change |
|---|---|
| `app/services/llm_client.py` | Cloud mode requires `INFERENCE_API_BASE`; never falls back to the SDK's default address. |
| `tests/unit/test_llm_client.py` | New test: empty or blank address in cloud mode → `ValueError`, no request sent, key not in the message. |
| `docs/ai-prompts/wbs-12.4-llm-base-url.md` | This log. |

## Test results (2026-12-20, local, PostgreSQL 16 from `docker compose up -d postgres`, FFmpeg on PATH)

| Command | Result |
|---|---|
| new test before the fix | 2 failed (request sent to `api.openai.com`, 401) |
| `pytest tests/unit/test_llm_client.py` | 15 passed |
| `ruff check .` | All checks passed |
| `pytest` (whole suite) | 980 passed, 1 skipped (opt-in real-model test), 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only, not related to this change |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 22 | 6,355 | 2,021,078 / 9,818 | n/a (see below) | Claude Code session file (session `bac4d8c3`): `usage` of the 9 responses from 2026-12-19T21:26:51Z (question about the bug) to 21:35:17Z (token request) | <#> |

The work came up in the middle of a long session of PR reviews and multi-turn debugging, so the
session totals from `ccusage` cannot be split. The row therefore sums the `usage` that Claude Code
recorded for each response of this work in the session file (deduplicated by message id). Not
included: finding the bug during the #60 review (mixed with other work) and writing this row.
Cost: n/a, because `ccusage` reports cost only per session and no reading was taken before this
work started. Fix only, without the explanation (7 responses from 21:28:07Z): 16 / 5,027 /
1,579,891 / 9,015.
