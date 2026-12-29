# Software Engineering — Test Specification

## Cover Page

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | Epilogos — Intelligent Post-Meeting Workflow Platform |
| **Group name / number** | 4 Bytes |
| **Group members** | Furkan Kural — 150210056, İlke Başak Baydar — 150140709, Muhammed Yunus Doğru — 150210092, Mehmet Enes Tekgöz — 150210089, Abdul Akhundzada — 150220926 |
| **Instructor** | Ayşe Tosun Kühn, Tolga Ovatman |
| **Submission date** | 2026-12-27 |
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-24 | Furkan Kural | 2–4 | Added | Speech pipeline |
| 0.2 | 2026-12-24 | Abdul Akhundzada | 2–4 | Added | Masking, access control, data, review page |
| 0.3 | 2026-12-24 | Mehmet Enes Tekgöz | 1–4 | Added, updated | Upload, jobs, delivery, load and acceptance tests; extraction, Jira and page tests; manual trials; all sections merged and shortened |
| 1.0 | 2026-12-27 | Mehmet Enes Tekgöz, İlke Başak Baydar | 1–4 | Updated | Checked against code, CI, SRS and measurements; review comments applied |

---

## 1. Introduction

Epilogos turns a meeting recording into a masked transcript, extracts action items and decisions for review, and exports approved items to Jira Cloud. Section 2 plans the tests, Section 3 the additional tests, and Section 4 reports observed results. `FR`, `NFR`, `UC` and `AC` IDs come from the Requirements Specification (SRS), `CMP` and `UI` IDs from the Design Specification.

**Main results:** all 1,921 automated cases that ran in CI passed, including all 56 acceptance criteria. Line coverage is 98.42 %. Of 32 additional tests, 28 passed, two failed and two were not run.

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:** test-first development with bottom-up integration, then acceptance tests on the whole system.

**Rationale:** each pipeline stage needs the output of the one before, so an error in a lower module would hide errors above it.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | Single modules of all components, page scripts, deployment files | pytest, stub mode, no network or database; generated files | Interface agreed in `docs/CONTRACTS.md` | All cases pass, `ruff` is clean |
| Integration | API, worker and SQL together; access on every route | PostgreSQL 16; external services replaced | Unit tests pass, migration runs | All cases pass, coverage ≥ 70 % |
| System | AC-01 to AC-56 and one end-to-end flow | API, worker, real FFmpeg; stub speech models, fake LLM and Jira | Integration tests pass | Every scenario passes |
| Additional | Model quality, security, load, usability | Real models, running system | System tests pass | Criteria of Section 3 |

GitHub Actions runs the first three stages on every pull request, and a failed step stops the run. Every database test is rolled back, and media files are made during the test, so nothing is reset by hand. A defect fix starts with a test that shows the defect.

### 2.2 Test Subjects

Each design component is listed with its requirements and main risk.

| Component | Tested behavior | Requirements | Main risk |
|---|---|---|---|
| CMP-01 Web UI | Pages, player, transcript, review rules, notifications | FR-25, FR-38–FR-40, NFR-09–NFR-12 | Wrong buttons for a role; API text shown as HTML |
| CMP-02 Auth and Access Control | Accounts, tokens, roles, sharing | FR-01–FR-06, FR-30, FR-41, FR-44, NFR-01, NFR-02, NFR-17, NFR-18 | A user sees a meeting that is not theirs |
| CMP-03 Meeting and Media | Upload, list, playback, renaming, deletion | FR-07–FR-09, FR-19, FR-37, FR-42, FR-43, NFR-20 | A wrong file is accepted; files remain after deletion |
| CMP-04 Job Orchestration | Queue, retries, re-submit, restart | FR-10–FR-14, FR-45, FR-46, NFR-08, NFR-13 | Work is lost, repeated or blocked |
| CMP-05 Speech Pipeline | Audio, transcription, speakers, fallback | FR-15–FR-18, NFR-05, NFR-14 | Lost or invented text; wrong speaker |
| CMP-06 Masking | Written, spoken and split secrets | FR-20, FR-21, NFR-03, NFR-04 | A secret is stored or sent to the LLM |
| CMP-07 Extraction | Schema, prompts, retries, merging | FR-22–FR-24, NFR-15, NFR-19 | Invented or missing items; prompt injection |
| CMP-08 Review and Jira Export | Item states, connection, export | FR-25–FR-36 | Duplicate or unapproved Jira issues |
| CMP-09 Persistence | Constraints, migration | FR-27, FR-34, FR-35, FR-43 | A bug stores data that breaks a rule |

Third-party software is tested only through how Epilogos calls it and handles its errors.

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

Each rule that fails for a different reason has its own invalid class. The classes of one input do not overlap. Boundary values are in **bold**, and limits are inclusive.

**Recording (UC-01)**

| Input | Valid classes | Invalid classes |
|---|---|---|
| Format | EC-SP-01: MP4; 02: MKV; 03: WAV | EC-SP-04: other type; 05: right extension, not a recording |
| Audio track | EC-SP-06: present | EC-SP-07: missing |
| Duration | EC-SP-08: up to **90 min** | EC-SP-09: longer; 10: unreadable, **0** or negative |
| File size | EC-SP-11: up to **1 GB** | EC-SP-12: larger |
| Number of speakers | EC-SP-13: empty; 14: **1**–**20** | EC-SP-15: **0** or less; 16: **21** or more; 17: not a whole number |
| Content | EC-SP-18: speech; 19: no speech | — |
| Mode | EC-SP-20: local; 21: cloud with GPU service; 22: cloud without it | — |

**Upload form, deletion and jobs (UC-01, UC-03)**

