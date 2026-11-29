# Software Engineering — Requirements Specification

## Cover Page
| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Requirements Specification |
| **Project title** | Epilogos — Intelligent Post-Meeting Workflow Platform |
| **Group name / number** | 4 Bytes |
| **Group members** | Furkan Kural — 150210056, İlke Başak Baydar — 150140709, Muhammed Yunus Doğru — 150210092, Mehmet Enes Tekgöz — 150210089, Abdul Akhundzada — 150220926 |
| **Instructor** | Ayşe Tosun Kühn, Tolga Ovatman |
| **Submission date** | 2026-11-08 |
| **Document version** | 1.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-11-08 | 4 Bytes | All | Added | Initial Requirements Specification baseline. |
| 2.0 | 2026-11-28 | 4 Bytes | Sections 1–3, 4, 5 | Updated / Added | Shortened SRS to meet word count limit; added User Interface Model and Flow Diagrams. |

---

## 1. Introduction

**Purpose & Scope:** Epilogos is a browser-based post-meeting workflow platform for agile software teams and engineering managers (Charter §3). Users upload ended recordings (MP4, MKV, WAV); the system transcribes them with speaker labels, masks secrets, extracts decisions and action items for review, and exports approved items to Jira Cloud in one click (Plan §1.1, Charter §1). Acceptance criteria are Gherkin feature files in `tests/acceptance/` (WBS-13.1); v2.0 adds the UI and flow models (WBS-13.2). **Out of scope:** live call bots/real-time transcription, cross-meeting/biometric speaker ID, two-way Jira sync, native mobile apps, non-Jira trackers, and paid always-on hosting.

**Key Terms:** *Job status*: `queued`, `preprocessing`, `transcribing`, `diarizing`, `masking`, `extracting`, `completed`, `failed`. *Checkpoint*: saved stage output (extracted audio, speaker turns, masked transcript, or items) for resume; never stores unmasked text. *Sensitive data / Masking*: API keys, tokens, passwords, and e-mails (including spoken cues) irreversibly replaced before storage, LLM calls, or Jira export. *Item state*: `pending`, `approved`, `rejected`, `exported`. *Inference mode*: `local` (host GPU) or `cloud` (free OpenAI-compatible STT/LLM APIs), pending instructor feedback. *CR-##*: an accepted customer change request, recorded as a GitHub `customer-requests` issue.

**Assumptions & Constraints:** (A-01) English post-meeting recordings; (A-02) team Jira Cloud site/account; (A-03) local GPU ~8–12 GB VRAM; (A-04) cloud mode for short non-sensitive demos only. (CON-01) Zero monetary budget (free tiers/open models); (CON-02) files ≤ 90 min and ≤ 1 GB; (CON-03) one-way Jira Cloud export; (CON-04) code freeze 2026-12-25, demo 2026-12-26; (CON-05) dual inference modes assumed pending instructor feedback.

**Document Structure:** Section 2 defines `FR-##` and `NFR-##`; Section 3 covers user types, personas, scenarios, WBS-linked user stories, diagrams, and `UC-##`; Section 4 presents UI mock-ups (`UI-01`–`UI-09`); Section 5 covers the ER model, data interfaces, and DFDs (Levels 0–2). Acceptance criteria (`AC-01`–`AC-56`) are in `tests/acceptance/`.

---

## 2. System Requirements

### 2.1 Functional Requirements

