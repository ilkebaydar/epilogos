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
| **Submission date** | 2026-11-29 |
| **Document version** | 2.0 |

---

## Change Log

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 1.0 | 2026-11-08 | 4 Bytes | All | Added | Initial Requirements Specification baseline. |
| 2.0 | 2026-11-29 | 4 Bytes | Sections 1–3, 4, 5 | Updated / Added | Shortened SRS to meet word count limit; added User Interface Model and Flow Diagrams. |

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

| Requirement ID | Quality attribute | Non-functional requirement (natural language) | Applies to | Verification / measurement |
|---|---|---|---|---|
| NFR-01 | Security | Passwords **shall** be stored only as salted one-way hashes. | Accounts (FR-01) | DB inspection. |
| NFR-02 | Security | Credentials/secrets **shall not** appear in plain text in DB, logs, or repo. | Whole system | Automated scan. |
| NFR-03 | Privacy | Masking **shall** achieve ≥ 90% recall on seeded secrets; precision **shall** be reported. | FR-20 | CI test; precision reported (CR-01). |
| NFR-04 | Privacy | No LLM request **shall** precede masking or contain detected secrets. | FR-21, FR-22 | Payload test. |
| NFR-05 | Privacy | Local mode **shall** send zero meeting data off-host. | Whole system (local) | Network-isolation test. |
| NFR-06 | Performance | Non-processing endpoints **shall** respond in < 500 ms (95th percentile). | Non-job endpoints | API load test. |
| NFR-07 | Performance | On target GPU (local), a 30-min meeting **shall** finish in ≤ 30 min. | FR-10–FR-24 (local) | Benchmark. |
| NFR-08 | Performance | Concurrent uploads **shall** execute sequentially without OOM errors. | FR-12 | Queue test. |
| NFR-09 | Usability | Clicking a transcript segment **shall** seek playback within 1 s. | FR-39 | Timed UI test. |
| NFR-10 | Usability | ≥ 2 of 3 external users **shall** complete upload → review → export unaided in ≤ 10 min (excl. processing). | UT-01, UT-02 | Walkthrough. |
| NFR-11 | Accessibility | Main pages **shall** score ≥ 85 on Lighthouse accessibility. | All pages | Lighthouse audit. |
| NFR-12 | Compatibility | UI **shall** work on current Chrome/Firefox across desktop and tablet viewports. | All pages | Manual check. |
| NFR-13 | Reliability | Job state **shall** survive worker restarts. | FR-10–FR-14, FR-45, FR-46 | Restart test. |
| NFR-14 | AI quality | With WBS-6.3 defaults on AMI headset-mix, WER **shall** be ≤ 25% and DER ≤ 30%. | FR-16, FR-17 | Benchmark. |
| NFR-15 | AI quality | On AMI/QMSum/MeetingBank samples, DeepEval faithfulness **shall** be ≥ 0.80. | FR-22–FR-24 | DeepEval run. |
| NFR-16 | Maintainability | Backend line coverage **shall** be ≥ 70%, with CI required to merge. | Backend | CI coverage gate. |
| NFR-17 | Security | Passwords < 8 characters **shall** be rejected (no other composition rules). | FR-01 | 7-char password test. |
| NFR-18 | Security | Meeting endpoints **shall** enforce ownership/sharing and role, blocking ID enumeration. | FR-37, FR-41, FR-44 | `tests/security/` cross-user tests. |
| NFR-19 | Security | Transcript prompt injections **shall not** alter extraction or exfiltrate text; outputs **shall** pass FR-24. | FR-22–FR-24 | Injection test. |
| NFR-20 | Privacy | Deleted media and extracted audio **shall** be removed from storage. | FR-42, FR-43 | Storage check. |