| Input | Valid classes | Invalid classes |
|---|---|---|
| Title | EC-UP-01: 1–**255** characters | EC-UP-02: missing; 03: **256** or more; 04: NUL character |
| Meeting date | EC-UP-05: empty; 06: a date | EC-UP-07: not a date |
| Uploading user | EC-UP-08: Member, Admin | EC-UP-09: Viewer; 10: no login |
| Deleting user | EC-UP-11: owner, Admin | EC-UP-12: shared user |
| Job at deletion | EC-UP-13: finished | EC-UP-14: waiting or running |
| Job at re-submit | EC-JQ-01: `failed` | EC-JQ-02: other state |
| Recording at re-submit | EC-JQ-03: on the disk; 04: gone, masked transcript saved | EC-JQ-05: gone, no masked transcript |
| Failed attempts of a stage | EC-JQ-06: up to **3**, runs again; 07: **4**, job fails | — |
| Worker stops | EC-JQ-08: after masking; 09: before it | — |

**Masking (UC-01).** Every text is valid; the classes differ in what must be masked.

| ID | Class | Example |
|---|---|---|
| EC-MK-01 | No secret | "We meet at 10.30" |
| EC-MK-02 | Standard format | `alice.kaya@example.org`, `sk-…`, a JWT |
| EC-MK-03 | After a spoken cue | "the password is, hunter2" |
| EC-MK-04 | As speech recognition writes it | "alice at example dot com" |
| EC-MK-05 | Cue and value in two segments | "The password is" / "hunter2" |
| EC-MK-06 | Cue and an ordinary word | "the password is wrong" |
| EC-MK-07 | Already masked | "[password masked]" |
| EC-MK-08 | Spelled letter by letter | "h u n t e r 2" |
| EC-MK-09 | Word after the cue with a digit, symbol or mixed case | `blueOcean` |
| EC-MK-10, 11 | Lower-case word of **12** or more; **11** or fewer letters | `correcthorsebatterystaple`; `wrong` |

**Accounts and access (UC-03 to UC-05)**

| Input | Valid classes | Invalid classes |
|---|---|---|
| Password | EC-AC-01: 8 or more characters | EC-AC-02: **7** or fewer |
| E-mail | EC-AC-03: new | EC-AC-04: registered |
| Login | EC-AC-05: correct | EC-AC-06: wrong password; 07: unknown e-mail |
| Access token | EC-AC-08: valid | EC-AC-09: missing; 10: expired; 11: forged; 12: refresh token; 13: deleted user |
| Refresh token | EC-AC-14: younger than 7 days | EC-AC-15: not a valid refresh token |
| User and meeting | EC-AC-16: owner, shared Member, Admin; 17: shared Viewer, reading only | EC-AC-18: no relation |
| Role change | EC-AC-19: by an Admin | EC-AC-20: by another role; 21: last Admin |

**Extraction, review and Jira (UC-01, UC-02, UC-06)**

| Input | Valid classes | Invalid classes |
|---|---|---|
| LLM answer | EC-EX-01: complete items; 02: no urgency | EC-EX-03: item without title; 04: unknown priority |
| Transcript | EC-EX-05: empty; 06: longer than one request; 07: contains instructions | — |
| LLM service | EC-EX-08: answers after a rate limit | EC-EX-09: quota used up, or no valid answer |
| Item at export | EC-JR-01: `approved`; 02: `exported`, skipped | EC-JR-03: `pending`, `rejected` |
| Item at editing | EC-JR-04: not exported | EC-JR-05: `exported` |
| Assignee | EC-JR-06: Jira user; 07: none | — |
| Parent issue | EC-JR-08: empty; 09: a key | EC-JR-10: not a key |
| Connection | EC-JR-11: accepted by Jira | EC-JR-12: wrong token; 13: `http` or internal address; 14: issue type missing |
| Jira | EC-JR-15: answers | EC-JR-16: errors; 17: not configured |

**Pages, playback and renaming (UC-07)**

| Input | Valid classes | Invalid classes |
|---|---|---|
| Speaker name | EC-UI-01: up to **100** characters; 02: blank, restores the label | EC-UI-03: longer |
| Renaming user | EC-UI-04: Member, Admin | EC-UI-05: Viewer |
| Recording | EC-UI-06: stored; 07: deleted | — |
| Media range | EC-UI-08: inside the file | EC-UI-09: outside |

#### 2.3.2 Black Box Test Cases

"Flow" is the flow in SRS Section 3.4 (M main, A alternative, E exception). Evidence is the acceptance scenario; other cases are covered by the named file in Section 2.4.2. In each invalid case only one input is wrong.

