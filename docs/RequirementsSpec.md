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

Each requirement is linked to the matching task(s) and deliverable(s) of the Project Plan (Sections 1.2 and 1.3). Some tasks need several requirements.

#### 2.1.1 Accounts and access control (T-01)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-01 | T-01 | D-06, D-01 | The system **shall** let anyone register with an e-mail address and a password, and log in with them. A newly registered user **shall** get the role Member. The first Admin **shall** be created during system setup, not through registration. | Must | A person registers with a new e-mail and a valid password and gets an account with the role Member; logging in with the same credentials returns an access token; a wrong password returns no token. (AC-01, AC-37, AC-44) |
| FR-02 | T-01 | D-06, D-01 | After a successful login the system **shall** issue an access token that expires after 30 minutes and a refresh token that is valid for 7 days. With a valid refresh token the user **shall** get a new access token without logging in again. | Must | An expired access token is rejected with 401; a refresh token issued 2 days earlier returns a new access token without a new login. (AC-02, AC-50) |
| FR-03 | T-01 | D-06, D-01 | Each user **shall** have exactly one role: Admin, Member or Viewer. Only an Admin **shall** be able to change the role of a user. | Must | A Member who tries to change a role gets 403; an Admin changes a Member to Viewer and the new role is stored. (AC-03, AC-45) |
| FR-04 | T-01 | D-06, D-01 | Only an Admin **shall** be able to create or change the Jira connection. | Must | A Member who tries to save a Jira connection gets 403; an Admin can save it. (AC-04) |
| FR-05 | T-01 | D-06, D-01 | A Viewer **shall not** be able to edit, approve, reject or export items, or rename speakers. | Must | A Viewer who tries to approve a pending item gets 403 and the item stays `pending`; the same holds for edit, reject, export and speaker renaming. (AC-03) |
| FR-06 | T-01 | D-06, D-01 | The system **shall** reject a request without a valid token with *401 Unauthorized*, and a request that the user's role does not permit with *403 Forbidden*. | Must | Automated API tests: a request without a valid token returns 401; a request not permitted for the role returns 403. (AC-02, AC-03, AC-04, AC-45) |

#### 2.1.2 Recording upload (T-02)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-07 | T-02 | D-01 | An Admin or Member **shall** be able to upload a recording in MP4, MKV or WAV format. | Must | A Member uploads a 20-minute, 300 MB MP4 with a title; a meeting is created and a processing job starts. MKV and WAV files are accepted in the same way. (AC-05) |
| FR-08 | T-02 | D-01 | The system **shall** reject a file in any other format, a file larger than 1 GB, or a recording longer than 90 minutes, and **shall** tell the user which rule was violated. | Must | A PDF file, a 1.2 GB MKV file and a 95-minute WAV file are each rejected, and the message names the violated rule (format, file size, duration). (AC-06) |
| FR-09 | T-02 | D-01 | For every accepted upload the system **shall** create a meeting linked to the recording and to the uploading user. The user **shall** enter a title, and **may** enter the meeting date (if it is empty, the upload date is used) and, in local mode, the number of speakers. An upload without a title **shall** be rejected. | Must | The created meeting is linked to the file and the uploader; an upload without a title is rejected; an empty meeting date is stored as the upload date. (AC-05, AC-49) |

