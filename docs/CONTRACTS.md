# Epilogos — data model and interface contracts

Part of the agent rules in `AGENTS.md`. Every module is written against these names and signatures.
Changing one needs a team decision and a PR that updates this file.

---

## 1. Data model (contract — Abdul implements in WBS-1.1, everyone codes against these names)

Primary keys are named `id` and are UUID (`uuid4`) except `roles.id` (smallint). Where the SRS ER diagram
says `user_id`, `media_id` …, **this table wins** (FKs keep the `<table>_id` form). Timestamps are `timestamptz`, UTC.
All text that came from a meeting is stored **masked** only.

| Table | Columns (key ones) |
|---|---|
| `roles` | `id` smallint PK, `name` unique (`Admin`, `Member`, `Viewer`) |
| `users` | `id`, `email` unique, `password_hash`, `role_id` FK, `created_at` |
| `meetings` | `id`, `owner_id` FK users, `title`, `uploaded_at`, `meeting_date`, `speaker_count_hint`, `inference_mode` |
| `meeting_shares` | PK(`meeting_id`, `user_id`), both FK |
| `media_files` | `id`, `meeting_id` FK, `kind` (`original`/`extracted_audio`), `storage_path`, `format`, `size_bytes`, `duration_s`; unique(`meeting_id`,`kind`) |
| `jobs` | `id`, `meeting_id` FK unique, `status`, `failed_stage`, `stage_attempts` JSONB (`{"transcribing": 2, …}`, default `{}`), `queue_seq`, `error_message`, `pipeline_config` JSONB, `updated_at` |
| `checkpoints` | `id`, `job_id` FK, `stage`, `output_ref`, `output` JSONB; unique(`job_id`,`stage`) |
| `speakers` | `id`, `meeting_id` FK, `generated_label`, `display_name` |
| `transcript_segments` | `id`, `meeting_id` FK, `speaker_id` FK nullable, `seq`, `start_ms`, `end_ms`, `masked_text` |
| `action_items` | `id`, `meeting_id` FK, `title`, `description`, `priority`, `assignee_name`, `jira_account_id`, `parent_issue_key`, `state`, `export_ref` UUID unique, `jira_issue_key` unique, `llm_metadata` JSONB |
| `decisions` | `id`, `meeting_id` FK, `statement`, `rationale`, `llm_metadata` JSONB |
| `jira_connection` | `id`, `site_url`, `account_email`, `api_token_encrypted` bytea, `project_key`, `issue_type`, `last_test_result`, `last_tested_at` (at most one row) |

Enumerations (store as strings):
- Job status: `queued`, `preprocessing`, `transcribing`, `diarizing`, `masking`, `extracting`, `completed`, `failed`.
- Item state: `pending`, `approved`, `rejected`, `exported`. `exported` is immutable; editing an `approved` item sets it back to `pending` (FR-27).
- Priority: `High`, `Medium`, `Low` (default `Medium`).

---

## 2. Interfaces between modules (contracts)

Write your module to these signatures. If one is not implemented yet, write against it and use the
`stub` mode or a fake in your tests.

### 2.1 Pipeline types — `app/pipeline/types.py`
```python
from pathlib import Path
from pydantic import BaseModel

class AudioChunk(BaseModel):
    path: Path
    offset_ms: int          # start of this chunk in the original recording

class RawSegment(BaseModel):
    start_ms: int
    end_ms: int
    text: str
    speaker: str | None = None   # "Speaker 1" … in local mode, None in cloud mode

# WordTime(start_ms: int, end_ms: int, end_char: int): when one word was spoken, where it ends in the text
# TimedSegment(RawSegment) adds words: list[WordTime]; only transcribe -> align, left out of every dump

class MediaInfo(BaseModel):
    format: str             # "mp4" | "mkv" | "wav"
    duration_s: float
    size_bytes: int

class SpeakerTurn(BaseModel):
    start_ms: int
    end_ms: int
    label: str              # "Speaker 1", "Speaker 2", …
```

