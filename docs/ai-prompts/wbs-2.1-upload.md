# AI log — wbs-2.1-upload
Member: Mehmet Enes Tekgöz · WBS: 2.1 · PR: <link when opened>

## Prompts

### P1 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt:**
> stublarla ilerleyelim

(Answer to the agent's options for WBS-2.1 while Abdul's models/auth (1.1, 1.2) and Furkan's
`probe` (4.1) are not merged yet.)

**Result:** `app/services/uploads.py` with the database-free part of upload and delete: the four
rejection rules named as in AC-06/AC-49 (`format`, `file size`, `duration`, `title`), meeting date
default (FR-09), upload streamed to `MEDIA_DIR` with a hard stop above the size limit (413, partial
file removed), and real file deletion (NFR-20). `probe` is passed in and tested with a fake that
follows CONTRACTS §2.2. Tests written first and seen failing.
**Kept / changed / rejected:** Kept. Rejected stubbing the SQLAlchemy models: that would mean
guessing Abdul's models and rewriting the endpoints when they land, so the endpoints in
`app/api/meetings.py` are wired after WBS-1.1/1.2.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