**Non-functional requirement notes / assumptions:**  
- **Environments & Constraints:** Chrome/Firefox on desktop/tablet; A-01–A-04 and CON-01–CON-05 (Section 1) apply.
- **Terms & Sources:** *Recall* (NFR-03) = detected share of seeded secrets; *precision* = true-positive share. Sources: Plan §1.4, WBS-1.3/6.3/7.1 and CR-01.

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

Each planned feature (T-01–T-11) has at least one use case; T-12 and T-13 are non-system activities.

#### 3.4.1 Use Case Coverage Matrix

| Project Plan task ID | Functional requirement ID(s) | Use case ID(s) | Scenario ID(s) |
|---|---|---|---|
| T-01 | FR-01–FR-06, FR-30, FR-41, FR-44 | UC-03, UC-04, UC-05, UC-06 | SC-01, SC-05 |
| T-02 | FR-07–FR-09, FR-42, FR-43 | UC-01, UC-03 | SC-02, SC-06 |
| T-03 | FR-10–FR-14, FR-45, FR-46 | UC-01 | SC-02 |
| T-04 | FR-15 | UC-01 | SC-03 |
| T-05 | FR-16 | UC-01 | SC-03 |
| T-06 | FR-17, FR-18 | UC-01 | SC-03 |
| T-07 | FR-20, FR-21 | UC-01, UC-02 | SC-03 |
| T-08 | FR-22–FR-24 | UC-01 | SC-04 |
| T-09 | FR-25–FR-28 | UC-02 | SC-04 |
| T-10 | FR-29, FR-31–FR-36 | UC-02, UC-06 | SC-01, SC-04 |
| T-11 | FR-19, FR-37–FR-41 | UC-03, UC-07 | SC-03, SC-05 |
| T-12, T-13 | — | — | — |

#### 3.4.2 UC-01 — Process a Meeting Recording

| Field | Description |
|---|---|
| **Goal / Purpose** | Turn a recording into a masked transcript and items. |
| **Actor(s)** | UT-02 Member (or UT-01 Admin); secondary: worker, UT-05 Cloud STT/LLM (cloud mode) |

**Pre-condition(s):** User logged in as Admin or Member.

**Main success flow:**
1. **Actor:** Uploads a recording with a title.
2. **System:** Validates format, size, and duration; creates meeting and queues job.
3. **System:** Displays job status and queue position while `queued`.
4. **System:** Worker extracts audio, transcribes segments, and labels speakers in local mode.
5. **System:** Masks sensitive data, then saves the transcript.
6. **System:** Extracts and schema-validates action items and decisions.
7. **System:** Marks job `completed`.
8. **Actor:** Opens the completed meeting.

**Alternative flows:**
- **A1 — Another job running (step 3):** Job stays `queued` until free.
- **A2 — Cloud mode (step 4):** Cloud STT, no speaker labels.

**Exception / error flows:**
- **E1 — Rule violation (step 2):** Upload rejected naming the rule.
- **E2 — Stage failure (steps 4–6):** 3 retries, then `failed` with the stage name; re-submittable.
- **E3 — Worker restart (steps 4–6):** Resumes from the last checkpoint before `queued` jobs.

**Post-condition(s):** Masked transcript and `pending` items exist, or the job is `failed`.

#### 3.4.3 UC-02 — Review and Export Action Items to Jira (critical)

| Field | Description |
|---|---|
| **Goal / Purpose** | Export verified action items to Jira in one action. |
| **Actor(s)** | UT-02 Member (or UT-01 Admin); secondary: UT-04 Jira Cloud |

**Pre-condition(s):** Job is `completed`; Admin configured and tested Jira connection.

**Main success flow:**
1. **Actor:** Opens the review screen.
2. **System:** Lists action items and decisions separately.
3. **Actor:** Edits fields, selects Jira assignee and optional parent issue, and approves or rejects items.
4. **Actor:** Triggers export.
5. **System:** Creates Jira tasks or sub-tasks for approved items with chosen assignees.
6. **System:** Stores and displays Jira issue keys.