#### 2.1.3 Background processing and progress (T-03)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-10 | T-03 | D-01 | Every accepted upload **shall** start a background job; the user **shall not** have to keep the upload page open until processing ends. | Must | After an upload the user can leave the page; the job still reaches `completed` or `failed`. (AC-07) |
| FR-11 | T-03 | D-01 | The system **shall** store the job status (see Glossary) and show the current status to the user. While a job is `queued`, the system **shall** show its position in the queue. | Must | The meeting page shows the current job status until it is `completed` or `failed`; a queued job shows its queue position. (AC-07, AC-08) |
| FR-12 | T-03 | D-01 | When several recordings are submitted, the system **shall** queue them and process them one after another without any of them failing because of the others. | Must | While one job is processed, two more uploads are `queued` at positions 1 and 2, and all three jobs end as `completed`. (AC-08) |
| FR-13 | T-03 | D-01 | If a processing stage fails, the system **shall** retry it up to 3 times. If it still fails, the job **shall** become `failed` and the user **shall** see an error message that names the failed stage. | Must | With a transcription stage that always fails, the stage is retried at most 3 times, the job becomes `failed`, and the message names the `transcribing` stage. (AC-09) |
| FR-14 | T-03 | D-01 | An Admin or Member **shall** be able to re-submit a failed job. | Must | A `failed` job is re-submitted and becomes `queued` again without a new upload. (AC-10) |

#### 2.1.4 Transcription and speakers (T-04, T-05, T-06)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-15 | T-04 | D-02 | For video recordings, the system **shall** extract the audio track and use it for transcription. | Must | An MP4 recording produces a transcript; the audio track was extracted and used. (AC-11) |
| FR-16 | T-05 | D-02 | The system **shall** produce a transcript as an ordered list of segments, each with a start time, an end time and text. | Must | The completed transcript is a time-ordered list of segments, each with a start time, an end time and text. (AC-11) |
| FR-17 | T-06 | D-02 | In local mode the system **shall** give every segment a speaker label. Speaker labels **shall** be unique within a meeting and **shall not** be linked across meetings. | Must | In local mode, a recording with two speakers produces segments labelled "Speaker 1" or "Speaker 2"; labels of different meetings are independent. (AC-12) |
| FR-18 | T-06 | D-02 | In cloud mode the system **shall** store the transcript without speaker labels. | Must | In cloud mode, the stored transcript segments have no speaker labels. (AC-43) |
| FR-19 | T-11 | D-05 | An Admin or Member **shall** be able to rename a speaker label. The new name **shall** apply to every segment with that label in the same meeting. | Must | Renaming "Speaker 1" to a name changes every segment with that label in the same meeting and no other meeting. (AC-13) |

#### 2.1.5 Masking of sensitive data (T-07)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-20 | T-07 | D-06, D-02 | The system **shall** detect and mask sensitive data (see Glossary) in the transcript before the transcript is stored. Detection **shall** cover values in a standard format (e.g., an e-mail address or an API key) and **should** cover values introduced by a spoken cue (e.g., "the password is ..."). Masking **shall** be irreversible: the original value is not stored anywhere. | Must | A recording in which an e-mail address and an API key are spoken produces a stored transcript that contains neither value. (AC-14) |
| FR-21 | T-07 | D-06, D-02 | The system **shall not** send any transcript text to an LLM, or any item text to Jira, unless it has passed masking. Text returned by an LLM and text edited by a user **shall** be treated as unmasked and **shall** pass masking before it is stored or exported. | Must | The outgoing LLM request is sent only after masking and does not contain a seeded secret; a secret returned by the LLM is not stored. (AC-15, AC-39) |

#### 2.1.6 Extraction of action items and decisions (T-08)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-22 | T-08 | D-03 | After masking, the system **shall** extract action items from the transcript. Each action item **shall** have a title, a description and a priority, and **may** have an assignee. The priority **shall** be High, Medium or Low; if it cannot be determined from the transcript, it **shall** be Medium. | Must | From a transcript in which a person is given a task, an action item with title, assignee, description and priority is listed; an item without any sign of urgency gets the priority Medium. (AC-16, AC-48) |
| FR-23 | T-08 | D-03 | The system **shall** extract the decisions made in the meeting. Each decision **shall** have a statement and **may** have a rationale. | Must | A decision agreed in the transcript is listed as a decision with its statement. (AC-16) |
| FR-24 | T-08 | D-03 | The system **shall** validate every extracted item against the defined item schema and **shall** present only items that pass validation. | Must | An item returned without a title fails schema validation and is not presented. (AC-17) |

