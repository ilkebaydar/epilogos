# AI log — wbs-3.4-pipeline-chain
Member: Muhammed Yunus Doğru · WBS: 3.4 · PR: <link when opened>

**Roles in this work**
- Yunus: directed the work; reviewed every result; approved every commit, push, PR, review and merge.
- Claude Code agent: wrote the code and the tests, ran the checks, wrote descriptive commit
  messages and presented each step to Yunus for approval.
- Gemini (Antigravity CLI): second-opinion code review.

## Prompts

### P1 — 2026-12-19 · Claude Code (claude-opus-5-5)
**Prompt (word for word; the first part was about pushing the 3.3 and 9.1 PRs):**
> yes, push both and open the PRs. then fill in the PR numbers in the AI logs with one docs commit
> per branch and push them too, no need to ask me again for that.
> after that start WBS-3.4 on a new branch feat/wbs-3.4-pipeline-chain from project-template: wire
> the real stages (Furkan's preprocess/transcribe/diarize/align, Abdul's masking, İlke's extract)
> into Enes's chain in place of the stubs, exactly as CONTRACTS §2.7 (checkpoints, AC-53/AC-54, 4
> attempts). test-first, stub mode in tests. commit locally, don't push — I'm going to sleep, show
> me everything when I'm back.

**Result:** The agent read CONTRACTS §2.1–§2.4 and §2.7, Enes's `stages.py` and `tasks.py` (the
chain takes the stage runners as an argument) and the pipeline modules. Test-first (17 unit and 21
integration tests red on a missing module; two test drafts had an empty description, which
`ActionItemDraft` refuses, and were corrected in a separate test commit). New file
`app/workers/runners.py`: one runner per stage. Preprocessing extracts the audio into the
meeting's folder and records it as the `extracted_audio` media file; its checkpoint holds paths
only. Transcribing saves nothing (raw text). Diarizing saves the speaker turns (times and labels)
and hands the labelled segments on in memory. Masking masks every segment, writes `speakers` and
`transcript_segments` (masked only) and saves the masked segments as its checkpoint. Extracting
reads the masked segments (from this run or from the masking checkpoint, AC-53), masks the result
again and writes `action_items` (pending) and `decisions`. A stage that runs again replaces what
it wrote before. In `tasks.py` only the two Celery entry points changed: they pass the real
runners; `run_job` and `drain_queue` without `runners` still use the stubs, so Enes's tests did not
change. The agent's own check found that a retry after a failed preprocessing attempt always
failed (the rollback expired the meeting row, MissingGreenlet); a test for every stage was added
(red), then each runner reloads the meeting.
**Kept / changed / rejected:** Kept.

### P2 — 2026-12-19 · Antigravity CLI (Gemini), second-opinion code review
**Prompt (command):**
> `agy -p "Read the whole file <scratchpad>\gemini\review-3.4.md with your file-reading tool and carry out the task it describes. Do not read any other file." --add-dir <scratchpad>\gemini --mode plan --output-format json --print-timeout 10m`