**Alternative flows:**
- **A1 — No assignee chosen (step 5):** Issue created unassigned; continues at step 6.
- **A2 — Already exported (step 5):** Skipped without duplicates.

**Exception / error flows:**
- **E1 — Viewer role (step 1):** Read-only view; export unavailable.
- **E2 — No Jira config (step 4):** Export refused.
- **E3 — Jira error/rate limit (step 5):** System retries and reports unexported items.

**Post-condition(s):** Approved items have stored Jira issue keys; decisions remain in Epilogos.

#### 3.4.4 UC-03 — Share a Meeting and Delete Its Recording

| Field | Description |
|---|---|
| **Goal / Purpose** | Share a meeting and remove media no longer needed. |
| **Actor(s)** | UT-02 Owner Member (or UT-01 Admin) |

**Pre-condition(s):** Meeting job is `completed`.

**Main success flow:**
1. **Actor:** Shares meeting with chosen users.
2. **Actor:** Recipients access meeting according to their role.
3. **Actor:** Owner exports approved items (UC-02).
4. **Actor:** Owner deletes the recording.
5. **System:** Removes recording and extracted audio; transcript and items remain readable.

**Alternative flows:**
- **A1 — Delete whole meeting (step 4):** All its data is removed; Jira issues unchanged.

**Exception / error flows:**
- **E1 — Unauthorized access (step 2):** Direct request returns *404 Not Found*.

**Post-condition(s):** Shared users have access; media is gone, other data remains.

#### 3.4.5 UC-04 — Register and Log In

| Field | Description |
|---|---|
| **Goal / Purpose** | Tie uploads and reviews to user accounts. |
| **Actor(s)** | UT-02 Member (plus UT-01 Admin, UT-03 Viewer for login) |

**Pre-condition(s):** System reachable; e-mail unregistered for signup.

**Main success flow:**
1. **Actor:** Submits e-mail and password on registration.
2. **System:** Validates password length ≥ 8 and creates Member account.
3. **Actor:** Logs in with credentials.
4. **System:** Verifies credentials and issues 30-min access token and 7-day refresh token.

**Alternative flows:**
- **A1 — Existing user (step 1):** Proceeds directly to step 3.
- **A2 — Token refresh (after step 4):** Renews the access token without re-login.

**Exception / error flows:**
- **E1 — Short password (step 2):** Registration refused.
- **E2 — Invalid credentials (step 4):** No token issued.
- **E3 — Missing/invalid token (after step 4):** Requests return *401 Unauthorized*.

**Post-condition(s):** User has one role and a valid token.

#### 3.4.6 UC-05 — Manage User Roles

| Field | Description |
|---|---|
| **Goal / Purpose** | Control actions through roles. |
| **Actor(s)** | UT-01 Admin |

**Pre-condition(s):** Admin logged in; target user registered.

**Main success flow:**
1. **Actor:** Selects user and new role (Admin, Member, or Viewer).
2. **System:** Verifies Admin privilege, stores role, and enforces it on subsequent requests.

**Alternative flows:**
- **A1 — Demote to Viewer (step 1):** User loses all edit and export rights.

**Exception / error flows:**
- **E1 — Non-Admin requester (step 2):** Returns *403 Forbidden*; role unchanged.

**Post-condition(s):** User has exactly one updated role.

#### 3.4.7 UC-06 — Configure the Jira Connection

| Field | Description |
|---|---|
| **Goal / Purpose** | Validate Jira settings and store credentials securely. |
| **Actor(s)** | UT-01 Admin; secondary: UT-04 Jira Cloud |

**Pre-condition(s):** Admin logged in.

**Main success flow:**
1. **Actor:** Enters Jira Cloud site, account, API token, target project, and issue type.
2. **System:** Encrypts API token and saves settings.
3. **Actor:** Triggers connection test.
4. **System:** Tests Jira Cloud connectivity and reports success.

**Alternative flows:**
- **A1 — Update existing config (step 1):** Admin edits saved settings and continues at step 2.