Each requirement links to its Project Plan task(s) and deliverable(s).

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-01 | T-01 | D-06, D-01 | Users **shall** register (assigned Member) and log in via e-mail/password; first Admin **shall** be created at setup. | Must | AC-01, AC-37, AC-44 |
| FR-02 | T-01 | D-06, D-01 | Login **shall** issue a 30-min access token and 7-day refresh token for silent renewal. | Must | AC-02, AC-50 |
| FR-03 | T-01 | D-06, D-01 | Each user **shall** have one role (`Admin`, `Member`, `Viewer`); only Admins **shall** change roles. | Must | AC-03, AC-45 |
| FR-04 | T-01 | D-06, D-01 | Only an Admin **shall** create or update the Jira connection. | Must | AC-04 |
| FR-05 | T-01 | D-06, D-01 | Viewers **shall not** edit, approve, reject, export items, or rename speakers. | Must | AC-03 |
| FR-06 | T-01 | D-06, D-01 | Unauthenticated requests **shall** return *401*; unauthorized role actions **shall** return *403*. | Must | AC-02–AC-04, AC-45 |
| FR-07 | T-02 | D-01 | Admins or Members **shall** upload MP4, MKV, or WAV recordings. | Must | AC-05 |
| FR-08 | T-02 | D-01 | Unsupported formats, files > 1 GB, or recordings > 90 min **shall** be rejected naming the violated rule. | Must | AC-06 |
| FR-09 | T-02 | D-01 | Uploads **shall** require a title and create a linked meeting; date (default: upload date) and local speaker count **may** be given. | Must | AC-05, AC-49 |
| FR-10 | T-03 | D-01 | Accepted uploads **shall** run as background jobs independent of keeping the upload page open. | Must | AC-07 |
| FR-11 | T-03 | D-01 | The system **shall** store and show job status and, when `queued`, queue position. | Must | AC-07, AC-08 |
| FR-12 | T-03 | D-01 | Concurrent uploads **shall** queue and execute sequentially without interfering. | Must | AC-08 |
| FR-13 | T-03 | D-01 | Failed stages **shall** retry up to 3 times before setting `failed` with the stage name shown. | Must | AC-09 |
| FR-14 | T-03 | D-01 | Admins or Members **shall** re-submit a `failed` job without re-uploading. | Must | AC-10 |
| FR-15 | T-04 | D-02 | For video files, the system **shall** extract the audio track for transcription. | Must | AC-11 |
| FR-16 | T-05 | D-02 | The system **shall** produce time-ordered segments with start time, end time, and text. | Must | AC-11 |
| FR-17 | T-06 | D-02 | Local mode **shall** assign meeting-unique speaker labels never linked across meetings. | Must | AC-12 |
| FR-18 | T-06 | D-02 | Cloud mode **shall** store transcript segments without speaker labels. | Must | AC-43 |
| FR-19 | T-11 | D-05 | Admins or Members **shall** rename a speaker label across all its segments in that meeting only. | Must | AC-13 |
| FR-20 | T-07 | D-06, D-02 | Sensitive data **shall** be irreversibly masked before storage (standard formats required; spoken cues **should** be covered). | Must | AC-14 |
| FR-21 | T-07 | D-06, D-02 | Unmasked text **shall not** reach LLMs or Jira; LLM outputs and user edits **shall** pass masking before storage/export. | Must | AC-15, AC-39 |
| FR-22 | T-08 | D-03 | Masked transcripts **shall** yield action items (title, description, priority High/Medium/Low defaulting to Medium, optional assignee). | Must | AC-16, AC-48 |
| FR-23 | T-08 | D-03 | Masked transcripts **shall** yield meeting decisions with a statement and optional rationale. | Must | AC-16 |
| FR-24 | T-08 | D-03 | Extracted items **shall** pass schema validation before presentation. | Must | AC-17 |
| FR-25 | T-09 | D-01, D-03, D-05 | Action items and decisions **shall** be shown in separate lists. | Must | AC-18 |
| FR-26 | T-09 | D-01, D-03, D-05 | Admins or Members **shall** edit any action item field and approve or reject items. | Must | AC-19, AC-20 |
| FR-27 | T-09 | D-01, D-03, D-05 | States (`pending`, `approved`, `rejected`, `exported`) **shall** persist; `exported` is immutable and editing `approved` resets to `pending`. | Must | AC-19, AC-20, AC-51, AC-52 |
| FR-28 | T-09 | D-01, D-03, D-05 | Decisions **shall not** be exported to Jira. | Must | AC-18 |
| FR-29 | T-10 | D-04 | Admins **shall** configure and test the Jira connection (site, account, token, project, issue type), reporting pass or failure reason. | Must | AC-21 |
| FR-30 | T-01 | D-06, D-01 | Jira credentials **shall** be stored encrypted, never in plain text. | Must | AC-22 |
| FR-31 | T-10 | D-04 | Admins or Members **shall** export all `approved` items in one action; non-approved items **shall not** export. | Must | AC-23 |
| FR-32 | T-10 | D-04 | Exported items **shall** use the configured issue type (*Task* default) and priority, or become sub-tasks if a parent issue is chosen. | Must | AC-46, AC-47 |
| FR-33 | T-10 | D-04 | Users **shall** pick Jira assignees from searchable project users (with name-match suggestions) or leave unassigned. | Must | AC-24, AC-41 |
| FR-34 | T-10 | D-04 | The system **shall** store each exported item's Jira key and **should** show it beside the item. | Must | AC-23 |
| FR-35 | T-10 | D-04 | Re-exporting **shall not** duplicate `exported` issues, even after a pre-save crash. | Must | AC-25, AC-42 |
| FR-36 | T-10 | D-04 | Jira errors/rate limits **shall** be retried, reporting any items that still fail. | Must | AC-26 |
| FR-37 | T-11 | D-05 | Meetings **shall** list with upload date and status; Members/Viewers see owned/shared only, Admins see all. | Must | AC-27, AC-30, AC-33 |
| FR-38 | T-11 | D-05 | Recordings **shall** play beside the transcript until deleted; afterward the transcript **shall** remain readable with an unavailable notice. | Must | AC-28, AC-34 |
| FR-39 | T-11 | D-05 | Selecting a transcript segment **shall** seek playback to its start time when media exists. | Must | AC-28 |
| FR-40 | T-11 | D-05 | During playback, the active segment **shall** be highlighted. | Should | AC-29 |
| FR-41 | T-01, T-11 | D-06, D-01, D-05 | Owners **shall** share/unshare meetings with users; shared actions obey recipient roles (FR-05). | Must | AC-31, AC-32 |
| FR-42 | T-02 | D-01 | Owners or Admins **shall** delete recordings/extracted audio while keeping transcript, items, decisions, and Jira keys. | Should | AC-34, AC-35 |
| FR-43 | T-02 | D-01 | Owners or Admins **shall** delete an entire meeting without changing existing Jira issues. | Should | AC-36 |
| FR-44 | T-01 | D-06, D-01 | Inaccessible meetings **shall** be hidden from lists and return *404 Not Found* directly. | Must | AC-30 |
| FR-45 | T-03 | D-01 | Stages **shall** save checkpoints (never unmasked text) so restarts resume from the last checkpoint; interruptions **shall** count as one attempt. | Must | AC-53, AC-54, AC-56 |
| FR-46 | T-03 | D-01 | Interrupted jobs **shall** resume ahead of `queued` jobs while keeping queue order. | Must | AC-55 |

**Functional requirement notes:**  
- **Wording & Priority:** **shall** = mandatory, **should** = desirable, **may** = optional. Core workflow, RBAC, and click-to-seek (FR-38, FR-39; CR-02) are *Must*; highlighting (FR-40) and deletion (FR-42, FR-43) are *Should*.
- **Traceability & Rules:** Verification lists the Gherkin scenarios (`AC-##`) in `tests/acceptance/`. Export is one-way. Job state and checkpoints live in PostgreSQL, not Redis; cloud jobs whose temporary media is gone fail and ask for re-upload.

### 2.2 Non-functional Requirements