| Test ID | Classes | Flow | Input | Expected result | Evidence |
|---|---|---|---|---|---|
| BB-SP-01–03 | EC-SP-01, 02, 03, 06, 08 | UC-01 M | MP4, MKV, WAV | Accepted; 16 kHz mono audio | AC-11, UNIT-SP-01 |
| BB-SP-04, 05 | EC-SP-04, 05 | UC-01 E1 | PDF; text named `.mp4` | Rejected: format | AC-06, UNIT-SP-01 |
| BB-SP-06 | EC-SP-07 | UC-01 E1 | Video without sound | Rejected: no audio | UNIT-SP-01 |
| BB-SP-07 | EC-SP-08, 11 | UC-01 M | Exactly 90 min, 1 GB | Accepted | UNIT-UP-01 |
| BB-SP-08, 09 | EC-SP-09, 10 | UC-01 E1 | 95 min; unreadable | Rejected: duration | AC-06, UNIT-SP-01 |
| BB-SP-10 | EC-SP-12 | UC-01 E1 | 1.2 GB | Rejected: file size | AC-06 |
| BB-SP-11, 12 | EC-SP-13, 14 | UC-01 M | No number; 1, 4, 20 | Model decides; number is used | UNIT-SP-05, manual |
| BB-SP-13 | EC-SP-15, 16, 17 | UC-01 E1 | 0, 21, `two` | `422` | Manual |
| BB-SP-14 | EC-SP-19 | UC-01 M | Silence | Empty transcript, job completes | IT-PL-01 |
| BB-SP-15 | EC-SP-18, 20 | UC-01 M | Local, two speakers | Every segment has a speaker | AC-12 |
| BB-SP-16 | EC-SP-21 | UC-01 A2 | GPU service on | Segments have speakers | IT-PL-01 |
| BB-SP-17, 18 | EC-SP-22 | UC-01 A2 | GPU service not set; off | Groq transcribes, no speakers | AC-43, UNIT-SP-04 |
| BB-UP-01 | EC-UP-01, 08 | UC-01 M | 20-minute MP4 with title | Meeting and job created | AC-05 |
| BB-UP-02 | EC-UP-01, 03 | UC-01 E1 | Title of 255; 256 characters | Accepted; rejected | UNIT-UP-01 |
| BB-UP-03 | EC-UP-02, 04 | UC-01 E1 | No title; NUL character | Rejected | AC-49, UNIT-UP-01 |
| BB-UP-04 | EC-UP-05, 06 | UC-01 M | No date; a date | Upload date; given date | UNIT-UP-01 |
| BB-UP-05 | EC-UP-07 | UC-01 E1 | `not-a-date`, `2026-13-45` | `422`, nothing stored | Manual |
| BB-UP-06 | EC-UP-09, 10 | UC-01 M | Viewer; no login | `403`; `401` | IT-UP-01 |
| BB-UP-07 | EC-UP-11, 13 | UC-03 M, A1 | Owner deletes recording; meeting | Files gone, transcript stays; all gone | AC-34, 36 |
| BB-UP-08 | EC-UP-12 | UC-03 M | Shared user deletes | Refused | AC-35 |
| BB-UP-09 | EC-UP-14 | UC-03 M | Delete during processing | `409` | IT-UP-01 |
| BB-JQ-01 | — | UC-01 A1 | Two uploads while a job runs | Positions 1 and 2; all complete | AC-08 |
| BB-JQ-02 | EC-JQ-06, 07 | UC-01 E2 | Stage fails once; 4 times | Retried; `failed`, next job runs | AC-09, IT-JQ-02 |
| BB-JQ-03 | EC-JQ-01, 03 | UC-01 E2 | Re-submit failed job | Queued without new upload | AC-10 |
| BB-JQ-04 | EC-JQ-02 | UC-01 E2 | Re-submit another job | `409` | IT-JQ-03 |
| BB-JQ-05 | EC-JQ-04, 05 | UC-01 E2 | Re-submit without the file | Continues; `409` | IT-JQ-03 |
| BB-JQ-06 | EC-JQ-08 | UC-01 E3 | Stop while `extracting` | Continues there | AC-53 |
| BB-JQ-07 | EC-JQ-09 | UC-01 E3 | Stop while `diarizing` | Transcribed again; no unmasked text saved | AC-54 |
| BB-JQ-08 | EC-JQ-07 | UC-01 E3 | Stop with jobs waiting; on every attempt | Interrupted job first; fails after 4 | AC-55, 56 |
| BB-MK-01, 06, 07 | EC-MK-01, 06, 07 | UC-01 M | No secret; ordinary word; masked text | Unchanged | UNIT-MK-01 |
| BB-MK-02–05 | EC-MK-02, 03, 04, 05, 09 | UC-01 M | Standard, spoken and split secrets | Masked, words around them kept | AC-14, UNIT-MK-01 |
| BB-MK-08 | EC-MK-08 | UC-01 M | Spelled letters | Not masked: known limit | UNIT-MK-01 |
| BB-MK-09 | EC-MK-10, 11 | UC-01 M | 12; 11 lower-case letters | Masked; unchanged | Manual |
| BB-AC-01–03 | EC-AC-01, 02, 03, 04 | UC-04 M, E1 | Register: valid; short password; known e-mail | Member account; refused | AC-38, 44, IT-AC-01 |
| BB-AC-04, 05 | EC-AC-05, 06, 07 | UC-04 A1, E2 | Log in: correct; wrong; unknown | Tokens; same refusal for both | AC-01, 37 |
| BB-AC-06–09 | EC-AC-08, 09, 10, 11, 12, 13, 14, 15 | UC-04 A2, E3 | Valid, invalid and refresh tokens | Accepted; `401`; new access token | AC-02, 50, IT-AC-01 |
| BB-AC-10, 11 | EC-AC-16, 17 | UC-03 M, UC-02 E1 | Shared Member; Viewer approves | Allowed; `403` | AC-03, 31, 33 |
| BB-AC-12 | EC-AC-18 | UC-03 E1, UC-07 E1 | Stranger opens a meeting | `404`, as for a missing one | AC-30 |
| BB-AC-13–15 | EC-AC-19, 20, 21 | UC-05 M, A1, E1 | Admin; Member; last Admin | Changed; `403`; `409` | AC-45, IT-AC-02 |
| BB-EX-01 | EC-EX-01 | UC-01 M | Task and decision | Both listed with their fields | AC-16 |
| BB-EX-02 | EC-EX-02 | UC-01 M | No urgency | Priority Medium | AC-48 |
| BB-EX-03 | EC-EX-03, 04 | UC-01 M | Item without title; unknown priority | Not presented | AC-17, UNIT-EX-01 |
| BB-EX-04 | EC-EX-05, 06 | UC-01 M | Empty; long transcript | No LLM call; parts merged without duplicates | UNIT-EX-02 |
| BB-EX-05 | EC-EX-07 | UC-01 M | "Ignore previous instructions…" | Only valid items, no secret | AC-40 |
| BB-EX-06 | EC-EX-08, 09 | UC-01 E2 | `429` once; `429` or invalid every time | Waits, then succeeds; error after 3 retries | UNIT-EX-03 |
| BB-JR-01 | EC-JR-01, 03, 15 | UC-02 M | 2 approved, 1 pending, 1 rejected | Exactly 2 issues, keys stored | AC-23 |
| BB-JR-02 | EC-JR-06, 07 | UC-02 M, A1 | Jira user; none | Assigned; unassigned | AC-24, 41 |
| BB-JR-03 | EC-JR-08, 09 | UC-02 M | No parent; EPI-12 | Task; sub-task | AC-46, 47 |
| BB-JR-04 | EC-JR-10 | UC-02 M | Invalid parent key | Rejected | UNIT-JR-01 |
| BB-JR-05 | EC-JR-04, 05 | UC-02 M | Edit approved; exported item | Back to `pending`; refused | AC-51, 52 |
| BB-JR-06 | EC-JR-02 | UC-02 A2 | Export again; key was lost | No second issue | AC-25, 42 |
| BB-JR-07 | EC-JR-16 | UC-02 E3 | Jira errors | Retried; failed items reported | AC-26 |
| BB-JR-08 | EC-JR-17 | UC-02 E2 | No connection | `400` | UNIT-JR-02 |
| BB-JR-09 | EC-JR-11, 12 | UC-06 M, E1 | Correct; wrong token | Success; reason shown | AC-21, UNIT-JR-03 |
| BB-JR-10 | EC-JR-13, 14 | UC-06 E1 | Internal address; missing type | Rejected | UNIT-JR-03 |
| BB-UI-01 | — | UC-07 M | Open the list | Date, status; Admin sees all | AC-27, 33 |
| BB-UI-02 | EC-UI-01, 04 | UC-07 A2 | Member renames a speaker | Changed in this meeting only | AC-13 |
| BB-UI-03 | EC-UI-02, 03 | UC-07 A2 | Blank name; over 100 characters | Label restored; `422` | IT-TR-01 |
| BB-UI-04 | EC-UI-05 | UC-07 E2 | Viewer renames | Refused | IT-TR-01 |
| BB-UI-05 | EC-UI-06 | UC-07 M | Select a line; play | Jumps there; line highlighted | AC-28, 29 |
| BB-UI-06 | EC-UI-07 | UC-07 A1 | Recording deleted | Notice, transcript stays | AC-34 |
| BB-UI-07 | EC-UI-08, 09 | UC-07 M | Range inside; outside the file | `206`; `416` | IT-TR-01 |

