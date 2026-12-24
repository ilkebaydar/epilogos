<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="app/static/img/logo-dark.svg">
    <img src="app/static/img/logo.svg" alt="Epilogos" width="360">
  </picture>
</h1>

[![CI](https://github.com/ilkebaydar/epilogos/actions/workflows/ci.yml/badge.svg?branch=project-template)](https://github.com/ilkebaydar/epilogos/actions/workflows/ci.yml?query=branch%3Aproject-template)

Epilogos turns a recorded meeting into work items. You upload the recording; in the background it
extracts the audio, transcribes it into timestamped segments, masks sensitive data (API keys,
tokens, passwords, e-mail addresses) before anything is stored or sent to a language model, and
then extracts action items and decisions. You review the items beside the transcript and the
recording, edit, approve or reject them, and export the approved ones to Jira Cloud in one click.

Live: **https://epilogos.onrender.com** (free plan: the first request after a quiet period is slow,
see [Deployment](#deployment)).

![The meeting list](docs/ui-polish/wbs-11.1-ui-polish/after-meetings-1280.png)

**Contents:** [Features](#features) · [Architecture](#architecture) ·
[Inference modes](#inference-modes) · [Set it up](#set-it-up) · [Run it locally](#run-it-locally) ·
[Tests](#tests) · [Deployment](#deployment) · [Documents](#documents) · [Team](#team) ·
[Known limitations](#known-limitations)

## Features

Requirement ids refer to [`docs/RequirementsSpec.md`](docs/RequirementsSpec.md).

- **Accounts and roles:** registration and e-mail/password login with a 30-minute access token and
  silent renewal; the first Admin is created at setup (FR-01, FR-02). One role per user: Admin,
  Member or Viewer; only Admins change roles, and Viewers can read but not upload, edit, approve,
  reject, export or rename speakers (FR-03, FR-05, FR-06, FR-07).
- **Upload:** MP4, MKV or WAV, up to 1 GB and 90 minutes, with a title, an optional date (the
  upload date by default) and, where speakers are labelled, an optional speaker count; anything else is rejected naming the rule (FR-07, FR-08, FR-09).
- **Background processing:** jobs run in a queue with status and queue position, a failed stage is
  retried up to 3 times, a failed job can be re-submitted, and after a restart a job continues
  from its last checkpoint, ahead of the queued ones (FR-10–FR-14, FR-45, FR-46).
- **Transcript:** time-ordered segments; speaker labels in local mode, and in cloud mode when the
  optional remote service is reachable; speakers can be renamed per meeting (FR-15–FR-19).
- **Masking:** sensitive data is masked irreversibly before storage, and unmasked text never
  reaches the language model or Jira (FR-20, FR-21).
- **Extraction:** action items (title, description, priority, optional assignee) and decisions
  (statement, optional rationale), schema-validated (FR-22, FR-23, FR-24).
- **Review:** separate lists for action items and decisions; edit, approve or reject; states are
  kept, and exported items cannot change (FR-25–FR-28).
- **Jira Cloud:** an Admin sets up and tests the connection, and the token is stored encrypted
  (FR-04, FR-29, FR-30). One click exports every approved item with the configured issue type
  (Task by default) or as sub-tasks of a parent issue, with an optional assignee picked from the
  project's users; the Jira key is kept, a second
  export creates no duplicates, and Jira errors are retried (FR-31–FR-36).
- **Meetings and playback:** a meeting list (Admins see all, others their own and shared ones);
  the recording plays beside the transcript, a click on a line jumps there, and the current line
  is highlighted (FR-37–FR-40).
- **Sharing and deletion:** owners share and unshare meetings; owners or Admins delete the
  recording (the transcript and items stay) or the whole meeting; meetings a user cannot open
  answer 404 (FR-41–FR-44).

## Architecture

Epilogos is one FastAPI application (Python 3.11) that serves both the REST API under `/api`
(OpenAPI at `/docs`) and the server-rendered pages. A Celery worker runs the processing jobs; Redis
only carries the job id, and the job state and checkpoints live in PostgreSQL, so after a lost message or
a restart a job continues from its last checkpoint. The worker is the only part that calls the speech and language models;
only the API calls Jira, during export. The full design is in
[`docs/DesignSpec.md`](docs/DesignSpec.md); the data model and interfaces are in
[`docs/CONTRACTS.md`](docs/CONTRACTS.md).

| Component | Technology | Where |
|---|---|---|
| Web UI | Jinja2 templates, Tailwind CSS (CDN), small vanilla JavaScript; no front-end build | `app/templates/`, `app/static/` |
| REST API | FastAPI, Pydantic; JWT in an httpOnly cookie | `app/api/`, `app/schemas/` |
| Database | PostgreSQL 16, SQLAlchemy 2.0 (async, asyncpg), Alembic migrations | `app/db/` |
| Background jobs | Celery with Redis as the broker; one queue, one job at a time | `app/workers/` |
| Speech pipeline | FFmpeg, then speech-to-text and speaker labels by inference mode | `app/pipeline/` |
| Masking and extraction | Rule-based masking; an OpenAI-compatible client with Instructor for schema-validated output | `app/pipeline/masking.py`, `app/pipeline/extract.py`, `app/services/llm_client.py` |
| Jira | Jira Cloud REST API v3; the token is encrypted with Fernet | `app/services/jira_client.py`, `app/services/export_service.py`, `app/core/crypto.py` |

## Inference modes

`INFERENCE_MODE` in `.env` picks where the models run.

| Mode | What it needs | What leaves the server |
|---|---|---|
| `stub` (default) | Nothing. Deterministic fake transcript, speakers and items; used by CI and the tests | Nothing; the Jira calls are simulated too |
| `cloud` (used for the demo) | An OpenAI-compatible provider: `INFERENCE_API_BASE`, `INFERENCE_API_KEY`, `STT_MODEL`, `LLM_MODEL` (`.env.example` points at Groq with `whisper-large-v3` and `openai/gpt-oss-120b`) | The audio goes to the speech-to-text provider; only masked transcript text goes to the language model |
| `local` | `pip install -e ".[local]"` (faster-whisper, pyannote.audio), `HF_TOKEN` for the pyannote models, `LOCAL_WHISPER_MODEL`, `LOCAL_WHISPER_DEVICE`, `DIARIZATION_DEVICE`, and an OpenAI-compatible language model server you run yourself (for example Ollama) at `INFERENCE_API_BASE` | Masked transcript text, to your own language model server. The models are downloaded from Hugging Face on first use |

In cloud and local mode, exporting sends the approved items (already masked) to the Jira Cloud
site the Admin has configured.

**Remote speech service (optional, cloud mode).** `scripts/diarize_server.py` can run on another
computer (for example a team member's GPU machine) to add speaker labels, and optionally to
transcribe as well. Settings, names only:

- `DIARIZATION_URL`: the service address; empty means no speaker labels in cloud mode
  (https only, except for localhost)
- `DIARIZATION_TOKEN`: a shared token, the same on both computers
- `REMOTE_TRANSCRIPTION`: `true` makes that service transcribe too; the cloud provider takes over
  if it is off or fails

The remote service receives the audio.

## Set it up

Pick what you want to run. Every path starts the same way:

```bash
git clone https://github.com/ilkebaydar/epilogos.git
cd epilogos
cp .env.example .env
```

| I want to… | Mode | Follow |
|---|---|---|
| look around, no keys and no models | `stub` | [1. Try it](#1-try-it-stub-mode) |
| process real recordings with a hosted provider | `cloud` | [2. Cloud mode](#2-cloud-mode-on-your-computer) |
| keep the audio and the models on my computer | `local` | [3. Local mode](#3-local-mode-with-ollama) |
| put it on a public address | `cloud` | [4. Render](#4-deploy-your-own-copy-on-render) |

Two values in `.env` are needed on every path. The commands that generate them are under
[Settings](#settings-env):

- `SECRET_KEY`: at least 32 characters
- `JIRA_ENCRYPTION_KEY`: a Fernet key. The app starts without it in development, but a Jira
  connection cannot be saved. Keep the same key: a stored Jira token cannot be read with another one.

Keys and passwords belong only in `.env` or in the Render dashboard, never in a commit.

### 1. Try it (stub mode)

Set the two values above and leave `INFERENCE_MODE=stub`. Then:

```bash
docker compose up --build
```

Open http://localhost:8000 and [create the first Admin](#the-first-admin). Transcripts and items are
fake in this mode, whatever you upload.

### 2. Cloud mode on your computer

1. Create an API key at an OpenAI-compatible provider that offers both speech-to-text and a language
   model. The defaults in `.env.example` are for [Groq](https://console.groq.com/keys).
2. Change these lines in `.env`:

   ```ini
   INFERENCE_MODE=cloud
   INFERENCE_API_BASE=https://api.groq.com/openai/v1
   INFERENCE_API_KEY=<your key>
   STT_MODEL=whisper-large-v3
   LLM_MODEL=openai/gpt-oss-120b
   ```

3. Start it with `docker compose up --build`. After a later change in `.env`, run
   `docker compose up -d` again so that the containers get the new values.

There are no speaker labels in this mode unless you also run the
[remote speech service](#inference-modes).

### 3. Local mode with Ollama

Local mode runs speech-to-text, speaker labels and the language model on your own computer. It needs
Python 3.11 or newer, FFmpeg, [Ollama](https://ollama.com/download) with a small model, for example
`qwen2.5:7b` (the 120B model of cloud mode does not fit), and a Hugging Face token for pyannote. The
variables are in [`.env.example`](.env.example).

### 4. Deploy your own copy on Render

[`render.yaml`](render.yaml) describes everything Render has to create.

1. Fork this repository. In your fork, set `branch` in `render.yaml` to the branch you want to deploy.
2. In the Render dashboard, create a new Blueprint and select your fork.
3. Render asks for the values that are not in the file:

   | Variable | Value |
   |---|---|
   | `JIRA_ENCRYPTION_KEY` | a new Fernet key; the app does not start without it |
   | `INFERENCE_API_BASE`, `INFERENCE_API_KEY`, `STT_MODEL`, `LLM_MODEL` | the same as in [cloud mode](#2-cloud-mode-on-your-computer) |
   | `DIARIZATION_URL`, `DIARIZATION_TOKEN` | empty, unless you run the remote speech service |
   | `REMOTE_TRANSCRIPTION` | `false`; the app does not start if it is empty |

   `SECRET_KEY`, the database and Redis are set up by Render. There is no `.env` file on Render: change
   a value later under the service's environment settings, which deploys the service again.
4. When the deploy is finished, `https://<your service>.onrender.com/health` answers
   `{"status":"ok"}`.
5. Create the first Admin from your computer, in an environment where the app is installed
   (`pip install -e .`): in your local `.env`, set `DATABASE_URL` for a moment to the database's
   *External Database URL* from the Render dashboard, with `postgresql+asyncpg://` at the start
   instead of `postgresql://`. Run `python -m app.db.create_admin <your e-mail>`, then put the old
   value back.

See [Deployment](#deployment) for the limits of the free plan.

## Run it locally

### Settings: `.env`

Copy [`.env.example`](.env.example) to `.env` and fill it in. Never commit `.env`; it is in
`.gitignore` and `.dockerignore`. The variables:

| Group | Variables |
|---|---|
| Application and security | `APP_ENV`, `SECRET_KEY` (at least 32 characters; required), `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`, `INFERENCE_MODE` |
| Database and Redis | `DATABASE_URL`, `REDIS_URL` |
| Models | `INFERENCE_API_BASE`, `INFERENCE_API_KEY`, `STT_MODEL`, `LLM_MODEL`, `LOCAL_WHISPER_MODEL`, `LOCAL_WHISPER_DEVICE`, `HF_TOKEN`, `DIARIZATION_DEVICE`, `DIARIZATION_URL`, `DIARIZATION_TOKEN`, `REMOTE_TRANSCRIPTION` |
| Media and limits | `MEDIA_DIR`, `MAX_UPLOAD_MB`, `MAX_DURATION_MIN` |
| Jira | `JIRA_ENCRYPTION_KEY` (a Fernet key; required when `APP_ENV=production`) |

`.env.example` shows how to generate `SECRET_KEY` and `JIRA_ENCRYPTION_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### With Docker Compose

Needs Docker with Compose v2.

```bash
cp .env.example .env          # then set SECRET_KEY in .env: Compose does not start without it
docker compose up --build
```

This starts PostgreSQL 16, Redis 7, the API with migrations applied, and one worker, in stub mode
unless `.env` sets `INFERENCE_MODE`. Open http://localhost:8000 (API docs at
http://localhost:8000/docs).

### Without Docker

Needs Python 3.11 or newer, FFmpeg on the `PATH`, PostgreSQL 16 and Redis 7.

```bash
cp .env.example .env          # set SECRET_KEY; DATABASE_URL and REDIS_URL point at your servers
docker compose up -d postgres redis   # optional: PostgreSQL and Redis in Docker, with the test database
python -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"       # add the "local" extra for local mode: ".[dev,local]"
alembic upgrade head
uvicorn app.main:app --reload
```

In a second terminal, the worker:

```bash
celery -A app.workers.celery_app worker -Q heavy -c 1 --prefetch-multiplier=1 --loglevel=info
```

On Windows add `--pool=solo` to the worker command.

### The first Admin

Registration only creates Members (FR-01), so the first Admin is created on the command line. The
password is asked twice and must have at least 8 characters.

```bash
docker compose exec api python -m app.db.create_admin admin@example.com   # with Docker Compose
python -m app.db.create_admin admin@example.com                           # without Docker
```

Further Admins are promoted from the Users page.

## Tests

The tests always run in `stub` mode and ignore `.env`, so no API key is used. Unit tests need no
database; the others use the `epilogos_test` database (Docker Compose creates it) on the
PostgreSQL server at `localhost:5432`, or on the server in the `DATABASE_URL` environment variable,
and roll back each test.

```bash
ruff check .
pytest tests/unit                          # no database, no network
pytest tests/integration tests/security    # PostgreSQL
pytest tests/acceptance tests/e2e -rs      # Gherkin scenarios AC-01 to AC-56, and the end-to-end test
```

Scenarios that need FFmpeg or Node.js are skipped where they are missing; `-rs` lists every skip
and its reason. With Docker Compose the tests can also run inside the API container, which has
FFmpeg:

```bash
docker compose exec api pytest tests/acceptance tests/e2e -rs
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs ruff, checks
`docker-compose.yml`, runs all test groups with FFmpeg installed and enforces 70 % line coverage, on
every push and pull request to `project-template` and `main`.

## Deployment

[`render.yaml`](render.yaml) is a Render blueprint for cloud mode on the free plan: one web service
(the API and an embedded Celery worker, started by `scripts/render-start.sh`), a free Key Value
instance as the broker and a free PostgreSQL database, all in Frankfurt. Secrets are not in the
file: Render generates `SECRET_KEY`, and the model, Jira and remote-service settings are entered in
the Render dashboard.

Live: **https://epilogos.onrender.com**

Free-plan limits:

- The web service has 512 MB and 0.1 CPU for the API and the worker together, and sleeps after
  15 minutes without requests; the next request wakes it, which takes a while (42 seconds when
  checked on 24 December). A job that
  was interrupted continues from its last checkpoint.
- Recordings are kept on the instance's temporary disk (`/tmp/media`) and are lost on every
  restart, redeploy or wake. Transcripts and items stay in PostgreSQL.
- The free PostgreSQL database expires 30 days after it is created.
- The Key Value broker has 25 MB and is not persistent; job state is in PostgreSQL.
- Groq's free plan allows about 200,000 language model tokens a day.

## Documents

| Document | Link |
|---|---|
| Project Charter | [`docs/Charter.MD`](docs/Charter.MD) |
| Project Plan | [`docs/Project_Plan.md`](docs/Project_Plan.md) |
| Requirements Specification and Analysis | [`docs/RequirementsSpec.md`](docs/RequirementsSpec.md) |
| Design Specification | [`docs/DesignSpec.md`](docs/DesignSpec.md) |
| Test Specification | coming after the freeze |
| Rules for coding agents | [`AGENTS.md`](AGENTS.md) |
| Data model and interfaces | [`docs/CONTRACTS.md`](docs/CONTRACTS.md) |
| AI use and token logs | [`docs/ai-prompts/`](docs/ai-prompts/) |

## Team

Team **4 Bytes**, BLG 411E Software Engineering, İstanbul Technical University (İTÜ), Fall 2026.
Instructors: Ayşe Tosun Kühn and Tolga Ovatman.

| Member | Role (from the Charter) |
|---|---|
| Furkan Kural | Product Owner and Audio Pipeline Developer |
| İlke Başak Baydar | Project Manager and Integration Developer |
| Muhammed Yunus Doğru | Backend Lead and Core API Developer |
| Abdul Akhundzada | Security and Database Administrator |
| Mehmet Enes Tekgöz | QA and DevOps Lead |

## Known limitations

- **Consent is not stored.** The privacy-notice and consent boxes on the register form are checked
  in the browser only. Explicit consent under KVKK must be provable, so a real deployment needs
  the consent time and the notice version saved with the user.
- **Notifications only while a tab is open.** The job-ended messages and browser notifications come
  from the pages' own polling; there is no push service.
- **Render free plan.** The service sleeps and wakes slowly, recordings are lost on every restart
  and wake, and the database expires after 30 days (see [Deployment](#deployment)).
- **End-to-end run of 19 December** ([`docs/test-runs/2026-12-19-e2e-cloud.md`](docs/test-runs/2026-12-19-e2e-cloud.md)):
    - masking missed spoken forms of an e-mail address and a password; this was fixed afterwards
      (PR #72, #82, with unit tests), but the end-to-end run has not been repeated;
    - speaker labels in cloud mode (PR #85, #88) came after the run and are not covered by it;
    - retry and re-submit of a failed job were not exercised in the run; integration tests cover
      them;
    - Jira export was not part of the run; it was tested by hand against a real Jira Cloud project.