**Exception / error flows:**
- **E1 — Test fails (step 4):** Reason shown; Admin retries.
- **E2 — Non-Admin requester (step 1):** Returns *403 Forbidden*.

**Post-condition(s):** Tested Jira connection stored with encrypted API token.

#### 3.4.8 UC-07 — Browse Meetings, Play Back a Recording and Rename Speakers

| Field | Description |
|---|---|
| **Goal / Purpose** | Find meetings, verify speech via playback, label speakers. |
| **Actor(s)** | UT-02 Member, UT-03 Viewer (also UT-01 Admin) |

**Pre-condition(s):** User logged in with at least one owned or shared meeting (Admin sees all).

**Main success flow:**
1. **Actor:** Opens meeting list.
2. **System:** Displays accessible meetings with upload date and status.
3. **Actor:** Opens a completed meeting.
4. **System:** Plays recording alongside transcript.
5. **Actor:** Clicks a transcript segment.
6. **System:** Seeks playback to segment start and highlights active segment.

**Alternative flows:**
- **A1 — Recording deleted (step 4):** Transcript only, with a notice.
- **A2 — Rename speaker (after step 4):** Updates all its segments in the meeting.

**Exception / error flows:**
- **E1 — Inaccessible meeting (step 3):** Returns *404 Not Found*.
- **E2 — Viewer rename attempt (A2):** Refused.

**Post-condition(s):** User has read the transcript and played the segment.

---


## 4. User Interface Model

Nine static mock-ups (WBS-11.1, sample data) cover the main workflows: `UI-01` → `UI-02` → `UI-03`/`UI-04`/`UI-05`; `UI-06` is a meeting tab, `UI-09` opens over `UI-05`, `UI-07`/`UI-08` open from the Admin menu. Screens share a top bar and hide role-restricted controls (also enforced by the API, FR-05, FR-06); red numbers match the notes below.

| Screen ID | Screen name | User story ID(s) | Plan component(s) | Related FR / UC ID(s) |
|---|---|---|---|---|
| UI-01 | Log in / Register | US-01 | WBS-11.1, 1.2 (D-05, D-06) | FR-01, FR-02, FR-06, NFR-17; UC-04 |
| UI-02 | Meeting list | US-04, US-11, US-12, US-16 | WBS-11.1, 3.3 (D-05, D-01) | FR-11, FR-14, FR-37, FR-44; UC-01, UC-07 |
| UI-03 | Upload recording | US-03, US-20 | WBS-2.1, 11.1 (D-01, D-05) | FR-07–FR-09; UC-01 |
| UI-04 | Job progress | US-04, US-16, US-17 | WBS-3.2, 3.3, 11.1 (D-01, D-05) | FR-10–FR-14, FR-45, FR-46; UC-01 |
| UI-05 | Playback & transcript | US-05, US-06, US-11, US-18, US-19 | WBS-11.2, 6.2, 7.1 (D-02, D-05, D-06) | FR-16–FR-20, FR-38–FR-40; UC-07 |
| UI-06 | Review and export | US-07, US-08, US-10, US-21, US-22 | WBS-9.1, 9.2, 10.2 (D-03–D-05) | FR-22–FR-28, FR-31–FR-36; UC-02 |
| UI-07 | Jira connection (Admin) | US-09, US-15 | WBS-10.1, 1.3 (D-04, D-06) | FR-04, FR-29, FR-30; UC-06 |
| UI-08 | Users and roles (Admin) | US-02 | WBS-1.2, 11.1 (D-05, D-06) | FR-03, FR-05, FR-06; UC-05 |
| UI-09 | Share & delete dialog | US-12–US-14 | WBS-1.1, 2.1, 11.1 (D-01, D-05, D-06) | FR-41–FR-44, NFR-20; UC-03 |

### 4.1 UI-01 — Log In / Register

![UI-01 Log in / Register](images/ui-01-login.png)