Each quality attribute below is measurable, or is measured and reported where no target value was set.

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|
| NFR-01 | Security | Passwords **shall** be stored only as salted one-way hashes. | Whole system (accounts, FR-01) | Security test reads the stored record. |
| NFR-02 | Security | Credentials and secrets **shall not** appear in plain text in the database, the logs or the repository. | Whole system | Review checklist and a test that scans stored data and logs. |
| NFR-03 | Privacy | Masking (FR-20) **shall** reach at least 90% recall on the team's seeded-secret test set of standard-format values (e-mail addresses, API keys, access tokens, passwords in a recognizable form). Precision (the share of masked items that were really sensitive) **shall** be measured and reported on the same set, without a target value. | FR-20 | Automated test in CI; precision is reported in the Test Report. 90% leaves a margin for speech-to-text output that splits or changes a value. |
| NFR-04 | Privacy | No request **shall** be sent to an LLM for a transcript before the masking of that transcript has completed, and no value that masking detected **shall** appear in the request. | FR-21, FR-22 | Test that checks the stage order and inspects outgoing payloads. |
| NFR-05 | Privacy | In local mode, no meeting data **shall** leave the host machine. Depends on E-08. | Whole system in local mode | Network-isolation check during a local run. |
| NFR-06 | Performance | API requests that do not start processing **shall** respond in under 500 ms for 95% of requests. | All API endpoints that do not start processing | Simple load test of the main endpoints. |
| NFR-07 | Performance | In local mode on the target GPU, a 30-minute meeting **shall** be processed in at most 30 minutes. | FR-10 to FR-24 in local mode | Timing on sample recordings (Test Report). |
| NFR-08 | Performance | Several simultaneous uploads **shall** complete one after another without out-of-memory errors. | FR-12 | Queue test with several uploads. |
| NFR-09 | Usability | After a transcript segment is selected, playback **shall** move to it within 1 second. | FR-39 | Timed UI test. |
| NFR-10 | Usability | At least 2 of 3 users outside the team **shall** complete the upload → review → export flow with a prepared sample recording, without help and within 10 minutes (processing time excluded). | UT-01, UT-02 (FR-07, FR-25 to FR-31) | Task-based walkthrough with 3 external users; every point where a user gets stuck is recorded in the Test Report. |
| NFR-11 | Accessibility | The main pages **shall** reach a Lighthouse accessibility score of at least 85. | All pages (UT-01 to UT-03) | Lighthouse report. |
| NFR-12 | Compatibility | The web interface **shall** work on current Chrome and Firefox, and **shall** be usable on desktop and tablet screens. | All pages (UT-01 to UT-03) | Manual check on both browsers and screen sizes. |
| NFR-13 | Reliability | A job's state **shall** survive a restart of the processing worker. | FR-10 to FR-14, FR-45, FR-46 | Fault-injection test (worker restart). |
| NFR-14 | AI quality | With the default configuration fixed in WBS-6.3, on the AMI headset-mix subset, the word error rate (WER) **shall** be at most 25% and the diarization error rate (DER) at most 30%. | FR-16, FR-17 | Benchmark run (WBS-6.3), reported in the Test Report together with the model and settings used. |
| NFR-15 | AI quality | On benchmark samples (AMI, QMSum, MeetingBank), the DeepEval faithfulness score of the extracted items **shall** be at least 0.80. | FR-22 to FR-24 | DeepEval run, reported in the Test Report together with the judge model used. |
| NFR-16 | Maintainability | Backend line coverage **shall** be at least 70%, and a change **shall** be merged only if CI passes. | Whole system (backend code) | Coverage report in CI; branch protection. |
| NFR-17 | Security | The system **shall** reject passwords shorter than 8 characters. No other composition rules are applied. | FR-01 | Registration test with a 7-character password. |
| NFR-18 | Security | Every function that returns or changes meeting data **shall** check ownership or sharing (FR-37, FR-41) and the role (FR-05). A user **shall not** reach another user's meeting by changing an identifier in a request. | FR-37, FR-41, FR-44 | Automated tests in `tests/security/`: for every such endpoint, user A requests the data of user B. |
| NFR-19 | Security | An instruction written inside a transcript (e.g., "ignore previous instructions and ...") **shall not** change what is extracted or cause text to be sent anywhere. Extracted items **shall** still pass FR-24. | FR-22 to FR-24 | Test with a transcript that contains such instructions. |
| NFR-20 | Privacy | After a recording is deleted (FR-42, FR-43), the media file and any audio extracted from it **shall** no longer exist in storage. | FR-42, FR-43 | Test that inspects storage after deletion. |

**Non-functional requirement notes / assumptions:**  
- **Supported environments.** Current versions of Chrome and Firefox on desktop and tablet screens. Local mode runs on a machine with a consumer GPU of about 8–12 GB VRAM ("target GPU" in NFR-07).
- **Assumptions and constraints.** The assumptions (A-01 to A-04) and constraints (CON-01 to CON-05) under which these requirements must hold are listed in Section 1.6 and Section 1.7.
- **Terms.** *Recall* (NFR-03) is the share of seeded secrets that masking detects; *precision* is the share of masked values that were really sensitive. The *seeded-secret test set* is a set of transcripts into which the team inserts known secrets in a standard format. *WER* is the word error rate and *DER* the diarization error rate. The *default configuration* (NFR-14) is the model and settings fixed after benchmarking in WBS-6.3.
- **Sources.** The source of each non-functional requirement:

| Requirement ID | Source |
|---|---|
| NFR-01 | Plan §1.4 |
| NFR-02 | Plan WBS-1.3 |
| NFR-03 | Plan §1.4, WBS-7.1, E-15 |
| NFR-04 | Plan §1.4, T-07 |
| NFR-05 | Plan §1.4 |
| NFR-06 | Plan §1.4 |
| NFR-07 | Plan §1.4 |
| NFR-08 | Plan §1.4 |
| NFR-09 | Plan §1.4 |
| NFR-10 | Plan §1.4, E-12 |
| NFR-11 | Plan §1.4 |
| NFR-12 | Plan D-05, §1.4 |
| NFR-13 | Plan §1.4 |
| NFR-14 | Plan §1.4, D-02, E-07 |
| NFR-15 | Plan §1.4, D-03, E-07 |
| NFR-16 | Plan §1.4 |
| NFR-17 | E-17 (NIST SP 800-63B minimum) |
| NFR-18 | Plan D-06, E-06 |
| NFR-19 | Plan T-08 |
| NFR-20 | E-14 |

---

## 3. Use Cases

### 3.1 User Types

| User type ID | User type / actor | Description and responsibilities | Goals / typical actions | Related requirement ID(s) |
|---|---|---|---|---|
| UT-01 | Admin | Administrator with all Member rights. | Jira setup, roles, any meeting. | FR-03, FR-04, FR-29, FR-30, FR-37, FR-42, FR-43 |
| UT-02 | Member | Default role of team members. | Upload, review, export, share and delete own meetings. | FR-01, FR-02, FR-07–FR-14, FR-19, FR-25–FR-28, FR-31–FR-43 |
| UT-03 | Viewer | Read-only stakeholder. | Read and play shared meetings. | FR-01, FR-02, FR-05, FR-37–FR-41, FR-44 |
| UT-04 | Jira Cloud (external) | Team's Jira Cloud API. | Users, issues, issue keys. | FR-29, FR-31–FR-36 |
| UT-05 | Cloud STT & LLM (external) | Free APIs, cloud mode only. | Transcription, item extraction. | FR-16, FR-18, FR-21–FR-24 |

**Access or role distinctions:**  
New accounts are Members; only the setup Admin changes roles. Viewers cannot upload, edit, approve, reject, export or rename. Members and Viewers see only owned or shared meetings (others: *404*), Admins see all; missing tokens get *401*, forbidden actions *403*. Cloud LLMs receive only masked text.

### 3.2 User Scenarios

#### Personas

Target users are agile software teams and engineering managers (Project Charter).

