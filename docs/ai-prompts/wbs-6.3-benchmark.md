# AI log — wbs-6.3-benchmark
Member: Furkan Kural · WBS: 6.3 · PR: https://github.com/ilkebaydar/epilogos/pull/19

## Prompts

### P1 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
move on to WBS-6.3 benchmarking, still no commits
````

**Result:** `scripts/benchmark.py` after `tests/unit/test_benchmark.py`: reads an AMI-style manifest (audio, NXT words files, RTTM, UEM), runs extract_audio → transcribe → diarize, scores WER with jiwer and DER with pyannote.metrics, reports CPU time and real-time factor as Markdown and JSON. Refuses to run unless `INFERENCE_MODE=local` (or stub with `--allow-stub`).
**Kept / changed / rejected:** kept. Changed after the first run: the report is written to the files before printing, because a Windows console (cp1254) cannot print "≤" and the first run's results were lost.

### P2 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
I have accepted the pyannote model conditions on Hugging Face and added `HF_TOKEN` to my local `.env.example` file.

Yes, please proceed with WBS-6.3, following these rules:
- Keep everything strictly local: do NOT `git commit`, do NOT `git push`, do NOT open a PR, and do NOT create any new branch.
- Only edit my owned pipeline/benchmark files and tests if needed; do not modify files owned by other teammates without telling me first.
- Before downloading the AMI subset, first tell me the exact download/file sizes and wait for my confirmation.
- Then install `pip install -e ".[local]"` into `.venv`, download the small AMI subset, run `scripts/benchmark.py` with `INFERENCE_MODE=local` and a practical `--max-seconds` limit for CPU, and check `HF_HUB_OFFLINE=1` for NFR-05.
- When finished, summarize the WER/DER/CPU time/RTF table, NFR-14 verdict, NFR-05 findings, and `ruff check .` / `pytest` results.
```[cite: 1, 2, 3]
````

**Result:** exact download sizes given first; `.[local]` installed; the AMI subset described.
**Kept / changed / rejected:** kept. `HF_TOKEN` was not in `.env` at first (and must never go in `.env.example`, which is tracked); the member moved it to `.env`.

### P3 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
I have added my token to `HF_TOKEN` in `.env` (and left `.env.example` untouched).

Yes, please proceed with step 1 (downloading the ~22.9 MB annotation/RTTM/UEM files and ~519 MB local models) and step 2 (retrying the AMI audio mirror and telling me the exact WAV sizes before downloading the audio files).

Keep everything strictly local: do NOT `git commit`, do NOT `git push`, do NOT open a PR, and do NOT create any new branch, and do not edit files owned by other teammates without telling me first.
````

**Result:** annotations, RTTM/UEM files and the models downloaded; AMI audio mirror sizes checked.
**Kept / changed / rejected:** kept.

### P4 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
I have saved my token to `HF_TOKEN` in `C:\dev\dersler\softeng\proje\epilogos\.env`.

Yes, please download the two AMI WAV files (60,423,487 bytes total), download the pyannote models (~32.6 MB), run the benchmark (`INFERENCE_MODE=local`, `--max-seconds 600`), run the NFR-05 check with real models, and then run `ruff check .` and `pytest`.

Keep everything strictly local: do NOT `git commit`, do NOT `git push`, do NOT open a PR, and do NOT create any new branch, and do not edit files owned by other teammates without telling me first.

When finished, summarize the WER/DER/CPU time/RTF table, NFR-14 verdict, NFR-05 findings, and `ruff check .` / `pytest` results.
````

**Result:** AMI audio downloaded; first WER-only benchmark run; first real-model no-network check. That check found that pyannote 4.x sends usage telemetry to otel.pyannote.ai, and that faster-whisper and pyannote contact huggingface.co at model load unless `HF_HUB_OFFLINE=1`.
**Kept / changed / rejected:** kept; telemetry was then switched off in `diarize.py` (WBS-6.1), test first.

### P5 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt**:
````text
I have accepted the conditions for `pyannote/speaker-diarization-community-1` on Hugging Face while signed in (my `HF_TOKEN` in `.env` stays the same).

Please download the remaining pyannote files (~26.7 MB), run the full benchmark with DER (`INFERENCE_MODE=local`, `--max-seconds 600`), run the real-model NFR-05 check, and then run `ruff check .` and `pytest`.

Keep everything strictly local: do NOT `git commit`, do NOT `git push`, do NOT open a PR, and do NOT create any new branch, and do not edit files owned by other teammates without telling me first.

When finished, summarize the WER/DER/CPU time/RTF table, NFR-14 verdict, NFR-05 findings, and `ruff check .` / `pytest` results.
```[cite: 1, 2, 3]
````

