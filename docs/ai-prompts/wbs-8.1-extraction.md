# AI log — wbs-8.1-extraction
Member: İlke Başak Baydar · WBS: 8.1 · Branch: `feat/wbs-8.1-extraction`

## Prompts

### P1 — 2026-12-12 · Antigravity IDE (Gemini Hydrogen High)
**Prompt:**
> WBS-8.0 is reviewed, committed, pushed, and its AI log is recorded. I have switched to branch `feat/wbs-8.1-extraction` (branched from `feat/wbs-8.0-llm-client`). Now proceed to Activity 2 (WBS-8.1) ONLY, following all requirements and acceptance criteria specified in the attached member brief `.md` for Activity 2 as well as `AGENTS.md` and `docs/CONTRACTS.md`: write unit tests first (`tests/unit/test_extraction.py`), implement `app/services/extraction.py`, and run `ruff check .` and `pytest`. Do not commit or push any changes; leave them in the working tree and stop for my review before starting Activity 3.

**Result:** Antigravity caught that `AGENTS.md` §2, `docs/CONTRACTS.md` §2.3, and Activity 2 of the member brief specify `app/schemas/extraction.py` and `app/pipeline/prompts/` (reserving `app/pipeline/extract.py` for WBS-8.2) rather than `app/services/extraction.py`, and paused to confirm target paths before modifying files.

**Kept / changed / rejected:** Accepted the agent's clarification to follow `AGENTS.md`, `docs/CONTRACTS.md`, and the brief paths.

---

### P2 — 2026-12-12 · Antigravity IDE (Gemini Hydrogen High)
**Prompt:**
> Follow AGENTS.md, CONTRACTS.md & brief: implement app/schemas/extraction.py and app/pipeline/prompts/ with tests/unit/test_extraction.py first.

**Result:** Followed test-first workflow: created 21 unit tests in `tests/unit/test_extraction.py` covering Pydantic schema validation, default `"Medium"` priority normalization, blank-string rejection, few-shot prompt message construction, and NFR-19 prompt injection defenses; then implemented `app/schemas/extraction.py` (`ActionItemDraft`, `DecisionDraft`, `ExtractionResult`) and `app/pipeline/prompts/` (`extraction.py`, `__init__.py` with `EXTRACTION_SYSTEM_PROMPT`, `FEW_SHOT_EXAMPLES`, `build_extraction_messages`, and `<transcript>` delimiter escaping). Verified `ruff check .` (`All checks passed!`) and `pytest tests/unit` (`81 passed`).

**Kept / changed / rejected:** Kept as generated after manual review of all three source files and test suite.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | Branch |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | İlke Başak Baydar | 8.1 | Antigravity IDE / Gemini Hydrogen (High) | 120,000 cumulative session total (context: 120K / 512K, 23%; +22.1K context growth from 97.9K in shared session) | included in 120K total | n/a | n/a | Antigravity Panel (`Conversation Context`) | `feat/wbs-8.1-extraction` |

*Note: Continued in the same Antigravity session after WBS-8.0 (which ended at 97.9K / 512K, 19%); `120K / 512K (23%)` is the exact cumulative context figure displayed at the end of WBS-8.1.*