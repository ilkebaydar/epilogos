# AI log — contracts-diarize-stub
Member: Mehmet Enes Tekgöz · WBS: 3.2 (CONTRACTS update) · PR: https://github.com/ilkebaydar/epilogos/pull/18

This branch only changes two lines of `docs/CONTRACTS.md`. The code change it documents
(`stages_for_mode` in `app/workers/stages.py`) is logged in `wbs-3.2-job-chain.md`, P2.

## Prompts

### P1 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt:**
> Evet, başla

(Answer to the agent's proposal to update CONTRACTS after Furkan agreed on PR #13 that diarizing
runs in local and stub mode and is skipped only in cloud, and İlke agreed in the team chat.)

**Result:** On a branch from `project-template`: §2.2 file map, `app/pipeline/diarize.py` "local and
stub; refuses in cloud"; §2.7 stage order, `diarizing (local and stub; skipped in cloud)`.
**Kept / changed / rejected:** Kept. A conflict with PR #6 (the next line, "at most 4 attempts") was
expected; the PR was opened only after #6 merged.

### P2 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt:**
> Evet, rebase et

**Result:** Rebased onto `project-template` after #6. In the conflict the agent kept #6's
"4 attempts" text and re-applied only the two diarizing lines; on the first try the §2.2 line was
lost (the whole file was taken from `project-template`) and the agent restored it before continuing.
**Kept / changed / rejected:** Kept; the final diff is the two lines only.

## Token usage

The session that made this branch also made the 3.2, 12.2 and 12.3 work; its cumulative row is added
here at the end of the session (count only the latest row, as in the other logs).

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