| Persona ID | Persona name | User type ID | Goals and context | Relevant needs or constraints |
|---|---|---|---|---|
| P-01 | Engineering manager | UT-01 | Sets up Jira and roles. | Secure credentials. |
| P-02 | Software developer | UT-02 | Uploads meetings, exports items. | Reliable, fast export. |
| P-03 | Stakeholder | UT-03 | Follows shared meetings. | Read-only access. |

#### Scenario Narratives

**SC-01 — Setting up the team workspace**  
**Persona:** P-01 — Engineering manager  
**Related requirements:** FR-01, FR-02, FR-03, FR-04, FR-06, FR-29, FR-30

The manager logs in with the setup Admin account; developers register as Members and a stakeholder is changed to Viewer. The manager enters the Jira site, account, API token, project and issue type and tests the connection: an invalid token reports the reason, a valid one passes and is stored encrypted.

**SC-02 — Uploading a sprint planning recording**  
**Persona:** P-02 — Software developer  
**Related requirements:** FR-07–FR-14, FR-45, FR-46

A PDF selected by mistake is rejected with the format rule. The developer uploads the 20-minute, 300 MB MP4 "Sprint 12 planning"; it queues behind a running job with its position shown and is `completed` when the developer returns. After a worker restart, interrupted jobs resume from their last checkpoint before queued jobs; a stage that keeps failing marks the job `failed`, and it can be re-submitted without re-upload.

**SC-03 — Reading the transcript of a meeting**  
**Persona:** P-02 — Software developer  
**Related requirements:** FR-15–FR-21, FR-37–FR-40

The completed meeting shows timestamped segments labelled "Speaker 1" and "Speaker 2". Renaming "Speaker 1" updates all its segments in this meeting only. Spoken e-mails and API keys appear masked. Clicking the segment at 12:40 seeks playback there and highlights it.

**SC-04 — Reviewing and exporting action items**  
**Persona:** P-02 — Software developer  
**Related requirements:** FR-22–FR-28, FR-31–FR-36

Items and decisions are listed separately. For an item assigned to "Speaker 2" the developer searches "Fur" and picks Jira user "Furkan K.", sets "EPI-12" as another item's parent, rejects one item and approves the rest. Export creates tasks or sub-tasks, shows their keys and keeps decisions in Epilogos; Jira errors are retried and failed items reported, and re-export creates no duplicates.

**SC-05 — Following the outcome as a stakeholder**  
**Persona:** P-03 — Stakeholder  
**Related requirements:** FR-05, FR-37, FR-41, FR-44

An owner shares a meeting with the stakeholder, who can read it but cannot approve items. Unshared meetings stay hidden and return *404*; removing the share revokes access.

**SC-06 — Cleaning up after the sprint**  
**Persona:** P-02 — Software developer (with P-01 — Engineering manager)  
**Related requirements:** FR-38, FR-42, FR-43

After export, the owner deletes the recording; the transcript, items and Jira keys remain and the player shows that playback is unavailable. Deleting a whole meeting removes its data without changing Jira issues. An Admin can do both for any meeting.

#### User Stories Linked to the Project Plan

User stories (`US-##`) map the user-facing WBS activities of the Project Plan (Section 2); US-01–US-13 are referenced by the feature files in `tests/acceptance/`.

| Scenario ID | Project Plan WBS activity ID | User story | Related requirement ID(s) |
|---|---|---|---|
| SC-05 | WBS-1.1 | **US-14:** As a Member, I want meetings and shares stored with my account, so that only chosen users see them. | FR-03, FR-37, FR-41 |
| SC-01 | WBS-1.2 | **US-01:** As a **team member**, I want to register and log in, so that uploads and reviews are tied to me. | FR-01, FR-02 |
| SC-01 | WBS-1.2 | **US-02:** As an **Admin**, I want actions limited by role, so that only authorized users modify items, export, or configure Jira. | FR-03, FR-04, FR-05, FR-06 |
| SC-01 | WBS-1.3 | **US-15:** As an Admin, I want the Jira token encrypted, so that it stays safe if storage leaks. | FR-30 |
| SC-02 | WBS-2.1 | **US-03:** As a **Member**, I want to upload a meeting recording, so that I avoid manual note-taking. | FR-07, FR-08, FR-09 |
| SC-06 | WBS-2.1 | **US-13:** As a **Member**, I want to delete a recording or meeting when unneeded, so that sensitive speech is not retained. | FR-42, FR-43 |
| SC-02 | WBS-3.2 | **US-04:** As a **Member**, I want to see my recording's processing status, so that I know when results are ready or what failed. | FR-10–FR-14, FR-45, FR-46 |
| SC-02 | WBS-3.3 | **US-16:** As a Member, I want job status and queue position, so that I know when results are ready. | FR-11 |
| SC-02 | WBS-3.4 | **US-17:** As a Member, I want safe stage order and named failures, so that nothing leaks and errors are clear. | FR-13, FR-21 |
| SC-03 | WBS-4.1 | **US-18:** As a Member, I want audio taken from videos, so that I can upload videos directly. | FR-15 |
| SC-03 | WBS-5.1 | **US-19:** As a Member, I want timestamped segments, so that I can find what was said when. | FR-16 |
| SC-02 | WBS-6.1 | **US-20:** As a Member, I want a speaker-count hint, so that diarization is more accurate. | FR-09, FR-17 |
| SC-03 | WBS-6.2 | **US-05:** As a **Member**, I want a timestamped transcript with renamable speaker labels, so that I know who said what. | FR-15–FR-19 |
| SC-03 | WBS-7.1 | **US-06:** As a **Member**, I want secrets and e-mails masked in transcripts, so that sensitive data never leaves the system. | FR-20, FR-21 |
| SC-04 | WBS-8.1 | **US-21:** As a Member, I want structured item fields, so that they are ready for Jira. | FR-22, FR-23, FR-24 |
| SC-04 | WBS-8.2 | **US-07:** As a **Member**, I want action items and decisions extracted automatically, so that agreed outcomes are not lost. | FR-22, FR-23, FR-24 |
| SC-04 | WBS-9.1 | **US-22:** As a Member, I want review states saved, so that progress survives reloads. | FR-26, FR-27 |
| SC-04 | WBS-9.2 | **US-08:** As a **Member**, I want to edit, approve, or reject extracted items, so that only valid items reach the backlog. | FR-25–FR-28 |
| SC-01 | WBS-10.1 | **US-09:** As an **Admin**, I want to connect Epilogos to Jira, so that approved items can be exported. | FR-29, FR-30 |
| SC-04 | WBS-10.2 | **US-10:** As a **Member**, I want one-click export of approved items to Jira, so that they enter the backlog without retyping. | FR-31–FR-36 |
| SC-01, SC-02 | WBS-11.1 | **US-23:** As a **user**, I want web pages for auth, meetings, upload, progress, roles, and sharing (`UI-01`–`UI-04`, `UI-08`, `UI-09`), so that I can complete **US-01–US-04** and **US-16** in the browser. | FR-01–FR-03, FR-05–FR-09, FR-11, FR-37 |
| SC-05 | WBS-11.1 | **US-12:** As a **Member**, I want to share a meeting with selected teammates, so that others cannot see all meetings. | FR-37, FR-41, FR-44 |
| SC-03 | WBS-11.2 | **US-11:** As a **Member**, I want synchronized playback with click-to-seek, so that I can verify what was said. | FR-37–FR-40 |