#### 2.1.7 Review and approval (T-09)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-25 | T-09 | D-01, D-03, D-05 | The system **shall** show the extracted action items of a meeting, and **shall** show the decisions in a separate list. | Must | The review screen shows action items and decisions in two separate lists. (AC-18) |
| FR-26 | T-09 | D-01, D-03, D-05 | An Admin or Member **shall** be able to edit every field of an action item, and to approve or reject it. | Must | A Member changes the assignee of a pending item and approves it; another pending item is rejected. (AC-19, AC-20) |
| FR-27 | T-09 | D-01, D-03, D-05 | The system **shall** store the state of every action item (`pending`, `approved`, `rejected`, `exported`). An item becomes `exported` when its Jira issue key is stored (FR-34). An `exported` item **shall not** be editable. Editing an `approved` item **shall** set it back to `pending`. | Must | An approved item is still `approved` after a page reload; editing an `approved` item sets it back to `pending`; editing an `exported` item is refused. (AC-19, AC-20, AC-51, AC-52) |
| FR-28 | T-09 | D-01, D-03, D-05 | Decisions **shall not** be exported to Jira. | Must | Decisions cannot be selected for export, and no decision is sent to Jira. (AC-18) |

#### 2.1.8 Jira integration (T-10)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-29 | T-10 | D-04 | An Admin **shall** be able to configure the Jira connection (Jira Cloud site, account, API token, target project and issue type), and **shall** be able to test it. The test **shall** report success or the reason for failure. | Must | An Admin saves a connection with an invalid API token and tests it; the test reports a failure and its reason. (AC-21) |
| FR-30 | T-01 | D-06, D-01 | The system **shall** store Jira credentials encrypted, never in plain text. | Must | After a connection is saved, the stored data does not contain the API token in plain text. (AC-22) |
| FR-31 | T-10 | D-04 | An Admin or Member **shall** be able to export the approved action items of a meeting to the configured Jira project in one action. Items that are not approved **shall not** be exported. | Must | For a meeting with 2 approved, 1 pending and 1 rejected item, one export creates exactly 2 Jira issues. (AC-23) |
| FR-32 | T-10 | D-04 | The system **shall** create each exported action item as a Jira task, with the Jira priority of the same name (FR-22). During review the user **may** choose a parent for an item: an issue that already exists in Jira (for example a task exported earlier from the same meeting). An item with a parent **shall** be created as a sub-task of that issue. | Must | An approved item with priority High and no parent becomes a Jira task with priority High; an item whose parent is "EPI-12" becomes a sub-task of "EPI-12". (AC-46, AC-47) |
| FR-33 | T-10 | D-04 | During review, the system **shall** let the user choose the Jira assignee of an item from a searchable list of the users of the target Jira project. The system **should** suggest a user by comparing the item's assignee name (the renamed speaker label in local mode, or the name extracted by the LLM in cloud mode) with the Jira users. If no user is chosen, the issue **shall** be created unassigned. | Must | A Member searches "Fur" in the assignee list, chooses a Jira user, and the issue is assigned to that user; an item without a chosen user is created unassigned. (AC-24, AC-41) |
| FR-34 | T-10 | D-04 | The system **shall** store the Jira issue key of every exported item, and **should** show it next to the item. | Must | The Jira issue key of each exported item is stored and shown next to the item. (AC-23) |
| FR-35 | T-10 | D-04 | Exporting the same meeting again **shall not** create duplicate Jira issues for `exported` items (FR-27). This **shall** also hold when an earlier export stopped after Jira created an issue but before its key was stored. | Must | Exporting a meeting again creates no new issue for exported items, also when the earlier export stopped after Jira created the issue but before its key was stored. (AC-25, AC-42) |
| FR-36 | T-10 | D-04 | If Jira returns an error or a rate-limit response, the system **shall** retry, and if the export still fails it **shall** tell the user which items were not exported. | Must | With Jira answering every request with a server error, the export is retried and the user is told which items were not exported. (AC-26) |