### 2.2 Pipeline functions (pure, no DB access)
```python
# app/pipeline/preprocess.py  (Furkan, WBS-4.1)
def probe(media_path: Path) -> MediaInfo   # ffprobe; raises ValueError if not a valid MP4/MKV/WAV (FR-08)
# MediaInfo(format: str, duration_s: float, size_bytes: int) is defined in app/pipeline/types.py (§2.1)
def extract_audio(media_path: Path, work_dir: Path, *, chunk_for_cloud: bool) -> list[AudioChunk]
    # 16 kHz mono WAV; when chunk_for_cloud, split so every chunk is < 25 MB

# app/pipeline/transcribe.py  (Furkan, WBS-5.1)
def transcribe(chunks: list[AudioChunk]) -> list[RawSegment]   # offsets already applied

# app/pipeline/diarize.py  (Furkan, WBS-6.1) — local and stub; refuses in cloud
def diarize(audio_path: Path, num_speakers: int | None) -> list[SpeakerTurn]

# app/pipeline/align.py  (Furkan, WBS-6.2)
def assign_speakers(segments: list[RawSegment], turns: list[SpeakerTurn]) -> list[RawSegment]
    # may return more segments than it receives: a TimedSegment is split where the speaker changes

# app/pipeline/masking.py  (Abdul, WBS-7.1)
class MaskResult(BaseModel):
    text: str
    counts: dict[str, int]      # always exactly these keys: "email", "api_key", "token", "password"
def mask_text(text: str) -> MaskResult
    # Placeholders (must match the UI mock-ups): "[e-mail masked]", "[API key masked]",
    # "[token masked]", "[password masked]". Irreversible: never return or log the original.

# app/pipeline/extract.py  (İlke, WBS-8.1/8.2)
def extract(segments: list[RawSegment]) -> ExtractionResult   # input is ALREADY masked
    # Every text field of the result is passed through mask_text again before returning (FR-21).
```

### 2.3 Extraction schemas — `app/schemas/extraction.py` (İlke)
```python
class ActionItemDraft(BaseModel):
    title: str
    description: str
    priority: Literal["High", "Medium", "Low"] = "Medium"
    assignee_name: str | None = None

class DecisionDraft(BaseModel):
    statement: str
    rationale: str | None = None

class ExtractionResult(BaseModel):
    action_items: list[ActionItemDraft]
    decisions: list[DecisionDraft]
```

### 2.4 Services
```python
# app/services/llm_client.py  (İlke, WBS-8.0)
def structured_completion(messages: list[dict], response_model: type[T]) -> T
    # OpenAI-compatible endpoint from settings + Instructor, low temperature, retries

# app/services/jira_client.py  (İlke, WBS-10.1/10.2)
def test_connection(cfg: JiraConfig) -> JiraTestResult
def search_users(cfg: JiraConfig, query: str) -> list[JiraUser]
def create_issue(cfg: JiraConfig, *, summary: str, description: str, priority: str,
                 assignee_account_id: str | None, parent_key: str | None, export_ref: UUID) -> str  # issue key
    # Idempotent (FR-35): every issue gets the label `epilogos-<export_ref>`. Before creating, search
    # JQL `labels = "epilogos-<export_ref>"`; if found, return that key instead of creating.

# app/core/security.py  (Abdul, WBS-1.2)
def hash_password(p: str) -> str ; def verify_password(p: str, h: str) -> bool
def create_access_token(user_id: UUID) -> str      # 30 min
def create_refresh_token(user_id: UUID) -> str     # 7 days

# app/core/crypto.py  (Abdul, WBS-1.3)
def encrypt(plain: str) -> bytes ; def decrypt(token: bytes) -> str   # Fernet(JIRA_ENCRYPTION_KEY)
```

### 2.5 Request dependencies — `app/api/deps.py`
```python
async def get_db() -> AsyncIterator[AsyncSession]                       # Yunus (WBS-3.1)
async def get_current_user(...) -> User                                  # Abdul: Bearer header OR `access_token` cookie
def require_role(*roles: str)                                            # Abdul: 403 if role not allowed
async def get_meeting_for_user(db: AsyncSession, meeting_id: UUID, user: User, *, write: bool = False) -> Meeting
    # Abdul: owner, shared user or Admin; otherwise 404 (FR-44); write=True also blocks Viewers (403)
def require_owner_or_admin(meeting: Meeting, user: User) -> None
    # Abdul: 403 unless user owns the meeting or is Admin. Use after get_meeting_for_user for
    # delete (FR-42, FR-43, Enes) and sharing (FR-41, Abdul).
```
It is a plain helper, not a `Depends`. Call it inside the handler:
`meeting = await get_meeting_for_user(db, meeting_id, user, write=True)` with `db = Depends(get_db)`,
`user = Depends(get_current_user)`. Until Abdul's version lands, stub it with the same signature.
**Every endpoint that touches meeting data must go through `get_meeting_for_user`** (NFR-18).