WBS-3.1, 6.3, 8.0, 12.1–12.4 and 13.1–13.5 are internal or documentation activities, so they have no user story.


### 3.3 Use Case Diagrams

The diagrams use the UML use case notation in Mermaid. Actor names are the user types of Section 3.1 and use case names are those of Section 3.4.

#### 3.3.1 Whole-System Use Case Diagram

```mermaid
flowchart LR
    UT01["UT-01 Admin"]
    UT02["UT-02 Member"]
    UT03["UT-03 Viewer"]
    UT04["UT-04 Jira Cloud"]
    UT05["UT-05 Cloud speech-to-text and LLM services"]

    subgraph System["Epilogos / system boundary"]
        UC04(["UC-04: Register and log in"])
        UC05(["UC-05: Manage user roles"])
        UC01(["UC-01: Process a meeting recording"])
        UC02(["UC-02: Review and export action items to Jira"])
        UC06(["UC-06: Configure the Jira connection"])
        UC07(["UC-07: Browse meetings, play back and rename speakers"])
        UC03(["UC-03: Share a meeting and delete its recording"])
    end

    UT01 -.->|"can do everything a Member can"| UT02
    UT01 --> UC05
    UT01 --> UC06
    UT02 --> UC04
    UT03 --> UC04
    UT02 --> UC01
    UT02 --> UC02
    UT02 --> UC07
    UT03 --> UC07
    UT02 --> UC03
    UC01 --- UT05
    UC02 --- UT04
    UC06 --- UT04
```

**Whole-system diagram notes:**  
The human actors are Admin, Member and Viewer; Admin can perform every Member use case in addition to UC-05 and UC-06. Processing a recording (UC-01) runs in the background after the upload and covers audio extraction, transcription, speaker labelling, masking and extraction. The external systems are secondary actors: Jira Cloud takes part in UC-02 and UC-06, and the cloud services take part in UC-01 only in cloud mode. Every planned user-facing feature (T-01 to T-11) is represented; T-12 and T-13 are not system features.

#### 3.3.2 Functionality-Specific Use Case Diagram — Accounts and Access Control

```mermaid
flowchart LR
    UT01["UT-01 Admin"]
    UT02["UT-02 Member"]
    UT03["UT-03 Viewer"]

    subgraph System["Accounts and access control / system boundary"]
        UC04(["UC-04: Register and log in"])
        UC05(["UC-05: Manage user roles"])
    end

    UT01 --> UC04
    UT02 --> UC04
    UT03 --> UC04
    UT01 --> UC05
```

**Functionality covered:** T-01 / FR-01 to FR-06 / UC-04, UC-05  
**Diagram notes:** Every human user registers and logs in the same way and starts as a Member; only the Admin changes roles. The role checks of FR-05, FR-06 and FR-44 apply to every other use case.

#### 3.3.3 Functionality-Specific Use Case Diagram — Recording Processing

```mermaid
flowchart LR
    UT02["UT-02 Member"]
    UT05["UT-05 Cloud speech-to-text and LLM services"]

    subgraph System["Recording processing / system boundary"]
        UC01(["UC-01: Process a meeting recording"])
    end

    UT02 --> UC01
    UC01 --- UT05
```

**Functionality covered:** T-02 to T-08 / FR-07 to FR-18, FR-20 to FR-24, FR-45, FR-46 / UC-01  
**Diagram notes:** The Member uploads a recording and follows its job. The stages run in a fixed order: audio extraction, transcription, speaker labelling in local mode, masking and extraction. Masking always runs before any text reaches an LLM. The cloud services are used only in cloud mode.

#### 3.3.4 Functionality-Specific Use Case Diagram — Review and Jira Export

```mermaid
flowchart LR
    UT01["UT-01 Admin"]
    UT02["UT-02 Member"]
    UT04["UT-04 Jira Cloud"]

    subgraph System["Review and Jira export / system boundary"]
        UC06(["UC-06: Configure the Jira connection"])
        UC02(["UC-02: Review and export action items to Jira"])
    end

    UT01 --> UC06
    UT02 --> UC02
    UC06 --- UT04
    UC02 --- UT04
```

**Functionality covered:** T-09, T-10 / FR-25 to FR-36 / UC-02, UC-06  
**Diagram notes:** The Admin configures and tests the Jira connection once (UC-06); after that, Members review the extracted items and export the approved ones (UC-02).

#### 3.3.5 Functionality-Specific Use Case Diagram — Meeting Dashboard and Playback

```mermaid
flowchart LR
    UT02["UT-02 Member"]
    UT03["UT-03 Viewer"]

    subgraph System["Meeting dashboard and playback / system boundary"]
        UC07(["UC-07: Browse meetings, play back and rename speakers"])
    end

    UT02 --> UC07
    UT03 --> UC07
```

**Functionality covered:** T-11 / FR-19, FR-37 to FR-40 / UC-07  
**Diagram notes:** Members and Viewers browse the meetings they can access and play recordings next to the transcript. Renaming speakers is available only to Members and Admins.

#### 3.3.6 Functionality-Specific Use Case Diagram — Meeting Sharing and Data Lifecycle

```mermaid
flowchart LR
    UT01["UT-01 Admin"]
    UT02["UT-02 Member (owner)"]
    UT03["UT-03 Viewer"]

    subgraph System["Meeting sharing and data lifecycle / system boundary"]
        UC03(["UC-03: Share a meeting and delete its recording"])
        UC07(["UC-07: Browse meetings, play back and rename speakers"])
    end

    UT02 --> UC03
    UT01 --> UC03
    UT03 --> UC07
```