#### 2.1.9 Meeting dashboard and synchronized playback (T-11)

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-37 | T-11 | D-05 | The system **shall** list meetings with their upload date and processing status. A user **shall** see only the meetings they own and the meetings shared with them. An Admin **shall** see all meetings. | Must | The meeting list shows upload date and status; a Member sees only own and shared meetings; an Admin sees all meetings. (AC-27, AC-30, AC-33) |
| FR-38 | T-11 | D-05 | The system **shall** play the recording of a meeting next to its transcript for as long as the recording exists (see FR-42). After the recording is deleted, the transcript **shall** stay readable and the system **shall** tell the user that playback is no longer available. | Should | The recording plays next to its transcript; after the recording is deleted the transcript stays readable and the playback area says that the recording is no longer available. (AC-28, AC-34) |
| FR-39 | T-11 | D-05 | While the recording exists, selecting a transcript segment **shall** move playback to the start time of that segment. | Should | Selecting the segment that starts at 12:40 moves playback to 12:40. (AC-28) |
| FR-40 | T-11 | D-05 | During playback, the segment being played **shall** be highlighted. | Should | During playback the segment being played is highlighted. (AC-29) |

#### 2.1.10 Meeting access and data lifecycle

| Requirement ID | Related task ID(s) | Related deliverable ID(s) | Functional requirement (natural language) | Priority | Verification / acceptance condition |
|---|---|---|---|---|---|
| FR-41 | T-01, T-11 | D-06, D-01, D-05 | The owner of a meeting **shall** be able to share it with one or more other users and to stop sharing it. A user a meeting is shared with **shall** be able to read it, and **shall** be able to edit, approve, reject or export its items only as far as their role permits (FR-05). | Must | The owner shares a meeting with a Viewer, who then sees and reads it; after the share is removed the Viewer no longer sees it. (AC-31, AC-32) |
| FR-42 | T-02 | D-01 | The owner of a meeting or an Admin **shall** be able to delete the recording of the meeting, together with any audio extracted from it. The transcript, the items, the decisions and the Jira issue keys **shall** remain. | Should | The owner deletes the recording; the recording and extracted audio are gone while the transcript, items and Jira issue keys remain; a non-owner Member is refused. (AC-34, AC-35) |
| FR-43 | T-02 | D-01 | The owner or an Admin **shall** be able to delete a meeting. Deleting a meeting **shall** remove its recording, transcript, items and decisions from the system. Jira issues that were already created **shall not** be changed. | Should | The owner deletes a meeting; its recording, transcript, items and decisions are removed and existing Jira issues are not changed. (AC-36) |
| FR-44 | T-01 | D-06, D-01 | For a user who neither owns a meeting nor has it shared with them, the meeting **shall** not appear in lists, and a direct request for it **shall** be answered with *404 Not Found*. | Must | A Member requests a meeting of another Member that is not shared with them by its identifier and gets 404; the meeting is not in their list. (AC-30) |
| FR-45 | T-03 | D-01 | After each processing stage completes, the system **shall** save its output as a checkpoint. If the processing worker stops while a job is running, the job **shall** continue after its last checkpoint instead of starting again. Unmasked transcript text **shall not** be saved in a checkpoint, so a job interrupted before masking completes **shall** run transcription again. An interruption **shall** count as one attempt of the interrupted stage (FR-13). | Must | The worker is stopped while a job is `extracting`; after the restart the job continues with extraction without running audio extraction, transcription or masking again, and ends as `completed`. (AC-53, AC-54, AC-56) |
| FR-46 | T-03 | D-01 | A job interrupted by a stop of the processing worker **shall** be continued before any `queued` job, and the `queued` jobs **shall** keep their order. | Must | Two jobs are `queued` when the worker stops during a third job; after the restart the interrupted job is continued first, then the two queued jobs in their order. (AC-55) |

