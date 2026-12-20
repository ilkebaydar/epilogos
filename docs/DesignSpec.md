# Software Engineering — Design Specification

> **Template instructions:** Replace all text in `[square brackets]` with your project's information. Add or remove rows and repeatable subsections as needed. Keep task (`T-##`), deliverable (`D-##`), and work-breakdown (`WBS-#.#`) IDs consistent with your **Project Plan**, and reuse the functional requirement (`FR-##`), non-functional requirement (`NFR-##`), and use case (`UC-##`) IDs from your **Requirements Specification**. Assign unique component (`CMP-##`) IDs in this document, if not already assigned. **Provide a class diagram for each designed component, a sequence or collaboration diagram for each use case, and a Level 2 DFD for at least one subtask or use case.** The diagrams and table entries below are illustrative placeholders, not finalized project design decisions.
>
> **Course guideline note:** The outline refers to the Software Design lecture's explanations of DFDs. Those notes were not provided. Check the final diagrams and their notation against your instructor's lecture guidelines before submission.

## Cover Page

Only one person from each group should submit this report. Under each heading or subheading, explain every item shown in its tables, charts, and diagrams.

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Design Specification |
| **Project title** | [Project title] |
| **Group name / number** | [Group name] |
| **Group members** | [Name — Student ID], [Name — Student ID], ... |
| **Instructor** | [Instructor's name] |
| **Submission date** | [YYYY-MM-DD] |
| **Document version** | [e.g., 1.0] |

---

## Change Log

Record which parts were added, removed, or updated in each revision.

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| [Version] | [YYYY-MM-DD] | [Name(s)] | [Section number and title] | [Added / Removed / Updated] | [What changed and why] |

---

## 1. Introduction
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

#### 3.2.3 UC-02 — [Use Case Name]

[Repeat the use case information table, sequence or collaboration diagram, main success flow, and alternative/exception flow notes from Section 3.2.2 for UC-02.]

#### 3.2.4 UC-03 — [Use Case Name]

[Repeat the same structure for UC-03. Add a subsection for **every additional use case** in the Requirements Specification.]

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
