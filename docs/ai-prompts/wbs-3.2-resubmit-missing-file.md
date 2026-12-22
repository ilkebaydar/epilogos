# AI log — wbs-3.2-resubmit-missing-file
Member: Mehmet Enes Tekgöz · WBS: 3.2 (fix) · PR: (opened after this log)

## Prompts

### P1 — 2026-12-22 · Claude Code (Opus 5.6)
**Prompt:**
> Evet, başla

(Answer to the agent's proposal to fix the re-submit of a job whose recording is no longer on the
disk. The agent found the gap while comparing the code with the SRS, which says that jobs whose
temporary media is gone "ask for re-upload" (SRS §2.1): the re-submit checked only the
`media_files` row, so after a restart on Render's temporary disk the job was queued again and
failed again.)

**Result:** Tests first: a job without a masked transcript gets 409 and "Upload it as a new
meeting" when the file is gone, and stays `failed`; a job with a masked transcript still
continues. The helpers of the re-submit tests and of the AC-10 scenario now create a real file.
Red: 2 failed.
Then `app/api/jobs.py` checks the original recording's row and its file, off the event loop.
Green: unit 1097 (1 skipped), integration 244, acceptance + end-to-end 59, security 10; `ruff`
clean.
**Kept / changed / rejected:** Kept. Not changed here: the sentence "Re-submitting does not need a
new upload." on the progress page (Yunus's file).

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