**Functional requirement notes:**  
- **Wording.** **shall** = mandatory, **should** = desirable, **may** = optional. Terms such as job status, sensitive data, masking, action item, decision and item state are defined in the Glossary (Section 1.3).
- **Priority.** *Must* is the priority of access control and the upload → review → export flow; *Should* is the priority of playback (FR-38 to FR-40) and manual deletion (FR-42, FR-43).
- **Verification.** The acceptance criteria named in the last column (`AC-##`) are the Gherkin scenarios of Appendix A; their IDs are used as test names (`test_AC##_...`).
- **Sources and rationale.** The source and the rationale of every requirement are given in the table below. Requirements that were added after the Project Plan come from the elicitation items of Appendix C (`E-##`) and are mapped to an existing WBS activity in Appendix B.
- **Business rules.** Anyone can register and gets the role Member; the first Admin is created during system setup, and only an Admin changes roles. The access token is valid for 30 minutes and the refresh token for 7 days. At upload the title is required, the meeting date is optional (default: upload date), and the number of speakers is optional and used only in local mode. An `exported` item cannot be edited (changes are made in Jira, since export is one-way), and editing an `approved` item sets it back to `pending`. Every exported item becomes a Jira task, or a sub-task of the parent issue chosen during review; the assignee is a Jira account chosen from the users of the target project. Job states and checkpoints (FR-45) are kept in the database and in file storage, not in the queue broker, so an interrupted job can be continued even if the queue broker loses its messages. In cloud mode, where uploaded media is stored only temporarily (Plan §1.1), a job whose recording or checkpoint no longer exists becomes `failed`, and the message says that the recording must be uploaded again.

