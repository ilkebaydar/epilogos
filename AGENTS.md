# Epilogos — rules for AI coding agents (AGENTS.md)

Read by every member's coding agent. Single source of truth for architecture, module boundaries and
working rules. Data model and interfaces: **`docs/CONTRACTS.md`** (part of these rules). Each member's
tasks: their personal brief (given to the agent directly, not in the repo). Read both before writing code.

This file wins over a brief. If something is missing, don't invent a convention: note it in the PR.

---

## 1. What we are building

Epilogos is a web platform for agile software teams. A user uploads a recorded meeting
(MP4/MKV/WAV, ≤ 1 GB, ≤ 90 min). The system:

1. extracts the audio (FFmpeg),
2. transcribes it into timestamped segments,
3. in local mode, labels speakers (diarization),
4. **masks sensitive data** (API keys, tokens, passwords, e-mail addresses) — always before any LLM call,
5. extracts **action items** and **decisions** with an LLM into schema-validated items,
6. lets the user review / edit / approve / reject items,
7. exports approved items to **Jira Cloud** as tasks or sub-tasks in one click.

Users also play the recording beside a clickable transcript, rename speakers, share, delete.

Requirements analysis: `docs/RequirementsSpec.md` on branch `docs/requirement-analysis`
(FR-01…FR-46, NFR-01…NFR-20, UC-01…UC-07, UI-01…UI-09, data model in §5.1).
Gherkin AC-01…AC-56 (Appendix A): only on `docs/requirements-spec` → `tests/acceptance/*.feature`.
The plan (WBS IDs, owners) is `docs/Project_Plan.md` on branch `docs/project-plan`.

**Demo target (code freeze 24 Dec, demo 25 Dec — dates pending the course poll):**
log in → upload a short meeting → watch progress → open transcript, click a line to seek →
review items → export to a Jira Cloud sandbox project. Cloud mode must work end to end.

---

## 2. Architecture (fixed — do not change without a team decision)

- **FastAPI monolith**, Python 3.11. REST API under `/api/...` (OpenAPI at `/docs`).
- **Server-rendered pages**: Jinja2 templates + Tailwind (CDN) + small vanilla JS that calls the REST API.
  No React/Next.js, no separate frontend build.
- **PostgreSQL 16** via SQLAlchemy 2.0 async (`asyncpg`), migrations with **Alembic**.
- **Celery + Redis** for background jobs; job state lives in **PostgreSQL** (Redis may lose messages).
- **Inference modes** (`INFERENCE_MODE` in `.env`):
  - `cloud` — **primary for the demo.** OpenAI-compatible APIs (Groq: Whisper large-v3 for STT, a hosted
    open model for extraction). No speaker labels in cloud mode (FR-18).
  - `local` — faster-whisper (CPU, int8) + pyannote.audio (CPU). LLM through the same
    OpenAI-compatible client pointed at a local server if one runs (vLLM needs CUDA: optional).
  - `stub` — deterministic fake outputs, **no network**. Used by CI and unit tests.
- **Deployment**: Docker Compose locally; Render free tier for cloud mode (single web service with an
  embedded worker). Owned by Enes (WBS-12.2).

### Repository layout (from the `project-template` branch)