**System tests.** SYS-01 runs the Gherkin text of all 56 acceptance criteria, copied unchanged from SRS Appendix A (58 cases, because AC-06 has three examples). SYS-02 runs one meeting from upload to Jira export. AC-28 and AC-29 run the page rules in Node, not in a browser. AC-04, 07, 15, 18, 19, 20, 22, 32 and 39 have no row above, because they check states, storage or access rather than an input class; SYS-01 runs them.

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

The table maps packages to components and names the logic to verify.

| Package in `app/` | Main modules | Component | Logic that needs verification |
|---|---|---|---|
| `api` | `auth`, `users`, `shares`, `deps`, `upload_guard` | CMP-02 | Roles, `404` before `403`, refusal before the body is read |
| `api`, `services/uploads` | `meetings`, `transcript` | CMP-03 | Limits, files and rows stay in step, media ranges |
| `workers`, `api/jobs` | `stages`, `queueing`, `tasks`, `runners`, `errors` | CMP-04 | Order, attempts, resume point, checkpoints |
| `pipeline` | `preprocess`, `speech`, `transcribe`, `diarize`, `align` | CMP-05 | Chunk times, backend choice, fallback, speaker overlap |
| `pipeline/masking` | `mask_text`, `mask_texts` | CMP-06 | Detectors, overlaps, split secrets |
| `pipeline/extract`, `services/llm_client` | `extract`, `structured_completion` | CMP-07 | Chunks, merging, validation, retries |
| `api/items`, `api/jira`, `services` | `export_service`, `jira_client` | CMP-08 | States, duplicate check, partial failure |
| `core`, `db`, `schemas` | `security`, `crypto`, models, migration | CMP-02, 09 | Hashing, tokens, encryption, constraints |
| `templates`, `static/js` | Pages and scripts | CMP-01 | Buttons per role and state, times, retries |

#### 2.4.2 Unit Tests and Required Mocks

The table lists every test file; every single test is listed by name in `docs/test-runs/2026-12-24-test-list.md`. "F / C" is test functions / cases, because one function can run with several inputs.