| Requirement ID | Source | Rationale |
|---|---|---|
| FR-01 | Plan T-01, E-10 | Every action must be tied to a user. Registration without an invitation or approval step keeps the flow simple. |
| FR-02 | Plan T-01, WBS-1.2, §1.4 Security, E-11 | A short access token limits the damage of a leaked token; the refresh token avoids logging in every 30 minutes. |
| FR-03 | Plan T-01, E-10 | Roles restrict actions (FR-04, FR-05). Since every new user starts as a Member, an Admin is the only way to make a user a Viewer or an Admin. |
| FR-04 | Plan T-01 | The connection holds credentials of the team's Jira site. |
| FR-05 | Plan T-01 | Viewers follow results without changing them. |
| FR-06 | Plan D-06, §1.4 Security | Makes access rules testable at the interface. |
| FR-07 | Plan T-02 | Formats listed in the scope. |
| FR-08 | Plan T-02, CON-02 | Limits stated in the plan; the user must know how to fix the upload. |
| FR-09 | Plan T-02, WBS-6.1, E-05 | The title identifies the meeting in lists. The number of speakers is the speaker-count hint of WBS-6.1 and improves diarization. |
| FR-10 | Plan T-03 | Processing can take as long as the meeting itself. |
| FR-11 | Plan T-03, §1.4 Usability | The user must know when results will be ready. |
| FR-12 | Plan §1.1 Concurrency, §1.4 Performance | A single GPU cannot run several jobs at once. |
| FR-13 | Plan §1.4 Reliability | Temporary errors should not lose the job; permanent errors must be visible. |
| FR-14 | Plan §1.1 Queue broker | Allows recovery without uploading the file again. |
| FR-15 | Plan T-04 | Only the audio is needed for the transcript. |
| FR-16 | Plan T-05 | Timestamps enable playback sync (FR-39) and review. |
| FR-17 | Plan T-06, §1.1 Out of scope | Who said what; cross-meeting identity is out of scope. |
| FR-18 | Plan §1.1 No diarization | Diarization does not run in the free cloud instance. Depends on E-08. |
| FR-19 | Plan T-11 | Generated labels ("Speaker 1") are not meaningful to readers or for Jira assignees. |
| FR-20 | Plan T-07 | Secrets spoken in meetings must not be kept. Speech-to-text output rarely keeps a secret in a machine-readable format, so rule-based detection of spoken values is desirable but cannot be guaranteed. |
| FR-21 | Plan T-07, D-06 | Prevents leaks to external services in both modes. An LLM can repeat or reconstruct a secret, and a user can type one. |
| FR-22 | Plan T-08, E-02 | These fields map to a Jira issue. The three values exist with the same names in Jira's default priority scheme. |
| FR-23 | Plan T-08, Charter §1, E-03 | Capturing decisions is a project objective. Decisions are only read in Epilogos (FR-28), so few fields are needed. |
| FR-24 | Plan T-08, D-03 | Invalid items cannot be reviewed or exported reliably. |
| FR-25 | Plan T-09 | Decisions and actions are reviewed differently. |
| FR-26 | Plan T-09 | The human review step guards against wrong or hallucinated items. |
| FR-27 | Plan WBS-9.1, WBS-10.2, E-04 | The review must survive page reloads, the export must know which items already have a Jira issue (FR-35), and a changed item must be approved again before export. Changes to an exported item are made in Jira (export is one-way, CON-03). |
| FR-28 | Plan T-09 | Jira holds work items; decisions are kept in Epilogos. |
| FR-29 | Plan WBS-10.1 | Export problems should be found before the first export. |
| FR-30 | Plan WBS-1.3, D-06 | The API token gives write access to the team's Jira. |
| FR-31 | Plan T-10, D-04 | One-click export is the main value of the product. |
| FR-32 | Plan T-10, E-01 | Tasks and sub-tasks are in the scope. A parent chosen by the user is simpler and more reliable than grouping by the LLM. |
| FR-33 | Plan T-10, WBS-10.1 | Jira needs an account, not a free-text name, and name matching alone is unreliable. The assignee does not need an Epilogos account. |
| FR-34 | Plan WBS-10.2 | Links the item to its issue and supports FR-35. |
| FR-35 | Plan D-04 | Users may retry after a partial failure, and a crash can happen between the Jira call and the database write. |
| FR-36 | Plan §1.4 Reliability, WBS-10.2 | Partial failures must be visible and recoverable. |
| FR-37 | Plan T-11, E-06 | Entry point to every meeting. Recordings contain speech that can be sensitive, so access is narrow by default. |
| FR-38 | Plan T-11, E-14 | Users check what was actually said. |
| FR-39 | Plan T-11, Charter §3 | Fast navigation in long recordings. |
| FR-40 | Plan T-11 | Shows where the listener is in the transcript. |
| FR-41 | E-06 | Lets a Viewer see a meeting while keeping the default access narrow. |
| FR-42 | E-14 | The recording is the only copy of the meeting that masking does not change. Deletion is manual: no automatic deletion runs on the free hosting tier (CON-01). |
| FR-43 | E-14 | Data minimization: users must be able to remove what they uploaded. |
| FR-44 | E-06, Plan §1.4 Security | Does not reveal that a meeting exists, and complements the role rules of FR-06. |
| FR-45 | Plan §1.4 Reliability, WBS-3.2, T-07 | A stage can take as long as the meeting itself, so repeating completed stages after a worker restart wastes GPU time (NFR-07). Unmasked text is not saved because masking must happen before storage (FR-20). Counting an interruption as an attempt stops a recording that crashes the worker from being repeated without end. |
| FR-46 | Plan §1.1 Concurrency, R-12 | A job that was already running should not wait behind jobs that were uploaded after it. |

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

#### 5.3.1 Level 0
*(To be completed with Context Diagram)*

#### 5.3.2 Level 1
*(To be completed with Level 1 DFD)*

#### 5.3.3 Level 2
*(To be completed with Level 2 DFD)*

---