```
app/
  main.py            app factory, router registration           (Yunus)
  core/
    config.py        Settings (pydantic-settings, reads .env)    (Yunus)
    security.py      password hashing, JWT create/decode         (Abdul)
    crypto.py        Fernet encrypt/decrypt for Jira token       (Abdul)
  db/
    base.py, session.py                                          (Yunus)
    models/*.py      SQLAlchemy models                           (Abdul)
    migrations/, create_admin.py  Alembic, first-Admin script    (Abdul)
  api/
    deps.py          get_db, get_current_user, require_role, get_meeting_for_user (Abdul; get_db Yunus)
    auth.py users.py shares.py                                   (Abdul)
    meetings.py      upload, list, detail, delete                (Enes: upload/delete; Yunus: list/detail)
    jobs.py          status, queue position, re-submit           (Yunus: status; Enes: re-submit)
    transcript.py    transcript, speaker rename, media stream    (Yunus)
    items.py         list/edit/approve/reject items, decisions   (Yunus)
    jira.py          connection, test, user search, export       (İlke)
    pages.py         all Jinja page routes                       (Yunus; templates per CONTRACTS)
  schemas/           Pydantic request/response + shared types    (owner of the feature)
  pipeline/
    types.py         AudioChunk, RawSegment, SpeakerTurn, MediaInfo (Furkan)
    preprocess.py    FFmpeg                                       (Furkan)
    transcribe.py    STT, cloud + local + stub                    (Furkan)
    diarize.py       pyannote                                     (Furkan)
    align.py         segment ↔ speaker alignment                  (Furkan)
    masking.py       PII/secret masking                           (Abdul)
    extract.py, prompts/  LLM extraction and prompt files         (İlke)
  services/
    llm_client.py    OpenAI-compatible + Instructor client        (İlke)
    jira_client.py   Jira Cloud REST v3                           (İlke)
    export_service.py approved items → Jira                       (İlke)
  workers/
    celery_app.py    Celery app, queues                           (Enes)
    tasks.py         job state machine, stage chain, checkpoints  (Enes: stub chain; Yunus: real stages)
    queueing.py      next_job, queue_position                     (Enes)
  templates/ static/ (see pages.py owners)
tests/
  unit/ integration/ security/ e2e/ acceptance/   (each owner tests their module; Enes owns infra + e2e + acceptance)
docs/
  CONTRACTS.md  ai-prompts/
pyproject.toml .env.example (Yunus) · docker-compose.yml Dockerfile .github/ tests/conftest.py (Enes) · alembic.ini (Abdul)
```

**Rule:** only edit files you own. The template is organised by layer (`api/`, `core/`, `db/`,
`pipeline/`, `services/`, `workers/`), so one member's module spans several folders: ownership is per
file as listed above, and unit tests go in `tests/unit/test_<file>.py`. Need a change in someone else's file? Ask them. Exception: a new dependency or settings key may go in your own PR (say so).

**Waiting on someone else's work:** before starting an activity whose brief lists "Depends on", run
`git fetch origin` and check the needed code is on `origin/project-template`
(`git log origin/project-template --oneline -- <file>`). If it is only on a remote branch
(`git branch -r`), say so. If it is not pushed at all, **stop and tell me**: who owns it, which
file/function is missing, and a one-line message for them. Until it lands, code against
`docs/CONTRACTS.md` with a stub, and re-check before opening the PR.

---

## 3. Working rules

### Code
- Python 3.11, type hints everywhere, `ruff check .` must pass (line length 100).
- Settings only through `app/core/config.py`; never read `os.environ` elsewhere; never hard-code secrets.
- Keep modules small and pure where possible (pipeline functions take data, return data, no DB).
- **Test-first, always:** for each activity first write tests from its FR/AC list, run them and see
  them fail, commit (`test(WBS-<id>): …`), then implement until they pass (`feat(WBS-<id>): …`).
- **Test DB:** `tests/unit/` uses no DB and no network (`INFERENCE_MODE=stub`, fakes). Anything that
  needs the DB goes to `tests/integration/` or `tests/security/` and uses **PostgreSQL** (never SQLite:
  JSONB, UUID), database `epilogos_test` from compose/CI, via the fixtures in `tests/conftest.py`
  (rollback per test).
- Log no secrets and no unmasked transcript text.

### Git and GitHub
- `project-template` is the integration branch; `main` stays untouched until code freeze.
- Branch per WBS activity **from `origin/project-template`**: `feat/wbs-<id>-<module>`, e.g.
  `feat/wbs-1.1-db-schema`.
  Before pushing: `git fetch && git rebase origin/project-template`.
- Commit messages: `<type>(WBS-<id>): <what>`, e.g. `feat(WBS-1.1): add models`.
  Small, focused commits; one PR per WBS activity per member.