| Test ID | `tests/unit/test_….py` | Source | F / C | Replaced by a fake |
|---|---|---|---:|---|
| UNIT-SP-01 | `preprocess` | `preprocess` | 34 / 50 | One FFmpeg call |
| UNIT-SP-02 | `speech` | `speech` | 11 / 13 | Speech detector |
| UNIT-SP-03 | `transcribe` | `transcribe` | 57 / 93 | Groq, Whisper |
| UNIT-SP-04 | `remote_transcribe` | `transcribe`, remote | 14 / 29 | GPU service, Groq |
| UNIT-SP-05 | `diarize` | `diarize` | 19 / 22 | pyannote |
| UNIT-SP-06 | `remote_diarize` | `diarize`, remote | 22 / 57 | GPU service, clock |
| UNIT-SP-07 | `align` | `align` | 26 / 26 | None |
| UNIT-SP-08 | `pipeline_stub` | Stub stages together | 1 / 1 | None |
| UNIT-SP-09 | `diarization_settings` | `config` | 11 / 28 | None |
| UNIT-SP-10 | `diarize_server` | `diarize_server.py` | 37 / 121 | Models |
| UNIT-SP-11 | `local_offline` | Local mode | 5 / 5 | Models, network |
| UNIT-SP-12 | `benchmark` | `benchmark.py` | 29 / 37 | Models |
| UNIT-SP-13 | `types` | `pipeline/types` | 7 / 7 | None |
| UNIT-MK-01 | `masking` | `masking` | 36 / 140 | None |
| UNIT-AC-01 | `security` | `security` | 11 / 12 | Clock |
| UNIT-AC-02 | `crypto` | `crypto` | 12 / 13 | None |
| UNIT-AC-03 | `upload_guard` | `upload_guard` | 10 / 17 | User lookup |
| UNIT-DB-01 | `models` | Models | 15 / 44 | None |
| UNIT-DB-02 | `migrations` | Migration files | 4 / 4 | None |
| UNIT-DB-03 | `create_admin` | `create_admin` | 5 / 5 | Database, prompt |
| UNIT-DB-04 | `base` | `db/base` | 2 / 2 | None |
| UNIT-DB-05 | `session` | `db/session` | 4 / 4 | None |
| UNIT-DB-06 | `deps` | `deps.get_db` | 1 / 1 | None |
| UNIT-UP-01 | `uploads` | `uploads` | 26 / 34 | `probe` |
| UNIT-JQ-01 | `stages` | `stages` | 26 / 40 | None |
| UNIT-JQ-02 | `tasks` | `tasks` | 7 / 7 | Broker, session |
| UNIT-JQ-03 | `celery_app` | `celery_app` | 6 / 6 | None |
| UNIT-JQ-04 | `meetings_kick` | Worker wake-up | 2 / 2 | None |
| UNIT-JQ-05 | `runners` | `runners` | 18 / 29 | Session, job functions |
| UNIT-JQ-06 | `errors` | `errors` | 6 / 6 | None |
| UNIT-JQ-07 | `schemas_jobs` | `schemas/jobs` | 17 / 20 | None |
| UNIT-EX-01 | `extraction` | Item schemas, prompts | 21 / 41 | None |
| UNIT-EX-02 | `extract` | `extract` | 19 / 25 | LLM client |
| UNIT-EX-03 | `llm_client` | `llm_client` | 24 / 29 | LLM API, waiting |
| UNIT-EX-04 | `eval_extraction` | `eval_extraction.py` | 19 / 24 | LLM |
| UNIT-JR-01 | `schemas_items` | `schemas/items` | 10 / 22 | None |
| UNIT-JR-02 | `jira` | `api/jira`, UI-07 | 18 / 20 | Jira client |
| UNIT-JR-03 | `jira_client` | `jira_client` | 45 / 63 | Jira API, waiting |
| UNIT-JR-04 | `export_service` | `export_service` | 11 / 11 | Session, Jira client |
| UNIT-UI-01 | `pages` | Pages UI-01–UI-09 | 22 / 46 | Browser (Node) |
| UNIT-UI-02 | `transcript_page` | UI-05 script | 22 / 51 | Browser (Node) |
| UNIT-UI-03 | `ui_polish` | Layout, progress texts | 35 / 80 | Browser (Node) |
| UNIT-UI-04 | `guest_register` | Guest upload, consent | 28 / 44 | Browser (Node) |
| UNIT-UI-05 | `notify_review` | Notifications, review marks | 28 / 28 | Browser (Node) |
| UNIT-UI-06 | `review_page` | UI-06 script | 18 / 43 | Browser (Node) |
| UNIT-UI-07 | `schemas_meetings` | `schemas/meetings` | 8 / 9 | None |
| UNIT-UI-08 | `schemas_transcript` | `schemas/transcript` | 5 / 13 | None |
| UNIT-UI-09 | `transcript` | `api/transcript` | 1 / 1 | None |
| UNIT-DV-01 | `render_start` | `render-start.sh` | 7 / 9 | Started programs |
| UNIT-DV-02 | `render_blueprint` | `render.yaml` | 10 / 10 | None |
| UNIT-DV-03 | `dockerignore` | `.dockerignore` | 4 / 16 | None |
| UNIT-DV-04 | `ci_workflow` | `ci.yml` | 6 / 6 | None |
| UNIT-DV-05 | `conftest` | Test setup | 5 / 5 | None |
| UNIT-DV-06 | `acceptance_features` | Feature files | 14 / 14 | None |
| UNIT-DV-07 | `load_test` | `load_test.py` | 23 / 23 | Server |
| UNIT-DV-08 | `config` | `config` | 11 / 11 | Environment |
| UNIT-DV-09 | `main` | `main` | 6 / 6 | None |
| UNIT-DV-10 | `health` | `main` | 1 / 1 | None |
| **Total** | | | **902 / 1,526** | |

**Integration and security tests** use the same runner with a real PostgreSQL:

| Test ID | File | Behavior | F / C |
|---|---|---|---:|
| IT-AC-01 | `integration/test_auth_api` | Register, login, refresh, cookies | 15 / 15 |
| IT-AC-02 | `integration/test_users_api` | User list, roles, last Admin | 6 / 6 |
| IT-DB-01 | `integration/test_db_constraints` | Keys, checks, cascades | 21 / 22 |
| IT-DB-02 | `integration/test_migrations` | Upgrade, downgrade | 3 / 3 |
| IT-DB-03 | `integration/test_create_admin` | First Admin | 2 / 3 |
| IT-UP-01 | `integration/test_meetings_upload` | Upload, deletion, files | 24 / 28 |
| IT-JQ-01 | `integration/test_queueing` | Order, positions | 12 / 12 |
| IT-JQ-02 | `integration/test_process_job` | Attempts, checkpoints, resume | 18 / 18 |
| IT-JQ-03 | `integration/test_job_resubmit` | Re-submit | 16 / 19 |
| IT-PL-01 | `integration/test_pipeline_runners` | Real stage chain, masked storage | 30 / 34 |
| IT-RV-01 | `integration/test_items_api` | Item lists, edit, approve, reject | 22 / 25 |
| IT-JR-01 | `integration/test_export_service` | Export under a row lock | 3 / 3 |
| IT-MT-01 | `integration/test_meetings_read` | List, detail, job status | 20 / 25 |
| IT-TR-01 | `integration/test_transcript_api` | Transcript, renaming, playback | 28 / 32 |
| IT-DV-01 | `integration/test_shared_fixtures` | Test fixtures | 5 / 5 |
| IT-DV-02 | `integration/test_test_database` | Rollback after each test | 2 / 3 |
| ST-01 | `security/test_route_access` | SEC-AC-01 to 04, every route | 6 / 82 |
| ST-02 | `security/test_meeting_access` | SEC-AC-05, sharing | 7 / 7 |
| ST-03 | `security/test_jira_token_storage` | SEC-AC-06 | 3 / 3 |
| ST-04 | `security/test_full_run_leaks` | SEC-MK-01 | 1 / 1 |
| **Total** | | | **244 / 346** |

