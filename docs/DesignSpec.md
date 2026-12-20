# Software Engineering — Design Specification

> **Template instructions:** Replace all text in `[square brackets]` with your project's information. Add or remove rows and repeatable subsections as needed. Keep task (`T-##`), deliverable (`D-##`), and work-breakdown (`WBS-#.#`) IDs consistent with your **Project Plan**, and reuse the functional requirement (`FR-##`), non-functional requirement (`NFR-##`), and use case (`UC-##`) IDs from your **Requirements Specification**. Assign unique component (`CMP-##`) IDs in this document, if not already assigned. **Provide a class diagram for each designed component, a sequence or collaboration diagram for each use case, and a Level 2 DFD for at least one subtask or use case.** The diagrams and table entries below are illustrative placeholders, not finalized project design decisions.
>
> **Course guideline note:** The outline refers to the Software Design lecture's explanations of DFDs. Those notes were not provided. Check the final diagrams and their notation against your instructor's lecture guidelines before submission.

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
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-12-20 | 4 Bytes | All sections | Added | First version. Describes the design as built on `project-template` (merge `38d964c`), including the Render deployment. Models follow Project Plan v1.1 and Requirements Analysis v2.1. Remote diarization is merged (PR #66, #71) but not yet enabled: the runner change is pending and `DIARIZATION_URL` is not set on Render; JSON-schema output in cloud mode is in review (PR #68). |

---

## 1. Introduction

This document describes how Epilogos is built. Epilogos turns a meeting recording into a masked transcript, extracts action items and decisions for review, and exports approved items to Jira Cloud. Section 2 gives the architecture and components (`CMP-##`); Section 3 the class, sequence (`UC-01`–`UC-07`) and data flow diagrams. `FR`, `NFR`, `UC` and `UT` IDs come from the Requirements Specification; `T`, `D` and `WBS` IDs from the Project Plan.

---

## 2. System Architecture

### 2.1 System Architecture Diagram

- **Internal components:** web UI, API, background worker, PostgreSQL database, media storage, Redis queue broker.
- **External components:** Jira Cloud, cloud speech-to-text and LLM API (Groq), remote diarization service (not yet enabled), Render (cloud hosting), local model runtimes (local mode only).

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
    GPU["Remote diarization service<br/>team GPU via HTTPS tunnel<br/>(cloud mode, not yet enabled)"]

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
    W -.->|"FLAC audio → speaker turns, not yet enabled"| GPU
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
| Remote diarization service (not yet enabled) | `scripts/diarize_server.py` on a team member's GPU, reached through an HTTPS tunnel; returns speaker turns only. Merged (PR #66, #71); needs the runner change, then `DIARIZATION_URL` on Render | Cloud, when `DIARIZATION_URL` is set |
| Render | Hosts the cloud deployment: one web service, Key Value, PostgreSQL (free plan) | Cloud |

**System architecture notes:**
One process serves the UI and the API; the browser sends JSON with an httpOnly token cookie. The API writes the meeting, media and job rows, stores the file, and puts only the job id on Redis. The worker reads the rest from PostgreSQL and media storage and writes results back; the page polls the job. The database is inside the system boundary. Only the API calls Jira (during export), and only the worker calls the model services. In cloud mode Groq receives the audio and masked text only (FR-21); the diarization service (PR #66, not yet enabled) receives the audio and returns only times and labels.

**Architectural decisions and constraints:**

| Decision | Reason | Requirements |
|---|---|---|
| Monolith with server-rendered pages | One deployable unit fits Render's single free web service; no front-end build | CON-01, NFR-12 |
| Job state and checkpoints in PostgreSQL | Free Redis is not persistent; a restart must not lose or repeat work | FR-45, FR-46, NFR-13 |
| One worker queue, concurrency 1 | A consumer GPU or a 512 MB instance can run only one job at a time | FR-12, NFR-08 |
| Mask before store and before LLM | Secrets must never be stored or sent | FR-20, FR-21, NFR-03, NFR-04 |
| OpenAI-compatible client for all LLMs | The same `llm_client` works with Groq and Ollama; only the base URL and model change | CON-05 |
| JSON-schema output in cloud, tool calls in local (planned, PR #68) | `gpt-oss-120b` broke tool calls on empty chunks; `qwen2.5:7b` found fewer items under a schema | FR-22–FR-24 |
| Jira export inline in the API | A few short REST calls; the user sees per-item results | FR-31, FR-36 |
| Settings only through `app/core/config.py`; secrets only in the environment | No secret in the repository or in `render.yaml` | NFR-02 |

Constraints: on Render's free plan the API and worker share one 512 MB, 0.1 CPU service (`scripts/render-start.sh`). It sleeps after 15 idle minutes, loses `/tmp/media` on restart, and its database expires after 30 days. Groq allows about 200k LLM tokens a day. Cloud mode sends audio out (A-04); local mode is the privacy path (NFR-05). NFR-06 passes locally (p95 16 ms) and on Render one request at a time (p95 157 ms), but not with 10 concurrent requests (p95 825 ms), an accepted risk under the zero budget (`scripts/load_test.py`, 2026-12-20, see the Test Report).

### 2.2 Component (Package) Diagram


```mermaid
flowchart TB
    FE["Frontend App / UI"]

    subgraph Backend["Backend App"]
        API["Request handling / service entry point"]
        AUTH["CMP-01: Auth Service"]
        REC["CMP-02: Recommendation Service"]
        MOV["CMP-03: Movie Service"]
    end

    DB[("Database")]
    LB["Letterboxd"]
    FB["Firebase"]

    FE -->|Requests| API
    API -->|Auth interface| AUTH
    API -->|Recommendation interface| REC
    API -->|Movie interface| MOV
    AUTH -.->|Example dependency| FB
    REC -.->|Example dependency| MOV
    MOV -.->|Example dependency| DB
    MOV -.->|Example dependency| LB
```

**Component diagram notes:**  

#### Component and Service Responsibilities

---

## 3. Low Level Design

Describe how the components defined in Section 2 are implemented and how they collaborate to realize the use cases from the Requirements Specification.

### 3.1 Class Diagrams

Provide **one class diagram for each designed software component**. Show major classes and interfaces, important attributes with data types and visibility, operations with parameters and return types, and relationships between classes. Indicate multiplicities where appropriate.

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

`extract` chunks the masked transcript and sends it inside `<transcript>` tags after the few-shot examples (NFR-19). `structured_completion` uses Instructor (temperature 0.1): invalid output goes back to the LLM for correction; if still invalid the stage fails and is retried (FR-13, FR-24). A missing priority becomes Medium (FR-22). Rate limits and server errors are retried with backoff (planned, PR #68: also Groq's unparsable-output answers, and JSON-schema output in cloud mode); only status and error codes are logged. Items that copy a few-shot example the chunk never mentions are dropped (`_drop_copied_examples`, PR #67).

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

### 3.2 Sequence or Collaboration Diagrams

Provide **a sequence diagram or a collaboration (communication) diagram for each use case** defined in the Requirements Specification. Show how the actor, UI, backend, relevant services, and data stores or external integrations interact to realize the use case. Use actual classes/interfaces and operations from Sections 2.2 and 3.1.

#### 3.2.1 Use Case Design Coverage Matrix

| Use case ID | Use case name | Related functional requirement ID(s) | Participating component ID(s) | Diagram reference |
|---|---|---|---|---|
| UC-01 | [Use case name] | FR-01, [FR-##] | [CMP-##] | Section 3.2.2 |
| UC-02 | [Use case name] | FR-02, [FR-##] | [CMP-##] | Section 3.2.3 |
| UC-03 | [Use case name] | FR-03, [FR-##] | [CMP-##] | Section 3.2.4 |

[Add rows until every use case from the Requirements Specification is covered. Include indirect or supporting use cases if they are defined separately in that document.]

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
- **Cloud mode (A2):** audio is chunked and sent to Groq; `diarizing` is skipped, so segments have no speakers (FR-18); remote diarization is merged but not yet enabled.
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

#### 3.2.4 UC-03 — [Use Case Name]

[Repeat the same structure for UC-03. Add a subsection for **every additional use case** in the Requirements Specification.]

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

### 3.3 Data Flow Diagram

Update and extend the DFDs submitted in **Requirements Specification Section 5.3**, where necessary, based on the detailed software design and the explanations in the Software Design lecture.

#### 3.3.1 Level 0 — Context Diagram

[Insert the revised Level 0 DFD or retain the original diagram if the design has not changed its external data exchanges. Show the entire software system as a single process and identify all external entities and the data exchanged with them.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 0](images/dfd_level_0.png)
-->

**Diagram notes:**  
[Explain each external entity, the data entering and leaving the system, and the system boundary. Identify changes from the Requirements Specification, if any.]

#### 3.3.2 Level 1 — Main System Processes

[Insert the revised Level 1 DFD. Decompose the system into its main data-processing functions, showing the external entities, processes, data stores, and labeled data flows.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 1](images/dfd_level_1.png)
-->

| Process ID | Process name | Input data flows | Output data flows | Related data store(s) | Related FR / UC ID(s) |
|---|---|---|---|---|---|
| 1.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |
| 2.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |
| 3.0 | [Process name] | [Named incoming data] | [Named outgoing data] | [Store ID / name, if applicable] | [FR-## / UC-##] |

**Diagram notes:**  
[Explain each process, its input and output data, the use of each data store, and how the processes support the system requirements. Verify that the external inputs and outputs balance with Level 0.]

#### 3.3.3 Level 2 — [Subtask / Use Case Name]

Select at least one Level 1 process that requires a more detailed design. Decompose it into subprocesses and show the movement and transformation of data within that process.

| Field | Description |
|---|---|
| **Parent process ID and name** | [e.g., 2.0 — Process name from Level 1] |
| **Related Project Plan subtask** | [T-## / WBS-#.#] |
| **Related use case(s)** | [UC-##] |
| **Related functional requirement(s)** | [FR-##] |
| **Reason for decomposition** | [Why the process needs more detailed modeling] |

[Insert the Level 2 DFD showing the subprocesses of the selected parent process, relevant data stores, and labeled data flows.]

<!-- Replace the placeholder above with your exported diagram, e.g.:
![DFD Level 2](images/dfd_level_2.png)
-->

| Subprocess ID | Subprocess name | Input data | Output data | Purpose |
|---|---|---|---|---|
| 2.1 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |
| 2.2 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |
| 2.3 | [Subprocess name] | [Incoming data] | [Outgoing data] | [Transformation performed] |

[Adjust the example subprocess numbering to match the chosen parent process.]

**Diagram notes:**  
[Explain each subprocess and how data flows between them. Verify that all data flows crossing the Level 2 diagram boundary account for the inputs and outputs of the corresponding Level 1 process. Repeat this subsection for additional subtasks or use cases where further detail is needed.]

#### DFD Updates from Requirements Analysis

| Diagram / process affected | Change from Requirements Specification | Reason for change | Related requirement or design component |
|---|---|---|---|
| [DFD level / process ID] | [Added / removed / modified data flow, entity, process, or data store] | [Reason based on the detailed design] | [FR-## / UC-## / CMP-##] |

[Record the changes made to the original DFDs. If no revisions are needed, explain why the original diagrams remain consistent with the design.]

<!--
Before submission:
- Replace all placeholders and remove illustrative-only connections and notes.
- Explain every table and diagram.
- Ensure the architecture and component diagrams agree and that each service has defined inputs and outputs.
- Include a class diagram for each designed component.
- Include a sequence or collaboration diagram for every use case.
- Verify that DFDs balance across levels and include at least one Level 2 DFD.
- Check traceability to the Project Plan and Requirements Specification.
- Verify course-specific UML and DFD notation requirements.
-->