**Users:** Visitors. **1. Tabs:** Registration creates Members. **2. Credentials:** Login issues tokens. **3. Log in:** Opens UI-02. **4. Error:** Generic message. **5. Password rule:** ≥ 8 chars. *Log out* or 401 returns here.

### 4.2 UI-02 — Meeting List

![UI-02 Meeting list](images/ui-02-meetings.png)

**Users:** Owned/shared meetings; Admins see all. **1. Upload:** Opens UI-03 (hidden for Viewers). **2. Filters:** All/Owned/Shared tabs and search. **3. Rows:** Title, dates, owner, items; opens UI-05 or UI-04. **4. Status:** Status, queue position or failed stage with *Re-submit*. **5. Auto-refresh:** Polls active jobs. Other URLs return 404.

### 4.3 UI-03 — Upload Recording

![UI-03 Upload recording](images/ui-03-upload.png)

**Users:** Admins, Members. **1. Drop zone:** MP4/MKV/WAV, ≤ 1 GB, ≤ 90 min. **2. Validation:** Names the violated rule. **3. Title:** Required. **4. Date:** Optional. **5. Speakers:** Optional local hint. **6. Submit:** Uploads, then UI-04.

### 4.4 UI-04 — Job Progress

![UI-04 Job progress](images/ui-04-progress.png)

**Users:** Users with access. **1. Stages:** Stepper with checkpoints. **2. Progress:** Percent and retries. **3. Note:** Safe to leave; restarts resume. **4. Queued:** Queue position. **5. Failed:** Stage, reason, *Re-submit*. Completion links to UI-05.

### 4.5 UI-05 — Meeting Detail: Playback and Transcript

![UI-05 Playback and transcript](images/ui-05-meeting.png)

**Users:** Users with access. **1. Player:** Beside the transcript. **2. Speakers:** *Rename*; hidden for Viewers and cloud mode. **3. Transcript:** Click seeks ≤ 1 s. **4. Current line:** Highlighted. **5. Masked values:** Placeholders. Header opens UI-09 and UI-06; deleted media shows a notice.

### 4.6 UI-06 — Review and Export

![UI-06 Review and export](images/ui-06-review.png)

**Users:** Admins, Members; Viewers read-only. **1. Action items:** Editable cards. **2. Approve/Reject:** Editing `approved` resets to `pending`; `exported` is read-only; edits are masked. **3. Assignee:** Jira user search or unassigned. **4. Parent:** Makes a sub-task. **5. Decisions:** Not exportable. **6. Export:** `approved` items only. **7. Result:** Keys and failed items with *Retry*.

### 4.7 UI-07 — Jira Connection (Admin)

![UI-07 Jira connection](images/ui-07-jira.png)

**Users:** Admins only. **1. Site/e-mail:** Jira account. **2. API token:** Encrypted, never shown. **3. Project/type:** From Jira; *Task* default. **4. Test:** Checks the connection. **5. Save.** **6. Result:** Failure reason or success time.

### 4.8 UI-08 — Users and Roles (Admin)

![UI-08 Users and roles](images/ui-08-users.png)

**Users:** Admins only. **1. Role:** Selector. **2. Change:** Row *Save*. **3. Summary:** Permissions. **4. Confirmation:** Applies on next request.

### 4.9 UI-09 — Share and Delete Dialog

![UI-09 Share and delete dialog](images/ui-09-share.png)

**Users:** Owner and Admins. **1. Share:** User search. **2. Access list:** *Stop sharing* revokes at once. **3. Delete recording:** Media only. **4. Delete meeting:** All data; Jira unchanged. Deletes need confirmation and are refused for non-owners.

---

## 5. Flow Diagrams

### 5.1 General Data Model

![ER diagram of Epilogos database](images/er-diagram.png)

Crow's foot notation; PostgreSQL target, refining WBS-1.1 (physical details belong to the Design Spec).