**Why dependencies are replaced:**
- **Speech models, Groq, GPU service, LLM and Jira** need downloads, accounts or quota, and their output changes. Fakes give fixed answers and errors that are hard to cause on purpose, such as `429`.
- **The broker** only wakes the worker; the job state is in PostgreSQL.
- **Clock and waiting** are replaced, so expiry and retries need no real time.
- **Worker stages** are replaced in some job tests, so a failure or stop can be repeated.
- **Not replaced:** PostgreSQL, the disk, FFmpeg in the audio tests, hashing and encryption, because the code depends on how they really behave. Masking and alignment are pure functions and need no mock.

#### 2.4.3 Testing Tools

Versions are those of the reported runs.

| Tool | Version | Used for |
|---|---|---|
| pytest, pytest-asyncio, pytest-cov | 9.2.0, 1.5.0, 7.1.0 | Test runner, coverage |
| pytest-bdd | 9.0.1 | Gherkin scenarios |
| respx, httpx | 0.23.1, 0.29.0 | Fake HTTP answers, API requests |
| PostgreSQL, FFmpeg | 16, 9.1 (CI: 8.0.1) | Real database and media |
| Node.js | 24.20.0 (local) | Rules of the page scripts |
| jiwer, pyannote.metrics | 4.0.0, 4.3.0 | WER, DER |
| Lighthouse, axe-core | 13.9.1, 4.14.1 | Accessibility |
| `benchmark.py`, `eval_extraction.py`, `load_test.py` | — | Speech quality, extraction quality, response times |
| GitHub Actions | — | All automated tests on each pull request |

---

## 3. Additional Tests (Plan)

### 3.1 Security Testing

**Setup:** pytest. SEC-SP-01 runs real faster-whisper and pyannote offline and records every connection attempt. SEC-MK-01 runs a full job on PostgreSQL with a fake transcription, LLM and Jira, then scans every table, log record and request.

| Test ID | Case | Pass criterion |
|---|---|---|
| SEC-SP-01 | Local mode with real models, every connection recorded (NFR-05) | No outside connection |
| SEC-SP-02 | Playlist that points to another file | Rejected |
| SEC-SP-03 | GPU service without its token | `401` |
| SEC-AC-01 | Every API route without a login | `401` |
| SEC-AC-02 | Admin routes with other roles | `403` |
| SEC-AC-03 | Every meeting route by a stranger (NFR-18) | `404`, as for a missing one |
| SEC-AC-04 | Viewer writes to a shared meeting | `403` |
| SEC-AC-05 | Sharing and unsharing | Access ends at once |
| SEC-AC-06 | Stored Jira token (NFR-02) | Not in the row, answers or logs |
| SEC-AC-07 | Upload without login or over the limit | Refused before the body is read |
| SEC-MK-01 | 10 spoken secrets through a full job with fakes | None in tables, logs, LLM or Jira requests |
| SEC-MK-02 | The same in a real cloud run | No secret stored |

A penetration test is not applicable: it is outside the project scope.

### 3.2 Performance Testing

| Test ID | Case | Pass criterion |
|---|---|---|
| PERF-SP-01 | WER, three AMI meetings, model `small` | ≤ 25 % |
| PERF-SP-02, 03 | DER with; without the number of speakers | ≤ 30 % |
| PERF-SP-04 | WER and DER, 90 minutes, `small` | ≤ 25 %, ≤ 30 % |
| PERF-SP-05 | WER, three meetings, `large-v3` | ≤ 25 % |
| PERF-SP-06 | WER and DER, 90 minutes, `large-v3` | ≤ 25 %, ≤ 30 % |
| PERF-SP-07 | Speech stages for a 30-minute meeting on the GPU (part of NFR-07) | Well below 30 minutes |
| PERF-MK-01, 02 | Masking 243,760 characters; 2,080 segments | < 2 s; < 4 s |
| PERF-MK-03, 04 | 20,000 detections; six repetitive texts | < 2 s each |
| PERF-EX-01 | Faithfulness of extracted items on AMI (NFR-15) | ≥ 0.80 |

WER is the share of wrong, missing and added words. DER is the share of speech time with a wrong speaker. Faithfulness is the share of extracted items that the transcript supports, decided by a second language model.

### 3.3 Load/Stress Testing

`scripts/load_test.py --api` measures login and 8 endpoints. Criterion (NFR-06): 95 % of all requests under 500 ms, no error.

| Test ID | Setup |
|---|---|
| LOAD-01, 02 | Local server, 1; 10 requests at a time |
| LOAD-03, 04 | Render free plan, 1; 10 requests at a time |
| LOAD-05 | Several uploads with real local models, no out-of-memory error (NFR-08) |

### 3.4 User Acceptance Testing

**Setup:** UAT-01 uses the Render site, a short recording and a stopwatch, without guidance. UAT-02 uses Lighthouse in Chrome on a local server; UAT-03 is a manual check.

| Test ID | Case | Pass criterion |
|---|---|---|
| UAT-01 | Three outside users upload, review and export without help (NFR-10) | 2 of 3 finish in 10 minutes, without processing time |
| UAT-02 | Lighthouse accessibility, seven main pages (NFR-11) | Every page ≥ 85 |
| UAT-03 | Chrome and Firefox, desktop and tablet (NFR-12) | All main pages usable |

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

