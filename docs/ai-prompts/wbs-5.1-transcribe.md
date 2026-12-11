# AI log — wbs-5.1-transcribe
Member: Furkan Kural · WBS: 5.1 · PR: https://github.com/ilkebaydar/epilogos/pull/11

## Prompts

### P1 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
we can move on to WBS-5.1 (transcription) on this branch in the meantime, do not commit anything
````

**Result:** `tests/unit/test_transcribe.py` first, then `app/pipeline/transcribe.py`: stub mode (fixed four-line script, with a fake e-mail address so masking can be shown); cloud mode (OpenAI-compatible `/audio/transcriptions`, `verbose_json` segments, chunk offsets applied, retries with backoff for 429/5xx and connection errors, `Retry-After` honoured), tested with `respx`; local mode (faster-whisper on CPU, int8, beam 5, VAD filter, model loaded once).
**Kept / changed / rejected:** kept. `httpx` is used directly because the `openai` client uses `httpx2`, which `respx` cannot mock.

### P2 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt** (an independent review, pasted; excerpt with the parts about this WBS — the full prompt is in `wbs-6.3-benchmark.md`):
````text
An independent review was conducted (read-only). Address the findings below in order. First verify each finding against my code; if you find any item incorrect or unnecessary, state why and do NOT apply it. Rules: edit only files I own; do NOT push, do NOT open a PR, and do NOT create a PR/branch workflow beyond what is specified; ask `"Commit as <name> <email>? (yes/no)"` before every commit; do NOT add AI signatures to commit messages; do NOT alter commit dates; work test-first.

Note: the branch/working tree is in `C:\dev\dersler\softeng\proje\epilogos`. Nothing is committed yet (everything is untracked). This clone has no push blocker (pre-push hook), yet still do NOT push.

## A. Small code fixes before committing

3. **`transcribe.py` (cloud):**
   - Add `language=en` to the request (A-01: English recordings).
   - Raise a clear `RuntimeError` if `response.json()` is not a dict.
   - If a segment's `start`/`end` is missing or `None`, skip the segment or raise a clear error instead of hitting a `TypeError`.
   - On HTTP 429, if `Retry-After` exceeds 60 seconds, do not waste retries: raise a clear "rate limit / quota exceeded" error and test this.
4. **`transcribe.py` (local):** Wrap `WhisperModel(...)` loading in a clear `RuntimeError` when the model is not cached and network access is disabled (`HF_HUB_OFFLINE=1`) ("model not downloaded; download once in an environment with internet access"). Do not hide the underlying error; use `from exc`.
````

**Result:** `language=en`; a clear error for a non-object response, for a segment without timestamps, for a 429 asking to wait more than 60 s (no retries wasted), and for a local model that is not downloaded (the original error kept as the cause).
**Kept / changed / rejected:** kept all. Changed: a segment without timestamps raises instead of being skipped (skipping would silently drop text), and `language=en` is also used in local mode, for consistency (assumption A-01). Checked with a real empty model cache and `HF_HUB_OFFLINE=1`.

### P3 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt**:
````text
onay aldım, kontrol et ve devam et
````

**Result:** checked PR #9 (approved, not merged yet), then made this branch on top of `feat/wbs-4.1-ffmpeg`: test commit checked red on its own in a clean worktree, feat commit green on its own, this log.
**Kept / changed / rejected:** kept.
## Token usage

All the pipeline work (WBS-4.1, 5.1, 6.1, 6.2, 6.3 and the review) ran in one session; its
`/usage` figures are recorded once, in `wbs-4.1-ffmpeg.md` (PR #9), and not repeated here.
Later sessions on this branch get their own row.

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