| Entity | Purpose | Significant attributes and keys |
|---|---|---|
| ROLE | Access roles. | `role_id` PK; `name` UK (`Admin`, `Member`, `Viewer`). |
| USER | User account. | `user_id` PK; `email` UK; `password_hash` (NFR-01); `role_id` FK. |
| MEETING | Uploaded meeting. | `meeting_id` PK; `owner_id` FK; `title`; `uploaded_at` (FR-37); `meeting_date`; `speaker_count_hint`; `inference_mode` (FR-09). |
| MEETING_SHARE | Sharing join (FR-41). | Composite PK/FK (`meeting_id`, `user_id`). |
| MEDIA_FILE | Media & audio. | `media_id` PK; `meeting_id` FK; `kind` (`original`/`extracted_audio`); `storage_path`; `format`; `size_bytes`; `duration_s`. |
| JOB | Processing job. | `job_id` PK; `meeting_id` FK/UK; `status`; `failed_stage` (FR-13); `stage_attempts`; `queue_seq`; `error_message`; `pipeline_config` (JSONB). |
| CHECKPOINT | Stage output (FR-45). | `checkpoint_id` PK; `job_id` FK; `stage` (UK w/ `job_id`); `output_ref`; `output` (JSONB). |
| SPEAKER | Local speaker. | `speaker_id` PK; `meeting_id` FK; `generated_label`; `display_name`. |
| TRANSCRIPT_SEGMENT | Masked segment. | `segment_id` PK; `meeting_id` FK; `speaker_id` FK (null in cloud); `seq`; `start_ms`; `end_ms`; `masked_text`. |
| ACTION_ITEM | Extracted task. | `item_id` PK; `meeting_id` FK; `title`; `description`; `priority`; `assignee_name`; `jira_account_id`; `parent_issue_key`; `state`; `export_ref` UK; `jira_issue_key` UK; `llm_metadata` (JSONB). |
| DECISION | Extracted decision. | `decision_id` PK; `meeting_id` FK; `statement`; `rationale`; `llm_metadata` (JSONB). |
| JIRA_CONNECTION | Jira config (FR-29). | `connection_id` PK; `site_url`; `account_email`; `api_token_encrypted` (FR-30); `project_key`; `issue_type`; `last_test_result`; `last_tested_at`. |

| Relationship | Cardinality | Rule |
|---|---|---|
| ROLE – USER | 1 : 0..N | Single role; Member default (FR-01, FR-03). |
| USER – MEETING | 1 : 0..N | Uploader owns meeting (FR-09). |
| USER – MEETING_SHARE – MEETING | M : N | Composite PK prevents duplicates; owner excluded. |
| MEETING – MEDIA_FILE | 1 : 0..N | Unique `(meeting_id, kind)`; 0 after FR-42 deletion. |
| MEETING – JOB | 1 : 1 | Created together (FR-10); re-submit reuses row (FR-14). |
| JOB – CHECKPOINT | 1 : 0..N | ≤ 1 per stage; never unmasked text (FR-45). |
| MEETING – SPEAKER | 1 : 0..N | Local only (FR-17, FR-18); rename updates once (FR-19). |
| MEETING – TRANSCRIPT_SEGMENT | 1 : 0..N | Ordered by `seq`; `start_ms < end_ms` (FR-16). |
| SPEAKER – TRANSCRIPT_SEGMENT | 0..1 : 1..N | Both belong to same meeting. |
| MEETING – ACTION_ITEM / DECISION | 1 : 0..N | Schema-validated items only (FR-24). |
| JIRA_CONNECTION | Standalone | At most one system-wide row. |

**Data business rules:** (1) `jira_issue_key` is set iff `state = exported` (immutable, FR-27, FR-34), and `export_ref` prevents duplicate issues on retry (FR-35). (2) Only masked text is stored in `masked_text`, items, decisions, and `llm_metadata` (FR-20, FR-21); FR-42 removes MEDIA_FILE rows/files, while FR-43 cascades all child tables without altering Jira. (3) Access checks owner, MEETING_SHARE, or Admin (FR-37, FR-41, FR-44), and JOB/CHECKPOINT in PostgreSQL preserve restart state (FR-45, FR-46, NFR-13).

