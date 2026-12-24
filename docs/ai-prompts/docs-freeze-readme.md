# AI log — docs-freeze-readme
Member: Muhammed Yunus Doğru · WBS: freeze (README) · PR: #103

**Roles in this work**
- Yunus: defined the sections and the rules (only what is in the repo, no invented features);
  reviewed every result; approves every push and PR.
- Claude Code agent: wrote the README from the repository and the merged documents, ran every
  command and opened every link in it, and presented the result to Yunus for approval.
- Gemini (Antigravity CLI, read-only): fact check of the draft against the repository files.

## Prompts

### P1 — 2026-12-24 · Claude Code (claude-opus-5-5)
**Prompt (word for word):**
> While #100, #101 and #102 wait for reviews, prepare the README for the freeze.
> Branch from origin/project-template: docs/freeze-readme. Rewrite README.md (English), based only on
> what is in the repo and the merged docs. Do not invent features.
>
> Sections:
> 1. Epilogos in one paragraph: meeting recording → masked transcript → action items and decisions →
>    review → Jira. Plus one screenshot from docs/ui-polish (the after-meetings or after-progress one).
> 2. Features: short list, each with its FR id from RequirementsSpec.md.
> 3. Architecture: one paragraph and the component list (FastAPI monolith, Jinja2 + Tailwind + JS,
>    PostgreSQL, Celery + Redis, inference modes), with a link to DesignSpec.md.
> 4. Inference modes:
>    - a table: cloud / local / stub, with what each needs and what leaves the server
>    - the remote STT and diarization settings (names only, no values)
> 5. Run it locally:
>    - docker compose and the manual way
>    - .env.example: which variables, never real values
>    - how to create the first Admin
> 6. Tests: how to run unit, integration and acceptance tests, plus the CI badge if there is a workflow.
> 7. Deployment: the Render blueprint, the free-plan limits, and the live URL
>    (https://epilogos.onrender.com).
> 8. Documents: links to Charter, Project Plan, Requirements, Design Spec (Test Spec "coming after the
>    freeze"), AGENTS.md, CONTRACTS.md and docs/ai-prompts/.
> 9. Team: the five names with their roles from the Charter, the course (BLG 411E, İTÜ, Fall 2026) and
>    the instructors.
> 10. Known limitations:
>     - consent not stored
>     - notifications only while a tab is open
>     - Render free plan sleeps and resets media
>     - #89's open points
>
> Check every command in the README by running it, and every link by opening it. Commits authored by
> Yunus, no AI lines; add an AI log like the others. Show me the rendered README before pushing.

**Result:** `README.md` rewritten from `.env.example`, `docker-compose.yml`, `render.yaml`,
`.github/workflows/ci.yml`, `app/core/config.py`, `app/db/create_admin.py`, `tests/conftest.py`,
`docs/test-runs/2026-12-19-e2e-cloud.md`, `docs/CONTRACTS.md` and the documents from #102 (Charter
roles, FR table, Design Spec §2.1, instructors from the cover pages). The screenshot is
`docs/ui-polish/wbs-11.1-ui-polish/after-meetings-1280.png` (demo data, all fictional).

**Checks (run on Windows, in a clean copy of the branch with #102's documents merged in and no
real `.env`):**
- Links: every relative link and anchor resolves; the CI badge, the CI page and
  https://epilogos.onrender.com answer 200 (`/health` → `{"status":"ok"}` after a 42 s wake).
- Docker Compose: `cp .env.example .env`, `SECRET_KEY` from the README's command, then
  `docker compose up --build`: all four services healthy, migrations applied, `/`, `/login` and
  `/docs` answer 200, stub mode. Port 5432 was taken by another project's container on this
  machine, so an extra override file moved only PostgreSQL's host port; the README command itself
  was unchanged.
- First Admin: `docker compose exec api python -m app.db.create_admin admin@example.com` created the
  Admin, who could log in. Without Docker the command starts and waits for the password on the
  console (Windows reads it from the console, so it could not be typed in automatically).
- Without Docker: `docker compose up -d postgres redis`, a new venv with Python 3.12 (Python 3.11
  is not installed here; the project needs 3.11 or newer), `pip install -e ".[dev]"`,
  `alembic upgrade head` on an empty database, `uvicorn app.main:app --reload` (`/health` and
  `/login` 200). The worker command failed on Windows with a pool PermissionError and started with
  `--pool=solo`, so the README says so. `pip install -e ".[dev,local]"` was not run: it downloads
  PyTorch and the speech models.
- Tests: `ruff check .` clean; `pytest tests/unit` 1414 passed, 32 skipped (the Windows-only
  `test_render_start` test deselected); `pytest tests/integration tests/security` 345 passed,
  1 skipped; `pytest tests/acceptance tests/e2e -rs` 47 passed, 12 skipped on the host (no
  FFmpeg); inside the API container 56 passed, 3 skipped (no Node.js there). The README now names
  both FFmpeg and Node.js as reasons for skips.
- Everything started for the check (containers, volumes, images, processes) was removed afterwards.

**Kept / changed / rejected:** see P2 for the changes from the fact check.

### P2 — 2026-12-24 · Antigravity CLI (Gemini, default model), read-only fact check

**Prompt, word for word** (followed by the README and its source files, not repeated here):

> You are fact-checking a README for a FastAPI web app against the project's own files, which are all
> included below. Rules: the README may only state what these files support; it must not invent
> features. Report every sentence in README.md that is NOT supported by, or contradicts, the other
> files (quote the README text, name the file and line that contradicts it or say "no source").
> Also report important facts from the sources that the README gets subtly wrong (numbers, names,
> limits, commands). Skip style. English, at most 400 words. Do not read any other file.

**Result and what was done:**
- Kept (changed in the README): a restart does not "lose no work", a job continues from its last
  checkpoint; in stub mode the Jira calls are simulated too, so only cloud and local mode send
  items to Jira; the upload date is optional and the speaker count applies only where speakers are
  labelled; the Jira issue type is configurable and the assignee optional; `app/core/crypto.py`
  added to the Jira row; Compose stops while `SECRET_KEY` is empty, so the manual steps now set
  `.env` before `docker compose up -d postgres redis` (confirmed by running it); CI also runs on
  push and validates `docker-compose.yml`; the Groq models are named as what `.env.example` sets.
- Rejected, checked against the repository: the screenshot, `/docs`, the `local` extra,
  `--pool=solo`, `.gitignore` and the FFmpeg skips do have sources (files Gemini was not given, or
  the command runs above); the live URL, the course and "Test Specification coming after the
  freeze" come from the prompt.
- Noted for the PR: the consent and notification limitations describe PR #100 and #101, which are
  not merged yet, and the document links need PR #102.

### P3 — 2026-12-24 · Claude Code (claude-opus-5-5), the setup guide and the logo

Prompt, word for word (`README_setup_draft.md` attached):

> Add the attached README_setup_draft.md to #103 (docs/freeze-readme):
> 1. The logo block replaces the "# Epilogos" line at the top.
> 2. "Set it up" goes after "Inference modes" and before "Run it locally"; add it to Contents.
> 3. The team decided not to detail local mode now. Replace section "3. Local mode with Ollama" with
>    one short paragraph: local mode runs speech-to-text, speaker labels and the language model on your
>    own computer. It needs Python 3.11+, FFmpeg, Ollama with a small model (e.g. qwen2.5:7b, since
>    the 120B cloud model does not fit), and a Hugging Face token for pyannote. The variables are in
>    .env.example. Keep the table row, pointing to this paragraph.
> 4. Check that every anchor in the new section exists (#settings-env, #the-first-admin, …) and
>    renders on GitHub, including the dark-mode logo.
> Commit as Yunus with the message "docs: add the setup guide and the logo to the README"; in the AI
> log say the setup text was written by Enes (keep his wording) and you only shortened section 3 and
> fixed links. Push to the same branch.

**Result:** the "Set it up" section and the logo block were written by Enes (Mehmet Enes Tekgöz) and
are kept in his wording. Claude Code only placed them, replaced section 3 ("Local mode with Ollama")
with the one paragraph from the prompt (the table row still points to it), added "Set it up" to the
Contents line and checked the links.

**Checks:** all 16 `#` links in the README resolve to a heading (GitHub's anchor rule applied to the
headings as GitHub's Markdown API renders them; no two headings share a name), including
`#settings-env`, `#the-first-admin`, `#inference-modes`, `#deployment` and the four step anchors;
the relative links `.env.example` and `render.yaml` exist. GitHub keeps the `<picture>` with the
dark-mode `<source>` (it wraps it in `themed-picture`); both logos are paths only, no fonts.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 | Muhammed Yunus Doğru | freeze | Antigravity CLI / Gemini (default model) | 40065 | 34710 (thinking_tokens 33464; total_tokens 74775) | 69730 / n/a | Google AI Pro plan | `usage` field of the `agy` JSON output (P2) | #103 |
| 2026-12-24 | Muhammed Yunus Doğru | freeze | Claude Code / claude-opus-5-5 | 198 | 58204 | 20201147 / 262274 | $7.30 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-24 14:38 (UTC+3) minus the 12:09 reading (total 295706130 − 275184307 = 20521823). Same session also covered opening PR #102, merging PR #89, stopping the demo and moving the demo files | #103 |
| 2026-12-24 | Muhammed Yunus Doğru | freeze | Claude Code / claude-opus-5-5 | 20 | 8440 | 2497647 / 18348 | $0.82 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session --json`, session `fef264da`, read 2026-12-24 17:36 (UTC+3) minus the 17:35 reading (total 29222913 − 26698458 = 2524455). P3, read before the commit | #103 |
