# AI log — wbs-12.4-llm-json-schema
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `fix/wbs-12.4-llm-json-schema` · PR: #68

Planned: W9 (2026-12-21) · Delivered: 2026-12-20

Found while measuring the extraction prompt of #67 on public AMI meetings in cloud mode (Groq,
`openai/gpt-oss-120b`): the run stopped at the first meeting every time, with Groq answering
`400 – Parsing failed. The model generated output that could not be parsed`.

## Prompts

### P1 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> llm_client'taki parsing failed hatasını konuşalım

**Result:** Explanation: `llm_client` uses Instructor's tool-call mode; Groq parses the model's tool
call itself and answers 400 when it cannot. `_is_transient` retries 429/5xx and network errors
only, and Instructor's validation retries do not cover an API error, so one such chunk fails the
whole extracting stage (and a job retry sends every chunk again). First proposal: retry this 400.
**Kept / changed / rejected:** <to fill after review>

### P2 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> ölçüm ne durumda nereden kontrol edebiliriz

**Result:** The measurement had failed again on the same chunk four times in a row, so the AI
stopped it and sent the chunks of AMI meeting ES2004d one by one. The failures were not random:
the three failing chunks were the ones with nothing to extract. There the model wrote its
reasoning instead of calling the tool (`output_parse_failed`), called a tool named `json`
(`tool_use_failed`), or wrote plain JSON without a call (`tool_use_failed`). The same three chunks
in Instructor's JSON-schema mode all passed (one now gave 1 item and 1 decision instead of
nothing). A retry alone would not have fixed it, so the plan changed to the JSON-schema mode.
**Kept / changed / rejected:** <to fill after review>

### P3 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> tamam uygulayalım ama sonra testleri tekrar deneyelim lokalde de deneyelim hatta

**Result:** Tests first: the fake answers in `tests/unit/test_llm_client.py` became JSON answers,
plus a test that the request has `response_format: json_schema` and no `tools` (9 failed before
the change). The local check then showed a regression: on Ollama, `qwen2.5:7b` held to a JSON
schema returned nothing with the old prompt and lost the action item with the new prompt (the
item #67 was written for). The AI stopped and proposed choosing the mode per inference mode.
**Kept / changed / rejected:** <to fill after review>

### P4 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> evet, modu inference moduna göre seçelim

**Result:** `_structured_output_mode(settings)`: cloud → `instructor.Mode.JSON_SCHEMA`, local →
`instructor.Mode.TOOLS` (as before). Tests: cloud sends a JSON schema and no tools; local sends
the tool and no `response_format` (2 failed before the change). Checked again for real, see below.
**Kept / changed / rejected:** <to fill after review>

### P5 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> tamam, bitince hakem adımını çalıştırırız. şimdi enes şöyle yazmış: [Enes's reply: yes, add it
> to #68; `FakeLLM.handle` is the only place that reads `tools`; keep the tool-call answer when the
> request has `tools`, otherwise answer with plain JSON in `message.content` and
> `finish_reason: "stop"`]

**Result:** CI on #68 had failed in the acceptance scenarios (#21, merged after this branch was
created): `FakeLLM` in `tests/acceptance/steps/extraction.py` (Enes's file, changed with his
approval) read `body["tools"]`, which cloud-mode requests no longer have (`KeyError: 'tools'`).
After a rebase on `project-template`, `FakeLLM` answers a tool call when the request has `tools`
and a JSON message otherwise. `pytest tests/acceptance tests/e2e` against the local Postgres
(`epilogos_test`): 59 passed.
**Kept / changed / rejected:** <to fill after review>

### P6 — 2026-12-20 · Claude Code (claude-opus-5-5)
**Prompt:**
> #68'e yeniden deneme eklemesini yapalım

**Result:** while running the AMI evaluation with JSON schema, Groq still answered a few requests
with 400 `json_validate_failed` ("Failed to generate JSON" / "Failed to validate JSON"); the same
request passed on the next try. `_is_transient` now also retries a 400 whose error code is
`json_validate_failed`, `tool_use_failed` or `output_parse_failed`, with the same backoff and
limit as 429/5xx. Other 400s still fail at once. The log line shows only the status and the error
code, never the message body (`failed_generation` can quote the transcript). Tests first: 5 failed
before the change (4 codes/messages retried once, giving up after the retries), all pass after it.
**Kept / changed / rejected:** <to fill after review>

## Checks with real models (2026-12-20)

| Run | Old prompt | New prompt (#67) |
|---|---|---|
| Local, Ollama `qwen2.5:7b`, 5-min sprint planning, JSON schema (rejected) | nothing | decision only, the story is lost |
| Local, same, tool calls (this branch) | "Provide rationale…", "Align story points" (both wrong), decision | "Build the profile photo upload functionality", decision (same as for #67) |
| Cloud, Groq `gpt-oss-120b`, same recording (this branch) | "Explain priorities", decision | "Implement profile photo upload" (Uday), 3 decisions |
| Cloud, the three ES2004d chunks that failed with tool calls | — | 3 of 3 pass |

Each local variant ran twice with the same output both times. Not checked: Render itself.

## Files changed in this branch

| File | Change |
|---|---|
| `app/services/llm_client.py` | `_structured_output_mode`: JSON schema in cloud mode, tool calls in local mode. Retry of Groq's 400s for unparsable structured output (P6). |
| `tests/unit/test_llm_client.py` | Fake answers as JSON (cloud) or tool call (local); two tests for the request format per mode; retry tests for the Groq 400 codes (P6). |
| `tests/acceptance/steps/extraction.py` (Enes, with his approval) | `FakeLLM` answers JSON when the request has no `tools`. |
| `docs/ai-prompts/wbs-12.4-llm-json-schema.md` | This log. |

## Test results (2026-12-20, local)

| Command | Result |
|---|---|
| changed tests before the change | 9 failed (JSON schema), then 2 failed (local keeps tool calls) |
| `pytest tests/unit/test_llm_client.py` | 17 passed |
| `ruff check .` | All checks passed |
| `pytest tests/unit` | 839 passed, 1 skipped, 1 failed: `test_render_start.py::test_when_one_process_stops_the_other_is_stopped_and_the_script_fails`, Windows only, not related to this change |
| after the rebase on #21: `pytest tests/acceptance tests/e2e` (local Postgres) | 59 passed |
| after the rebase on #21: `pytest tests/unit` | 878 passed, 1 skipped, 1 failed (the same Windows-only test) |
| P6, new tests before the change | 5 failed |
| P6: `pytest tests/unit/test_llm_client.py` | 23 passed |
| P6: `ruff check .` | All checks passed |
| P6: `pytest tests/unit` | 870 passed, 1 skipped, 1 failed (the same Windows-only test) |
| P6: `pytest tests/acceptance tests/e2e` (local Postgres) | 59 passed |

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 76 | 25,933 | 8,128,932 / 29,348 | n/a (see below) | Claude Code session file (session `bac4d8c3`): `usage` of the 30 responses from 2026-12-20T11:44:42Z (P1) to 12:02:12Z (writing this log) | #68 |

This work ran in the same long session as the AMI measurement, so the session totals from
`ccusage` cannot be split. The row sums the `usage` Claude Code recorded for each response of this
work in the session file (deduplicated by message id). It includes restarting the AMI measurement
with the fix. Not included: the first two failed measurement runs before P1, and the responses
after 12:02:12Z (finishing this file and the commit commands). Cost: n/a, because `ccusage`
reports cost only per session.