### 2.6 REST API (paths are a contract; response models live in `app/schemas/`)
| Method & path | Purpose | Owner |
|---|---|---|
| `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `GET /api/auth/me` | accounts, tokens, current user (`UserOut`, any logged-in user) | Abdul |
| `GET /api/users`, `PATCH /api/users/{id}/role` | Admin: users and roles | Abdul |
| `GET/POST /api/meetings/{id}/shares`, `DELETE /api/meetings/{id}/shares/{user_id}` | sharing (FR-41) | Abdul |
| `POST /api/meetings` (multipart) | upload + create meeting + job (FR-07–FR-10) | Enes |
| `DELETE /api/meetings/{id}`, `DELETE /api/meetings/{id}/recording` | delete (FR-42, FR-43) | Enes |
| `GET /api/meetings`, `GET /api/meetings/{id}` | list (owned/shared/all for Admin), detail | Yunus |
| `GET /api/meetings/{id}/job` | status, stage, attempts, queue position, error | Yunus |
| `POST /api/meetings/{id}/job/resubmit` | FR-14 | Enes |
| `GET /api/meetings/{id}/transcript`, `PATCH /api/meetings/{id}/speakers/{speaker_id}` | transcript, rename (FR-19) | Yunus |
| `GET /api/meetings/{id}/media` | audio/video stream with HTTP 206 Range | Yunus |
| `GET /api/meetings/{id}/items`, `GET /api/meetings/{id}/decisions` | review lists | Yunus |
| `PATCH /api/items/{id}`, `POST /api/items/{id}/approve`, `POST /api/items/{id}/reject` | review actions (FR-26, FR-27, edits re-masked) | Yunus |
| `GET/PUT /api/jira/connection`, `POST /api/jira/connection/test`, `GET /api/jira/users?q=` | Jira config (Admin), user search | İlke |
| `POST /api/meetings/{id}/export` | export approved items | İlke |

Pages (Jinja): Yunus writes **every** route in `app/api/pages.py` in WBS-3.1 (one line each, rendering
one template), so nobody else edits it. Each page owner edits only their template and JS:
UI-06 review tab → `templates/partials/review.html` + `static/js/review.js` (Abdul);
UI-07 → `templates/admin_jira.html` + `static/js/admin_jira.js` (İlke). Routes: `/login` UI-01, `/` meeting list UI-02, `/upload` UI-03,
`/meetings/{id}/progress` UI-04, `/meetings/{id}` transcript + player UI-05 (tab), review tab UI-06,
`/admin/jira` UI-07, `/admin/users` UI-08, share/delete dialog UI-09. The mock-ups are in
`docs/images/ui-*.png` on `docs/requirement-analysis` — follow them.

### 2.7 Job processing (Enes builds the chain, Yunus plugs in real stages)
`app/workers/tasks.py::process_job(job_id)` runs the stages in this fixed order and updates
`jobs.status` before each: `preprocessing → transcribing → diarizing (local and stub; skipped in cloud) → masking → extracting → completed`.
- Each stage gets at most **4 attempts** (first try + 3 retries, FR-13; the UI shows "attempt 2 of 4").
  `stage_attempts[stage]` counts attempts made, starting at 1. After the 4th failed or interrupted
  attempt the job becomes `failed` with `failed_stage`.
- **Checkpoints (FR-45, as the SRS defines them — AC-53, AC-54):** after each stage save a checkpoint,
  but **never unmasked text**. So `preprocessing` saves the audio paths; `transcribing` and `diarizing`
  save **nothing with text** (diarizing may save its speaker turns: times + labels only); `masking`
  saves the masked segments; `extracting` saves the result. On resume: start after the last saved
  checkpoint. A job stopped during `transcribing` or `diarizing` therefore runs transcription again
  (AC-54 requires exactly this); a job stopped during `extracting` does not (AC-53).
- **Interrupted job (FR-45, FR-46, AC-55, AC-56):** a job whose `status` is a running stage
  (`preprocessing` … `extracting`) when the worker starts. On worker start, for each such job:
  the interrupted attempt counts (FR-45); if that was the 4th attempt → `failed` with `failed_stage`;
  otherwise it is resumed (next attempt).
- **Order (one place, Enes, `app/workers/queueing.py`):** `next_job(db)` picks interrupted jobs first,
  then `queued` jobs by `queue_seq`. `queue_position(db, job) -> int | None` is **1-based**: 1 = this job is
  picked next. It counts only waiting jobs (the job being processed right now is not counted); None
  if the job is not waiting. AC-08: one job processing + two uploads → positions 1 and 2. Yunus's job API only calls it.
- **DB access from Celery:** tasks are sync. Each task calls `asyncio.run(_run(job_id))` and inside
  uses `async with worker_session() as db:` from `app/db/session.py` (Yunus): a fresh async engine with
  `NullPool`, so no connection is shared between event loops. No second (sync) driver.
- Privacy note: in `cloud` mode the audio goes to the STT provider before masking is possible
  (masking needs text). Known limitation, stated in the Design Spec; sensitive meetings use `local`
  mode (NFR-05); the demo uses a recording with no real personal data.
- One Celery queue, `heavy`, `concurrency=1`, `prefetch=1`. Jira export does **not** use Celery: it runs
  inline in `POST /api/meetings/{id}/export` and returns the per-item results (needed for the Retry banner).

### 2.8 JSON shapes (Pydantic models in `app/schemas/`, owner = owner of the endpoint)
Errors use FastAPI's default `{"detail": "..."}`. Times are ISO 8601 UTC. IDs are UUID strings.
```python
# --- auth (schemas/auth.py, Abdul) ---
class RegisterIn(BaseModel): email: EmailStr; password: str        # POST /api/auth/register → 201 UserOut
class LoginIn(BaseModel): email: EmailStr; password: str           # POST /api/auth/login, JSON body → 200 TokenOut
class TokenOut(BaseModel): access_token: str; refresh_token: str; token_type: str = "bearer"
    # login and refresh ALSO set httpOnly cookies `access_token` and `refresh_token` (SameSite=Lax,
    # Secure when APP_ENV=production) — the pages rely on the cookie. Logout clears both cookies.
    # POST /api/auth/refresh reads the `refresh_token` cookie or body {"refresh_token": "..."}.
