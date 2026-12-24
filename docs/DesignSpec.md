# Software Engineering — Design Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Design Specification |
| **Project title** | Epilogos — Intelligent Post-Meeting Workflow Platform |
| **Group name / number** | 4 Bytes |
| **Group members** | Furkan Kural — 150210056, İlke Başak Baydar — 150140709, Muhammed Yunus Doğru — 150210092, Mehmet Enes Tekgöz — 150210089, Abdul Akhundzada — 150220926 |
| **Instructor** | Ayşe Tosun Kühn, Tolga Ovatman |
| **Submission date** | 2026-12-20 |
| **Document version** | 1.1 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-20 | 4 Bytes | All sections | Added | First version. Describes the design as built on `project-template` (merge `38d964c`), including the Render deployment. Models follow Project Plan v1.1 and Requirements Analysis v2.1. Remote diarization is merged (PR #66, #71) but not yet enabled: the runner change is pending and `DIARIZATION_URL` is not set on Render; JSON-schema output in cloud mode is in review (PR #68). |
| 1.1 | 2026-12-23 | İlke Başak Baydar | 2, 3 | Updated | Remote service enabled (PR #85, #88): diarization and optional transcription, Groq fallback. PR #68 merged; token counts logged (PR #90). |

---

## 1. Introduction

This document describes how Epilogos is built. Epilogos turns a meeting recording into a masked transcript, extracts action items and decisions for review, and exports approved items to Jira Cloud. Section 2 gives the architecture and components (`CMP-##`); Section 3 the class, sequence (`UC-01`–`UC-07`) and data flow diagrams. `FR`, `NFR`, `UC` and `UT` IDs come from the Requirements Specification; `T`, `D` and `WBS` IDs from the Project Plan.

---

## 2. System Architecture

### 2.1 System Architecture Diagram

- **Internal components:** web UI, API, background worker, PostgreSQL database, media storage, Redis queue broker.
- **External components:** Jira Cloud, cloud speech-to-text and LLM API (Groq), remote diarization service (optional), Render (cloud hosting), local model runtimes (local mode only).

```mermaid
flowchart LR
    User["User (Admin / Member / Viewer)"]

    subgraph System["Epilogos (one Docker image)"]
        FE["Web UI<br/>Jinja2 pages + vanilla JS"]
        BE["API<br/>FastAPI monolith"]
        W["Worker<br/>Celery, queue 'heavy', 1 job at a time"]
        DB[("PostgreSQL 16<br/>users, meetings, jobs,<br/>transcripts, items")]
        FS[("Media storage<br/>MEDIA_DIR")]
        Q[("Redis<br/>broker: job ids only")]
    end

    Jira["Jira Cloud<br/>REST API v3"]
    Groq["Groq API<br/>Whisper + GPT-OSS 120B<br/>(cloud mode)"]
    Local["Local runtimes<br/>faster-whisper, pyannote,<br/>Ollama Qwen 2.5 7B,<br/>vLLM optional (local mode)"]
    GPU["Remote diarization service<br/>team GPU via HTTPS tunnel<br/>(cloud mode, optional)"]

    User -->|HTTPS: pages, forms| FE
    FE -->|JSON over HTTPS, cookie JWT| BE
    BE -->|JSON, media stream| FE
    BE <-->|SQL| DB
    BE -->|store / delete files| FS
    BE -->|job id| Q
    Q -->|job id| W
    W <-->|job state, checkpoints, results| DB
    W <-->|audio files| FS
    BE <-->|issues, users, test| Jira
    W <-->|audio / masked text → segments, JSON items| Groq
    W <-->|local calls| Local
    W -.->|"audio → speaker turns, segments"| GPU
```

#### Internal Components

| Component | Responsibility | Technology |
|---|---|---|
| Web UI | All pages: meetings, upload, progress, player, review, admin | Jinja2, Tailwind, vanilla JS |
| API | REST under `/api`, auth, access checks, upload, review, export | FastAPI, Pydantic, async SQLAlchemy |
| Worker | Runs the five processing stages of one job at a time | Celery, queue `heavy`, concurrency 1, prefetch 1 |
| PostgreSQL | All persistent state, including job status and checkpoints | PostgreSQL 16, Alembic migrations |
| Media storage | Recording and extracted audio per meeting | Volume (local), `/tmp/media` (cloud) |
| Redis | Celery broker. Carries only the job id | Redis 7 / Render Key Value |

#### External Components

| Component | Used for | Mode |
|---|---|---|
| Jira Cloud | Test the connection, search project users, create tasks and sub-tasks (FR-29–FR-36) | Both |
| Groq API (OpenAI-compatible) | Speech-to-text with `whisper-large-v3`; extraction with `openai/gpt-oss-120b` | Cloud |
| Local runtimes | faster-whisper (STT), pyannote.audio (diarization), Qwen 2.5 7B on Ollama (vLLM optional on a CUDA GPU) for extraction | Local |
| Remote diarization service (optional) | `scripts/diarize_server.py` on a team member's GPU, reached through an HTTPS tunnel; returns speaker turns and optionally segments (PR #85); if it is off, there are no speakers | Cloud, when `DIARIZATION_URL` is set |
| Render | Hosts the cloud deployment: one web service, Key Value, PostgreSQL (free plan) | Cloud |

**System architecture notes:**
One process serves the UI and the API; the browser sends JSON with an httpOnly token cookie. The API writes the meeting, media and job rows, stores the file, and puts only the job id on Redis. The worker reads the rest from PostgreSQL and media storage and writes results back; the page polls the job. The database is inside the system boundary. Only the API calls Jira (during export), and only the worker calls the model services. In cloud mode Groq receives the audio and masked text only (FR-21); the remote service receives the audio and returns labels and, if it transcribes, text it then deletes.

**Architectural decisions and constraints:**

| Decision | Reason | Requirements |
|---|---|---|
| Monolith with server-rendered pages | One deployable unit fits Render's single free web service; no front-end build | CON-01, NFR-12 |
| Job state and checkpoints in PostgreSQL | Free Redis is not persistent; a restart must not lose or repeat work | FR-45, FR-46, NFR-13 |
| One worker queue, concurrency 1 | A consumer GPU or a 512 MB instance can run only one job at a time | FR-12, NFR-08 |
| Mask before store and before LLM | Secrets must never be stored or sent | FR-20, FR-21, NFR-03, NFR-04 |
| OpenAI-compatible client for all LLMs | The same `llm_client` works with Groq and Ollama; only the base URL and model change | CON-05 |
| JSON-schema output in cloud, tool calls in local (PR #68) | `gpt-oss-120b` broke tool calls on empty chunks; `qwen2.5:7b` found fewer items under a schema | FR-22–FR-24 |
| Jira export inline in the API | A few short REST calls; the user sees per-item results | FR-31, FR-36 |
| Settings only through `app/core/config.py`; secrets only in the environment | No secret in the repository or in `render.yaml` | NFR-02 |

Constraints: on Render's free plan the API and worker share one 512 MB, 0.1 CPU service (`scripts/render-start.sh`). It sleeps after 15 idle minutes, loses `/tmp/media` on restart, and its database expires after 30 days. Groq allows about 200k LLM tokens a day. Cloud mode sends audio out (A-04); local mode is the privacy path (NFR-05). NFR-06 passes locally (p95 16 ms) and on Render one request at a time (p95 157 ms), but not with 10 concurrent requests (p95 825 ms), an accepted risk under the zero budget (`scripts/load_test.py`, 2026-12-20, see the Test Report).

### 2.2 Component (Package) Diagram

```mermaid
flowchart TB
    UI["CMP-01: Web UI<br/>app/api/pages.py, templates, static/js"]

    subgraph Backend["Epilogos backend"]
        AUTH["CMP-02: Auth and Access Control<br/>auth, users, shares, deps, core.security, core.crypto"]
        MEET["CMP-03: Meeting and Media<br/>meetings, transcript, services.uploads"]
        JOB["CMP-04: Job Orchestration<br/>workers.*, api.jobs"]
        SPEECH["CMP-05: Speech Pipeline<br/>preprocess, speech, transcribe, diarize, align"]
        MASK["CMP-06: Masking<br/>pipeline.masking"]
        EXT["CMP-07: Extraction<br/>extract, prompts, services.llm_client"]
        REV["CMP-08: Review and Jira Export<br/>items, jira, export_service, jira_client"]
        DATA["CMP-09: Persistence<br/>db.models, db.session, Alembic"]
    end

    DB[("PostgreSQL")]
    Q[("Redis")]
    Jira["Jira Cloud"]
    AI["Groq / local models / diarization service"]

    UI -->|"/api JSON"| AUTH
    UI -->|"/api JSON"| MEET
    UI -->|"/api JSON"| JOB
    UI -->|"/api JSON"| REV
    MEET -->|get_current_user, get_meeting_for_user| AUTH
    REV -->|get_current_user, get_meeting_for_user| AUTH
    JOB -->|get_meeting_for_user| AUTH
    MEET -->|kick_worker| JOB
    MEET -.->|probe| SPEECH
    JOB -->|extract_audio, transcribe, diarize, assign_speakers| SPEECH
    JOB -->|mask_text| MASK
    JOB -->|extract| EXT
    REV -->|mask_text on edits| MASK
    AUTH --> DATA
    MEET --> DATA
    JOB --> DATA
    REV --> DATA
    DATA --> DB
    JOB -->|job id| Q
    SPEECH -.-> AI
    EXT -.-> AI
    REV -->|REST| Jira
```

**Component diagram notes:**
Dotted arrows are external calls. Every API component checks access through CMP-02 (`get_meeting_for_user` answers 404 for a meeting the user may not see). CMP-03 calls `probe` (CMP-05) to validate uploads and `kick_worker` (CMP-04) to queue the job. Only CMP-04 runs CMP-05, CMP-06 and CMP-07 on transcripts, through the runners in `app/workers/runners.py`. CMP-08 calls CMP-06 because user edits count as unmasked (FR-21). Only CMP-09 talks to the database.

#### Component and Service Responsibilities

| ID | Component | Responsibility | Owner |
|---|---|---|---|
| CMP-01 | Web UI | Pages UI-01–UI-09, polling, player and transcript sync, review forms | Yunus, Abdul (review and export page) |
| CMP-02 | Auth and Access Control | Register, login, refresh, roles, sharing, access checks, Jira token encryption | Abdul |
| CMP-03 | Meeting and Media | Upload validation and storage, meeting list and detail, transcript, speaker rename, media stream, deletion | Enes (upload, delete), Yunus |
| CMP-04 | Job Orchestration | Queue, attempts, checkpoints, resume, status and re-submit | Enes, Yunus (runners) |
| CMP-05 | Speech Pipeline | Audio extraction, speech gaps, STT, diarization, alignment | Furkan |
| CMP-06 | Masking | Detect and irreversibly mask secrets and e-mail addresses | Abdul |
| CMP-07 | Extraction | Chunk the masked transcript, build prompts, call the LLM, validate | İlke |
| CMP-08 | Review and Jira Export | Item edit, approve, reject; Jira connection, user search, idempotent export | Yunus (review API), İlke (Jira) |
| CMP-09 | Persistence | ORM models, sessions, migrations | Abdul |

---

## 3. Low Level Design

Module-level functions are drawn as operations of a `«module»` class, since Python modules act as service classes here.

### 3.1 Class Diagrams

#### CMP-01 — Web UI

```mermaid
classDiagram
    class pages {
        <<module>>
        +render(request, name, active, context) HTMLResponse
        +login_page(request) HTMLResponse
        +meetings_page(request) HTMLResponse
        +upload_page(request) HTMLResponse
        +progress_page(request, meeting_id) HTMLResponse
        +meeting_page(request, meeting_id) HTMLResponse
        +admin_jira_page(request) HTMLResponse
        +admin_users_page(request) HTMLResponse
    }
    class api_js {
        <<script>>
        +apiFetch(path, opts) Promise
        +refreshSession() Promise
        +redirectToLogin() void
        +safeNextPath(raw) str
        +getCurrentUser() Promise
    }
    class ui_js {
        <<script>>
        +progressPercent(status, inferenceMode) int
        +stageLabel(stage) str
        +statusChip(job) str
    }
    class transcript_js {
        <<script>>
        +initTranscript() void
        +activeIndex(segments, ms) int
        +seekSeconds(segment) float
        +canRename(role, inferenceMode) bool
    }
    class review_js {
        <<script>>
        +initReview() void
        +reviewActions(state, role) List
        +changedFields(item, draft) dict
        +summarizeExport(results, items) str
    }
    pages ..> ui_js : includes
    pages ..> transcript_js : includes
    pages ..> review_js : includes
    ui_js ..> api_js
    transcript_js ..> api_js
    review_js ..> api_js
```

Scripts load all data from `/api` through `apiFetch`, so access checks stay in the API; on 401 it refreshes once, else redirects to `/login`; `safeNextPath` allows only local return paths, and `getCurrentUser` reads the role from `/api/auth/me`. `transcript.js` seeks on a segment click (FR-39) and highlights the playing segment (FR-40).

#### CMP-02 — Auth and Access Control

```mermaid
classDiagram
    class security {
        <<module>>
        +hash_password(p: str) str
        +verify_password(p: str, h: str) bool
        +create_access_token(user_id: UUID) str
        +create_refresh_token(user_id: UUID) str
        +decode_token(token: str, expected_type) UUID
    }
    class deps {
        <<module>>
        +get_current_user(request, db) User
        +require_role(*roles: str) Callable
        +get_meeting_for_user(db, meeting_id, user, write) Meeting
        +require_owner_or_admin(meeting, user) None
    }
    class auth_api {
        <<router>>
        +register(payload: RegisterIn) UserOut
        +login(payload: LoginIn) TokenOut
        +refresh(payload: RefreshIn) TokenOut
        +logout() Response
        +me() UserOut
    }
    class users_api {
        <<router>>
        +list_users() List~UserOut~
        +change_role(user_id, payload: RoleUpdate) UserOut
    }
    class shares_api {
        <<router>>
        +list_shares(meeting_id) List~ShareOut~
        +add_share(meeting_id, payload: ShareIn) ShareOut
        +remove_share(meeting_id, user_id) Response
    }
    class crypto {
        <<module>>
        +encrypt(plain: str) bytes
        +decrypt(token: bytes) str
    }
    auth_api ..> security
    deps ..> security
    users_api ..> deps
    shares_api ..> deps
    deps ..> User
```

Passwords are bcrypt hashes (NFR-01); there is no login rate limiting (E-17, free tier). Tokens (30 min / 7 days, FR-02) are httpOnly `SameSite=Lax` cookies, `Secure` in production, against cross-site requests; pages use only the cookies, the body copy serves API clients and tests. A copied refresh token stays valid until it expires after logout: an accepted risk. `get_meeting_for_user` gives 404 unless the user owns, shares or administers the meeting (FR-44). Endpoints addressed by a child id (item, speaker, share) load it only within such a meeting (NFR-18). `crypto` encrypts the Jira API token with Fernet (FR-30, WBS-1.3). `create_admin` makes the first Admin at setup (FR-01).

#### CMP-03 — Meeting and Media

```mermaid
classDiagram
    class meetings_api {
        <<router>>
        +upload_meeting(file, title, meeting_date, speaker_count_hint) MeetingOut
        +list_meetings() List~MeetingOut~
        +get_meeting(meeting_id) MeetingOut
        +delete_recording(meeting_id) Response
        +delete_meeting(meeting_id) Response
    }
    class transcript_api {
        <<router>>
        +get_transcript(meeting_id) List~SegmentOut~
        +rename_speaker(meeting_id, speaker_id, payload) SpeakerOut
        +stream_media(meeting_id) FileResponse
    }
    class uploads {
        <<module>>
        +check_title(title) str
        +check_extension(filename) str
        +check_media(info, limits: UploadLimits) None
        +probe_and_check(path, limits, probe) MediaInfo
        +save_upload(upload, path, limits) int
        +media_path(media_dir, meeting_id, fmt) Path
        +remove_media_files(paths) List~Path~
    }
    class UploadLimits {
        +int max_bytes
        +int max_duration_s
        +from_settings(settings)$ UploadLimits
    }
    class UploadRejected {
        +str rule
        +int status_code
    }
    class Meeting {
        +str title
        +date meeting_date
        +int speaker_count_hint
    }
    class MediaFile {
        +str format
        +int size_bytes
        +float duration_s
    }
    meetings_api ..> uploads
    uploads ..> UploadLimits
    uploads ..> UploadRejected : raises
    meetings_api ..> Meeting
    Meeting "1" *-- "0..2" MediaFile
```

Uploads are checked by name, then by `probe` (FR-08), streamed in 1 MiB chunks to `MEDIA_DIR/<meeting id>/`; above 1 GB the partial file is deleted. `UploadRejected` names the broken rule (format 415, size 413, duration or title 422). Deleting a recording removes its files and rows (FR-42, NFR-20); deleting a meeting cascades (FR-43).

#### CMP-04 — Job Orchestration

```mermaid
classDiagram
    class stages {
        <<module>>
        +STAGES: tuple
        +MAX_ATTEMPTS: int = 4
        +stages_for_mode(mode, remote_diarization) List~str~
        +start_attempt(stage_attempts, stage) dict
        +after_failure(stage_attempts, stage) str
        +resume_stage(saved, stages) str
        +is_interrupted(status) bool
        +processing_order(jobs) List
    }
    class JobRef {
        +object id
        +str status
        +int queue_seq
    }
    class queueing {
        <<module>>
        +next_job(db) Job
        +queue_position(db, job) int
        +recover_interrupted(db) List~UUID~
    }
    class tasks {
        <<module>>
        +run_job(db, job_id, runners) str
        +drain_queue(db) List
        +start_worker(db) List~UUID~
        +process_job(job_id: str) str
        +process_next() List~str~
    }
    class StageContext {
        +AsyncSession db
        +Job job
        +Meeting meeting
        +dict checkpoints
        +dict carried
    }
    class StageResult {
        +Any checkpoint
        +Any carry
    }
    class runners {
        <<module>>
        +run_preprocessing(ctx) StageResult
        +run_transcribing(ctx) StageResult
        +run_diarizing(ctx) StageResult
        +run_masking(ctx) StageResult
        +run_extracting(ctx) StageResult
    }
    class celery_app {
        <<module>>
        +kick_worker() None
    }
    class Job {
        +str failed_stage
        +JSON stage_attempts
        +int queue_seq
        +str error_message
    }
    class Checkpoint {
        +str output_ref
    }
    tasks ..> stages
    tasks ..> queueing
    tasks ..> runners
    queueing ..> JobRef
    runners ..> StageContext
    runners ..> StageResult
    Job "1" *-- "0..5" Checkpoint
```

`stages.py` holds pure rules: stage order, 4 attempts per stage (FR-13), resume after the last resume point (`preprocessing`, `masking`, `extracting`; FR-45), interrupted jobs first (FR-46). `run_job` sets `jobs.status`, runs the runner, saves the checkpoint and carries the result on. Unmasked segments are never saved, so a job stopped before masking transcribes again (AC-54). `stages_for_mode` skips `diarizing` in cloud mode unless remote diarization is configured (`DIARIZATION_URL`, PR #71). `error_message` holds only the stage and the error type.

#### CMP-05 — Speech Pipeline

```mermaid
classDiagram
    class preprocess {
        <<module>>
        +probe(media_path) MediaInfo
        +extract_audio(media_path, work_dir, chunk_for_cloud) List~AudioChunk~
        +split_wav(wav_path, out_dir, chunk_seconds) List~AudioChunk~
    }
    class speech {
        <<module>>
        +cut_gaps(path) CutAudio
    }
    class CutAudio {
        +Path path
        +original_ms(start_ms, end_ms) tuple
    }
    class transcribe {
        <<module>>
        +transcribe(chunks) List~RawSegment~
        +merge_short_segments(segments) List~RawSegment~
    }
    class diarize {
        <<module>>
        +diarize(audio_path, num_speakers) List~SpeakerTurn~
    }
    class align {
        <<module>>
        +assign_speakers(segments, turns) List~RawSegment~
    }
    class AudioChunk {
        +Path path
        +int offset_ms
    }
    class RawSegment {
        +int start_ms
        +int end_ms
        +str text
        +str speaker
    }
    class SpeakerTurn {
        +int start_ms
        +int end_ms
        +str label
    }
    class MediaInfo {
        +str format
        +float duration_s
        +int size_bytes
    }
    preprocess ..> AudioChunk
    preprocess ..> MediaInfo
    transcribe ..> speech
    speech ..> CutAudio
    transcribe ..> RawSegment
    diarize ..> SpeakerTurn
    align ..> RawSegment
    align ..> SpeakerTurn
```

FFmpeg makes 16 kHz mono WAV (FR-15), chunked in cloud mode, where `cut_gaps` drops long silences before Groq and `original_ms` maps times back. `transcribe` uses faster-whisper locally and Groq Whisper in the cloud, or the remote service (Groq for chunks it fails) (FR-16). `diarize` runs pyannote in local mode; cloud mode has no speakers (FR-18). With `DIARIZATION_URL` set (PR #66), cloud mode `diarize` calls the remote service; if it is off, it returns no turns and the meeting still finishes. `merge_short_segments` never joins two speakers. `assign_speakers` gives each segment the speaker with the largest time overlap (FR-17).

#### CMP-06 — Masking

```mermaid
classDiagram
    class masking {
        <<module>>
        +mask_text(text: str) MaskResult
    }
    class MaskResult {
        +str text
        +dict counts
    }
    class _Span {
        +int start
        +int end
        +str kind
        +int priority
    }
    masking ..> MaskResult
    masking ..> _Span
```

`mask_text` finds e-mail addresses, API keys, tokens and passwords (also after "the password is"), merges overlapping spans and writes placeholders such as `[e-mail masked]`; only counts are kept (FR-20). It is applied to transcript segments, to LLM output and to user edits (FR-21). Known limitation: speech-to-text forms such as "x at example dot com", or a password of several words after the cue, are not yet masked (#58; fix in review, PR #72). The seeded-secret test set and the outgoing-payload test (NFR-03, NFR-04) cover risk R-04.

#### CMP-07 — Extraction

```mermaid
classDiagram
    class extract {
        <<module>>
        +extract(segments) ExtractionResult
    }
    class prompts_extraction {
        <<module>>
        +EXTRACTION_SYSTEM_PROMPT: str
        +FEW_SHOT_EXAMPLES: tuple
        +build_extraction_messages(transcript) List~dict~
    }
    class FewShotExample {
        +str transcript
        +str output_json
    }
    class llm_client {
        <<module>>
        +structured_completion(messages, response_model) T
    }
    class ExtractionResult {
        +List~ActionItemDraft~ action_items
        +List~DecisionDraft~ decisions
    }
    class ActionItemDraft {
        +str title
        +str description
        +Priority priority
        +str assignee_name
    }
    class DecisionDraft {
        +str statement
        +str rationale
    }
    extract ..> prompts_extraction
    extract ..> llm_client
    prompts_extraction *-- FewShotExample
    ExtractionResult *-- "0..*" ActionItemDraft
    ExtractionResult *-- "0..*" DecisionDraft
```

`extract` chunks the masked transcript and sends it inside `<transcript>` tags after the few-shot examples (NFR-19). `structured_completion` uses Instructor (temperature 0.1): invalid output goes back to the LLM for correction; if still invalid the stage fails and is retried (FR-13, FR-24). A missing priority becomes Medium (FR-22). Rate limits, server errors and Groq's unparsable-output answers are retried with backoff (PR #68); only status codes, error codes and token counts are logged (PR #90). Items that copy a few-shot example the chunk never mentions are dropped (`_drop_copied_examples`, PR #67).

#### CMP-08 — Review and Jira Export

```mermaid
classDiagram
    class items_api {
        <<router>>
        +list_items(meeting_id) List~ActionItemOut~
        +list_decisions(meeting_id) List~DecisionOut~
        +update_item(item_id, payload: ActionItemUpdate) ActionItemOut
        +approve_item(item_id) ActionItemOut
        +reject_item(item_id) ActionItemOut
    }
    class jira_api {
        <<router>>
        +get_jira_connection() JiraConnectionOut
        +save_jira_connection(payload) JiraConnectionOut
        +test_jira_connection() JiraTestResult
        +search_jira_users(query) List~JiraUser~
        +export_meeting_to_jira(meeting_id) JiraExportResponse
    }
    class export_service {
        <<module>>
        +export_meeting_action_items(db, meeting_id, cfg) List~ExportItemResult~
    }
    class jira_client {
        <<module>>
        +test_connection(cfg) JiraTestResult
        +search_users(cfg, query) List~JiraUser~
        +create_issue(cfg, summary, description, priority, assignee_account_id, parent_key, export_ref) str
    }
    class ActionItem {
        +UUID id
        +str title
        +str description
        +str priority
        +str assignee_name
        +str jira_account_id
        +str parent_issue_key
        +str state
        +UUID export_ref
        +str jira_issue_key
    }
    class JiraConnection {
        +str site_url
        +str account_email
        +bytes api_token_encrypted
        +str project_key
        +str issue_type
    }
    jira_api ..> export_service
    jira_api ..> jira_client
    jira_api ..> crypto : CMP-02
    export_service ..> jira_client
    export_service ..> ActionItem
    jira_api ..> JiraConnection
```

Editing an approved item sets it back to `pending`; an exported item cannot be edited (FR-27). The API token is stored encrypted with Fernet (FR-30). Export creates a task, or a sub-task when `parent_issue_key` is set (FR-32), without holding a lock during the Jira call. After the key returns, the row is locked and re-checked: if unchanged the key is stored (FR-34); if edited meanwhile it gets a new `export_ref`. The label `epilogos-<export_ref>` lets a retried export find an issue created earlier (FR-35). Title and description are masked again before they are sent (FR-21). Jira errors and rate limits are retried; items that still fail are reported one by one (FR-36).

#### CMP-09 — Persistence

```mermaid
classDiagram
    class Role {
        +str name «unique»
    }
    class User {
        +str email «unique»
        +str password_hash
    }
    class Meeting {
        +UUID owner_id
        +str inference_mode
    }
    class MeetingShare {
        +UUID meeting_id «PK»
        +UUID user_id «PK»
    }
    class MediaFile {
        +str kind «unique per meeting»
        +str storage_path
    }
    class Job {
        +UUID meeting_id «unique»
        +str status
    }
    class Checkpoint {
        +str stage «unique per job»
        +JSON output
    }
    class Speaker {
        +str generated_label «unique per meeting»
        +str display_name
    }
    class TranscriptSegment {
        +int seq «unique per meeting»
        +int start_ms
        +int end_ms
        +UUID speaker_id
        +str masked_text
    }
    class ActionItem {
        +str state
        +UUID export_ref «unique»
        +str jira_issue_key «unique»
    }
    class Decision {
        +str statement
        +str rationale
    }
    class JiraConnection {
        +bytes api_token_encrypted
    }
    class session {
        <<module>>
        +get_sessionmaker() async_sessionmaker
        +worker_session() AsyncSession
    }
    Role "1" --> "0..*" User
    User "1" --> "0..*" Meeting : owns
    Meeting "1" *-- "0..*" MeetingShare
    User "1" --> "0..*" MeetingShare
    Meeting "1" *-- "0..2" MediaFile
    Meeting "1" *-- "0..1" Job
    Job "1" *-- "0..5" Checkpoint
    Meeting "1" *-- "0..*" Speaker
    Meeting "1" *-- "0..*" TranscriptSegment
    Speaker "0..1" --> "0..*" TranscriptSegment
    Meeting "1" *-- "0..*" ActionItem
    Meeting "1" *-- "0..*" Decision
```

Key fields and unique constraints are shown; the full attribute list is in the Requirements Analysis data model (5.1). One Alembic migration creates the schema; at most one JiraConnection row exists. Composition (filled diamond) means the rows are deleted with the meeting (FR-43). `TranscriptSegment.speaker_id` is null when there are no speakers. Each Celery task uses `worker_session()`, a fresh `NullPool` engine, since every task runs its own event loop.

### 3.2 Sequence or Collaboration Diagrams

#### 3.2.1 Use Case Design Coverage Matrix

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
|---|---|---|---|---|
| UC-01 | Process a meeting recording | FR-07–FR-18, FR-20–FR-24, FR-45, FR-46 | CMP-01–CMP-07, CMP-09 | Section 3.2.2 |
| UC-02 | Review and export action items to Jira | FR-05, FR-21, FR-25–FR-28, FR-31–FR-36 | CMP-01, CMP-02, CMP-06, CMP-08, CMP-09 | Section 3.2.3 |
| UC-03 | Share a meeting and delete its recording | FR-05, FR-37, FR-38, FR-41–FR-44 | CMP-01–CMP-03, CMP-09 | Section 3.2.4 |
| UC-04 | Register and log in | FR-01, FR-02, FR-06 | CMP-01, CMP-02, CMP-09 | Section 3.2.5 |
| UC-05 | Manage user roles | FR-03, FR-05, FR-06 | CMP-01, CMP-02, CMP-09 | Section 3.2.6 |
| UC-06 | Configure the Jira connection | FR-04, FR-29, FR-30 | CMP-01, CMP-02, CMP-08, CMP-09 | Section 3.2.7 |
| UC-07 | Browse meetings, play back a recording and rename speakers | FR-05, FR-19, FR-37–FR-40, FR-44 | CMP-01–CMP-03, CMP-09 | Section 3.2.8 |

#### 3.2.2 UC-01 — Process a Meeting Recording

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Process a meeting recording |
| **Related Project Plan task(s)** | T-02–T-08; WBS-2.1, 3.2, 3.4, 4.1, 5.1, 6.1, 6.2, 7.1, 8.2 |
| **Related functional requirement(s)** | FR-07–FR-18, FR-20–FR-24, FR-45, FR-46 |
| **Actor(s)** | UT-02 — Member (or UT-01 Admin); UT-05 — cloud STT and LLM (cloud mode) |
| **Participating components** | CMP-01 Web UI, CMP-02, CMP-03, CMP-04, CMP-05, CMP-06, CMP-07, CMP-09 |
| **Pre-condition(s)** | The user is logged in as Admin or Member. |
| **Post-condition(s)** | The meeting has a masked transcript and `pending` items, or the job is `failed` with the stage named. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Member
    participant UI as Web UI (upload, progress)
    participant API as meetings_api
    participant UP as uploads
    participant DB as PostgreSQL
    participant Q as Redis
    participant T as tasks.run_job
    participant R as runners
    participant M as Model services

    U->>UI: choose file, title, date, speakers
    UI->>API: POST /api/meetings (multipart)
    API->>UP: check_title, check_extension
    API->>UP: save_upload (stream, ≤ 1 GB)
    API->>UP: probe_and_check (duration ≤ 90 min)
    alt Valid upload
        API->>DB: insert Meeting, MediaFile, Job(queued, queue_seq)
        API->>Q: kick_worker() → process_next
        API-->>UI: 201 MeetingOut
        loop every few seconds
            UI->>API: GET /api/meetings/{id}/job
            API-->>UI: status, queue_position
        end
        Q->>T: process_next()
        T->>DB: next_job(), resume_stage()
        loop each stage of stages_for_mode
            T->>DB: status = stage, start_attempt
            T->>R: run_<stage>(ctx)
            R->>M: extract_audio / transcribe / diarize / extract
            M-->>R: audio, segments, turns, items
            R-->>T: StageResult(checkpoint, carry)
            T->>DB: save checkpoint (never unmasked text)
        end
        T->>DB: segments, items, decisions, status = completed
        UI-->>U: open meeting
    else Invalid file
        UP-->>API: UploadRejected(rule)
        API-->>UI: 413 / 415 / 422 with rule
        UI-->>U: show the broken rule
    end
```

**Main success flow:**
`meetings_api` checks the title and extension, streams the file within the size limit and probes it (FR-08). It creates the meeting, media file and `queued` job in one transaction (FR-09, FR-10) and sends only the job id to Redis. The progress page polls the status and queue position (FR-11). `run_job` finds the start stage and runs each stage in turn: audio extraction (FR-15), transcription (FR-16), diarization (FR-17), masking and storage (FR-20), and extraction from masked text with validated results (FR-21–FR-24). The job ends `completed`.

**Alternative / exception flows:**
- **Another job is running (A1):** the new job stays `queued`; `queue_position` counts the waiting jobs before it (FR-12).
- **Cloud mode (A2):** audio is chunked and sent to Groq or the remote service, which also labels speakers; without it `diarizing` is skipped and segments have no speakers (FR-18).
- **Invalid file (E1):** shown in the `else` branch; no rows are created and the partial file is deleted.
- **Stage fails (E2):** retried up to 3 more times, then the job is `failed` with `failed_stage` (FR-13); re-submit queues it again (FR-14).
- **Worker stops (E3):** `recover_interrupted` counts the attempt; the job resumes after its last checkpoint, before queued jobs (FR-45, FR-46).

#### 3.2.3 UC-02 — Review and Export Action Items to Jira

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Review and export action items to Jira |
| **Related Project Plan task(s)** | T-09, T-10; WBS-9.1, 9.2, 10.2 |
| **Related functional requirement(s)** | FR-05, FR-21, FR-25–FR-28, FR-31–FR-36 |
| **Actor(s)** | UT-02 — Member (or UT-01 Admin); UT-04 — Jira Cloud |
| **Participating components** | CMP-01, CMP-02, CMP-06, CMP-08, CMP-09 |
| **Pre-condition(s)** | The job is `completed`; an Admin has saved and tested the Jira connection. |
| **Post-condition(s)** | Every approved item is a Jira issue whose key is stored; decisions stay in Epilogos. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as Member
    participant UI as Web UI (meeting page)
    participant IA as items_api
    participant JA as jira_api
    participant ES as export_service
    participant JC as jira_client
    participant DB as PostgreSQL
    participant J as Jira Cloud

    UI->>IA: GET items, GET decisions
    IA-->>UI: two lists
    U->>UI: search assignee "Fur"
    UI->>JA: GET /api/jira/users?query=Fur
    JA->>JC: search_users(cfg, query)
    JC->>J: GET user/assignable/search
    J-->>JC: users
    JC-->>JA: List~JiraUser~
    JA-->>UI: users
    U->>UI: edit item, approve
    UI->>IA: PATCH /api/items/{id} (masked, state → pending)
    UI->>IA: POST /api/items/{id}/approve
    U->>UI: Export to Jira
    UI->>JA: POST /api/meetings/{id}/export
    JA->>ES: export_meeting_action_items
    loop each approved item
        ES->>JC: create_issue(masked summary, description, priority, assignee, parent, export_ref)
        JC->>J: search label epilogos-export_ref
        alt Issue already exists
            J-->>JC: existing key
        else New issue
            JC->>J: POST issue (task or sub-task)
            alt Created
                J-->>JC: key
            else Error or 429 after retries
                J-->>JC: error
            end
        end
        JC-->>ES: key or error
        opt Key returned
            ES->>DB: lock row (FOR UPDATE), re-check
            alt Unchanged and still approved
                ES->>DB: jira_issue_key, state = exported
            else Changed during export
                ES->>DB: new export_ref, stays approved
            end
        end
    end
    ES-->>UI: per-item results
    UI-->>U: keys and failed items
```

**Main success flow:**
Items and decisions are listed separately (FR-25). The user picks a Jira assignee (FR-33), edits and approves; edits are masked (FR-21) and reset an approved item to `pending` (FR-27). Export decrypts the token and, for each approved item, creates a task or a sub-task of the chosen parent (FR-31, FR-32). Only when Jira returns a key is the row locked and re-checked; if unchanged, the key is stored and the item set `exported` (FR-34).

**Alternative / exception flows:**
- **No assignee (A1):** the issue is created unassigned (FR-33).
- **Exported before (A2):** exported items are skipped; if an earlier export stopped after Jira created the issue, the `export_ref` search finds it (FR-35).
- **Viewer (E1):** edit, approve, reject and export return 403; the page is read-only (FR-05).
- **No Jira connection (E2):** export is refused with a message that an Admin must configure Jira.
- **Jira error or rate limit (E3):** retried with backoff; items that still fail stay `approved` and are listed in the response (FR-36).
- **Edited during export (E4):** the item gets a new `export_ref` and stays `approved`, so the next export creates an issue with the new text.

#### 3.2.4 UC-03 — Share a Meeting and Delete Its Recording

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Share a meeting and delete its recording |
| **Related Project Plan task(s)** | T-01, T-02, T-11; WBS-1.2, 2.1 |
| **Related functional requirement(s)** | FR-05, FR-37, FR-38, FR-41–FR-44 |
| **Actor(s)** | UT-02 — Member who owns the meeting (or UT-01 Admin) |
| **Participating components** | CMP-01, CMP-02, CMP-03, CMP-09 |
| **Pre-condition(s)** | The job is `completed`. |
| **Post-condition(s)** | Chosen users can read the meeting; after deletion no media file exists, and transcript, items and keys remain. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor O as Owner
    participant UI as Web UI (share dialog)
    participant SA as shares_api
    participant MA as meetings_api
    participant D as deps
    participant UP as uploads
    participant DB as PostgreSQL
    participant FS as Media storage

    O->>UI: Share with e-mail
    UI->>SA: POST /api/meetings/{id}/shares
    SA->>D: get_meeting_for_user, require_owner_or_admin
    alt Owner or Admin, e-mail registered
        SA->>DB: insert MeetingShare
        SA-->>UI: 201 ShareOut
    else No access / not owner
        D-->>UI: 404 / 403
    else No such user / already shared
        SA-->>UI: 404 / 409
    end
    O->>UI: Delete recording
    UI->>MA: DELETE /api/meetings/{id}/recording
    MA->>D: get_meeting_for_user, require_owner_or_admin
    MA->>DB: delete MediaFile rows
    MA->>UP: remove_media_files(paths)
    UP->>FS: unlink original and audio
    MA-->>UI: 204
    UI-->>O: transcript stays, player says "recording deleted"
```

**Main success flow:**
Only the owner or an Admin changes shares; a `MeetingShare` row grants access within the user's role (FR-05, FR-37, FR-41). Deleting the recording removes its rows and files (FR-42, NFR-20); transcript, items and keys remain and the player shows a notice (FR-38).

**Alternative / exception flows:**
- **Whole meeting deleted (A1):** `DELETE /api/meetings/{id}` deletes the files and, by cascade, all rows of the meeting; Jira is not called (FR-43).
- **No access (E1):** `get_meeting_for_user` answers 404 to a user who neither owns nor shares the meeting, so its existence is not revealed (FR-44).
- **Share fails (E2):** an e-mail with no account gives 404, an existing share 409, the owner 400.

#### 3.2.5 UC-04 — Register and Log In

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | Register and log in |
| **Related Project Plan task(s)** | T-01; WBS-1.2 |
| **Related functional requirement(s)** | FR-01, FR-02, FR-06 |
| **Actor(s)** | UT-02 — Member (UT-01, UT-03 for login) |
| **Participating components** | CMP-01, CMP-02, CMP-09 |
| **Pre-condition(s)** | No account exists for the e-mail (registration). |
| **Post-condition(s)** | The user has one role and valid token cookies. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor P as Person
    participant UI as Web UI (/login)
    participant AA as auth_api
    participant S as security
    participant DB as PostgreSQL

    P->>UI: Register tab: e-mail, password
    UI->>AA: POST /api/auth/register
    alt Password ≥ 8 chars, e-mail new
        AA->>S: hash_password
        AA->>DB: insert User(role = Member)
        AA-->>UI: 201 UserOut
    else Too short or e-mail taken
        AA-->>UI: 422 / 409
    end
    P->>UI: Login tab
    UI->>AA: POST /api/auth/login
    AA->>DB: select User by e-mail
    AA->>S: verify_password
    alt Correct
        AA->>S: create_access_token, create_refresh_token
        AA-->>UI: 200, httpOnly cookies
    else Wrong
        AA-->>UI: 401
    end
    Note over UI,AA: later: POST /api/auth/refresh issues a new access token
```

**Main success flow:**
Registration checks the password length (NFR-17), stores a bcrypt hash and assigns Member (FR-01). Login verifies it and sets the token cookies (FR-02).

**Alternative / exception flows:**
- **Existing user (A1):** goes straight to login.
- **Access token expired (A2):** `/api/auth/refresh` issues a new one (FR-02).
- **Short password (E1) / wrong password (E2):** 422 / 401, no account or token. **No valid token (E3):** every API request returns 401 and pages redirect to `/login` (FR-06).

#### 3.2.6 UC-05 — Manage User Roles

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Manage user roles |
| **Related Project Plan task(s)** | T-01; WBS-1.2 |
| **Related functional requirement(s)** | FR-03, FR-05, FR-06 |
| **Actor(s)** | UT-01 — Admin |
| **Participating components** | CMP-01, CMP-02, CMP-09 |
| **Pre-condition(s)** | The Admin is logged in; the target user exists. |
| **Post-condition(s)** | The user has exactly one, new role. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor A as Admin
    participant UI as Web UI (/admin/users)
    participant UA as users_api
    participant D as deps
    participant DB as PostgreSQL

    UI->>UA: GET /api/users
    UA->>D: require_role("Admin")
    UA-->>UI: users with roles
    A->>UI: choose Viewer for a user
    UI->>UA: PATCH /api/users/{id}/role
    UA->>D: require_role("Admin")
    alt Requester is Admin
        UA->>DB: update role_id
        UA-->>UI: 200 UserOut
    else Not Admin
        D-->>UI: 403
    end
```

**Main success flow:**
`require_role("Admin")` checks the requester and the new role is stored (FR-03); roles are read per request, so it applies at once.

**Alternative / exception flows:**
- **Made a Viewer (A1):** from the next request, edit, approve, reject, export and rename return 403 (FR-05).
- **Not an Admin (E1):** 403 and no change (FR-06).
- **Last Admin (E2):** demoting the only Admin, also oneself, returns 409; Admin rows are locked so two Admins cannot demote each other at once.

#### 3.2.7 UC-06 — Configure the Jira Connection

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Configure the Jira connection |
| **Related Project Plan task(s)** | T-10, T-01; WBS-10.1, 1.3 |
| **Related functional requirement(s)** | FR-04, FR-29, FR-30 |
| **Actor(s)** | UT-01 — Admin; UT-04 — Jira Cloud |
| **Participating components** | CMP-01, CMP-02, CMP-08, CMP-09 |
| **Pre-condition(s)** | The Admin is logged in. |
| **Post-condition(s)** | A tested connection exists; the token is stored only encrypted. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor A as Admin
    participant UI as Web UI (/admin/jira)
    participant JA as jira_api
    participant C as crypto
    participant JC as jira_client
    participant DB as PostgreSQL
    participant J as Jira Cloud

    A->>UI: site, e-mail, API token, project, issue type
    UI->>JA: PUT /api/jira/connection
    JA->>C: encrypt(api_token)
    JA->>DB: upsert JiraConnection
    JA-->>UI: 200 (token not returned)
    A->>UI: Test connection
    UI->>JA: POST /api/jira/connection/test
    JA->>DB: read connection
    JA->>C: decrypt(token)
    JA->>JC: test_connection(cfg)
    JC->>J: myself, project (issueTypes)
    alt Valid
        J-->>JC: 200
        JC-->>UI: success
    else Invalid
        J-->>JC: 401 / 404
        JC-->>UI: failure and reason
    end
    JA->>DB: last_test_result, last_tested_at
```

**Main success flow:**
The token is encrypted with `JIRA_ENCRYPTION_KEY` and never returned (FR-30). The test decrypts it, checks the account and the project, and finds the issue type in the project's `issueTypes`, and stores and shows the result (FR-29).

**Alternative / exception flows:**
- **Existing connection changed (A1):** the same `PUT` replaces the single connection row (FR-04).
- **Test fails (E1):** the result names the reason (wrong token, unknown project or issue type).
- **Not an Admin (E2):** 403 (FR-04, FR-06).

#### 3.2.8 UC-07 — Browse Meetings, Play Back a Recording and Rename Speakers

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Browse meetings, play back a recording and rename speakers |
| **Related Project Plan task(s)** | T-11; WBS-11.1, 11.2 |
| **Related functional requirement(s)** | FR-05, FR-19, FR-37–FR-40, FR-44 |
| **Actor(s)** | UT-02 — Member; UT-03 — Viewer (UT-01 Admin) |
| **Participating components** | CMP-01, CMP-02, CMP-03, CMP-09 |
| **Pre-condition(s)** | The user can access at least one meeting. |
| **Post-condition(s)** | The user has read the transcript and, if the recording exists, listened to it. |

**Sequence diagram:**

```mermaid
sequenceDiagram
    actor U as User
    participant UI as Web UI (/, meeting page)
    participant MA as meetings_api
    participant TA as transcript_api
    participant D as deps
    participant DB as PostgreSQL
    participant FS as Media storage

    UI->>MA: GET /api/meetings
    MA->>DB: own + shared (all for Admin)
    MA-->>UI: list with date and status
    U->>UI: open meeting
    UI->>TA: GET /api/meetings/{id}/transcript
    TA->>D: get_meeting_for_user
    TA-->>UI: segments with speakers
    UI->>TA: GET /api/meetings/{id}/media (Range)
    alt Recording exists
        TA->>FS: read bytes
        TA-->>UI: 206 Partial Content
    else Deleted
        TA-->>UI: 404, page shows notice
    end
    U->>UI: click segment
    UI->>UI: player.currentTime = start, highlight
    U->>UI: rename "Speaker 1"
    UI->>TA: PATCH /api/meetings/{id}/speakers/{sid}
    TA->>DB: update Speaker.display_name
```

**Main success flow:**
Owned and shared meetings (all for an Admin) are listed with date and status (FR-37); the recording plays with HTTP range requests (FR-38). A segment click seeks (FR-39), the playing segment is highlighted (FR-40), and renaming updates one `Speaker` row for all its segments (FR-19).

**Alternative / exception flows:**
- **Recording deleted (A1):** the media endpoint answers 404 and the page says playback is no longer available; the transcript stays (FR-38).
- **No access (E1):** 404 (FR-44). **Viewer renames (E2):** 403 (FR-05). Without speakers, the rename control is hidden.

### 3.3 Data Flow Diagrams

Notation as in the Requirements Analysis (5.3); dashed lines are cloud-mode flows. Stores: D1 Users and roles, D2 Meetings and shares, D3 Media files, D4 Jobs and checkpoints, D5 Transcripts and speakers, D6 Action items and decisions, D7 Jira connection.

#### 3.3.1 Level 0 — Context Diagram

```mermaid
flowchart LR
    M["Member"]
    V["Viewer"]
    A["Admin"]
    J["Jira Cloud"]
    C["Cloud STT and LLM (Groq)"]
    G["Remote diarization service<br/>(optional)"]
    P(("0<br/>Epilogos"))

    M -->|credentials, recording + metadata, edits, approvals, export, share, delete| P
    P -->|tokens, job status, transcript, media stream, items, export result| M
    V -->|credentials, meeting requests| P
    P -->|shared transcript, items, media stream| V
    A -->|Jira settings, role changes| P
    P -->|test result, user list| A
    P -->|issues, user searches, connection test| J
    J -->|issue keys, project users, errors| P
    P -.->|audio chunks, masked text| C
    C -.->|segments, JSON items| P
    P -.->|FLAC audio| G
    G -.->|speaker turns, segments| P
```

**Diagram notes:**
An Admin also has all Member flows (not repeated). In cloud mode, Groq receives audio and masked text only. **Change from the Requirements Specification:** a new external entity, the remote diarization service, receives audio and returns labels and, optionally, text.

#### 3.3.2 Level 1 — Main System Processes

```mermaid
flowchart LR
    M["Member"]
    V["Viewer"]
    A["Admin"]
    J["Jira Cloud"]
    C["Cloud STT / LLM"]
    G["Remote diarization (optional)"]
    P1("1.0 Authenticate and authorize")
    P2("2.0 Ingest recording")
    P3("3.0 Process recording")
    P4("4.0 Present meetings and playback")
    P5("5.0 Review items")
    P6("6.0 Configure Jira and export")
    P7("7.0 Share and delete")
    D1[/"D1 Users and roles"/]
    D2[/"D2 Meetings and shares"/]
    D3[/"D3 Media files"/]
    D4[/"D4 Jobs and checkpoints"/]
    D5[/"D5 Transcripts and speakers"/]
    D6[/"D6 Items and decisions"/]
    D7[/"D7 Jira connection"/]

    M -->|credentials| P1
    V -->|credentials| P1
    A -->|role changes| P1
    P1 <-->|users, roles| D1
    P1 -->|tokens| M
    P1 -->|user list| A
    M -->|recording, title, date, speakers, re-submit| P2
    P2 -->|meeting| D2
    P2 -->|file| D3
    P2 -->|queued job| D4
    D4 -->|jobs, checkpoints| P3
    D3 <-->|recording / extracted audio| P3
    D2 -->|speaker hint, mode| P3
    P3 -->|status, checkpoints| D4
    P3 -->|masked segments, speakers| D5
    P3 -->|validated items, decisions| D6
    P3 -.->|audio, masked text| C
    C -.->|segments, items| P3
    P3 -.->|audio| G
    G -.->|turns, segments| P3
    M -->|meeting requests, speaker names| P4
    D2 --> P4
    D3 -->|media stream| P4
    D4 -->|status, queue position| P4
    P4 <-->|transcript / names| D5
    P4 -->|meetings, transcript, media| M
    V -->|meeting requests| P4
    P4 -->|shared transcript, media| V
    M -->|edits, approvals, assignee, parent| P5
    P5 <-->|items, states| D6
    D7 --> P5
    P5 <-->|user search / users| J
    P5 -->|items, decisions| M
    P5 -->|items, decisions| V
    A -->|Jira settings| P6
    M -->|export request| P6
    P6 <-->|settings, test result| D7
    P6 <-->|approved items / keys| D6
    P6 <-->|issues / keys, errors| J
    P6 -->|export result| M
    P6 -->|test result| A
    M -->|share, delete| P7
    D1 --> P7
    P7 -->|shares, deletions| D2
    P7 -->|deleted files| D3
    P7 -->|deletions| D4
    P7 -->|deletions| D5
    P7 -->|deletions| D6
```

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
|---|---|---|---|---|---|
| 1.0 | Authenticate and authorize | Credentials, role changes | Tokens, user list | D1 | FR-01–FR-06; UC-04, UC-05 |
| 2.0 | Ingest recording | Recording and metadata, re-submit | New meeting, file, queued job | D2, D3, D4 | FR-07–FR-10, FR-14; UC-01 |
| 3.0 | Process recording | Jobs and checkpoints, recording, speaker hint; segments, items and turns from external services | Status, checkpoints, extracted audio, masked segments, items | D2–D6 | FR-11–FR-18, FR-20–FR-24, FR-45, FR-46; UC-01 |
| 4.0 | Present meetings and playback | Meeting requests, speaker names | Lists, status, transcript, media stream | D2–D5 | FR-11, FR-19, FR-37–FR-40, FR-44; UC-07 |
| 5.0 | Review items | Edits, approvals, assignee, parent | Items and decisions, Jira users | D6, D7 | FR-21, FR-25–FR-28, FR-33; UC-02 |
| 6.0 | Configure Jira and export | Jira settings, export request | Test result, issues, keys, export result | D6, D7 | FR-29–FR-36; UC-02, UC-06 |
| 7.0 | Share and delete | Share and delete requests | Share changes, deletions | D1–D6 | FR-41–FR-43, NFR-20; UC-03 |

**Diagram notes:**
Access reads of D1 and D2 by 2.0–7.0 are not drawn. Only the job id goes to 3.0 through the broker; 3.0 reads the job from D4. Only 3.0 calls model services; only 5.0 and 6.0 call Jira. **Balancing:** every Level 0 flow appears here: Member flows map to 1.0, 2.0, 4.0–7.0; Viewer flows to 1.0, 4.0 and 5.0; Admin flows to 1.0 and 6.0; Jira flows to 5.0 and 6.0; Groq and remote diarization flows to 3.0.

#### 3.3.3 Level 2 — Process 3.0 "Process recording"

| Field | Description |
|---|---|
| **Parent process ID and name** | 3.0 — Process recording |
| **Related Project Plan subtask** | T-03–T-08; WBS-3.2, 3.4, 4.1, 5.1, 6.1, 6.2, 7.1, 8.2 |
| **Related use case(s)** | UC-01 |
| **Related functional requirement(s)** | FR-11–FR-18, FR-20–FR-24, FR-45, FR-46 |
| **Reason for decomposition** | The riskiest process: data changes form at every step, unmasked text exists only in part of it, and checkpoints decide what repeats after a crash. |

```mermaid
flowchart LR
    C["Cloud STT / LLM"]
    G["Remote diarization (optional)"]
    D2[/"D2 Meetings"/]
    D3[/"D3 Media files"/]
    D4[/"D4 Jobs and checkpoints"/]
    D5[/"D5 Transcripts and speakers"/]
    D6[/"D6 Items and decisions"/]
    S1("3.1 Schedule job")
    S2("3.2 Extract audio")
    S3("3.3 Transcribe")
    S4("3.4 Diarize and align")
    S5("3.5 Mask text")
    S6("3.6 Extract items")
    S7("3.7 Validate and store")

    D4 -->|queued and interrupted jobs, checkpoints| S1
    S1 -->|status, attempts, error| D4
    S1 -->|resume stage| S2
    D3 -->|recording| S2
    S2 -->|16 kHz WAV, chunks| D3
    S2 -->|audio checkpoint| D4
    S2 -->|audio chunks| S3
    S3 -.->|speech-only audio chunks| C
    C -.->|timed segments| S3
    S3 -.->|audio chunks| G
    G -.->|timed segments| S3
    S3 -->|raw segments, in memory| S4
    S3 -->|raw segments, in memory, no speakers| S5
    D2 -->|speaker-count hint| S4
    S2 -->|audio| S4
    S4 -.->|FLAC audio| G
    G -.->|speaker turns| S4
    S4 -->|turns checkpoint| D4
    S4 -->|labelled raw segments, in memory| S5
    S5 -->|masked segments, speakers| D5
    S5 -->|masking checkpoint| D4
    D5 -->|masked transcript| S6
    S6 -.->|masked chunks| C
    C -.->|JSON items| S6
    S6 -->|raw items| S7
    S7 -->|pending items, decisions| D6
    S7 -->|extraction checkpoint| D4
```

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 3.1 | Schedule job | Jobs and checkpoints | Status, attempts, error; resume stage | Interrupted first, then by `queue_seq`; attempts; resume point (FR-13, FR-45, FR-46) |
| 3.2 | Extract audio | Recording | WAV and chunks; audio checkpoint | FFmpeg to 16 kHz mono, chunked in cloud mode (FR-15) |
| 3.3 | Transcribe | Audio chunks; cloud segments | Raw timed segments (memory only) | faster-whisper, remote service or Groq Whisper; silences cut before upload (FR-16) |
| 3.4 | Diarize and align | Audio, speaker hint, raw segments; remote turns | Turns checkpoint; labelled segments | pyannote locally, remote service in cloud mode; segment gets the speaker with most overlap (FR-17) |
| 3.5 | Mask text | Raw segments | Masked segments and speakers; checkpoint | Irreversible masking before any storage (FR-20) |
| 3.6 | Extract items | Masked transcript | Raw items | Chunked prompts to Ollama or Groq; only masked text leaves (FR-21, NFR-04) |
| 3.7 | Validate and store | Raw items | `pending` items, decisions; checkpoint | Schema check, re-mask LLM text, default priority Medium (FR-21, FR-22, FR-24) |

**Diagram notes:**
Transcript text lives only in worker memory from 3.3 to 3.5, so a crash there repeats transcription. In cloud mode 3.4 is skipped when the remote service is off (FR-18). 3.6 reads only masked text and 3.7 masks the LLM answer again. **Balancing:** stores D2–D6 and the external flows match process 3.0 at Level 1.

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Specification | Reason for change | Related requirement or design component |
|---|---|---|---|
| Level 0, Level 1 (3.0), Level 2 (3.4) | Added external entity "Remote diarization service" with flows audio → turns | Enabled (PR #85, #88). Pyannote cannot run in 512 MB; speakers in cloud mode come from a team GPU | FR-17, FR-18; CMP-05 |
| Level 2, 3.4 | Renamed "Diarize (local)" to "Diarize and align"; also runs in cloud mode | Same reason | FR-17, FR-18; CMP-04, CMP-05 |
| Level 2, 3.3 | Flow to cloud is "speech-only audio chunks" | Silences are cut so Whisper does not invent text | FR-16; CMP-05 |
| Level 2, 3.6 | Local LLM is Qwen 2.5 7B on Ollama; vLLM optional (Plan v1.1) | No CUDA-only setup; same OpenAI-compatible API | FR-22; CMP-07 |
| Level 1, 2.0 → 3.0 | Only the job id passes to 3.0 (through the broker) | Free Redis is not persistent; all data is read from stores | FR-45, FR-46, NFR-13; CMP-04 |
