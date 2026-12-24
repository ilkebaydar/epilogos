# Software Engineering — Test Specification

> **Template instructions:** Replace text in `[square brackets]` with project information. Repeat rows and subsections as needed. Reuse requirement (`FR-##`, `NFR-##`) and use case (`UC-##`) IDs from the **Requirements Specification** and component IDs (`CMP-##`) from the **Design Specification**. Keep each test ID consistent from planning through execution. The sample IDs and rows illustrate the format, not completed tests.
>
> **Course guideline note:** Check the strategy, equivalence partitions, and unit test documentation against the course slides, which were not supplied. Complete Sections 2 and 3 when planning tests. In Section 4, report only observed results; mark unexecuted tests **Not run** rather than assuming an outcome.

## Cover Page

Only one person from each group should submit this report. Under each heading or subheading, explain every item shown in its tables, charts, and diagrams.

| Field | Details |
|---|---|
| **Course** | BLG 411E Software Engineering |
| **Report name** | Test Specification |
| **Project title** | [Project title] |
| **Group name / number** | [Group name] |
| **Group members** | [Name — Student ID], [Name — Student ID], ... |
| **Instructor** | [Instructor's name] |
| **Submission date** | [YYYY-MM-DD] |
| **Document version** | [e.g., 1.0] |

---

## Change Log

Record which parts were added, removed, or updated in each revision. Use the lecture-slide example if the course specifies a format.

| Version | Date | Author(s) | Section(s) affected | Change type | Description of change |
|---|---|---|---|---|---|
| 0.1 | 2026-12-24 | Furkan Kural | 2.1–2.4, 3.1, 3.2, 4.1–4.3, Appendix A | Added | Speech pipeline (CMP-05): test plan, black box and unit tests, quality and speed results |
| 0.2 | 2026-12-24 | Abdul Akhundzada | 2.1–2.4, 3.1, 3.2, 4.1–4.3, Appendix B | Added | Masking, access control and data (CMP-02, CMP-06, CMP-09) and the review page (UI-06): test plan, black box and unit tests, security tests, masking quality and speed results |
| [Version] | [YYYY-MM-DD] | [Name(s)] | [Section number and title] | [Added / Removed / Updated] | [What changed and why] |

---

## 1. Introduction

---

## 2. Test Plan

### 2.1 Testing Strategy

**Selected strategy:**

**Rationale:** 

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit |  | [Test runner, fixtures, mocks] | [What must be ready] | [How to decide whether to proceed] |
| Integration | | [Real dependencies or test doubles] | [Prerequisites] | [Expected evidence] |
| System | | [Build, configuration, data set] | [Prerequisites] | [Acceptance criteria] |

[Describe the planned execution order, how test data will be reset, and which tests will be repeated after changes or defect fixes.]

#### Speech pipeline (CMP-05)

The speech pipeline is tested bottom-up: first each module alone, then the chain with the database, then a whole job through the upload API. The rules that must always hold (formats, times, speaker labels, retries) have exact expected results. The models do not give the same text on every version, so they are not in CI. Their quality is measured on recordings with a reference transcript (Section 3.2).

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | `preprocess`, `speech`, `transcribe`, `diarize`, `align`, remote GPU service, benchmark script | pytest, `INFERENCE_MODE=stub`, no network; 3-second files made with FFmpeg; model and HTTP fakes | The module and its interface in `docs/CONTRACTS.md` exist | All cases pass, `ruff` is clean |
| Integration | The stages in the worker: stored segments, speakers, checkpoints | PostgreSQL 16; stub models; real FFmpeg in one case | Unit tests pass | Rows in the database match the expected segments and speakers |
| System | Upload to stored transcript (AC-11, AC-12, AC-43) | The API and the worker chain; a 22-second MP4; stub models | Integration tests pass | The Gherkin scenarios pass |
| Quality | WER, DER and processing time | Real models on AMI meetings, Furkan's GPU | System tests pass | NFR-14 targets are met |

Every test makes its files in a temporary folder and the database is rolled back after each test, so no data has to be reset by hand. All unit, integration and system tests run again in CI on every pull request. The quality measurement is repeated by hand when a model or a speech setting changes.

#### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

These parts protect the data, so most of their tests ask one question: can something get out that should not? Masking (CMP-06) is a pure function, so its rules are tested case by case and its recall is measured on a seeded set of fake secrets (NFR-03). Access control (CMP-02) is tested on every API route with real tokens and PostgreSQL, because one route without a check is enough to show a meeting to the wrong person. The database rules (CMP-09) are tested in PostgreSQL itself, since the database enforces them, not the application. A last test runs a whole job and searches every table and every log record for the secrets that were said in it.

| Stage | Components or behaviors under test | Environment and test data | Entry condition | Completion criterion |
|---|---|---|---|---|
| Unit | `masking`, `security`, `crypto`, the upload guard, models and migration files, the first-Admin script, the review page script (UI-06) | pytest, `INFERENCE_MODE=stub`, no network, no database; the seeded set `tests/unit/data/masking_seeded.json`; the review page rules run in Node | The module and its interface in `docs/CONTRACTS.md` exist | All cases pass; recall on the seeded set ≥ 90 % |
| Integration | Register, login, refresh, roles; database constraints; the migration; the first-Admin script | PostgreSQL 16 (`epilogos_test`); each test in a transaction that is rolled back | Unit tests pass; `alembic upgrade head` works | The database refuses every bad row; the API gives the expected status codes |
| Security | Every API route for every role; sharing; Jira token storage; the upload guard; a full job searched for secrets | PostgreSQL 16; tokens signed with a test key; in the full job FFmpeg, speech-to-text, the LLM and Jira are fakes | Integration tests pass | No route answers without the right login and role; no secret or token is found anywhere |
| System | AC-01–AC-04, AC-14, AC-15, AC-22, AC-30–AC-33, AC-37–AC-39, AC-44, AC-45, AC-50 | The Gherkin scenarios of WBS-12.3 on the API and the worker chain | Security tests pass | The scenarios pass |

No data has to be reset by hand: the database is rolled back after every test. All stages run in CI on every pull request, and the recall measurement is one of the unit tests, so a masking change that drops recall below 90 % fails CI and cannot be merged. After every masking fix the masking tests and the full-job search are run again (defect D1 in Section 4.2).

### 2.2 Test Subjects

#### Speech pipeline (CMP-05)

| Subject | Requirements | Main risk |
|---|---|---|
| Recording check and audio extraction | FR-07, FR-08, FR-15 | A wrong file is accepted, or a crafted file makes FFmpeg read other files |
| Transcription (local, Groq, remote GPU service) | FR-16 | Lost or invented text, wrong times after chunking |
| Diarization and alignment | FR-09, FR-17, FR-18 | Words given to the wrong person |
| Fallback when the GPU service is off | FR-18 | The job fails instead of finishing without speakers |
| Speech and speaker quality | NFR-14, NFR-07 | Results too poor or too slow to use |
| Local mode privacy | NFR-05 | Audio or text leaves the computer |

#### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

| Subject | Requirements | Main risk |
|---|---|---|
| Masking of e-mail addresses, API keys, tokens and passwords | FR-20, FR-21, NFR-03, NFR-04 | A secret is stored or sent to the LLM; ordinary words become unreadable |
| Secrets as speech-to-text writes them, also split over two segments | FR-20 (issue #58) | "alice at example dot com" or "The password is" / "hunter2" stays readable |
| Accounts and tokens | FR-01, FR-02, NFR-01, NFR-17 | A password can be read back; an old or forged token is accepted |
| Roles and meeting access | FR-03, FR-05, FR-06, FR-41, FR-44, NFR-18 | A user sees or changes a meeting that is not theirs |
| Upload guard | FR-07, FR-08 | Anybody can fill the server's disk without a login |
| Jira token storage | FR-30, NFR-02 | The token can be read in the database, an answer or a log |
| Database rules | FR-27, FR-29, FR-34, FR-35, FR-43, FR-45 | A bug in the application breaks a rule, e.g. a second Jira issue for one item |
| Review page (UI-06) | FR-25–FR-28, FR-31–FR-34 | Wrong buttons for a role or state; text from the API shown as HTML |

### 2.3 Black Box Testing

#### 2.3.1 Equivalence Partitioning

For each input, use the rules in the Requirements Specification to group values that should produce the same behavior. Define **valid and invalid equivalence classes**. Use separate classes for distinct failure rules, such as a missing required value and an incorrectly formatted value.

[Explain the partition boundaries. Check that classes for the same rule do not overlap and that every relevant value belongs to a class. Include boundary values where applicable.]

##### Recording and speech input (UC-01)

| Input | Class ID | Class | Valid? | Representative / boundary values |
|---|---|---|---|---|
| File format | EC-SP-01 | MP4 | Valid | 3-second MP4 |
| | EC-SP-02 | MKV | Valid | 3-second MKV |
| | EC-SP-03 | WAV | Valid | 3-second WAV |
| | EC-SP-04 | Other file type | Invalid | PDF |
| | EC-SP-05 | Accepted extension, but the content is not a recording | Invalid | Text named `.mp4`; a playlist |
| Audio track | EC-SP-06 | At least one | Valid | Video with sound |
| | EC-SP-07 | None | Invalid | Video without sound |
| Duration | EC-SP-08 | More than 0 and at most 90 min | Valid | 3 s, 20 min, **90 min** |
| | EC-SP-09 | More than 90 min | Invalid | 95 min |
| | EC-SP-10 | Not readable, zero or negative | Invalid | missing, `N/A`, 0, -1 |
| File size | EC-SP-11 | At most 1 GB (1024 MB) | Valid | 300 MB, **1 GB** |
| | EC-SP-12 | More than 1 GB | Invalid | 1.2 GB |
| Number of speakers (optional) | EC-SP-13 | Empty | Valid | no value |
| | EC-SP-14 | Whole number from 1 to 20 | Valid | **1**, 4, **20** |
| | EC-SP-15 | Less than 1 | Invalid | **0**, -1 |
| | EC-SP-16 | More than 20 | Invalid | **21** |
| | EC-SP-17 | Not a whole number | Invalid | `two`, `2.5` |
| Content | EC-SP-18 | Contains speech | Valid | stub script, AMI meetings |
| | EC-SP-19 | No speech | Valid | silence |
| Mode | EC-SP-20 | Local | Valid | — |
| | EC-SP-21 | Cloud, remote GPU service reachable | Valid | — |
| | EC-SP-22 | Cloud, remote GPU service off or not set | Valid | — |

Boundary values are in bold. The classes of one input do not overlap: a file is first sorted by its extension (EC-SP-04), then by its real content (EC-SP-05). A recording without speech is a valid input: the job must finish with an empty transcript. The limits are inclusive, so exactly 90 minutes and exactly 1 GB are accepted.

##### Masking input (UC-01, step 5; edits in UC-02, step 3)

Every text is a valid input; the classes differ in what has to be masked.

| Input | Class ID | Class | Valid? | Representative / boundary values |
|---|---|---|---|---|
| Text | EC-MK-01 | No secret | Valid | "We meet at 10.30", clean sentences of the seeded set |
| | EC-MK-02 | Secret in a standard format | Valid | `alice.kaya@example.org`, `sk-…`, `ghp_…`, `AKIA…`, a JWT |
| | EC-MK-03 | Secret after a spoken cue | Valid | "the password is, hunter2", "the token is abc123def456ghi" |
| | EC-MK-04 | Secret as speech-to-text writes it | Valid | "alice at example dot com", "s k dash demo1234567890abcdef" |
| | EC-MK-05 | Cue and value in two segments | Valid | "The password is" / "hunter2" |
| | EC-MK-06 | Cue followed by an ordinary word | Valid | "the password is wrong", "What was the password, Furkan?" |
| | EC-MK-07 | Text that already has placeholders | Valid | "the password is [password masked]" |
| | EC-MK-08 | Value spelled letter by letter | Valid | "h u n t e r 2" (known limit) |
| Word after "the password is" | EC-MK-09 | Has a digit, a symbol or MixedCase | Valid | `hunter2`, `Kedi2024!`, `blueOcean` |
| | EC-MK-10 | Only lower-case letters, 12 or more | Valid | **12** letters, `correcthorsebatterystaple` |
| | EC-MK-11 | Only lower-case letters, 11 or fewer | Valid | `wrong`, **11** letters |

EC-MK-09 to EC-MK-11 split the word after the cue without overlap: the first class is checked first, the length decides only for words of lower-case letters. Recall comes first on purpose, so a long word that only describes a password is masked too (Section 4.3).

##### Accounts and access (UC-03, UC-04, UC-05)

| Input | Class ID | Class | Valid? | Representative / boundary values |
|---|---|---|---|---|
| Password at registration | EC-AC-01 | 8 characters or more | Valid | an 11-character password |
| | EC-AC-02 | Fewer than 8 characters | Invalid | **7** characters |
| E-mail at registration | EC-AC-03 | Not registered yet | Valid | `new@example.com` |
| | EC-AC-04 | Already registered | Invalid | the same address again |
| Login | EC-AC-05 | Right e-mail and password | Valid | — |
| | EC-AC-06 | Wrong password | Invalid | — |
| | EC-AC-07 | Unknown e-mail | Invalid | — |
| Access token | EC-AC-08 | Valid, in the header or the cookie | Valid | — |
| | EC-AC-09 | Missing | Invalid | — |
| | EC-AC-10 | Expired | Invalid | issued **31 min** ago (lifetime 30 min) |
| | EC-AC-11 | Forged, changed or not a token | Invalid | another key, one changed character, `garbage` |
| | EC-AC-12 | A refresh token used as an access token | Invalid | — |
| | EC-AC-13 | Of a user deleted since | Invalid | — |
| Refresh token | EC-AC-14 | Valid, younger than 7 days | Valid | issued **2 days** ago |
| User and meeting | EC-AC-15 | Owner, Member it is shared with, Admin | Valid | read and change |
| | EC-AC-16 | Viewer it is shared with | Valid for reading only | approve an item |
| | EC-AC-17 | Neither owner, nor shared with, nor Admin | Invalid | any meeting route |
| Role change | EC-AC-18 | Requested by an Admin | Valid | Member → Viewer |
| | EC-AC-19 | Requested by a Member or Viewer | Invalid | — |
| | EC-AC-20 | Would leave no Admin | Invalid | the last Admin demoted |

A stranger (EC-AC-17) and a missing meeting must get the same answer, so a meeting ID cannot be tested for existence (FR-44).

#### 2.3.2 Black Box Test Cases

Map each test case to its use case and flow in **Requirements Specification Section 3.4**. Test each class with at least one representative value. When isolating an invalid input, keep the other inputs valid.

##### Recording and speech input (UC-01)

| Test ID | Classes | Use case and flow | Input | Expected result | Test | Level |
|---|---|---|---|---|---|---|
| BB-SP-01 | EC-SP-01, 06, 08 | UC-01 main, 1–4 | 3-second MP4 | Accepted; 16 kHz mono audio | `test_probe_valid_recordings[mp4]`, `test_extract_audio_gives_16k_mono_wav[mp4]`, AC-11 | Unit, system |
| BB-SP-02 | EC-SP-02 | UC-01 main, 1–4 | 3-second MKV | As BB-SP-01 | the same tests, `[mkv]` | Unit |
| BB-SP-03 | EC-SP-03 | UC-01 main, 1–4 | 3-second WAV | As BB-SP-01 | the same tests, `[wav]` | Unit |
| BB-SP-04 | EC-SP-04 | UC-01 E1 | `minutes.pdf` | Rejected, names the format rule; nothing stored | `test_another_format_is_rejected_by_name_ac06`, `test_probe_rejects_non_media_files[pdf]` | Unit, integration |
| BB-SP-05 | EC-SP-05 | UC-01 E1 | Text named `.mp4`; HLS playlist | Rejected as a format error; the playlist's target is not read | `test_probe_rejects_non_media_files[fake_mp4]`, `test_probe_rejects_a_playlist` | Unit |
| BB-SP-06 | EC-SP-07 | UC-01 E1 | MP4 without sound | Rejected, says there is no audio | `test_probe_rejects_video_without_audio`, `test_a_recording_without_audio_is_rejected_with_its_own_message` | Unit, integration |
| BB-SP-07 | EC-SP-08, 11 | UC-01 main, 2 | 90 min and 1 GB exactly | Accepted | `test_limits_are_inclusive` | Unit |
| BB-SP-08 | EC-SP-09 | UC-01 E1 | 95-minute WAV | Rejected, names the duration rule | `test_probe_reports_long_duration_so_upload_can_reject_it`, `test_a_too_long_recording_is_rejected_ac06` | Unit, integration |
| BB-SP-09 | EC-SP-10 | UC-01 E1 | Duration missing, `N/A`, 0, -1 | Rejected, says the duration is not readable | `test_media_info_from_probe_requires_a_duration`, `test_an_unreadable_duration_is_a_duration_rejection` | Unit |
| BB-SP-10 | EC-SP-12 | UC-01 E1 | 1.2 GB MKV | Rejected, names the file size rule | `test_file_over_1_gb_is_rejected_naming_the_file_size_rule` | Unit |
| BB-SP-11 | EC-SP-13 | UC-01 main, 4 | No speaker count | The model decides the number | `test_local_without_hint_lets_pyannote_choose` | Unit |
| BB-SP-12 | EC-SP-14 | UC-01 main, 1 and 4 | Speaker count 1, 4, 20 in the form; 3 in the job | Accepted by the form; the number reaches the diarizer | Manual request to `POST /api/meetings`; `test_diarizing_gets_the_audio_and_the_speaker_count_hint` | Manual, integration |
| BB-SP-13 | EC-SP-15, 16, 17 | UC-01 E1 | Speaker count 0, -1, 21, `two`, `2.5` | `422`, names the speaker count field | Manual request to `POST /api/meetings` | Manual |
| BB-SP-14 | EC-SP-19 | UC-01 main, 4–7 | Recording without speech | Empty transcript, job `completed` | `test_cloud_recording_without_any_speech_gives_an_empty_transcript`, `test_an_empty_transcript_completes_without_items` | Unit, integration |
| BB-SP-15 | EC-SP-18, 20 | UC-01 main, 4 | Local mode, two speakers | Every segment has "Speaker 1" or "Speaker 2" | AC-12, `test_speakers_are_saved_and_linked_in_local_and_stub_mode_ac12` | System, integration |
| BB-SP-16 | EC-SP-21 | UC-01 A2 | Cloud mode, GPU service on | Segments have speakers | `test_cloud_with_remote_speakers_stores_them_and_shows_them_in_the_transcript` | Integration |
| BB-SP-17 | EC-SP-22 | UC-01 A2 | Cloud mode, GPU service not set | Segments without speakers, job `completed` | AC-43, `test_cloud_without_remote_speakers_stays_as_it_was_fr18` | System, integration |
| BB-SP-18 | EC-SP-22 | UC-01 A2 | Cloud mode, GPU service off | Groq transcribes; no speakers; no error | `test_the_cloud_takes_over`, `test_a_computer_that_is_off_means_no_speakers` | Unit |

In each invalid case only one input is wrong; the others are valid. The size and duration cases give the checking function the size and length directly, so no 1.2 GB file is needed. The 95-minute WAV of BB-SP-08 is a real file with a very low sample rate (about 6 MB).

##### Masking input (UC-01)

| Test ID | Classes | Use case and flow | Input | Expected result | Test | Level |
|---|---|---|---|---|---|---|
| BB-MK-01 | EC-MK-01 | UC-01 main, 5 | Clean sentences | Text unchanged, every count 0 | `test_clean_text_is_returned_unchanged_with_zero_counts`, `test_clean_sentences_next_to_each_other_get_no_new_mask` | Unit |
| BB-MK-02 | EC-MK-02 | UC-01 main, 5 | Each standard format | Its placeholder; each secret counted once | `test_standard_format_is_masked_with_its_placeholder`, `test_every_secret_in_a_sentence_is_masked_and_counted_once`, AC-14 | Unit, system |
| BB-MK-03 | EC-MK-03, 09 | UC-01 main, 5 | "the password is, hunter2", "token was = abcdef123456" | The value masked, the cue kept | `test_value_after_a_spoken_cue_is_masked`, `test_password_needs_a_digit_symbol_mixed_case_or_passphrase_length` | Unit |
| BB-MK-04 | EC-MK-04 | UC-01 main, 5 | "alice at example dot com", "s k dash …" | Masked without the words around it | `test_secret_in_spoken_form_is_masked`, `test_spoken_email_is_masked_without_the_words_around_it`, `test_key_with_a_spelled_out_prefix_is_masked` | Unit |
| BB-MK-05 | EC-MK-05 | UC-01 main, 5 | "The password is" / "hunter2" | Placeholder in the second segment | `test_secret_split_over_segments_is_masked`, `test_no_seeded_secret_is_left_wherever_its_sentence_is_split` | Unit |
| BB-MK-06 | EC-MK-06, 11 | UC-01 main, 5 | "the password is wrong", "the password, Furkan?" | Text unchanged | `test_short_ordinary_word_after_password_cue_stays_readable`, `test_comma_after_the_cue_keeps_ordinary_words`, `test_ordinary_words_in_the_next_segment_stay_readable` | Unit |
| BB-MK-07 | EC-MK-07 | UC-02 main, 3 (an edit is masked again) | Text with placeholders | Unchanged; masking twice changes nothing | `test_placeholders_after_a_cue_are_left_alone`, `test_masking_twice_changes_nothing_more`, AC-39 | Unit, system |
| BB-MK-08 | EC-MK-08 | UC-01 main, 5 | "h u n t e r 2" | **Not** masked: known limit | `test_known_limit_a_value_spelled_letter_by_letter_is_not_masked` | Unit |
| BB-MK-09 | EC-MK-10, 11 | UC-01 main, 5 | 11 and 12 lower-case letters after the cue | 11 stays, 12 is masked | Manual call of `mask_text`, 2026-12-24 | Manual |

##### Accounts and access (UC-03, UC-04, UC-05)

| Test ID | Classes | Use case and flow | Input | Expected result | Test | Level |
|---|---|---|---|---|---|---|
| BB-AC-01 | EC-AC-01, 03 | UC-04 main, 1–2 | New e-mail, valid password | `201`, role Member | `test_register_creates_a_member_ac44`, AC-44 | Integration, system |
| BB-AC-02 | EC-AC-02 | UC-04 E1 | 7-character password | Refused; no account created | `test_short_password_is_refused_and_no_account_is_created_ac38`, AC-38 | Integration, system |
| BB-AC-03 | EC-AC-04 | UC-04 main, 2 | Registered e-mail | Refused | `test_registering_an_existing_email_is_refused` | Integration |
| BB-AC-04 | EC-AC-05 | UC-04 main, 3–4 | Right e-mail and password | Both tokens; httpOnly cookies | `test_login_issues_tokens_and_sets_httponly_cookies_ac01`, AC-01 | Integration, system |
| BB-AC-05 | EC-AC-06, 07 | UC-04 E2 | Wrong password; unknown e-mail | The same answer for both; no token | `test_wrong_password_and_unknown_email_get_the_same_answer_ac37`, AC-37 | Integration, system |
| BB-AC-06 | EC-AC-08 | UC-04 main, 4 | Bearer header; cookie | Both accepted | `test_me_accepts_a_bearer_header_or_the_cookie` | Integration |
| BB-AC-07 | EC-AC-09 … 12 | UC-04 E3 | Missing, expired, forged, refresh token | `401` | `test_requests_without_a_valid_access_token_get_401_ac02`, `test_expired_access_token_is_rejected`, `test_forged_tampered_and_garbage_tokens_are_rejected`, `test_a_token_cannot_be_used_as_the_other_type`, AC-02 | Unit, integration, system |
| BB-AC-08 | EC-AC-13 | UC-04 E3 | Token of a deleted user | `401` | `test_token_of_a_deleted_user_is_rejected` | Integration |
| BB-AC-09 | EC-AC-14 | UC-04 A2 | Refresh token from 2 days ago | A new access token | `test_refresh_token_from_two_days_ago_gives_a_new_access_token_ac50`, AC-50 | Integration, system |
| BB-AC-10 | EC-AC-15 | UC-03 main, 2 | Owner, shared Member, Admin | Read and change allowed | `test_owner_shared_user_and_admin_can_read`, `test_write_access`, AC-31, AC-33 | Security, system |
| BB-AC-11 | EC-AC-16 | UC-03 main, 2; UC-02 E1 | Shared Viewer approves an item | `403` | `test_write_access`, `test_a_viewer_reads_a_shared_meeting_but_changes_nothing`, AC-03 | Security, system |
| BB-AC-12 | EC-AC-17 | UC-03 E1 | Stranger opens a meeting | `404`, the same as for a missing ID | `test_someone_elses_meeting_looks_like_it_does_not_exist_ac30`, `test_a_strangers_meeting_looks_like_a_missing_one`, AC-30 | Security, system |
| BB-AC-13 | EC-AC-18 | UC-05 main, 1–2; A1 | Admin makes a Member a Viewer | Stored; the next request uses the new role | `test_an_admin_changes_a_member_to_viewer_ac45`, `test_role_change_applies_to_the_next_request` | Integration |
| BB-AC-14 | EC-AC-19 | UC-05 E1 | Member changes a role | `403`; role unchanged | `test_a_member_cannot_change_a_role_ac45`, AC-45 | Integration, system |
| BB-AC-15 | EC-AC-20 | UC-05 main, 2 | Demote the last Admin | `409`; role unchanged | `test_the_last_admin_cannot_be_demoted` | Integration |

In each invalid case only one input is wrong. BB-MK-09 has no automated test for the exact 11/12 boundary yet; the automated passphrase case uses a 25-letter word.

### 2.4 White Box Testing

#### 2.4.1 Source Code Structure

List the packages, modules, classes, and functions in the build under test. Map them to the design components and identify the logic that needs verification.

##### Speech pipeline (CMP-05)

| Module | Main functions | Logic that needs verification |
|---|---|---|
| `app/pipeline/preprocess.py` | `probe`, `extract_audio`, `split_wav`, `compress_audio` | Accepted formats, reading the duration, exact chunk borders, FFmpeg limited to local files |
| `app/pipeline/speech.py` | `cut_gaps`, `CutAudio.original_ms` | Which gaps are cut; times put back where they were |
| `app/pipeline/transcribe.py` | `transcribe`, `merge_short_segments` | Choice of backend, retry rules, invented text, merging, fallback to Groq |
| `app/pipeline/diarize.py` | `diarize`, `run_remote_job` | Choice of backend, speaker hint, retry and time limits, broken answers |
| `app/pipeline/align.py` | `assign_speakers` | Largest overlap, gaps, splitting between two speakers, label order |
| `scripts/diarize_server.py` | Job API of the GPU computer | One job at a time, token, limits, deletion |
| `scripts/benchmark.py` | WER, DER, speaker attribution | The measurement itself must be right |

##### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

| Module | Main functions | Logic that needs verification |
|---|---|---|
| `app/pipeline/masking.py` | `mask_text`, `mask_texts`, `_find_spans`, `_resolve_overlaps`, `_looks_like_password` | Each detector; which detection wins when two overlap; counts; masking twice changes nothing; secrets over two segments |
| `app/core/security.py` | `hash_password`, `verify_password`, `create_access_token`, `create_refresh_token`, `decode_token` | Salted one-way hash; long passwords; lifetimes; token type; forged tokens |
| `app/core/crypto.py` | `encrypt`, `decrypt` | The key comes only from the settings; no fallback key; changed ciphertext is refused |
| `app/api/deps.py` | `get_current_user`, `require_role`, `get_meeting_for_user`, `require_owner_or_admin` | Header or cookie; `404` before `403`; Viewers do not write |
| `app/api/auth.py`, `users.py`, `shares.py` | Register, login, refresh, logout, me; users and roles; shares | Status codes, cookies, the last Admin, sharing rules |
| `app/api/upload_guard.py` | `UploadGuard` | Refusal before the body is read |
| `app/db/models/`, `app/db/migrations/` | Tables, constraints, the migration | Names as in CONTRACTS §1; cascades; check constraints |
| `app/db/create_admin.py` | `create_admin`, `main` | First Admin; password rule; the password is never printed |
| `app/templates/partials/review.html`, `app/static/js/review.js` | Review tab (UI-06) | Buttons per state and role; an edit sends only changed fields; API text is never parsed as HTML |

#### 2.4.2 Unit Tests and Required Mocks

List **every unit test** and link it to the source artifact it exercises.

[Explain why each dependency is replaced and how the test isolates the code under examination. If no mocks are required, explain why.]

##### Speech pipeline (CMP-05)

The table groups the tests by file; Appendix A lists every test function by name. "Functions / cases" differ because one function can run with several inputs.

| Test ID | Test file (`tests/unit/`) | Source | What is checked | Functions / cases | Replaced by a fake |
|---|---|---|---|---:|---|
| UNIT-SP-01 | `test_preprocess.py` | `preprocess.py` | Format, duration and audio-track checks; 16 kHz mono output; chunk offsets; FFmpeg input limits | 34 / 50 | None for the FFmpeg cases (real FFmpeg, 3-second files made by the test); `_run` in 2 cases, to read the command line |
| UNIT-SP-02 | `test_speech.py` | `speech.py` | Finding and cutting long gaps; mapping times back | 11 / 13 | Speech detector output (`_speech_probs`), except 4 cases that run the real detector |
| UNIT-SP-03 | `test_transcribe.py` | `transcribe.py` | Stub, cloud and local transcription; retries; dropping invented text; merging short segments | 57 / 93 | Groq (HTTP answers with `respx`), `WhisperModel`, `_sleep` |
| UNIT-SP-04 | `test_remote_transcribe.py` | `transcribe.py` (remote service) | Transcript from the GPU computer; fallback to Groq | 14 / 29 | The GPU service and Groq (HTTP), audio compression, the clock |
| UNIT-SP-05 | `test_diarize.py` | `diarize.py` | Stub and local diarization; speaker hint; telemetry off; clear errors | 19 / 22 | pyannote `Pipeline` (fakes for the 3.x and 4.x API), `torch` |
| UNIT-SP-06 | `test_remote_diarize.py` | `diarize.py` (remote service) | Upload, polling, retries, time limits, broken answers | 22 / 57 | The GPU service (HTTP), audio compression, the clock |
| UNIT-SP-07 | `test_align.py` | `align.py` | Speaker of each segment; splitting where the speaker changes; label numbering | 26 / 26 | None: pure function |
| UNIT-SP-08 | `test_pipeline_stub.py` | `transcribe`, `diarize`, `align` | The stub stages fit together | 1 / 1 | None: stub mode |
| UNIT-SP-09 | `test_diarization_settings.py` | `app/core/config.py` | Remote service settings; secrets never shown | 11 / 28 | None |
| UNIT-SP-10 | `test_diarize_server.py` | `scripts/diarize_server.py` | Job queue, token, size limits, deletion of audio on the GPU computer | 37 / 121 | The two models; the web server in the start tests |
| UNIT-SP-11 | `test_local_offline.py` | Local mode as a whole | No connection leaves the computer (NFR-05) | 5 / 5 | Models in 1 case; network calls are blocked and recorded |
| UNIT-SP-12 | `test_benchmark.py` | `scripts/benchmark.py` | WER, DER and speaker attribution are calculated correctly | 29 / 37 | Models (stub mode) |
| **Total** | | | | **266 / 482** | |

**Why these parts are replaced:**
- **Models (faster-whisper, pyannote):** they need large downloads and are slow, and their output can change between versions. The fakes return fixed segments, so the tests check our code around the model.
- **Groq and the GPU service:** a test must not need a key, cost quota or fail because of the network. Fake HTTP answers also make errors possible that are hard to cause on purpose, such as `429`, a cut upload or an answer that is not JSON.
- **Clock and waiting:** retries wait for seconds or minutes. The tests record the waiting times instead of waiting.
- **Not replaced:** FFmpeg runs for real in the preprocessing tests, and the speech detector in 4 cases, because the code depends on how they really behave. `align.py` needs no mock: it takes data and returns data.

##### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

Appendix B lists every test function by name.

| Test ID | Test file (`tests/`) | Source | What is checked | Functions / cases | Replaced by a fake |
|---|---|---|---|---:|---|
| UNIT-MK-01 | `unit/test_masking.py` | `masking.py` | Every detector, overlaps, counts, split segments, known limits, speed, NFR-03 on the seeded set | 36 / 140 | None: pure function |
| UNIT-AC-01 | `unit/test_security.py` | `security.py` | Hashing, token lifetimes and types, forged tokens, missing key | 11 / 12 | The clock, to make tokens issued in the past |
| UNIT-AC-02 | `unit/test_crypto.py` | `crypto.py` | Round trip, wrong or missing key, changed ciphertext, nothing logged | 12 / 13 | None: the key is set in the settings |
| UNIT-AC-03 | `unit/test_upload_guard.py` | `upload_guard.py` | Bytes read before a refusal; login and size checks | 10 / 17 | `get_current_user` in 1 test function, for the endpoint behind the guard |
| UNIT-DB-01 | `unit/test_models.py` | `app/db/models/` | Tables, columns, keys, cascades and constraints as in the contract | 15 / 44 | None: reads the SQLAlchemy metadata |
| UNIT-DB-02 | `unit/test_migrations.py` | `app/db/migrations/`, `alembic.ini` | One head, shared metadata, no database URL in the file | 4 / 4 | None: reads the files |
| UNIT-DB-03 | `unit/test_create_admin.py` | `create_admin.py` | Input checks of the first-Admin script | 5 / 5 | The database step and the password prompt |
| UNIT-RV-01 | `unit/test_review_page.py` | `review.html`, `review.js` | Lists, buttons per state and role, edits, assignee search, export summary | 18 / 43 | The browser: the rules without page access run in Node |
| **Total (unit)** | | | | **111 / 278** | |
| IT-AC-01 | `integration/test_auth_api.py` | `auth.py`, `deps.py` | Register, login, cookies, refresh, logout, role read on every request | 15 / 15 | None: PostgreSQL |
| IT-AC-02 | `integration/test_users_api.py` | `users.py` | User list and role change by Admins only; the last Admin | 6 / 6 | None: PostgreSQL |
| IT-DB-01 | `integration/test_db_constraints.py` | models, migration | Every unique key, check constraint and cascade in PostgreSQL | 21 / 22 | None: PostgreSQL |
| IT-DB-02 | `integration/test_migrations.py` | migration | Upgrade, downgrade, upgrade again; the migration matches the models | 3 / 3 | None: PostgreSQL |
| IT-DB-03 | `integration/test_create_admin.py` | `create_admin.py` | The first Admin is created with a hashed password; an existing account is left as it is | 2 / 3 | None: PostgreSQL |
| **Total (integration)** | | | | **47 / 49** | |

**Why these parts are replaced:**
- **The clock:** an expired token has to be made in the past without waiting 30 minutes.
- **The database step and the password prompt** in the first-Admin unit tests: they check only the input rules; IT-DB-03 runs the same script against PostgreSQL.
- **The browser:** the page rules are plain functions in `review.js`, so Node runs them without a browser. The page as a whole was checked in a headless browser against a fake of the API during WBS-9.2; that check was not repeated on this build.
- **Not replaced:** masking, hashing, encryption and the database. Masking is pure, and the other three are exactly what has to be trusted, so the tests use the real libraries and PostgreSQL, never SQLite.

#### 2.4.3 Testing Tools

##### Speech pipeline (CMP-05)

| Tool | Version | Used for |
|---|---|---|
| pytest, pytest-cov | 9.2.0, 7.1.0 | Running tests, line coverage |
| respx, httpx | 0.23.1, 0.29.0 | Fake HTTP answers of Groq and the GPU service |
| FFmpeg | 9.1 | Making test files, real extraction |
| jiwer | 4.0.0 | Word error rate (WER) |
| pyannote.metrics | 4.3.0 | Diarization error rate (DER) |
| `scripts/benchmark.py` | — | Runs the real pipeline on AMI meetings and writes the report |

##### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

| Tool | Version | Used for |
|---|---|---|
| pytest, pytest-cov, pytest-asyncio | 9.2.0, 7.1.0, 1.5.0 | Running tests, statement coverage, async tests |
| httpx | 0.29.0 | Requests to the app without a server (`ASGITransport`) |
| PostgreSQL | 16.16 | Integration and security tests (Docker Compose, database `epilogos_test`) |
| SQLAlchemy, asyncpg, Alembic | 2.1.10, 0.32.0, 1.20.1 | Database access and the migration under test |
| bcrypt, PyJWT, cryptography | 5.1.0, 2.15.1, 51.0.1 | The real hashing, tokens and Fernet encryption under test |
| Node | 26.15.1 | The rules of the review page |
| pytest-bdd | 9.0.1 | The Gherkin scenarios (WBS-12.3) |

---

## 3. Additional Tests (Plan)

For each applicable test type, describe the cases, tools, setup, and pass criteria. If a test type does not apply, write **Not applicable** and explain why.

### 3.1 Security Testing

#### Speech pipeline (CMP-05)

| Test ID | Case | Setup | Pass criterion |
|---|---|---|---|
| SEC-SP-01 | Local mode sends nothing out (NFR-05) | Real faster-whisper and pyannote in a separate process, models already downloaded, `HF_HUB_OFFLINE=1`; every connection attempt is recorded | No connection outside the computer |
| SEC-SP-02 | A crafted upload cannot make FFmpeg open other files or URLs | HLS playlist that points to another local file | Rejected; no output file |
| SEC-SP-03 | The GPU service refuses requests without the token | Every route except `/health`, with a missing or wrong token | `401`; the upload is not read |

#### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

| Test ID | Case | Setup | Pass criterion |
|---|---|---|---|
| SEC-AC-01 | Every API route needs a login (FR-06) | The routes are read from the app itself, so a new route is tested without changing the test; only register, login, refresh and logout are public | `401` without a valid access token |
| SEC-AC-02 | Admin routes refuse other roles (FR-03, FR-04, FR-06) | The Admin-only routes, called by a Member and a Viewer | `403` |
| SEC-AC-03 | Another user's meeting looks like a missing one (FR-44, NFR-18) | Every route with a meeting or item ID, called by a user without access | `404`, the same as for a random ID |
| SEC-AC-04 | A Viewer reads a shared meeting but changes nothing (FR-05) | Every write route of a meeting shared with a Viewer; the upload | `403`; reading works |
| SEC-AC-05 | Sharing rules (FR-41) | Owner, shared users, Admin and a stranger; sharing and unsharing | Only the owner and Admins manage shares; unsharing removes access at once |
| SEC-AC-06 | The Jira token is never in plain text (FR-30, NFR-02) | The token is saved through the API | Not in the row (as text or hex), not in any answer, not in any log record at DEBUG level |
| SEC-AC-07 | An upload is refused before its body is read (FR-07, FR-08) | `POST /api/meetings` without a login, with a forged token, with a declared size over the limit | `401` or `413`; the app reads at most the first chunk |
| SEC-MK-01 | No secret is left after a full job (FR-20, FR-21, NFR-02, NFR-04) | 10 spoken secrets go through the real stages, the review API and the export; FFmpeg, speech-to-text, the LLM and Jira are fakes | None of the 10 values in any row of any table, any log record, the LLM request or the Jira issue |
| SEC-MK-02 | The same after a real cloud run | One meeting through Groq and Jira Cloud; then every text value of every table and the worker log is masked again | Masking again changes nothing: it is idempotent, so any change is a secret that was stored |

### 3.2 Performance Testing

#### Speech quality and speed (NFR-14, NFR-07)

**Data:** three meetings of the AMI corpus (ES2004a, IS1009a, ES2004c; 70 minutes, four speakers each, headset mix) and one 90-minute recording joined from AMI meetings, the longest length we accept.
**Tool:** `scripts/benchmark.py`, which runs the same functions as the worker with the real models. All runs use the GPU, and no other model runs on it at the same time. One extra WER run uses the CPU, the default device.

| Test ID | Case | Pass criterion |
|---|---|---|
| PERF-SP-01 | WER on the three meetings, default model (`small`) | ≤ 25 % |
| PERF-SP-02 | DER on the three meetings, number of speakers given | ≤ 30 % |
| PERF-SP-03 | DER on the three meetings, number of speakers **not** given | ≤ 30 % |
| PERF-SP-04 | WER and DER on the 90-minute recording, default model (`small`) | ≤ 25 % and ≤ 30 % |
| PERF-SP-05 | WER with `large-v3`, the model of the GPU service | ≤ 25 % |
| PERF-SP-06 | WER and DER on the 90-minute recording, `large-v3` | ≤ 25 % and ≤ 30 % |
| PERF-SP-07 | Speech processing time on the GPU, slower model (`large-v3`) | Well below the length of the recording, so that extraction also fits into NFR-07 (30-minute meeting in ≤ 30 min) |

- **WER** = (wrong + missing + added words) ÷ words in the reference. Case, punctuation, fillers (um, uh, hmm) and spellings such as *gonna* are made equal first. "WER strict" only ignores case and punctuation. The target is checked with the first one.
- **DER** = share of speech time given to the wrong speaker, missed, or marked although nobody spoke. Borders have a tolerance of 0.25 s, and overlapping speech is scored.
- Totals are calculated from all words or all seconds together, not as an average of the meetings.

#### Masking speed (NFR-07)

Masking runs on every segment of every meeting, so it must not slow a job down, also for text that makes regular expressions slow. The cases use the seeded set, repeated.

| Test ID | Case | Pass criterion |
|---|---|---|
| PERF-MK-01 | One long text: the seeded set 40 times (243,760 characters) | < 2 s |
| PERF-MK-02 | 2,080 segments (more than a 90-minute meeting, half of them with a secret) through `mask_texts` | < 4 s |
| PERF-MK-03 | 20,000 detections for the overlap check (before #82 it compared every pair) | < 2 s |
| PERF-MK-04 | Six repetitive texts that slow a backtracking pattern down, e.g. "a dot " 20,000 times | < 2 s each |

### 3.3 Load/Stress Testing

### 3.4 User Acceptance Testing

---

## 4. Test Results

### 4.1 Implementation Summary and Test Coverage

**Build:** [Version or commit identifier]  
**Test environment:** [Platform, configuration, dependency versions, and data set]  
**Execution period and tester(s):** [Dates and names]

Count each distinct test ID once using its latest status for the reported build. A test is **implemented** when its automated code or executable manual procedure is ready. Count blocked tests separately from tests that were simply not run. Do not count unimplemented cases as executed.

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration | [#] | [#] | [#] | [#] | [#] | [#] |
| Black box | [#] | [#] | [#] | [#] | [#] | [#] |
| Unit | [#] | [#] | [#] | [#] | [#] | [#] |
| Additional tests | [#] | [#] | [#] | [#] | [#] | [#] |
| **Total** | [#] | [#] | [#] | [#] | [#] | [#] |

**Coverage method:** Choose **one** of the following options and remove the unused subsection. Report the numerator, denominator, and percentage. If the denominator is zero, report **N/A** and explain why. A coverage percentage measures what was exercised, not how many tests passed.

#### Option 1 — Code Coverage Using a Test Tool

**Tool, version, and command:** [Tool and reproducible command]  
**Metric and scope:** [Select one metric, such as line or branch coverage. Identify included packages and justify exclusions.]

**Code coverage (%) = covered items ÷ total measurable items × 100**

[Insert the coverage tool's report as a figure or table. Calculate overall coverage from totals, not the average of package percentages.]

#### Option 2 — Use Case Path Coverage

List every distinct main, alternative, and exception path from the Requirements Specification, including paths with no test. Define the step sequence for each path and state how repeated steps are handled.

**Path coverage (%) = distinct paths exercised ÷ all defined paths × 100**

**Calculation:** [Number of distinct paths exercised] ÷ [Total number of defined paths] × 100 = [Coverage]%

[Count each path once even if several tests exercise it. Mark it covered only when execution evidence shows the path was exercised. Identify uncovered paths and explain why they were missed.]

#### Speech pipeline (CMP-05)

**Build:** `c553e35` (`project-template`, 2026-12-23)  
**Test environment:** unit tests and quality measurement on Windows 11, Python 3.11.18, FFmpeg 9.1, Furkan's GPU; integration and system tests in CI (GitHub Actions, PostgreSQL 16)  
**Execution period and tester:** 2026-12-24, Furkan Kural; CI run [51417889788](https://github.com/ilkebaydar/epilogos/actions/runs/51417889788) of 2026-12-23

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration (IT-SP) | 7 | 7 | 7 | 0 | 0 | 0 |
| Black box (BB-SP) | 18 | 18 | 18 | 0 | 0 | 0 |
| Unit (UNIT-SP, cases) | 482 | 482 | 482 | 0 | 0 | 0 |
| Additional (SEC-SP, PERF-SP) | 10 | 10 | 9 | 1 | 0 | 0 |

The black box cases are mostly checked by the automated tests named in Section 2.3.2, so these rows must not be added together. In CI, 10 unit tests are skipped because the benchmark packages and the models are not installed there; they were run on the test computer.

**Line coverage of the speech pipeline** (`pytest --cov=app.pipeline --cov=scripts`, unit tests only):

| Module | Lines | Not covered | Coverage |
|---|---:|---:|---:|
| `preprocess.py` | 119 | 6 | 95 % |
| `speech.py` | 96 | 1 | 99 % |
| `transcribe.py` | 284 | 6 | 98 % |
| `diarize.py` | 251 | 5 | 98 % |
| `align.py` | 63 | 0 | 100 % |
| `types.py` | 24 | 0 | 100 % |
| **Total** | **837** | **18** | **97.8 %** |

`scripts/diarize_server.py` has 98 % (321 of 328 lines) and `scripts/benchmark.py` 93 % (371 of 399). They are not part of the backend package, so they are listed apart.

#### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

**Build:** `7b224dc` (`project-template`, 2026-12-24)
**Test environment:** macOS 27.0.1 on Apple M1, Python 3.13.0, PostgreSQL 16.16 in Docker, Node 26.15.1; CI run [51460790174](https://github.com/ilkebaydar/epilogos/actions/runs/51460790174) on the same commit (GitHub Actions, Python 3.11, PostgreSQL 16, FFmpeg)
**Execution period and tester:** 2026-12-24, Abdul Akhundzada

| Test group | Planned | Implemented | Passed | Failed | Blocked | Not run |
|---|---:|---:|---:|---:|---:|---:|
| Integration (IT-AC, IT-DB; 49 cases) | 5 | 5 | 5 | 0 | 0 | 0 |
| Black box (BB-MK, BB-AC) | 24 | 24 | 24 | 0 | 0 | 0 |
| Unit (UNIT-MK, UNIT-AC, UNIT-DB, UNIT-RV; cases) | 278 | 278 | 278 | 0 | 0 | 0 |
| Additional (SEC-AC, SEC-MK, PERF-MK) | 13 | 12 | 12 | 0 | 0 | 1 |

The black box cases are checked by the tests named in Section 2.3.2, so the rows must not be added together. SEC-MK-02 needs a real cloud run and has not been run yet. The project uses Python 3.11; this machine has 3.13, and CI ran the same tests on 3.11 (passed).

**Statement coverage of these modules** (`pytest --cov=<module>` for each module below, over the 17 test files of Section 2.4.2 and Section 3.1):

| Module | Statements | Not covered | Coverage |
|---|---:|---:|---:|
| `pipeline/masking.py` | 130 | 0 | 100 % |
| `core/security.py` | 47 | 0 | 100 % |
| `core/crypto.py` | 20 | 0 | 100 % |
| `api/deps.py` | 57 | 0 | 100 % |
| `api/auth.py` | 70 | 4 | 94 % |
| `api/users.py` | 27 | 0 | 100 % |
| `api/shares.py` | 42 | 0 | 100 % |
| `api/upload_guard.py` | 27 | 0 | 100 % |
| `db/models/` (9 files) | 225 | 2 | 99 % |
| `db/create_admin.py` | 50 | 5 | 90 % |
| `schemas/auth.py` | 49 | 0 | 100 % |
| **Total** | **744** | **11** | **98.5 %** |

Not covered: in `auth.py`, two registrations of the same e-mail at the same moment (lines 95–97) and a refresh token of a user deleted after it was issued (line 136; the same case for an access token is tested); in `create_admin.py`, the command-line wrapper (lines 49–52, 88), whose function is tested; in the models, two `__repr__` methods that exist only to keep the token and the password hash out of logs. The migration is checked by running it (IT-DB-02), not by coverage. `review.js` runs in Node, so pytest-cov does not measure it. For the whole backend CI measured 98.41 % on this commit (NFR-16: ≥ 70 %).

### 4.2 Test Execution Results

Record the observed outcome of each test. Reference the planned case rather than rewriting the procedure. Retain separate run IDs for retests and use only the latest applicable result in Section 4.1.

| Run ID | Test ID | Expected result | Actual result | Status | Evidence / defect ID |
|---|---|---|---|---|---|
| RUN-01 | [IT-##] | [Expected data or state] | [Observed data or state] | [Passed / Failed / Blocked / Not run] | [Log, screenshot, or issue] |
| RUN-02 | [BB-##] | [Expected response] | [Observed response] | [Status] | [Evidence] |
| RUN-03 | [UNIT-##] | [Expected assertion] | [Observed result] | [Status] | [Test runner output] |

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| [Issue ID] | [Test IDs] | [Difference from expected behavior or reason blocked] | [Fix or next action] | [Build and run ID] | [Open / Resolved / Pending retest] |

[Summarize failures and outstanding risks. Explain any tests that could not be executed and how this limits the conclusions.]

#### Speech pipeline (CMP-05)

| Run ID | Test ID | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|
| RUN-SP-01 | UNIT-SP-01 … 12 | All cases pass | 482 of 482 cases passed | Passed | pytest output, 2026-12-24 |
| RUN-SP-02 | IT-SP-01 | Speakers saved, every segment linked | As expected | Passed | `test_speakers_are_saved_and_linked_in_local_and_stub_mode_ac12`, CI run 51417889788 |
| RUN-SP-03 | IT-SP-02 | The hint reaches the diarizer | As expected | Passed | `test_diarizing_gets_the_audio_and_the_speaker_count_hint`, CI run 51417889788 |
| RUN-SP-04 | IT-SP-03 | Chunks used, offsets kept, no speakers | As expected | Passed | `test_a_cloud_job_chunks_the_audio_and_has_no_speakers_fr18`, CI run 51417889788 |
| RUN-SP-05 | IT-SP-04 | Speakers from the GPU service shown in the transcript | As expected | Passed | `test_cloud_with_remote_speakers_stores_them_and_shows_them_in_the_transcript`, CI run 51417889788 |
| RUN-SP-06 | IT-SP-05 | No speakers, job completed | As expected | Passed | `test_cloud_without_remote_speakers_stays_as_it_was_fr18`, CI run 51417889788 |
| RUN-SP-07 | IT-SP-06 | Job completed, nothing stored | As expected | Passed | `test_an_empty_transcript_completes_without_items`, CI run 51417889788 |
| RUN-SP-08 | IT-SP-07 | 16 kHz mono WAV stored | As expected | Passed | `test_preprocessing_with_the_real_ffmpeg`, CI run 51417889788 |
| RUN-SP-09 | BB-SP-01 … 11, 14 … 18 | See Section 2.3.2 | As expected | Passed | The tests named there; pytest output and CI run 51417889788 |
| RUN-SP-10 | BB-SP-12 | 1, 4 and 20 are accepted; the job passes the number on | Accepted by the form check; 3 reached the diarizer | Passed | Manual requests, 2026-12-24; IT-SP-02 |
| RUN-SP-11 | BB-SP-13 | `422` that names the field | `422` for 0, -1, 21, `two` and `2.5` | Passed | Manual requests, 2026-12-24 |

BB-SP-12 and BB-SP-13 have no automated test for the upload form yet. The GPU service has one for the same limits (`test_the_hint_is_1_to_20`).

#### Masking, access control and data (CMP-02, CMP-06, CMP-09, UI-06)

| Run ID | Test ID | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|
| RUN-MA-01 | UNIT-MK-01 … UNIT-RV-01 | All cases pass | 278 of 278 cases passed | Passed | pytest output, 2026-12-24 |
| RUN-MA-02 | IT-AC-01 … IT-DB-03 | All cases pass | 49 of 49 cases passed | Passed | pytest with PostgreSQL 16, 2026-12-24 |
| RUN-MA-03 | BB-MK-01 … 08, BB-AC-01 … 15 | See Section 2.3.2 | As expected | Passed | The tests named there, in RUN-MA-01 and RUN-MA-02 |
| RUN-MA-04 | BB-MK-09 | 11 letters stay, 12 are masked | `abcdefghijk` stays, `abcdefghijkl` becomes `[password masked]` | Passed | Manual call, 2026-12-24 |
| RUN-MA-05 | AC-01–AC-04, AC-22, AC-30–AC-33, AC-37, AC-38, AC-44, AC-45, AC-50 | The scenarios pass | 14 of 14 passed | Passed | pytest-bdd, 2026-12-24 |
| RUN-MA-06 | AC-14, AC-15, AC-39 | The scenarios pass | Skipped on this machine (no FFmpeg); passed in CI | Passed | CI run 51460790174: 59 acceptance and end-to-end tests passed, none skipped |

**Failures, blockers, and retests:**

| Defect / issue ID | Affected test ID(s) | Observed problem and impact | Corrective action | Retest build / run | Current status |
|---|---|---|---|---|---|
| D1 (PR #89, row 3a; issue #58) | SEC-MK-02 | In the end-to-end cloud run of 2026-12-19 (build `dad82a5`) an e-mail address and a password, as Whisper wrote them ("… at … dot …", "the password is, …"), were stored unmasked and sent to the LLM. Severity: High (privacy) | Spoken forms masked (#72); secrets over two segments masked (#82); the seeded set extended; BB-MK-04 and BB-MK-05 added | `7b224dc`: RUN-MA-01, RUN-MA-07, SEC-MK-01 passed. The real cloud run has not been repeated | Fixed; real-run retest pending (SEC-MK-02) |
| CI speed failure (#82) | PERF-MK-03 | The overlap check compared every pair of detections, so a speed test failed at random in CI | Only the neighbours are compared now; a new test compares the result with the all-pairs version on 3,000 random cases | `7b224dc`: RUN-MA-10 | Resolved |

The automated tests show that the known forms of secrets are masked and that no route opens a meeting to the wrong user. Two limits remain: the seeded set was written by the developer of the masking rules, so it shows coverage of the known forms, not of every real secret; and the real cloud run that found D1 has not been repeated with the fix (SEC-MK-02).

### 4.3 Additional Test Results

Report the results of each applicable test planned in Section 3. Use the same test and run IDs as in Section 4.2. Compare measured values or observed behavior with the original criteria. Do not count these tests twice in Section 4.1.

#### Speech quality and speed (CMP-05)

Models: faster-whisper 1.2.1 (`small` is the default, `large-v3` runs on the GPU service) and pyannote `speaker-diarization-3.1`. Measured on 2026-12-24 with build `c553e35`.

| Run ID | Test ID | Criterion | Result | Status |
|---|---|---|---|---|
| RUN-SP-12 | PERF-SP-01 | WER ≤ 25 % | 23.0 % on the GPU (24.1 % on the CPU) | Passed |
| RUN-SP-13 | PERF-SP-02 | DER ≤ 30 % | 13.9 % | Passed |
| RUN-SP-14 | PERF-SP-03 | DER ≤ 30 % | 13.9 % | Passed |
| RUN-SP-15 | PERF-SP-04 | WER ≤ 25 %, DER ≤ 30 % | WER 27.0 %, DER 13.9 % | **Failed** |
| RUN-SP-16 | PERF-SP-05 | WER ≤ 25 % | 22.2 % | Passed |
| RUN-SP-17 | PERF-SP-06 | WER ≤ 25 %, DER ≤ 30 % | WER 23.5 %, DER 13.9 % | Passed |
| RUN-SP-18 | PERF-SP-07 | Well below 30 min | 1.7 min for a 30-minute meeting (speech stages only) | Passed |
| RUN-SP-19 | SEC-SP-01 | No outside connection | No connection attempt, telemetry off (5 of 5 cases) | Passed |
| RUN-SP-20 | SEC-SP-02 | Playlist rejected | Rejected, no output file | Passed |
| RUN-SP-21 | SEC-SP-03 | `401` without the token | `401` on 7 routes with 10 wrong headers each; upload not read | Passed |

**Default model (`small`, GPU, number of speakers given):**

| Meeting | Length (min) | WER | WER strict | DER | Words given to the right speaker | STT time (s) | Diarization time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| ES2004a | 17.5 | 23.9 % | 29.0 % | 17.0 % | 97.9 % | 21 | 16 |
| IS1009a | 14.0 | 24.6 % | 29.4 % | 17.6 % | 95.5 % | 15 | 13 |
| ES2004c | 38.9 | 22.3 % | 25.7 % | 11.6 % | 97.3 % | 52 | 36 |
| **Total** | 70.4 | **23.0 %** | 27.1 % | **13.9 %** | 97.1 % | 88 | 65 |

**Model of the GPU service (`large-v3`, GPU, number of speakers given):**

| Meeting | Length (min) | WER | WER strict | DER | Words given to the right speaker | STT time (s) | Diarization time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| ES2004a | 17.5 | 23.5 % | 28.5 % | 17.0 % | 97.2 % | 40 | 16 |
| IS1009a | 14.0 | 22.3 % | 27.2 % | 17.6 % | 95.1 % | 28 | 13 |
| ES2004c | 38.9 | 21.6 % | 25.0 % | 11.6 % | 97.3 % | 110 | 36 |
| **Total** | 70.4 | **22.2 %** | 26.1 % | **13.9 %** | 96.9 % | 178 | 66 |

**90-minute recording, first with `small`, then with `large-v3` (GPU, number of speakers given):**

| Meeting | Length (min) | WER | WER strict | DER | Words given to the right speaker | STT time (s) | Diarization time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|
| long90 | 89.9 | 27.0 % | 30.6 % | 13.9 % | 97.9 % | 99 | 84 |
| long90 | 89.9 | 23.5 % | 27.3 % | 13.9 % | 97.3 % | 228 | 88 |

**What the results mean:**
- **The 90-minute recording misses the WER target with the default model** (27.0 %, target 25 %). Speaker labels are still good (DER 13.9 %). With `large-v3`, the model of the GPU service, it meets the target (23.5 %). For long recordings `LOCAL_WHISPER_MODEL=large-v3` is the better choice.
- **All three normal meetings are within the WER target on the GPU, but the margin is small:** 23.0 % with the default model. On the CPU it is 24.1 % in total, and ES2004a alone is above the limit there (26.9 %). With "WER strict" the target would not be met (27.1 %).
- **Speakers are the stronger part.** DER is less than half of the limit, and about 97 of 100 words get the right speaker. Without the number of speakers the DER on these three meetings was the same.
- **`large-v3` helps most with long recordings.** On the three meetings it is only slightly better than `small` (22.2 % and 23.0 %), but on the 90-minute recording the difference is 3.5 points. It takes about twice as long to transcribe.
- **Speed is not a problem on the GPU:** transcription and diarization of the 90-minute recording take about 3 minutes with `small` and about 5 minutes with `large-v3`.

**Limits of this measurement:**
- Only three AMI meetings with four speakers each were used, so the numbers can be different for other recordings. AMI is meeting speech in English recorded with headsets; a laptop microphone will probably give worse results.
- The accuracy of Groq was not measured. It runs `whisper-large-v3` too, but with other settings, so the result above cannot be used for it.
- PERF-SP-07 covers transcription and diarization only. NFR-07 also includes extraction by the local LLM.

**Interpretation and next steps:**  

#### Masking quality, speed and security (CMP-06, CMP-02)

Measured on 2026-12-24 with build `7b224dc` on an Apple M1. Times are the median of 5 runs (3 for each repetitive text).

| Run ID | Test ID | Criterion | Result | Status |
|---|---|---|---|---|
| RUN-MA-07 | NFR-03 (in UNIT-MK-01) | Recall ≥ 90 % on the seeded set; precision reported | Recall 100 % (62 of 62); precision 86.1 % (10 false positives in 49 clean sentences) | Passed |
| RUN-MA-08 | PERF-MK-01 | < 2 s | 0.60 s | Passed |
| RUN-MA-09 | PERF-MK-02 | < 4 s | 0.35 s | Passed |
| RUN-MA-10 | PERF-MK-03 | < 2 s | 0.04 s | Passed |
| RUN-MA-11 | PERF-MK-04 | < 2 s each | Slowest 0.22 s ("a dot " 20,000 times) | Passed |
| RUN-MA-12 | SEC-AC-01 | `401` | `401` on all 26 routes that need a login; the route lists match the app | Passed |
| RUN-MA-13 | SEC-AC-02 | `403` | 10 of 10 | Passed |
| RUN-MA-14 | SEC-AC-03 | `404` like a missing ID | 34 of 34 | Passed |
| RUN-MA-15 | SEC-AC-04 | `403` on writes | 10 of 10 write routes; the upload refused | Passed |
| RUN-MA-16 | SEC-AC-05 | Sharing rules | 7 of 7 | Passed |
| RUN-MA-17 | SEC-AC-06 | Token nowhere in plain text | Not in the row, the answers or the logs (3 of 3) | Passed |
| RUN-MA-18 | SEC-AC-07 | Refused before the body is read | 17 of 17 cases | Passed |
| RUN-MA-19 | SEC-MK-01 | None of the 10 values found | None found in any table, log record, LLM request or Jira issue | Passed |
| RUN-MA-20 | SEC-MK-02 | Masking again changes nothing | — | Not run |

**What the results mean:**
- **Recall is 100 % on the seeded set (62 of 62).** On 2026-12-20, before the spoken forms were added (#72), the same set gave 87.1 % (54 of 62), below the target. That run is recorded in `docs/ai-prompts/wbs-7.1-spoken-secrets.md`.
- **Precision is 86.1 % on purpose.** 9 of the 10 false positives are long or hyphenated words after "the password is" ("automatically", "case-sensitive"); the tenth is "the team at example dot com", which reads exactly like a spoken address. A missed password leaks; an extra mask only costs readability.
- **Masking is far below its time limits:** a text the length of the seeded set 40 times takes 0.6 s, and the slowest repetitive text 0.22 s, where a backtracking pattern needs up to a minute.
- **Access control holds on every route the app has**, not on a hand-picked list: a new route without a check fails SEC-AC-01 at once.

**Limits of this measurement:**
- The seeded set is fake and written by the developer of the rules. Real transcripts may hold forms it does not have.
- Known limits stay: a value spelled letter by letter (BB-MK-08), and a password after a question ("What's the password?" / "hunter2") are not masked.
- In cloud mode the audio reaches the speech-to-text provider before masking is possible (Design Specification); sensitive meetings use local mode.

---

## Appendix A — Unit Tests of the Speech Pipeline

266 test functions, 482 cases. The IDs are those of Section 2.4.2.

**UNIT-SP-01 — `tests/unit/test_preprocess.py`**

- `test_max_chunk_bytes_respects_groq_limit`
- `test_default_chunk_length_fits_under_the_limit`
- `test_split_wav_offsets_and_lengths`
- `test_split_wav_loses_and_duplicates_no_samples`
- `test_split_wav_exact_multiple_has_no_empty_tail`
- `test_split_wav_short_audio_returns_the_file_itself`
- `test_split_wav_removes_stale_chunks_from_an_earlier_attempt`
- `test_media_info_from_probe_maps_formats`
- `test_media_info_from_probe_rejects_other_formats`
- `test_media_info_from_probe_requires_an_audio_track`
- `test_media_info_duration_falls_back_to_the_audio_stream`
- `test_media_info_duration_falls_back_to_the_matroska_duration_tag`
- `test_media_info_duration_from_format_tag`
- `test_media_info_from_probe_requires_a_duration`
- `test_media_info_from_probe_rejects_missing_format_section`
- `test_probe_valid_recordings`
- `test_probe_reports_long_duration_so_upload_can_reject_it`
- `test_probe_rejects_non_media_files`
- `test_probe_rejects_video_without_audio`
- `test_ffmpeg_inputs_are_limited_to_local_files_and_our_formats`
- `test_probe_rejects_a_playlist`
- `test_extract_audio_rejects_a_playlist`
- `test_probe_missing_file`
- `test_extract_audio_gives_16k_mono_wav`
- `test_extract_audio_downmixes_and_resamples`
- `test_extract_audio_keeps_the_original`
- `test_extract_audio_creates_work_dir`
- `test_extract_audio_cloud_short_recording_is_one_chunk`
- `test_extract_audio_cloud_splits_with_correct_offsets`
- `test_extract_audio_cloud_chunks_cover_the_whole_recording`
- `test_extract_audio_fails_without_an_audio_track`
- `test_extract_audio_missing_file`
- `test_compressed_audio_is_smaller_and_gives_the_same_samples_back`
- `test_compressing_an_unreadable_file_leaves_nothing_behind`

**UNIT-SP-02 — `tests/unit/test_speech.py`**

- `test_a_long_gap_in_the_middle_is_cut_with_padding_on_both_sides`
- `test_a_short_pause_is_not_cut`
- `test_gaps_at_the_start_and_the_end_are_cut`
- `test_no_speech_gives_no_regions`
- `test_times_are_mapped_back_to_the_recording`
- `test_a_segment_that_only_touches_the_padding_does_not_stretch_over_the_gap`
- `test_cut_gaps_keeps_only_the_speech`
- `test_cut_gaps_leaves_a_file_it_cannot_read_alone`
- `test_cut_gaps_leaves_a_wav_that_ends_in_the_middle_of_a_sample_alone`
- `test_the_real_model_finds_speech_between_two_silences`
- `test_the_real_model_finds_no_speech_in_silence_or_noise`

**UNIT-SP-03 — `tests/unit/test_transcribe.py`**

- `test_stub_returns_ordered_segments_without_speakers`
- `test_stub_is_deterministic`
- `test_stub_applies_chunk_offsets`
- `test_stub_multiple_chunks_stay_in_time_order`
- `test_stub_contains_seeded_fake_secrets_for_masking_demo`
- `test_no_chunks_gives_no_segments`
- `test_cloud_request_shape`
- `test_cloud_converts_seconds_and_applies_offsets`
- `test_cloud_drops_empty_segments_and_handles_missing_list`
- `test_cloud_rejects_a_response_that_is_not_an_object`
- `test_cloud_segment_without_timestamps_is_a_clear_error`
- `test_cloud_long_retry_after_means_quota_exceeded`
- `test_cloud_retries_429_with_backoff`
- `test_cloud_honours_retry_after`
- `test_cloud_gives_up_after_max_attempts`
- `test_cloud_retries_server_and_connection_errors`
- `test_cloud_client_error_fails_fast_without_leaking_key`
- `test_cloud_needs_configuration`
- `test_cloud_drops_text_invented_over_silence`
- `test_cloud_silence_thresholds`
- `test_cloud_keeps_a_segment_without_usable_scores`
- `test_cloud_drops_a_long_segment_with_almost_no_words_whatever_its_scores`
- `test_cloud_limits_for_a_long_segment_with_almost_no_words`
- `test_cloud_run_of_short_segments_is_not_dropped_for_its_merged_length`
- `test_cloud_drops_a_few_words_when_whisper_is_almost_sure_nobody_spoke`
- `test_cloud_does_not_send_a_gap_where_nobody_speaks`
- `test_cloud_does_not_send_a_chunk_without_any_speech`
- `test_cloud_logs_a_warning_for_a_chunk_without_any_speech`
- `test_cloud_keeps_the_cut_audio_in_the_meeting_folder_and_removes_it`
- `test_cloud_recording_without_any_speech_gives_an_empty_transcript`
- `test_cloud_short_answer_next_to_a_gap_is_not_taken_for_invented_text`
- `test_cloud_all_segments_dropped_gives_an_empty_transcript`
- `test_cloud_merges_a_run_of_one_word_segments`
- `test_cloud_what_counts_as_short`
- `test_cloud_does_not_merge_across_a_pause`
- `test_cloud_does_not_merge_past_a_sentence_end`
- `test_cloud_merged_segment_may_reach_but_not_exceed_the_maximum`
- `test_cloud_long_run_is_split_without_losing_or_reordering_words`
- `test_cloud_dropped_segment_is_not_merged_into_its_neighbours`
- `test_cloud_merges_across_a_chunk_boundary_with_correct_offsets`
- `test_cloud_pause_at_a_chunk_boundary_is_measured_in_recording_time`
- `test_cloud_merges_in_time_order_even_if_chunks_are_not`
- `test_cloud_merging_overlapping_segments_keeps_the_later_end`
- `test_cloud_maximum_length_uses_the_later_end_of_overlapping_segments`
- `test_stub_segments_are_not_merged`
- `test_cloud_with_remote_diarization_leaves_short_segments_apart`
- `test_merge_short_segments_never_joins_different_speakers`
- `test_merge_short_segments_without_speakers_merges_as_before`
- `test_local_uses_faster_whisper_on_cpu_int8`
- `test_local_transcribes_in_english`
- `test_local_model_not_downloaded_gives_a_clear_error`
- `test_local_without_faster_whisper_installed`
- `test_local_segments_are_neither_dropped_nor_merged`
- `test_local_on_the_gpu_uses_float16_and_is_tried_once_at_loading`
- `test_local_without_a_usable_gpu_is_a_clear_error`
- `test_local_settings_against_invented_and_lost_words`
- `test_local_word_times`

**UNIT-SP-04 — `tests/unit/test_remote_transcribe.py`**

- `test_the_gpu_computer_transcribes_and_the_cloud_is_not_asked`
- `test_the_transcript_is_deleted_from_the_other_computer`
- `test_a_transcription_never_shares_a_job_with_diarization`
- `test_times_are_kept_inside_the_audio`
- `test_word_times_arrive_with_the_offset`
- `test_word_times_that_do_not_fit_are_ignored_but_the_text_is_kept`
- `test_short_segments_stay_apart_until_the_speakers_are_known`
- `test_the_cloud_takes_over`
- `test_a_computer_that_is_off_is_not_asked_again_for_every_chunk`
- `test_waiting_has_a_limit`
- `test_it_is_off_by_default`
- `test_only_cloud_mode_uses_the_other_computer`
- `test_it_needs_the_address_of_the_service`
- `test_env_example_documents_the_settings`

**UNIT-SP-05 — `tests/unit/test_diarize.py`**

- `test_stub_returns_fixed_turns_without_reading_the_file`
- `test_stub_respects_the_speaker_count_hint`
- `test_invalid_speaker_count`
- `test_cloud_mode_has_no_diarization`
- `test_local_runs_pyannote_and_normalises_turns`
- `test_local_without_hint_lets_pyannote_choose`
- `test_local_pipeline_is_loaded_once`
- `test_local_supports_pyannote_3_api`
- `test_local_refuses_to_run_if_telemetry_stays_on`
- `test_local_type_error_inside_pyannote_is_not_swallowed`
- `test_local_model_not_downloaded_gives_a_clear_error`
- `test_local_turns_off_pyannote_telemetry_before_loading`
- `test_local_gated_model_gives_a_clear_error`
- `test_local_needs_hf_token`
- `test_local_without_pyannote_installed`
- `test_local_missing_audio_file`
- `test_the_model_is_loaded_once_on_the_gpu`
- `test_cuda_that_is_missing_stops_with_a_clear_error`
- `test_the_default_device_leaves_the_model_where_it_is`

**UNIT-SP-06 — `tests/unit/test_remote_diarize.py`**

- `test_sends_the_audio_and_polls_until_the_turns_are_there`
- `test_without_a_hint_no_number_is_sent`
- `test_a_retry_takes_the_result_without_sending_the_audio_again`
- `test_the_job_id_depends_on_the_audio_and_the_hint_only`
- `test_a_recording_without_speech_is_a_result_not_a_failure`
- `test_turns_come_back_in_time_order`
- `test_neither_torch_nor_pyannote_is_imported`
- `test_a_computer_that_is_off_means_no_speakers`
- `test_tunnel_and_server_errors_are_retried`
- `test_refusals_and_redirects_end_at_once`
- `test_an_upload_cut_by_the_tunnel_is_sent_again_only_if_it_did_not_arrive`
- `test_a_service_that_forgets_the_job_gets_the_audio_again_but_not_forever`
- `test_a_slow_computer_is_given_up_after_the_total_limit`
- `test_a_slow_upload_is_cut_at_the_total_limit`
- `test_every_request_is_short`
- `test_a_failed_job_means_no_speakers_and_can_be_tried_again_later`
- `test_broken_answers_mean_no_speakers`
- `test_an_answer_that_is_not_json_means_no_speakers`
- `test_a_huge_answer_is_not_read_into_memory`
- `test_audio_that_cannot_be_compressed_means_no_speakers`
- `test_a_missing_audio_file_is_still_an_error`
- `test_an_invalid_hint_is_still_an_error`

**UNIT-SP-07 — `tests/unit/test_align.py`**

- `test_alternating_speakers`
- `test_every_segment_gets_a_label_like_speaker_n`
- `test_single_speaker`
- `test_segment_spanning_two_turns_takes_the_larger_overlap`
- `test_overlap_is_summed_over_turns_of_the_same_speaker`
- `test_overlapping_turns_from_simultaneous_speech`
- `test_equal_overlap_goes_to_the_earlier_turn`
- `test_turn_order_in_the_input_does_not_matter`
- `test_segment_in_a_gap_goes_to_the_nearest_turn`
- `test_segment_before_first_and_after_last_turn`
- `test_gap_exactly_in_the_middle_goes_to_the_earlier_turn`
- `test_zero_length_segment_inside_a_turn`
- `test_labels_are_renumbered_in_order_of_first_appearance`
- `test_labels_are_contiguous_when_a_speaker_gets_no_segment`
- `test_existing_speaker_values_are_replaced`
- `test_no_turns_leaves_speakers_unset`
- `test_no_segments`
- `test_order_times_and_text_are_kept_and_inputs_not_mutated`
- `test_a_segment_is_split_where_the_speaker_changes`
- `test_one_word_alone_does_not_split_a_segment`
- `test_the_words_never_leave_the_alignment`
- `test_no_word_is_lost_or_moved_by_splitting`
- `test_one_word_joins_the_words_before_it`
- `test_a_word_in_a_gap_takes_the_nearest_turn_even_outside_the_segment`
- `test_parts_never_end_before_they_start`
- `test_words_look_only_at_the_turns_near_their_segment`

**UNIT-SP-08 — `tests/unit/test_pipeline_stub.py`**

- `test_stub_turns_match_the_stub_transcript`

**UNIT-SP-09 — `tests/unit/test_diarization_settings.py`**

- `test_remote_diarization_is_off_by_default`
- `test_the_settings_come_from_the_environment`
- `test_only_cloud_mode_uses_the_remote_service`
- `test_a_url_without_a_token_is_a_configuration_error`
- `test_a_token_without_a_url_is_fine`
- `test_a_token_that_cannot_be_sent_in_a_header_is_refused`
- `test_http_is_allowed_on_this_computer_only`
- `test_other_addresses_are_refused_without_showing_them`
- `test_unknown_device_is_refused`
- `test_configuration_errors_and_repr_never_show_secrets`
- `test_env_example_documents_the_settings_without_values`

**UNIT-SP-10 — `tests/unit/test_diarize_server.py`**

- `test_a_job_from_upload_to_result`
- `test_the_client_in_diarize_understands_the_result`
- `test_a_failed_job_says_nothing_about_the_reason`
- `test_the_same_job_twice_runs_once`
- `test_the_same_job_twice_at_the_same_moment_runs_once`
- `test_one_job_at_a_time_and_the_service_keeps_answering`
- `test_the_waiting_line_is_limited`
- `test_delete`
- `test_old_results_expire`
- `test_left_over_audio_is_deleted_at_start`
- `test_waiting_audio_is_deleted_at_stop`
- `test_a_transcription_job`
- `test_word_times_are_sent`
- `test_transcription_and_diarization_share_one_line`
- `test_kinds_it_cannot_do_are_refused_before_the_upload`
- `test_an_upload_to_transcribe_is_opened_like_one_to_diarize`
- `test_everything_but_health_needs_the_token`
- `test_without_the_token_the_upload_is_not_even_read`
- `test_the_token_is_compared_in_constant_time`
- `test_health_is_open_and_says_nothing_else`
- `test_there_are_no_api_docs`
- `test_other_job_ids_are_refused`
- `test_nothing_from_the_client_is_used_in_a_path`
- `test_the_hint_is_1_to_20`
- `test_an_empty_upload_is_refused`
- `test_a_large_upload_is_stopped_while_it_arrives`
- `test_a_stalled_upload_is_dropped_and_can_be_sent_again`
- `test_the_upload_goes_through_the_guarded_extract_audio`
- `test_a_recording_that_is_too_long_is_not_diarized`
- `test_it_does_not_start_without_a_token`
- `test_it_runs_in_local_mode_only`
- `test_main_loads_the_model_then_listens_on_this_computer_only`
- `test_main_can_leave_transcription_out`
- `test_main_reports_a_model_error_without_serving`
- `test_a_second_service_on_the_same_port_stops_before_touching_anything`
- `test_the_work_folder_belongs_to_one_port`
- `test_ctrl_c_is_a_normal_stop`

**UNIT-SP-11 — `tests/unit/test_local_offline.py`**

- `test_guard_blocks_and_records_outside_calls`
- `test_guard_catches_the_cloud_code_path`
- `test_guard_allows_localhost`
- `test_local_pipeline_makes_no_outside_call`
- `test_real_local_models_make_no_outside_call`

**UNIT-SP-12 — `tests/unit/test_benchmark.py`**

- `test_normalize_text`
- `test_standardize_text_removes_fillers_and_spelling_variants`
- `test_read_ami_words_merges_speakers_in_time_order`
- `test_read_ami_words_crops_by_start_time`
- `test_read_rttm_and_crop`
- `test_read_uem`
- `test_read_uem_keeps_only_the_given_meeting`
- `test_crop_wav`
- `test_load_manifest_resolves_paths_relative_to_it`
- `test_load_manifest_rejects_bad_entries`
- `test_word_error_rate`
- `test_word_error_rate_standard_normalisation`
- `test_word_error_rate_needs_reference_words`
- `test_der_is_label_invariant_and_accumulates`
- `test_der_only_scores_inside_the_uem`
- `test_der_scores_only_inside_uem_regions_clipped_to_the_audio`
- `test_load_manifest_reads_optional_uem`
- `test_speaker_attribution_counts_words_given_to_the_reference_speaker`
- `test_speaker_attribution_ignores_label_names`
- `test_markdown_report_has_rows_totals_targets_and_settings`
- `test_print_report_survives_a_console_without_unicode`
- `test_platform_label_tells_windows_11_from_10`
- `test_peak_memory_is_measured_on_windows_and_linux`
- `test_environment_info_records_models_and_machine`
- `test_environment_info_says_where_each_model_ran`
- `test_gpu_memory_is_the_highest_value_seen`
- `test_gpu_memory_needs_a_cuda_build_of_pytorch`
- `test_main_refuses_to_benchmark_stub_mode_by_accident`
- `test_main_end_to_end_in_stub_mode`

---

## Appendix B — Unit, Integration and Security Tests of Masking, Access Control and Data

175 test functions, 420 cases. The IDs are those of Sections 2.4.2 and 3.1.

**UNIT-MK-01 — `tests/unit/test_masking.py`**

- `test_clean_text_is_returned_unchanged_with_zero_counts`
- `test_counts_always_have_exactly_the_four_keys`
- `test_standard_format_is_masked_with_its_placeholder`
- `test_value_after_a_spoken_cue_is_masked`
- `test_password_needs_a_digit_symbol_mixed_case_or_passphrase_length`
- `test_short_ordinary_word_after_password_cue_stays_readable`
- `test_cue_followed_by_an_ordinary_word_is_not_a_token_or_key`
- `test_secret_in_spoken_form_is_masked`
- `test_spoken_email_is_masked_without_the_words_around_it`
- `test_written_email_with_turkish_letters_is_masked_whole`
- `test_ordinary_at_is_not_an_email`
- `test_comma_after_the_cue_keeps_ordinary_words`
- `test_key_with_a_spelled_out_prefix_is_masked`
- `test_known_limit_a_value_spelled_letter_by_letter_is_not_masked`
- `test_every_secret_in_a_sentence_is_masked_and_counted_once`
- `test_masking_twice_changes_nothing_more`
- `test_masking_the_seeded_set_twice_changes_nothing_more`
- `test_placeholders_after_a_cue_are_left_alone`
- `test_strings_used_by_extract_and_export_tests`
- `test_original_value_is_not_kept_anywhere_in_the_result`
- `test_nothing_is_logged`
- `test_a_long_transcript_is_masked_quickly`
- `test_repetitive_text_does_not_slow_masking_down`
- `test_many_secrets_do_not_slow_the_overlap_check_down`
- `test_overlaps_are_resolved_as_if_every_pair_was_compared`
- `test_secret_split_over_segments_is_masked`
- `test_ordinary_words_in_the_next_segment_stay_readable`
- `test_mask_texts_of_nothing`
- `test_secrets_inside_one_segment_are_masked_and_counted_as_by_mask_text`
- `test_clean_sentences_next_to_each_other_get_no_new_mask`
- `test_no_seeded_secret_is_left_wherever_its_sentence_is_split`
- `test_masking_split_texts_twice_changes_nothing_more`
- `test_known_limit_of_split_secrets`
- `test_mask_texts_logs_nothing`
- `test_a_long_meeting_in_segments_is_masked_quickly`
- `test_seeded_set_recall_is_at_least_90_percent_and_precision_is_reported`

**UNIT-AC-01 — `tests/unit/test_security.py`**

- `test_hash_is_salted_and_one_way`
- `test_verify_accepts_right_and_rejects_wrong_password`
- `test_long_passwords_are_not_truncated`
- `test_verify_rejects_a_malformed_hash`
- `test_access_token_round_trip_gives_the_user_id`
- `test_lifetimes_are_30_minutes_and_7_days`
- `test_expired_access_token_is_rejected`
- `test_refresh_token_issued_two_days_ago_is_still_valid`
- `test_a_token_cannot_be_used_as_the_other_type`
- `test_forged_tampered_and_garbage_tokens_are_rejected`
- `test_missing_or_short_secret_key_is_an_error`

**UNIT-AC-02 — `tests/unit/test_crypto.py`**

- `test_encrypt_then_decrypt_returns_the_original`
- `test_ciphertext_is_bytes_without_the_plain_token`
- `test_same_token_encrypts_differently_each_time`
- `test_unicode_survives_the_round_trip`
- `test_missing_key_is_an_error_in_every_environment`
- `test_blank_key_counts_as_missing`
- `test_malformed_key_is_an_error_that_does_not_echo_the_key`
- `test_token_from_another_key_raises_a_clear_error`
- `test_tampered_ciphertext_is_rejected`
- `test_garbage_is_rejected`
- `test_nothing_is_logged`
- `test_key_comes_only_from_settings`

**UNIT-AC-03 (also SEC-AC-07) — `tests/unit/test_upload_guard.py`**

- `test_an_upload_without_a_login_is_refused_unread`
- `test_an_upload_with_an_invalid_token_is_refused_unread`
- `test_a_valid_login_gets_past_the_guard`
- `test_a_declared_size_over_the_limit_is_refused_unread_ac06`
- `test_the_upload_route_counts_the_bytes_that_arrive`
- `test_a_malformed_content_length_does_not_crash_the_guard`
- `test_a_large_json_body_is_refused_unread`
- `test_a_large_json_body_of_undeclared_size_stops_at_the_limit`
- `test_a_normal_request_without_a_login_still_reaches_its_route`
- `test_the_meeting_list_is_not_guarded_but_still_needs_a_login`

**UNIT-RV-01 — `tests/unit/test_review_page.py`**

- `test_items_and_decisions_are_separate_lists`
- `test_decisions_are_marked_as_not_exported`
- `test_export_button_is_hidden_for_viewers_and_starts_disabled`
- `test_result_banner_starts_hidden_and_is_announced`
- `test_script_never_parses_api_data_as_html`
- `test_actions_per_state`
- `test_no_actions_while_the_role_is_unknown`
- `test_state_counts`
- `test_export_label`
- `test_edit_sends_only_changed_fields`
- `test_edit_without_changes_sends_nothing`
- `test_clearing_a_field_sends_null`
- `test_parent_issue_key`
- `test_assignee_suggestions`
- `test_first_search_uses_the_first_name`
- `test_unlinked_assignee_is_shown_as_unassigned_in_jira`
- `test_export_summary_lists_new_keys_and_failed_items`
- `test_issue_link`

**UNIT-DB-01 — `tests/unit/test_models.py`**

- `test_models_package_exports_the_names_teammates_import`
- `test_every_contract_table_exists_with_its_columns`
- `test_primary_key_is_a_uuid_named_id`
- `test_roles_primary_key_is_smallint`
- `test_meeting_shares_primary_key_is_meeting_and_user`
- `test_unique_constraints_from_srs`
- `test_meeting_children_cascade_on_delete`
- `test_checkpoints_cascade_with_their_job`
- `test_timestamps_are_timezone_aware`
- `test_json_columns_are_jsonb`
- `test_jira_token_is_stored_as_bytes`
- `test_speaker_on_a_segment_is_optional`
- `test_enumerations_and_rules_are_check_constraints`
- `test_enumeration_values_match_the_contract`
- `test_python_defaults_match_the_contract`

**UNIT-DB-02 — `tests/unit/test_migrations.py`**

- `test_alembic_ini_points_to_app_db_migrations`
- `test_history_has_exactly_one_head_and_one_base`
- `test_env_targets_the_shared_metadata`
- `test_alembic_ini_holds_no_database_url`

**UNIT-DB-03 — `tests/unit/test_create_admin.py`**

- `test_valid_input_creates_admin_with_normalised_email`
- `test_password_shorter_than_8_is_refused`
- `test_mismatched_confirmation_is_refused`
- `test_invalid_email_is_refused`
- `test_existing_account_exits_non_zero_without_echoing_the_password`

**IT-AC-01 — `tests/integration/test_auth_api.py`**

- `test_register_creates_a_member_ac44`
- `test_short_password_is_refused_and_no_account_is_created_ac38`
- `test_registering_an_existing_email_is_refused`
- `test_nobody_can_register_as_admin`
- `test_login_issues_tokens_and_sets_httponly_cookies_ac01`
- `test_login_cookies_are_secure_in_production`
- `test_wrong_password_and_unknown_email_get_the_same_answer_ac37`
- `test_me_accepts_a_bearer_header_or_the_cookie`
- `test_requests_without_a_valid_access_token_get_401_ac02`
- `test_role_change_applies_to_the_next_request`
- `test_token_of_a_deleted_user_is_rejected`
- `test_refresh_token_from_two_days_ago_gives_a_new_access_token_ac50`
- `test_refresh_needs_a_valid_refresh_token`
- `test_logout_clears_both_cookies`
- `test_password_hashing_runs_in_the_thread_pool`

**IT-AC-02 — `tests/integration/test_users_api.py`**

- `test_only_an_admin_lists_users`
- `test_a_member_cannot_change_a_role_ac45`
- `test_an_admin_changes_a_member_to_viewer_ac45`
- `test_unknown_role_or_user_is_refused`
- `test_the_last_admin_cannot_be_demoted`
- `test_admin_rows_are_locked_while_checking_the_last_admin`

**IT-DB-01 — `tests/integration/test_db_constraints.py`**

- `test_roles_are_seeded`
- `test_user_role_is_loaded_with_the_user`
- `test_defaults_for_job_and_item`
- `test_queue_seq_grows_with_each_job`
- `test_email_is_unique`
- `test_one_job_per_meeting`
- `test_one_media_file_per_meeting_and_kind`
- `test_one_checkpoint_per_job_and_stage`
- `test_jira_issue_key_is_unique`
- `test_export_ref_is_unique`
- `test_a_meeting_is_shared_once_per_user`
- `test_at_most_one_jira_connection`
- `test_unknown_job_status_is_rejected`
- `test_unknown_item_state_and_priority_are_rejected`
- `test_issue_key_is_set_exactly_when_exported`
- `test_segment_must_end_after_it_starts`
- `test_segment_cannot_use_a_speaker_from_another_meeting`
- `test_unknown_media_kind_is_rejected`
- `test_deleting_a_meeting_removes_every_child_row`
- `test_orm_delete_of_a_meeting_also_cascades`
- `test_a_user_who_owns_meetings_cannot_be_deleted`

**IT-DB-02 — `tests/integration/test_migrations.py`**

- `test_upgrade_head_creates_every_table_and_seeds_roles`
- `test_migration_matches_the_models`
- `test_downgrade_to_base_and_upgrade_again`

**IT-DB-03 — `tests/integration/test_create_admin.py`**

- `test_creates_an_admin_with_a_hashed_password`
- `test_an_existing_account_is_refused_and_left_unchanged`

**SEC-AC-01 … SEC-AC-04 — `tests/security/test_route_access.py`**

- `test_the_lists_name_existing_routes`
- `test_every_route_needs_a_login`
- `test_admin_routes_refuse_other_roles`
- `test_a_strangers_meeting_looks_like_a_missing_one`
- `test_a_viewer_reads_a_shared_meeting_but_changes_nothing`
- `test_a_viewer_cannot_upload`

**SEC-AC-05 — `tests/security/test_meeting_access.py`**

- `test_owner_shared_user_and_admin_can_read`
- `test_someone_elses_meeting_looks_like_it_does_not_exist_ac30`
- `test_write_access`
- `test_require_owner_or_admin`
- `test_owner_shares_and_unshares_ac31_ac32`
- `test_share_input_errors`
- `test_only_owner_or_admin_manage_shares`

**SEC-MK-01 — `tests/security/test_full_run_leaks.py`**

- `test_no_secret_is_left_after_a_full_run`

**SEC-AC-06 — `tests/security/test_jira_token_storage.py`**

- `test_stored_row_contains_no_plain_token`
- `test_api_responses_never_return_the_token`
- `test_no_log_record_contains_the_token`