**Result:** full benchmark with DER on 2 × 10-minute slices; real-model no-network test 5/5.
**Kept / changed / rejected:** kept. The pre-fix runs probably sent telemetry once; the member was told.

### P6 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt** (an independent review, pasted, full text):
````text
An independent review was conducted (read-only). Address the findings below in order. First verify each finding against my code; if you find any item incorrect or unnecessary, state why and do NOT apply it. Rules: edit only files I own; do NOT push, do NOT open a PR, and do NOT create a PR/branch workflow beyond what is specified; ask `"Commit as <name> <email>? (yes/no)"` before every commit; do NOT add AI signatures to commit messages; do NOT alter commit dates; work test-first.

Note: the branch/working tree is in `C:\dev\dersler\softeng\proje\epilogos`. Nothing is committed yet (everything is untracked). This clone has no push blocker (pre-push hook), yet still do NOT push.

## A. Small code fixes before committing

1. **ffmpeg/ffprobe input hardening (`preprocess.py`):** Add `-protocol_whitelist file` and `-format_whitelist wav,matroska,webm,mov,mp4,m4a` for user-uploaded files (in `probe` and `extract_audio` commands, before `-i`). Write a test for this (e.g., command-line arguments and rejecting an HLS/m3u8 text file). Rationale: NFR-05/NFR-18, defense against network/local file access via a crafted playlist.
2. **`probe` duration fallback:** If `format.duration` is missing, fall back to the video/audio stream `duration`, and if still missing, to `tags.DURATION`. Prevent a valid MKV from being rejected just because duration is missing in the header. Write a test for this.
3. **`transcribe.py` (cloud):**
   - Add `language=en` to the request (A-01: English recordings).
   - Raise a clear `RuntimeError` if `response.json()` is not a dict.
   - If a segment's `start`/`end` is missing or `None`, skip the segment or raise a clear error instead of hitting a `TypeError`.
   - On HTTP 429, if `Retry-After` exceeds 60 seconds, do not waste retries: raise a clear "rate limit / quota exceeded" error and test this.
4. **`transcribe.py` (local):** Wrap `WhisperModel(...)` loading in a clear `RuntimeError` when the model is not cached and network access is disabled (`HF_HUB_OFFLINE=1`) ("model not downloaded; download once in an environment with internet access"). Do not hide the underlying error; use `from exc`.
5. **`diarize.py`:**
   - The `except TypeError` fallback swallows other `TypeError`s. Inspect the pyannote version or `from_pretrained` signature (`inspect.signature`) and pick the right argument; fall back only on signature mismatch.
   - `_load_pipeline` error wrapper: clear error when cache is empty + offline.
   - Telemetry: after calling `set_telemetry_metrics(False)`, add an assertion/check verifying `is_metrics_enabled()` is `False` if the real module exists, and tie this to the opt-in real-model test (`EPILOGOS_REAL_MODELS=1`). Also test that `PYANNOTE_METRICS_ENABLED=false` is set in the process as well.
