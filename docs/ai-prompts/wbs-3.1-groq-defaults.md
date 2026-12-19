# AI log — wbs-3.1-groq-defaults
Member: Muhammed Yunus Doğru · WBS: 3.1 · PR: <link when opened>

**Roles in this work**
- Yunus: directed the work; reviewed every result; approved every commit, push, PR, review and merge.
- Claude Code agent: wrote the change and the tests, ran the checks, wrote descriptive commit
  messages and presented each step to Yunus for approval.

## Prompts

### P1 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt (word for word; items 1 and 3 of the same message were about merging #54 and #55 and
waiting on #57):**
> 2. New small PR, branch feat/wbs-3.1-groq-defaults from the new project-template (I own
>    .env.example and config.py): add the Groq defaults İlke agreed on —
>    INFERENCE_API_BASE=https://api.groq.com/openai/v1, STT_MODEL=whisper-large-v3,
>    LLM_MODEL=openai/gpt-oss-120b — to .env.example (key stays empty) and, if config.py has no
>    defaults for them, there too. Test-first if config changes. Reviewer: ilkebaydar.
>    Show me before push.

**Result:** `config.py` had empty defaults for all three. Test-first (2 of 3 new tests red, then
green): `.env.example` now has the Groq address and both models, the key stays empty;
`config.py` defaults `STT_MODEL` and `LLM_MODEL` to the agreed models. `INFERENCE_API_BASE` keeps
no default in `config.py`: the LLM client refuses local mode without an explicit address
(NFR-05, local runs stay on this machine), and a Groq default would send local-mode extraction
requests to the cloud. A test keeps it empty.
**Kept / changed / rejected:** Kept, with the address left out of `config.py` for the reason above
(shown to Yunus before the push).

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | Muhammed Yunus Doğru | 3.1 | Claude Code / claude-opus-5-5 | 42 | 12833 | 4761488 / 22100 | $1.39 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-19 17:28 (UTC+3) minus the 17:16 reading (total 148603728 − 143807265 = 4796463). Same session also covered pushing the session-expiry fix to PR #57 and merging PRs #54 and #55 | #… |