- **Commits are authored by the team member who owns the work, from their own GitHub account.**
- **Ask before every commit and every PR.** Show the member the author that will be used
  (`git config user.name`, `git config user.email`, and the active account from `gh auth status`) and ask:
  *"Commit as <name> <email>? (yes/no)"*. Commit only after an explicit "yes". If the answer is no, or
  the identity looks wrong, stop and let the member fix it — never pick an identity yourself.
- **Never add yourself (the AI agent) as an author, co-author or contributor.** No `Co-Authored-By`
  trailer, no "Generated with …" line, no session link, no tool or model name in commit messages, PR
  titles or PR descriptions. AI use is documented in `docs/ai-prompts/` instead (see below).
  After each commit run `git log -1 --format=%B`; if any such line slipped in and the commit is not
  pushed yet, remove it with `git commit --amend` (message only) before pushing.
- **Never change commit dates** (no `--date`, no `GIT_AUTHOR_DATE`/`GIT_COMMITTER_DATE`, no rebasing
  history to look older). Late work is delivered now, honestly dated.
  In the PR description write: `Planned: <week/date from the plan> · Delivered: <today>`.
  The plan revision will record the delay.
- Open the PR with **target (base) branch `project-template`** — never `main`. CI must pass and at least
  one teammate is added as reviewer and approves before merging. Never push directly to
  `project-template` or `main`. At code freeze, `project-template` is merged into `main` through one PR
  and `v1.0.0` is released from `main`.
- `git pull --rebase` before you push. Never force-push `project-template` or `main`; on your own feature branch after a rebase, `git push --force-with-lease` is fine.

### AI usage and token log (course requirement — the instructors measure token use)
- One file per branch: `docs/ai-prompts/<branch-name>.md` without `feat/` (e.g. `wbs-1.1-db-schema.md`),
  so nobody edits the same file. Start it with the member's name.
- Format and template: `docs/ai-prompts/README.md`. After an important AI-assisted change (design,
  schema, whole module, hard bug), add the **prompt word for word**, the result, and what was kept,
  changed or rejected. Not every message, no raw chat dumps, never secrets or real meeting data.
- **Token usage — whenever an AI agent is used (any tool: Claude Code, Codex, Antigravity, Cursor, …):**
  the agent's token use must be tracked and written down. Before you finish each work session and
  before opening each PR, remind the member to read the usage figures from their tool and add one row to
  the token table in `docs/ai-prompts/<branch-name>.md` (columns and where to read the numbers: the
  README). Copy numbers exactly; never estimate; unavailable → `n/a`.
- At project end each member adds a total row (and, if the tool allows, a JSON export in
  `docs/ai-prompts/usage/<member-name>.json`).

### Definition of done for a WBS activity
1. The acceptance criteria in your brief and the related `AC-##` scenarios pass.
2. Unit tests for the module pass in CI with `INFERENCE_MODE=stub`.
3. `ruff check .` and `pytest` pass locally.
4. PR opened with the planned/delivered dates, reviewed and merged.
5. A few lines for the Design Spec / Test Spec added to your notes (your section of the reports).

---

## 4. Schedule (to be confirmed with `schedule.odp`)

| When | Milestone |
|---|---|
| 11–12 Dec | Template fixed (`af5008b`). Merge order: Yunus's skeleton (3.1) → Abdul's models (1.1) → the rest; until then pure modules and stubs |
| 13–17 Dec | All modules implemented, tests first (each member's first activities) |
| Week 11 | **Design Specification due** |
| 17–20 Dec | Integration: real stages in the chain (WBS-3.4), review + export, player, E2E |
| Week 12 | **Test Specification due** |
| 21–23 Dec | Bug fixing, benchmarks, demo data, Render deployment |
| 24 Dec | **Code freeze** — `project-template` → `main` PR, `v1.0.0` release on `main` (pending poll) |
| 25 Dec | **Demo** (pending poll) |