**Prompt (task file, word for word; CONTRACTS §2.2/§2.7 and the code of `stages.py`,
`tasks.py`, `runners.py` and the two test files followed it):**
> You are reviewing a pull request for a FastAPI + SQLAlchemy 2.0 async + PostgreSQL 16 project (Python 3.11).
> Review ONLY the code in this file. Do not read any other file.
>
> Context (contract, fixed by the team; quoted from docs/CONTRACTS.md §2.2 and §2.7 below):
> - The job chain (tasks.py, another member's file) is fixed. This PR adds app/workers/runners.py: the real stage runners (preprocessing, transcribing, diarizing, masking, extracting) that call the pipeline functions, and makes the Celery entry points (_process, _drain) pass them to run_job / drain_queue.
> - Pipeline functions (other members' modules, assume they work as documented): extract_audio(media_path, work_dir, *, chunk_for_cloud) -> list[AudioChunk] (writes work_dir/audio.wav, and chunk_NNN.wav files in cloud mode); transcribe(chunks) -> list[RawSegment]; diarize(audio_path, num_speakers) -> list[SpeakerTurn]; assign_speakers(segments, turns) -> list[RawSegment]; mask_text(text) -> MaskResult(text, counts); extract(segments) -> ExtractionResult (input already masked; output masked again).
> - Data model: transcript_segments(meeting_id, speaker_id nullable, seq, start_ms, end_ms, masked_text; unique(meeting_id, seq); CHECK start_ms < end_ms; composite FK (speaker_id, meeting_id) -> speakers(id, meeting_id)); speakers(meeting_id, generated_label unique per meeting, display_name); media_files(meeting_id, kind original|extracted_audio unique per meeting, storage_path, format, size_bytes, duration_s); action_items(title text, description text, priority, assignee_name varchar 255, state pending|approved|rejected|exported, ...); decisions(statement, rationale).
> - Deleting a recording or a meeting removes every media_files path and then the whole folder <MEDIA_DIR>/<meeting id>/; both are refused (409) while the job is running.
> - Re-submitting a failed job is only allowed without the recording when the masking checkpoint exists.
> - Users can rename speakers (speakers.display_name) after the job completed.
> - Tests: tests/integration run on PostgreSQL with a per-test rolled-back transaction (savepoints); tests/unit use no DB. CI has no FFmpeg, so the integration tests replace extract_audio with a fake.
>
> Find real problems only: correctness bugs, privacy leaks (unmasked meeting text stored in the database, in a checkpoint, in an error message or in a log), wrong resume behaviour against AC-53/AC-54, attempt counting, transaction problems (rows written by a failed attempt, rows left half-written), file handling (paths, leftovers, deleted files), blocking calls on the event loop, contract mismatches, missing test cases for important behaviour. For each finding give: file, line or snippet, why it is wrong, and a concrete fix. If something is fine, do not list it. Answer in English, at most 15 findings, most severe first.

**Result:** 11 findings. (1) Retries fail with MissingGreenlet after the rollback (the review saw
the code before the agent's own fix of the same bug). (2) Masking run again would delete renamed
speakers. (3) Old chunk files in the audio folder could be transcribed again. (4) The read
transaction stays open while FFmpeg or diarization runs ("idle in transaction"). (5) An empty
chunk list or a missing audio path in the checkpoint is accepted. (6) Outside cloud mode, masking
silently falls back to segments without speakers. (7) Small CPU and file work runs on the event
loop. (8)–(10) Missing tests: the error message when the recording is missing, retries of
database-writing stages, reviewed items and the `extracted_audio` row on a new run, every text
field of the extraction, the extraction checkpoint, AC-54 for a job stopped during masking.
(11) In Enes's chain, replaying transcribing for AC-54 can push its attempt count past 4.
**Kept / changed / rejected:** (1) already fixed; its extra assertion added. (4), (5), (6)
accepted, tests first (7 red, then green): each stage closes its read transaction before the long
call, the audio checkpoint must have a path and at least one chunk, masking outside cloud mode
requires the diarized transcript. (8)–(10) accepted as tests. Rejected: (2) masking writes its
rows together with its checkpoint, so it never runs again once the speakers exist (resume starts
after it); (3) `split_wav` already deletes old chunks and nothing globs the folder; (7) the worker
runs one job per event loop, so nothing else waits on it. (11) is a question for Enes's chain,
noted in the PR.

### P3 — 2026-12-19 · Claude Code (claude-opus-5-5), one end-to-end run in cloud mode
**Prompts (word for word):**
> good. finish Gemini's review and the Docker FFmpeg run, then run the full suite. reviewers for
> 3.4: itu-itis24-tekgozm21 and Furkan (find his login from his commits with gh, show me). push and
> open the PR after I say yes.
> real end-to-end: yes, one cloud run. I'll put the Groq key in .env (never commit it). use a short
> recording with no personal data, show me the transcript, masked segments and extracted items, and
> log the tokens.

> sen env oluştur ben key'i yapıştırırıım

> key'i yapıştırdım, çalıştır

> yes: list the models, pick one for extraction, put it in .env and resubmit. also: the failed job
> had no text in error_message — make sure a failed stage stores the exception message (masked,
> short). show me the extraction result.

**Result:** Recording: 55 s of Windows text-to-speech reading a fictional stand-up written for the
test (no personal data; a placeholder `team-lead@example.com` and the fake password "hunter2" to
show masking). The run went through the real upload endpoint and then the body of the Celery task
`process_next` with the real stages, inside the project's Docker image (FFmpeg), against a local
PostgreSQL. The Groq key stayed in the git-ignored `.env`. Preprocessing, transcription (Groq
`whisper-large-v3`, 14 segments) and masking worked. Extraction failed 4 times with `NotFoundError`:
`llama-3.3-70b-versatile` (taken from the LLM client's tests) is not offered on the account. The
model list (a metadata request) offered `openai/gpt-oss-120b`; it went into `.env`, and the failed
job was re-submitted through the resubmit endpoint: it resumed from the masking checkpoint (AC-53
with the real API, no new transcription) and completed with 4 action items and 2 decisions.
The error message of that failure showed only the exception type, so `app/workers/errors.py` was
added test-first (5 unit tests and 3 changed integration assertions red, then green): the failed
stage's exception text, masked and cut to 200 characters; for validation errors only field names
and error types.
Finding for WBS-7.1 (masking, not changed here): Whisper writes speech as spoken, and two of the
test values were not masked: `team-lead at example.com` (e-mail written with "at") and
`the temporary password is, hunter2` (comma after "is"). Both were stored and sent to the LLM; the
extracted item "Change the temporary password (hunter2) after the demo." also kept it.
Token use of the run (from the `usage` of the provider responses): STT 1 request, 54.6 s of audio
(the STT API reports no tokens); LLM `openai/gpt-oss-120b` 1 request, 903 prompt and 706
completion tokens (425 of them reasoning), 1,609 in total; the 4 failed calls with the unknown
model returned no usage.
**Kept / changed / rejected:** Kept. Model choice noted for the LLM client's owner (WBS-8.0).

### P4 — 2026-12-19 · Claude Code (claude-opus-5-5), team decision on the stored error message
**Prompt (word for word; items 1 and 3 of the same message were about merging #53 and the 11.2 PR):**
> 2. Decision for #55: the stored error message keeps only the stage and the exception type,
> e.g. "extracting failed after 4 attempts (NotFoundError)". No exception text in the DB or
> the UI (masking has known gaps); full detail only in the worker log. Test-first on
> feat/wbs-3.4-pipeline-chain, commit, show me the diff, then push to #55 after my yes.

**Result:** Test-first (6 unit tests and 3 changed integration assertions red, then green).
`failure_message` now gives `<stage> failed after <n> attempts (<Type>).` and nothing else. The
detail goes to the worker log through `log_failed_attempt`, for every failed attempt (a warning
while it will be retried, an error for the last): job id, stage, attempt, the traceback and the
exception text. AGENTS.md allows no unmasked transcript text in logs, so that text still goes
through `mask_text` (not shortened), validation errors still show only field names and error types,
and the record carries no `exc_info`, so no handler prints the unmasked exception again. The one
call in `tasks.py` now logs before deciding retry or fail. This replaces the masked 200-character
text described in P3.
**Kept / changed / rejected:** Kept.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | Muhammed Yunus Doğru | 3.4 | Claude Code / claude-opus-5-5 | 228 | 104818 | 20259053 / 238573 | $8.06 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-19 10:14 (UTC+3) minus the 09:24 reading (total 106924250 − 86321578 = 20602672). Same session also covered pushing PRs #53 and #54 and their PR-number commits | #55 |
| 2026-12-19 | Muhammed Yunus Doğru | 3.4 | Antigravity CLI / Gemini (default model) | 30693 | 68956 (thinking_tokens 62773; total_tokens 99649) | 35263 / n/a | Google AI Pro plan | `usage` field of the `agy` JSON output (P2) | #55 |
| 2026-12-19 | Muhammed Yunus Doğru | 3.4 | Claude Code / claude-opus-5-5 | 58 | 20656 | 4925277 / 197844 | $2.98 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-19 16:33 (UTC+3) minus the 10:58 reading (total 137545788 − 132401953 = 5143835). Same session also covered pushing PR #57 and its PR-number commit and merging PR #53 (P4) | #55 |