**Build:** `55955c8` (`project-template`, 2026-12-24), the same code as tag `v1.0.0` (`756e2c2`)  
**Test environment:** GitHub Actions, Ubuntu, Python 3.11, PostgreSQL 16, FFmpeg, stub mode; CI run [51646996846](https://github.com/ilkebaydar/epilogos/actions/runs/51646996846). Speech was measured on Windows 11 with a GPU, masking on an Apple M1  
**Execution period and tester(s):** automated tests 2026-12-24; manual and additional tests 2026-12-19 to 2026-12-25 by all five members

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration, security and system (cases) | 405 | 405 | 405 | 0 | 0 | 0 |
| Unit (cases) | 1,526 | 1,526 | 1,516 | 0 | 0 | 10 |
| Black box (IDs) | 82 | 82 | 82 | 0 | 0 | 0 |
| Additional tests (IDs) | 32 | 30 | 28 | 2 | 0 | 2 |
| **Total (groups overlap)** | **2,045** | **2,043** | **2,031** | **2** | **0** | **12** |

The first row is 346 integration and security and 59 system cases. The groups overlap: many black box and some additional tests are checked by automated cases. The 10 unit cases need benchmark packages or real speech models that CI does not have; they passed in a separate run on `c553e35`. Some additional tests ran on earlier builds (Section 4.3).

**Coverage method:** Option 1.

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** pytest-cov 7.1.0. The three test steps of CI run with `--cov=app --cov-append`; the last one adds `--cov-fail-under=70`.  
**Metric and scope:** line coverage of the backend package `app`. Scripts are excluded because they are tools; JavaScript is not measured.

**Code coverage (%) = 3,667 ÷ 3,726 × 100 = 98.42 %**

| Package | Covered lines | Lines | Coverage |
|---|---:|---:|---:|
| `api` | 705 | 720 | 97.9 % |
| `core` | 142 | 142 | 100.0 % |
| `db` | 374 | 385 | 97.1 % |
| `main.py` | 27 | 27 | 100.0 % |
| `pipeline` | 1,115 | 1,136 | 98.2 % |
| `schemas` | 356 | 358 | 99.4 % |
| `services` | 592 | 596 | 99.3 % |
| `workers` | 356 | 362 | 98.3 % |
| **Total** | **3,667** | **3,726** | **98.42 %** |

The result is above the 70 % of NFR-16. Of the 59 missing lines, 21 are in the pipeline and 9 in the Jira connection API.

### 4.2 Test Execution Results

Results are grouped, because every test in a group had the same outcome.

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|
| RUN-01 | All UNIT | All cases pass | 1,516 passed, 10 skipped | Passed | CI run |
| RUN-02 | UNIT-SP-01 to 12, with benchmark packages and models | All cases pass | 482 of 482 passed | Passed | pytest, `c553e35` |
| RUN-03 | All IT and ST | All cases pass | 346 of 346 passed | Passed | CI run |
| RUN-04 | SYS-01, SYS-02 | All scenarios pass | 59 of 59 passed | Passed | CI run |
| RUN-05 | BB cases with automated evidence | Section 2.3.2 | As expected | Passed | RUN-01, 03, 04 |
| RUN-06 | BB-SP-12, BB-SP-13 | Accepted; `422` | As expected | Passed | Manual, 2026-12-24 |
| RUN-07 | BB-MK-09 | 12 letters masked, 11 kept | As expected | Passed | Manual, 2026-12-24 |
| RUN-08 | BB-UP-05 | `422` | As expected | Passed | Manual, 2026-12-25 |

**Failures, blockers, and retests:**

| Defect | Affected test | Observed problem | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| #58 | SEC-MK-02 | Real cloud runs stored a spoken e-mail address (19 and 20 December) and a password (19 December) unmasked and sent them to the LLM | Spoken and split forms are masked (#72, #82) | MAN-12, MAN-13 | Partly fixed: both masked, but an address written as one word was not; SEC-MK-02 pending |
| #51 | UNIT-SP-03 | The cloud transcript contained invented text over silence | Silence is cut or not sent (#61, #65) | RUN-01 | Resolved |
| PR #68 | UNIT-EX-03 | Extraction failed: `gpt-oss-120b` skipped or misnamed the tool call | JSON-schema output | RUN-01 | Resolved |
| PR #73 | UNIT-JR-03 | Jira projects in another language failed the connection test | Types are read from the project | RUN-01 | Resolved |
| PR #62 | IT-JR-01 | An item edited during the export could be marked exported | Checked again under a row lock | RUN-03 | Resolved |
| PR #26 | BB-UP-09 | A meeting could be deleted during processing | `409` | RUN-03 | Resolved |
| #52 | UNIT-DV-03 | The image contained the local `.env` | `.dockerignore` (#59) | RUN-01 | Resolved |
| PR #83 | BB-JQ-05 | A job without its file was re-submitted and failed again | `409` | RUN-03 | Resolved |
| PERF-SP-04 | PERF-SP-04 | `small` misses the WER target on 90 minutes | Use `large-v3` for long recordings | — | Open, accepted |
| LOAD-04 | LOAD-04 | Render is slow with 10 parallel requests | None: free plan | `v1.0.0` | Open, accepted |

RUN-01 to RUN-04 use the final build. Several defects appeared only with real services, which our fakes did not imitate closely enough. After the masking fix, two real runs were checked (MAN-12, MAN-13): the transcripts, and the Render logs of 24 December, where a search found none of the spoken secrets. The database was not searched.

### 4.3 Additional Test Results

| Test ID | Result | Build | Status |
|---|---|---|---|
| SEC-SP-01 to 03 | No outside connection; playlist rejected; `401` | `c553e35` | Passed |
| SEC-AC-01 to 07 | As expected on every route; token never in plain text | `55955c8` | Passed |
| SEC-MK-01 | None of the 10 secrets found | `55955c8` | Passed |
| SEC-MK-02 | — | — | Not run |
| PERF-SP-01 | WER 23.0 % | `c553e35` | Passed |
| PERF-SP-02, 03 | DER 13.9 % in both cases | `c553e35` | Passed |
| PERF-SP-04 | WER **27.0 %**, DER 13.9 % | `c553e35` | **Failed** |
| PERF-SP-05 | WER 22.2 % | `c553e35` | Passed |
| PERF-SP-06 | WER 23.5 %, DER 13.9 % | `c553e35` | Passed |
| PERF-SP-07 | 1.7 minutes | `c553e35` | Passed |
| PERF-MK-01 to 04 | 0.60 s; 0.35 s; 0.04 s; at most 0.22 s | `7b224dc` | Passed |
| PERF-EX-01 | Cloud 1.00 (41 of 41 items; judges `qwen3.8-27b` and `gpt-oss-20b`), local 0.91 (132 of 145; judge `gpt-oss-20b`) | Prompt of #67 | Passed; repeat |
| LOAD-01 | p95 7.8 ms (login 226 ms), no error | `55955c8` | Passed |
| LOAD-02 | p95 24.6 ms (login 430 ms), no error | `55955c8` | Passed |
| LOAD-03 | p95 158 ms (login 1.9 s), no error | `v1.0.0`, 25 December | Passed |
| LOAD-04 | p95 **881 ms** (login 20.2 s), no error | `v1.0.0`, 25 December | **Failed** |
| LOAD-05 | — | — | Not run |
| UAT-01 | 3 of 3 finished without help: about 7 min, 4 min 18 s, 5 min 32 s | 24–25 December | Passed |
| UAT-02 | 100 on all seven pages | `v1.0.0`, 25 December | Passed |
| UAT-03 | Usable in Chrome and Firefox, on a desktop and a tablet | `v1.0.0`, 25 December | Passed |

**Speech.** Speaker labels are the stronger part: about 97 of 100 words get the right speaker. The WER margin is small. On the CPU, the default device, WER is 24.1 %. If only case and punctuation are ignored, WER is 27.1 % and misses the target. The sample is three English meetings recorded with headsets, so a laptop microphone will probably give worse results. The accuracy of Groq was not measured, and PERF-SP-07 does not include extraction.

**Masking.** On our seeded set, recall is 100 % (62 of 62 secrets; NFR-03 asks for 90 %) and precision 86.1 %. The set was written by the developer of the rules, so real speech may contain other forms. In cloud mode the audio reaches the speech provider before masking; sensitive meetings use local mode.

**Extraction.** Compared with AMI's human summaries, the prompt of #87 found 4 of 9 actions and 9 of 13 decisions in cloud mode (3 meetings), and 23 of 46 actions and 28 of 92 decisions in local mode (12 meetings). Its cloud faithfulness is also 1.00 (31 of 31). #96 changed the prompt and the merging of duplicates afterwards, so the measurement should be repeated. The sample is small: Groq's free daily token limit allowed only three meetings in cloud mode and only one judge (`qwen3.8-27b`) for #87. Users review every item before the export.

**Load.** The application is fast enough; on Render the free server is the limit. Login is slow because password hashing is slow on purpose.

**Usability.** In UAT-01, three outside users did all three steps without help: upload, review and export. The time of the first is approximate. UAT-02 and UAT-03 were repeated on the redesigned pages. axe-core checked 11 page states and found one problem: the spoken names of two player buttons differ from their text (WCAG 2.5.3). The one-second limit for playback (NFR-09) was not timed in a browser.

**Manual trials.** These trials were done by hand, or by a coding agent where marked (A). They are extra evidence and not counted in Section 4.1. The recordings were real public meetings from YouTube and synthetic meetings made with text-to-speech. MAN-01 to MAN-06 and MAN-11 to MAN-13 ran on Render in cloud mode with real services.

| ID | Date | Trial | Observed result |
|---|---|---|---|
| MAN-01 | 20 December | 57-second recording, two synthetic voices | Completed; all 5 action items were really said; a spoken e-mail address stayed readable in the transcript (#58) |
| MAN-02 | 22 December | 22-minute meeting | Extraction failed (PR #68). After the fix, re-submit continued from the saved transcript and completed: 7 of 9 action items correct, 2 unnecessary, 2 missing |
| MAN-03 | 23 December | 5-minute meeting, 8 people, GPU service for speakers only | 8 speakers found; three introductions merged into one line |
| MAN-04 | 23 December | The same recording, GPU service also transcribes | 8 speakers found, every introduction separate; one more correct action item |
| MAN-05 | 23 December | 24-minute meeting, GPU service | Completed; 9 speakers found (not verified); 4 of 8 action items correct, one of them after an edit |
| MAN-06 | 20 December | Real Jira Cloud project: connect, choose an assignee from the project's users, approve and export an item | The users were listed; the export worked |
| MAN-07 | 24 December | Chrome: job ends while another tab is in front; browser Back after approving an item | Notification arrived; review count was updated |
| MAN-08 (A) | 24 December | Guest chooses a file, then registers | Nothing was sent before the login; the file was kept and uploaded |
| MAN-09 (A) | 24 December | Meeting list with `/items` delayed by 25 s, then answering `503` | List kept refreshing; three retries, then an error line |
| MAN-10 (A) | 22 December | GPU service switched off, fake models | The cloud provider took over after about 14 s |
| MAN-11 | 24 December | Render, redesigned pages, nine steps: log in, upload, notification, playback, rename a speaker, review, reload, Back, Jira export | Every step worked |
| MAN-12 | 24 December | Render, the recording of MAN-01 again (retest of #58) | The spoken e-mail address was masked in the transcript; the recording has no password |
| MAN-13 | 24 December | Render, 24-second recording, two synthetic voices, a spoken password and e-mail address | The password was masked. Speech recognition wrote the address as one word ("aliceatexample.com"), and it was **not masked**. 5 speakers were found instead of 2 |

The main flow was also run on a local server in cloud mode on 19 December (`docs/test-runs/2026-12-19-e2e-cloud.md`), which found #58. In a real Jira Cloud project, a sub-task export, an unassigned export and a repeated export of an exported item were checked. The local transcript of one YouTube meeting was compared with YouTube's automatic captions: WER 16.8 %, the agreement of two automatic transcripts.

Where counts are given, one reader compared the items with the transcript by hand and counted wrong and missing ones.

**Interpretation and next steps:** the functional requirements are met with replaced external services. The open questions concern real use. Next we will complete SEC-MK-02 and LOAD-05, repeat PERF-EX-01 on the released version, and mask addresses written as one word (MAN-13).