**Functionality covered:** T-01, T-02, T-11 / FR-41 to FR-44 / UC-03  
**Diagram notes:** The owner shares a meeting and deletes its recording or the whole meeting; an Admin can do the same. A user with whom a meeting is shared reads it through UC-07.

### 3.4 Use Cases

Every planned feature of the Project Plan (T-01 to T-11) has at least one use case. One use case may cover several requirements when they form a single user goal.

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01, FR-02, FR-03, FR-04, FR-05, FR-06, FR-30, FR-41, FR-44 | UC-03, UC-04, UC-05, UC-06 | SC-01, SC-05 |
| T-02 | FR-07, FR-08, FR-09, FR-42, FR-43 | UC-01, UC-03 | SC-02, SC-06 |
| T-03 | FR-10, FR-11, FR-12, FR-13, FR-14, FR-45, FR-46 | UC-01 | SC-02 |
| T-04 | FR-15 | UC-01 | SC-03 |
| T-05 | FR-16 | UC-01 | SC-03 |
| T-06 | FR-17, FR-18 | UC-01 | SC-03 |
| T-07 | FR-20, FR-21 | UC-01, UC-02 | SC-03 |
| T-08 | FR-22, FR-23, FR-24 | UC-01 | SC-04 |
| T-09 | FR-25, FR-26, FR-27, FR-28 | UC-02 | SC-04 |
| T-10 | FR-29, FR-31, FR-32, FR-33, FR-34, FR-35, FR-36 | UC-02, UC-06 | SC-01, SC-04 |
| T-11 | FR-19, FR-37, FR-38, FR-39, FR-40, FR-41 | UC-03, UC-07 | SC-03, SC-05 |
| T-12 | — | — | — |
| T-13 | — | — | — |

T-12 (testing, CI/CD and deployment) and T-13 (project documentation) are not features of the system, so they have no use case.

#### 3.4.2 UC-01 — Process a Meeting Recording

| Field | Description |
|---|---|
| **Use case ID** | UC-01 |
| **Use case name** | Process a meeting recording |
| **Goal / Purpose** | The user turns a meeting recording into a masked transcript and extracted items without taking notes by hand. |
| **Actor(s)** | UT-02 — Member (or UT-01 Admin); secondary actors: processing worker; UT-05 — cloud speech-to-text and LLM APIs (cloud mode only) |
| **Related Project Plan task(s)** | T-02, T-03, T-04, T-05, T-06, T-07, T-08 |
| **Related functional requirement(s)** | FR-07 to FR-18, FR-20 to FR-24, FR-45, FR-46 |

**Pre-condition(s):**  
The user is logged in with role Admin or Member.

**Main success flow:**

1. **Actor:** The user uploads a recording.
2. **System:** The system checks format, size and duration (FR-08), creates the meeting and starts a job (FR-09, FR-10).
3. **System:** The system shows the job status and, while queued, the queue position (FR-11).
4. **System:** The worker extracts the audio (FR-15), transcribes it (FR-16) and, in local mode, assigns speaker labels (FR-17).
5. **System:** The system masks sensitive data and stores the transcript (FR-20). No transcript text is sent to an LLM before this step (FR-21).
6. **System:** The system extracts and validates action items and decisions (FR-22–FR-24).
7. **System:** The job becomes `completed`.
8. **Actor:** The user opens the meeting.

**Alternative flows:**

- **A1 — Another job is running (branches from step 3):**
  1. Another job is running: the new job stays `queued` and shows its position (FR-12).
  2. The flow continues at step 4 when the job's turn comes.
- **A2 — Cloud mode (branches from step 4):**
  1. The audio is transcribed by the cloud speech-to-text API and no speaker labels are assigned (FR-18).
  2. The flow continues at step 5.

**Exception / error flows (if applicable):**

- **E1 — The file breaks a rule (occurs at step 2):** The upload is rejected and the reason is shown (FR-08). The use case ends.
- **E2 — A stage fails (occurs at steps 4–6):** It is retried up to 3 times. If it still fails, the job becomes `failed` with the stage name (FR-13). The user may re-submit the job (FR-14).
- **E3 — The processing worker stops (occurs at steps 4–6):** After the restart, the job continues after its last checkpoint, before any queued job (FR-45, FR-46). The interruption counts as one attempt of the stage (FR-13).

**Post-condition(s):**  
The meeting has a masked transcript and extracted items in `pending` state, or the job is `failed` with a stage-specific error.

#### 3.4.3 UC-02 — Review and Export Action Items to Jira (critical)

| Field | Description |
|---|---|
| **Use case ID** | UC-02 |
| **Use case name** | Review and export action items to Jira |
| **Goal / Purpose** | Only correct action items reach the team's Jira backlog, in one action and without retyping. |
| **Actor(s)** | UT-02 — Member (or UT-01 Admin); secondary actor: UT-04 — Jira Cloud |
| **Related Project Plan task(s)** | T-09, T-10 |
| **Related functional requirement(s)** | FR-05, FR-21, FR-25 to FR-28, FR-31 to FR-36 |

**Pre-condition(s):**  
The meeting's job is `completed`. An Admin has configured and tested the Jira connection (FR-29).

**Main success flow:**

1. **Actor:** The user opens the review screen.
2. **System:** Action items and decisions are listed separately (FR-25).
3. **Actor:** The user edits items where needed, chooses the Jira assignee from the list of project users (FR-33), and approves or rejects each action item (FR-26, FR-27).
4. **Actor:** The user starts the export (FR-31).
5. **System:** For each approved item, the system creates a Jira task or sub-task (FR-32) with the chosen assignee (FR-33).
6. **System:** The system stores and shows the issue keys (FR-34).

**Alternative flows:**

- **A1 — No Jira user chosen (branches from step 5):**
  1. No Jira user was chosen for the item: the issue is created unassigned (FR-33).
  2. The flow continues at step 6.
- **A2 — Items exported before (branches from step 5):**
  1. Some items were exported before, or an earlier export stopped half-way: they are not created again (FR-35).
  2. The flow continues with the remaining items.

**Exception / error flows (if applicable):**

- **E1 — The user is a Viewer (occurs at step 1):** The items are read-only and export is not available (FR-05).
- **E2 — No Jira connection is configured (occurs at step 4):** The export is refused and the user is told that an Admin must configure the Jira connection.
- **E3 — Jira returns an error or rate limit (occurs at step 5):** The system retries; items that still fail are reported (FR-36).

**Post-condition(s):**  
Every approved action item exists as a Jira issue whose key is stored (FR-34). Decisions stay in Epilogos (FR-28).