6. **`test_local_offline.py`:** In the real-model test, if `HF_HUB_OFFLINE` is set via `monkeypatch.setenv` after `huggingface_hub` is imported, it has no effect because the variable is read at import time. Fix: run the test in a separate subprocess with environment variables set from the start, or also monkeypatch `huggingface_hub.constants.HF_HUB_OFFLINE`. Add to the test file's docstring that socket protection is active only for the lifetime of the test.
7. **`benchmark.py`:**
   - Fix the docstring phrase `"as in Whisper's English text normaliser"`: either use the real `EnglishTextNormalizer` (if adding a dependency, note it for the PR) or write `"simplified, inspired by Whisper's normaliser"`. Make clearly visible in the report which normaliser was used.
   - Write at the top of the report or in the environment section: subset used (how many meetings, how many seconds), model size, whether a `num_speakers` hint was provided (oracle), collar value, and `skip_overlap` value.
   - Add an option like `--no-speaker-hint` (ignoring `num_speakers` from the manifest) so hint-free DER can be measured.
   - `read_uem`: filter by `item.id`, since a UEM file can contain multiple file IDs.
   - In timing, warm up the model once before measurement (or report load time separately). In environment info, `platform.platform()` shows Windows 11 as `"Windows-10"`; fix or add a note based on build number (Windows 11 if build >= 22000).
8. **Alignment quality (optional but recommended):** Add a user-visible metric for `align.py`: percentage of words/segments assigned to the reference speaker when compared against reference speaker intervals. Put it as a separate row in the benchmark report.

## B. Measurements (after code changes, via benchmark)

1. Run at least one AMI meeting at FULL length (preferably >= 30 min; NFR-07 is defined for a 30-minute meeting). Record STT time, diarization time, RTF, and peak memory usage. Comment on whether it scales linearly up to the 90-minute limit.
2. Re-measure and report DER on the existing 2 x 10 min slice under: (a) `collar=0`, (b) without `num_speakers` hint, (c) current setup (`collar=0.25`, hint `4`).
3. If useful, also measure cloud (Groq `large-v3`) WER on the same slice, since the demo uses cloud mode.
4. Present the results outside `tmp/` as a markdown ready to copy into the Test Spec (add a new file to the repo ONLY if I explicitly approve; otherwise provide the table in chat).

## C. NFR-14 / NFR-07 reporting language (not code; draft text for the report)

State these facts plainly for the Test Spec rather than merely saying `"met"`:
- WER 24.2% (standard normalisation) -> meets target; WER strict 29.7% -> does not meet target. `ES2004a` alone is 26.5%. Margin is 0.8 percentage points; across ~2.5k reference words, standard error is ~+-0.9 points, so the result is not statistically distinguishable from 25%.
- Subset: 2 meetings x first 10 min, `small` model, CPU int8, beam 5, VAD enabled, hint = 4 speakers, collar 0.25.
- Hypothesis ~1,910 words vs. reference ~2,461: deletions dominate (overlap, `"yeah/mm-hmm"`, VAD).
- NFR-07 says `"target on GPU"`, whereas the code is CPU-only. Document this discrepancy and that measurement ran on CPU (Ryzen 7 9800X3D, 16 threads); results will differ on weaker CPUs.
- Include cloud (Groq) quality as well if measured.

## D. Commit/PR preparation (preparation only; I will do push and PR)