class UserOut(BaseModel): id: UUID; email: str; role: str; created_at: datetime   # GET /api/users → list
    # Users have no display name: the UI shows the e-mail wherever the mock-ups show a name.
class RoleUpdate(BaseModel): role: Literal["Admin", "Member", "Viewer"]   # PATCH /api/users/{id}/role
class ShareIn(BaseModel): email: EmailStr                          # POST .../shares → 201 ShareOut
    # The owner types the exact e-mail (no user search for non-Admins); unknown e-mail → 404.
class ShareOut(BaseModel): user_id: UUID; email: str; role: str    # GET .../shares → list
# --- meetings and jobs ---
# POST /api/meetings (multipart: file, title, meeting_date?, speaker_count_hint?) → 201 MeetingOut
# POST /api/meetings/{id}/job/resubmit → 202 JobStatusOut ; DELETE endpoints → 204
class MeetingOut(BaseModel):      # GET /api/meetings, /api/meetings/{id}           (schemas/meetings.py)
    id: UUID; title: str; meeting_date: date | None; uploaded_at: datetime
    owner_email: str; inference_mode: str; job_status: str; has_recording: bool
    action_item_count: int; decision_count: int
class JobStatusOut(BaseModel):    # GET /api/meetings/{id}/job                       (schemas/jobs.py)
    status: str; failed_stage: str | None; stage_attempts: dict[str, int]
    queue_position: int | None; error_message: str | None; updated_at: datetime
    checkpoints: list[str]        # stages whose checkpoint is saved, e.g. ["preprocessing", "masking"]
    stages: list[str]             # stages this job runs, in order: stages_for_mode(meeting mode,
                                  # remote_diarization); cloud lists "diarizing" only with remote speakers
class SegmentOut(BaseModel):      # GET /api/meetings/{id}/transcript → list          (schemas/transcript.py)
    id: UUID; seq: int; start_ms: int; end_ms: int
    speaker_id: UUID | None; speaker_name: str | None; masked_text: str
class ActionItemOut(BaseModel):   # GET /api/meetings/{id}/items → list               (schemas/items.py)
    id: UUID; title: str; description: str; priority: str; assignee_name: str | None
    jira_account_id: str | None; parent_issue_key: str | None; state: str; jira_issue_key: str | None
class ActionItemUpdate(BaseModel):  # PATCH /api/items/{id}; every field optional; text is re-masked
    title: str | None = None; description: str | None = None; priority: str | None = None
    assignee_name: str | None = None; jira_account_id: str | None = None; parent_issue_key: str | None = None
class DecisionOut(BaseModel):     # GET /api/meetings/{id}/decisions → list
    id: UUID; statement: str; rationale: str | None
class ExportItemResult(BaseModel):  # POST /api/meetings/{id}/export → {"results": [...]}  (schemas/jira.py)
    item_id: UUID; status: Literal["created", "already_exported", "failed"]
    jira_issue_key: str | None; error: str | None
class JiraConfig(BaseModel):      # internal only, built from jira_connection with the token decrypted in memory
    site_url: str; account_email: str; api_token: str; project_key: str; issue_type: str
class JiraConnectionIn(BaseModel):   # PUT /api/jira/connection (api_token optional on update)
    site_url: str; account_email: str; api_token: str | None = None; project_key: str; issue_type: str = "Task"
    # project_key and issue_type: at most 32 characters (String(32)); issue_type, if sent, not empty
class JiraConnectionOut(BaseModel):  # GET /api/jira/connection — never returns the token
    site_url: str; account_email: str; project_key: str; issue_type: str; has_token: bool
    last_test_result: str | None; last_tested_at: datetime | None
class JiraTestResult(BaseModel):  # POST /api/jira/connection/test
    ok: bool; message: str
    issue_types: list[str] = []  # the project's issue types (no sub-task types), once it was reached
class JiraUser(BaseModel):        # GET /api/jira/users?q= → list
    account_id: str; display_name: str; email: str | None = None
```