#### 3.4.4 UC-03 — Share a Meeting and Delete Its Recording

| Field | Description |
|---|---|
| **Use case ID** | UC-03 |
| **Use case name** | Share a meeting and delete its recording |
| **Goal / Purpose** | The owner lets chosen users read a meeting and removes the recording when it is no longer needed. |
| **Actor(s)** | UT-02 — Member who owns the meeting (or UT-01 Admin) |
| **Related Project Plan task(s)** | T-01, T-02, T-11 |
| **Related functional requirement(s)** | FR-05, FR-37, FR-38, FR-41, FR-42, FR-43, FR-44 |

**Pre-condition(s):**  
The meeting's job is `completed`.

**Main success flow:**

1. **Actor:** The owner shares the meeting with chosen users (FR-41).
2. **Actor:** The users read the meeting as far as their role permits (FR-37, FR-05).
3. **Actor:** The owner exports the approved items (UC-02).
4. **Actor:** The owner deletes the recording (FR-42).
5. **System:** The system deletes the recording and any extracted audio (NFR-20); the transcript stays readable (FR-38).

**Alternative flows:**

- **A1 — The whole meeting is deleted (branches from step 4):**
  1. The owner deletes the whole meeting instead: all its data is removed (FR-43).
  2. The use case ends.

**Exception / error flows (if applicable):**

- **E1 — A user without access requests the meeting (occurs at step 2):** The system answers as if it did not exist (FR-44).

**Post-condition(s):**  
The chosen users can read the meeting. After deletion the recording and any extracted audio no longer exist; the transcript, items, decisions and Jira issue keys remain.

#### 3.4.5 UC-04 — Register and Log In

| Field | Description |
|---|---|
| **Use case ID** | UC-04 |
| **Use case name** | Register and log in |
| **Goal / Purpose** | A person gets an account and access to Epilogos, so that every upload and review is tied to a user. |
| **Actor(s)** | UT-02 — Member (also UT-01 Admin and UT-03 Viewer for login) |
| **Related Project Plan task(s)** | T-01 |
| **Related functional requirement(s)** | FR-01, FR-02, FR-06 |

**Pre-condition(s):**  
The system is set up and reachable. For registration, no account exists for the e-mail address.

**Main success flow:**

1. **Actor:** Opens the registration page and enters an e-mail address and a password.
2. **System:** Checks that the password has at least 8 characters (NFR-17).
3. **System:** Creates the account with the role Member (FR-01).
4. **Actor:** Logs in with the e-mail address and the password.
5. **System:** Verifies the credentials and issues an access token that expires after 30 minutes and a refresh token that is valid for 7 days (FR-02).

**Alternative flows:**

- **A1 — Existing user logs in (branches from step 1):**
  1. The person already has an account and logs in.
  2. The flow continues at step 4.
- **A2 — Access token expired (branches after step 5):**
  1. The access token expires while the refresh token is still valid.
  2. The system issues a new access token without a new login (FR-02).

**Exception / error flows (if applicable):**

- **E1 — Password too short (occurs at step 2):** The registration is refused and no account is created (NFR-17).
- **E2 — Wrong password (occurs at step 5):** No access token is issued (FR-01).
- **E3 — No valid token (occurs after step 5):** Every request is answered with *401 Unauthorized* (FR-06).

**Post-condition(s):**  
The user has an account with exactly one role (Member after registration) and a valid access token.

#### 3.4.6 UC-05 — Manage User Roles

| Field | Description |
|---|---|
| **Use case ID** | UC-05 |
| **Use case name** | Manage user roles |
| **Goal / Purpose** | The Admin gives each user the right role, so that only the right people can change items, export or configure Jira. |
| **Actor(s)** | UT-01 — Admin |
| **Related Project Plan task(s)** | T-01 |
| **Related functional requirement(s)** | FR-03, FR-05, FR-06 |

**Pre-condition(s):**  
The Admin is logged in. The user whose role is changed has registered.

**Main success flow:**

1. **Actor:** Selects a user.
2. **Actor:** Chooses a new role: Admin, Member or Viewer.
3. **System:** Checks that the requester is an Admin and stores the new role (FR-03).
4. **System:** Checks the user's next requests against the new role.

**Alternative flows:**

- **A1 — User made a Viewer (branches from step 2):**
  1. The Admin chooses the role Viewer.
  2. After step 4 the user can no longer edit, approve, reject or export items or rename speakers (FR-05).

**Exception / error flows (if applicable):**

- **E1 — The requester is not an Admin (occurs at step 3):** The system answers *403 Forbidden* and the role stays unchanged (FR-06).

**Post-condition(s):**  
The user has exactly one role.

#### 3.4.7 UC-06 — Configure the Jira Connection

| Field | Description |
|---|---|
| **Use case ID** | UC-06 |
| **Use case name** | Configure the Jira connection |
| **Goal / Purpose** | Export problems are found before the first export, and the Jira credentials are stored safely. |
| **Actor(s)** | UT-01 — Admin; secondary actor: UT-04 — Jira Cloud |
| **Related Project Plan task(s)** | T-10, T-01 |
| **Related functional requirement(s)** | FR-04, FR-29, FR-30 |

**Pre-condition(s):**  
The Admin is logged in.

**Main success flow:**

1. **Actor:** Enters the Jira Cloud site, the account, the API token, the target project and the issue type.
2. **System:** Stores the connection; the API token is stored encrypted (FR-30).
3. **Actor:** Starts the connection test.
4. **System:** Tests the connection with Jira Cloud and reports success (FR-29).

**Alternative flows:**

- **A1 — Existing connection changed (branches from step 1):**
  1. A connection already exists and the Admin changes it (FR-04).
  2. The flow continues at step 2.

**Exception / error flows (if applicable):**

- **E1 — The test fails (occurs at step 4):** The test reports the reason for failure (FR-29); the Admin corrects the settings and repeats from step 1.
- **E2 — The requester is not an Admin (occurs at step 1):** The request is answered with *403 Forbidden* (FR-04, FR-06).

**Post-condition(s):**  
A tested Jira connection exists, and its API token is not stored in plain text.

#### 3.4.8 UC-07 — Browse Meetings, Play Back a Recording and Rename Speakers

| Field | Description |
|---|---|
| **Use case ID** | UC-07 |
| **Use case name** | Browse meetings, play back a recording and rename speakers |
| **Goal / Purpose** | The user finds a meeting and checks what was actually said, and by whom. |
| **Actor(s)** | UT-02 — Member; UT-03 — Viewer (also UT-01 Admin) |
| **Related Project Plan task(s)** | T-11 |
| **Related functional requirement(s)** | FR-05, FR-19, FR-37, FR-38, FR-39, FR-40, FR-44 |