### 5.2 Important Data Considerations

| Interface | Format / mechanism | Reason | Validation / constraints |
|---|---|---|---|
| Browser ↔ API | HTTPS JSON; Bearer JWT | One OpenAPI for all clients | Pydantic 422; UTC ISO 8601; 401/403/404 (FR-06, FR-44). |
| Upload | Streamed `multipart/form-data` | ≤ 1 GB without base64 | FFmpeg probe, size, duration, title (FR-08, FR-09). |
| Job polling | Periodic JSON polling | No sockets on free tier | Status enum; client timeout. |
| Playback | HTTP `206 Partial Content` | Fast seek (FR-39) | Access check (NFR-18); 404 after deletion. |
| API → worker | Celery/Redis JSON, `job_id` only | Free Redis is not persistent | No text or secrets; queue rebuilt from `JOB` (FR-46). |
| Pipeline audio | 16 kHz mono WAV, chunked in cloud | STT/diarization input | Offsets shifted; checkpointed (FR-45). |
| Segments/turns | JSON `{start_ms, end_ms, text, speaker}` | One schema, no document DB | Unmasked text only in worker memory (FR-20). |
| LLM extraction | OpenAI Chat Completions + Instructor | Same API in both modes | Masked input (NFR-04); schema check (FR-24); re-masked output (FR-21); NFR-19. |
| Cloud STT | OpenAI multipart transcription | Free hosted Whisper | Demos only (A-04); no speakers (FR-18). |
| Jira Cloud | REST v3 JSON, Basic auth | Official API | Priority, account ID, parent (FR-32, FR-33); `export_ref` idempotency (FR-35); backoff (FR-36). |

**Effect on components:** Pydantic validates every boundary; job state in PostgreSQL survives Redis restarts (FR-45, FR-46); no unmasked text is stored or sent (FR-20, NFR-04).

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

#### 5.3.3 Level 2 — Process 3.0 "Process recording"

![DFD Level 2](images/dfd-level2.png)

Decomposes Process 3.0 into seven pipeline subprocesses.

| Subprocess | Function | Inputs | Outputs |
|---|---|---|---|
| 3.1 Schedule | Prioritize interrupted over queued jobs, resolve checkpoint, track 3 retries | Jobs/checkpoints (D4) | Status/attempts/error (D4); resume point → 3.2 |
| 3.2 Audio | Extract 16 kHz mono WAV via FFmpeg (chunked in cloud) | Job; media (D3) | Audio (D3); checkpoint (D4); audio → 3.3/3.4 |
| 3.3 Transcribe | faster-whisper (local) or cloud STT segments | Audio; cloud segments | Raw segments → 3.4 (local) or 3.5 (cloud); chunks → cloud |
| 3.4 Diarize (local) | pyannote.audio speaker alignment | Audio; segments; hint (D2) | Turns (D4); labelled raw segments → 3.5 |
| 3.5 Mask text | Irreversibly mask sensitive data | Raw segments | Masked segments/speakers (D5); checkpoint (D4) |
| 3.6 Extract | Chunked masked transcript → local vLLM or cloud LLM | Masked text (D5); cloud items | Masked chunks → cloud; raw JSON → 3.7 |
| 3.7 Validate | Re-mask LLM text, schema check, default Medium | Raw JSON | `pending` items/decisions (D6); checkpoint (D4) |

**Balancing & guarantees:** Inputs and outputs match Process 3.0 (`D4*` repeats D4). Unmasked text stays in memory from 3.3 to 3.5 and 3.7 re-masks outputs (FR-20, FR-21); crashes before masking repeat transcription, later ones resume from checkpoints (FR-45, FR-46); cloud mode skips 3.4 (FR-18).

---