1. Split work by WBS: 4.1 (`types` + `preprocess`), 5.1 (`transcribe`), 6.1 (`diarize`), 6.2 (`align`), 6.3 (`benchmark` + offline test). For each WBS, make `test(WBS-x): ...` first, then `feat(WBS-x): ...`. Ensure each test commit genuinely fails on its own; do not fabricate history. Branch names should be `feat/wbs-<id>-<module>`; the current branch name belongs to 4.1—propose names for the others and ask for my approval.
2. Prepare the log at `docs/ai-prompts/<branch-name>.md` (with my name at the top: `Furkan Kural`; prompts verbatim; for the token table, ask me for values from `/usage` or `npx ccusage@latest session` rather than guessing).
3. I do not own `pyproject.toml` (Yunus does). If needed, propose this dependency note for my PR and state it in the PR description: `bench` extra (`jiwer`, `pyannote.metrics`), version range note for `pyannote.audio` (currently tested with real models only on `4.2.0`), and note on `torchcodec` + shared FFmpeg DLLs for pyannote 4.x on Windows. Verify that `diarize` works in a clean venv after `pip install -e ".[local]"` (`torchcodec` had been installed manually).
4. The `scripts/` directory is not in the `AGENTS.md` layout; prepare text for the PR description noting `"added per brief"`.
5. Write separate messages for other teammates (text only; do NOT send them):
   - **Enes (CI/Docker/compose):** `sudo apt-get install -y ffmpeg` step in CI (currently ~20 preprocess tests are silently skipped in CI without ffmpeg); `PYANNOTE_METRICS_ENABLED=false` in compose/Dockerfile and `HF_HUB_OFFLINE=1` after models are downloaded; model cache via image build or volume; cleanup of `work_dir` (`audio.wav` and `chunk_*.wav` contain meeting audio) after processing finishes; extension/size/duration validation on upload belongs with him (`probe` only measures).
   - **Yunus (`pyproject.toml`, `.env.example`):** the dependency notes above; no need to add variables to `.env.example`, though `PYANNOTE_METRICS_ENABLED` and `HF_HUB_OFFLINE` can be mentioned as comments. Important: pydantic reads `.env` but does not write to `os.environ`, so on bare-metal runs those two variables won't take effect from `.env`; in compose they pass via `env_file`.
6. Remind me that `git fetch && git rebase origin/project-template` is needed before pushing (local `origin` ref may be stale).

## Expected output

- First verify items in A one by one and state which ones you will apply; ask for my approval before committing.
- After code changes, show `ruff check .` and `pytest tests/unit` output. Also show that tests requiring ffmpeg actually run (Windows ffmpeg path: `C:\Users\furka\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Shared_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build-shared\bin`; if not in `PATH`, add it only for that process).
- Before running B measurements, state the estimated time and resource usage.
- Provide the texts for C and D in chat.
````

**Result:** for this WBS: subprocess real-model test with `HF_HUB_OFFLINE=1` from the start and hosts recorded until exit; report lists meetings, length, speaker hint, collar, skip_overlap and the normaliser; `--no-speaker-hint`; UEM filtered by meeting; models warmed up and timed apart; Windows 11 shown correctly; peak memory; speaker-attribution column (A8).
**Kept / changed / rejected:** kept all. Corrections: the review's word counts (1,910 / 2,461 words, 131/575/24) are under strict normalisation, not the standard one; the old real-model test was not wrong in practice (huggingface_hub was not imported earlier) but was fragile.

### P7 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt**:
````text
Let's start the B1/B2 runs
Keep everything strictly local: do NOT git commit, do NOT git push, do NOT open a PR, and do NOT create any new branch, and do not edit files owned by other teammates without telling me first.
````

**Result:** B1: full ES2004c (38.9 min) and B2: three DER variants on the 2 × 10-minute slices, run locally one after another (about 45 min). Results are in the PR description.
**Kept / changed / rejected:** kept. The checkout was moved (detached, no new branch) to `project-template` so the merged pipeline code was on disk.

### P8 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt**:
````text
prepare the 6.3 branch and PR text with these results, geçmişte yaptığımız gibi yap, gerekli kurallara uy
````

**Result:** this branch: the no-network and stub-pipeline tests (they test already-merged code, so they pass on their own and get their own commit), the benchmark tests (red on their own), the script (green on its own), this log and the PR text.
**Kept / changed / rejected:** kept.

## Token usage

All of this pipeline work (WBS-4.1, 5.1, 6.1, 6.2, 6.3, the review and the B1/B2 runs) ran in one
Claude Code session, from its start to the reading below. The row is that session's running total;
it includes the earlier reading in `wbs-4.1-ffmpeg.md` (PR #9), so count only the latest.

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | Furkan Kural | 6.3 | Claude Code / Opus 5.5 | 476 | 271K | 56.1M / 683.4K | $29.63 (session limit 14%, weekly 13%) | `/usage` report 2026-12-12T07:07:40Z; running total for the session, includes the row in wbs-4.1; count only the latest. Covers the whole session from its start (WBS-4.1, 5.1, 6.1, 6.2, 6.3, review, B1/B2) | #19 |