**Pre-condition(s):**  
The user is logged in and owns, or has been shared, at least one meeting (an Admin sees all meetings).

**Main success flow:**

1. **Actor:** Opens the meeting list.
2. **System:** Lists the meetings the user can access with their upload date and processing status (FR-37).
3. **Actor:** Opens a completed meeting.
4. **System:** Plays the recording next to the transcript (FR-38).
5. **Actor:** Selects a transcript segment.
6. **System:** Moves playback to the start time of the segment (FR-39) and highlights the segment being played (FR-40).

**Alternative flows:**

- **A1 — Recording deleted (branches from step 4):**
  1. The recording of the meeting was deleted (UC-03).
  2. The transcript stays readable and the system tells the user that playback is no longer available (FR-38); steps 5 and 6 do not apply.
- **A2 — Speaker renamed (branches after step 4):**
  1. A Member or Admin renames a speaker label.
  2. The new name applies to every segment with that label in the same meeting (FR-19).

**Exception / error flows (if applicable):**

- **E1 — Meeting not accessible (occurs at step 3):** A request for a meeting the user neither owns nor has been shared is answered with *404 Not Found* (FR-44).
- **E2 — A Viewer tries to rename a speaker (occurs in A2):** The change is refused (FR-05).

**Post-condition(s):**  
The user has read the transcript and, if the recording exists, listened to the selected part.

---


## 4. User Interface Model

| Screen ID | Screen name | User story ID(s) | Project Plan component(s) | Related requirement or use case ID(s) |
|---|---|---|---|---|
| UI-01 | Login & Registration | US-01 | T-01 | FR-01, FR-02, UC-04 |
| UI-02 | Meeting Dashboard | US-11, US-12 | T-11 | FR-37, FR-41, UC-07 |
| UI-03 | Upload Recording Modal | US-03 | T-02 | FR-07, FR-08, FR-09, UC-01 |
| UI-04 | Meeting Transcript & Playback | US-05, US-11 | T-11 | FR-19, FR-38, FR-39, FR-40, UC-07 |
| UI-05 | Action Items & Decisions Review | US-08, US-10 | T-09, T-10 | FR-25 to FR-28, FR-31 to FR-34, UC-02 |
| UI-06 | Share Meeting Modal | US-12 | T-01, T-11 | FR-41, UC-03 |
| UI-07 | Jira Configuration (Admin) | US-09 | T-10 | FR-04, FR-29, FR-30, UC-06 |
| UI-08 | User Role Management (Admin) | US-02 | T-01 | FR-03, UC-05 |

### 4.1 UI-01 — Login & Registration
*(To be completed with mockup and screen explanation)*

---

## 5. Flow Diagrams

### 5.1 General Data Model
*(To be completed with ERD diagram and entity descriptions)*

### 5.2 Important Data Considerations

| Interface or data exchange | Format or mechanism | Reason for choice | Validation or compatibility constraints |
|---|---|---|---|
| Client — Backend REST API | JSON over HTTPS | Standard lightweight payload format for web clients | Schema validated via Pydantic; Bearer JWT required |
| Backend — Atlassian Jira Cloud | JSON (Jira REST API v3) | Official Jira Cloud integration protocol | Encrypted API token; strict issue/sub-task payload validation |
| Backend — Cloud STT / LLM APIs | Multipart/form-data & JSON | OpenAI-compatible inference endpoints (cloud mode only) | Only masked transcript text sent to LLM (FR-21) |

### 5.3 Data Flow Diagrams

**Gane & Sarson** notation (dashed = cloud-only, `*` = repeated). Stores: `D1` USER/ROLE, `D2` MEETING/SHARE, `D3` MEDIA_FILE, `D4` JOB/CHECKPOINT, `D5` SPEAKER/SEGMENT, `D6` ITEM/DECISION, `D7` JIRA_CONNECTION.

#### 5.3.1 Level 0

![DFD Level 0](images/dfd-level0.png)

Process 0 is Epilogos with five external entities (Admin also has Member flows; local mode has no cloud flows).

| Entity | Flows into Epilogos | Flows out of Epilogos |
|---|---|---|
| Member | Credentials; media + metadata; edits/approvals/rejections, assignee/parent; speaker names; re-submit/share/delete/export | Tokens; job status/queue; transcript/media stream; items/decisions; export keys/errors |
| Viewer | Credentials; list & shared-meeting requests | Shared transcript, items, decisions, media stream |
| Admin | Jira settings; role updates | Connection test result; user list |
| Jira Cloud | Issue keys; project users; errors/rate limits | Issue requests; user searches; connection tests |
| Cloud STT/LLM | Timestamped segments; JSON items | Audio chunks; masked transcript only (FR-21) |

#### 5.3.2 Level 1

![DFD Level 1](images/dfd-level1.png)

Seven processes; 2.0–7.0 check token, role and access via D1/D2 (FR-05, FR-06, FR-44).

| Process | Function | Stores | Requirements |
|---|---|---|---|
| 1.0 Auth & roles | Register, login, refresh tokens, update roles | D1 (R/W) | FR-01–06, NFR-01, NFR-17 |
| 2.0 Ingest | Validate upload, store media, queue/re-queue job | D2–D4 (W) | FR-07–10, FR-14 |
| 3.0 Process | Run pipeline & checkpoints (Level 2) | D2–D4 (R); D3–D6 (W) | FR-11–18, FR-20–24, FR-45, FR-46 |
| 4.0 Playback & view | List meetings, serve transcript/media, rename speakers | D2–D5 (R); D5 (W) | FR-11, FR-19, FR-37–40, FR-44 |
| 5.0 Review | Serve items/decisions, mask/save edits, search Jira users | D6 (R/W), D7 (R) | FR-21, FR-25–28, FR-32, FR-33 |
| 6.0 Jira export | Save/test Jira config, export approved items, save keys | D6, D7 (R/W) | FR-29–36 |
| 7.0 Share & delete | Manage shares; delete recordings or meetings | D1 (R); D2 (R/W/D); D3–D6 (D) | FR-41–43, NFR-20 |

**Balancing:** Every Level 0 flow maps to one of 1.0–7.0 (Jira Cloud to 5.0/6.0, cloud STT/LLM to 3.0) with no extra flows.

#### 5.3.3 Level 2
*(To be completed with Level 2 DFD)*

---

