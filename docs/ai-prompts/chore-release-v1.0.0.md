# AI log — chore-release-v1.0.0
Member: Muhammed Yunus Doğru · WBS: 12.2 (release) · PR: #104

**Roles in this work**
- Yunus: decided the release steps, reviews every result and approves every push and PR.
- Claude Code agent: changed the test and `render.yaml`, ran the checks and drafted the release PR
  and the release notes for Yunus to approve.

## Prompts

### P1 — 2026-12-24 · Claude Code (claude-opus-5-5)
**Prompt:**
> Cancel the final run with a new recording and a login: no new upload today, to save the Groq quota.
> Enes ran the full flow on the live site this evening; I'll paste his notes and you write the record
> from them.
>
> Do this now instead:
> 1. Branch chore/release-v1.0.0 from origin/project-template: in render.yaml set branch: main and
>    update its comment. Push, open the PR to project-template with İlke, Enes and Furkan as reviewers,
>    and add the PR number to the AI log BEFORE asking for review. Branch protection now dismisses
>    stale approvals and needs the last push approved by someone else.
> 2. Draft, without opening it yet: the PR project-template → main ("Release v1.0.0": merged PRs and
>    doc links) and the v1.0.0 release notes (features, modes, known limitations from the README).
> 3. When I paste Enes's notes: write docs/test-runs/2026-12-24-e2e-cloud-final.md from them (tester:
>    Enes; PASS/FAIL only for what he reports, NOT RUN for the rest), branch docs/final-e2e, PR to
>    project-template with İlke and Furkan as reviewers, PR number in the AI log before review.
> Ask me before each push.

**Result:**
- `tests/unit/test_render_blueprint.py` (Enes's test, which pinned `project-template`) now expects
  `main`; it failed first, then `render.yaml` got `branch: main` with a new comment. All 10
  blueprint tests pass and `ruff check .` is clean.
- `main` holds only `README.md` (two commits, both already in `project-template`). Once this PR is
  merged, Render looks for the app on `main`, so the release PR (`project-template` → `main`) has
  to be merged right after it; the PR description says so.
- The release PR text and the v1.0.0 release notes are drafted outside the repository and not
  opened yet.

**Kept / changed / rejected:** kept. The CI badge in the README still points at
`project-template`; left for the release step.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 | Muhammed Yunus Doğru | 12.2 | Claude Code / claude-opus-5-5 | 80 | 27936 | 8198899 / 274140 | $4.39 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-24 19:14 (UTC+3) minus the 17:36 reading (total 314021394 − 305520339 = 8501055). Also covers the check of the live site, the README notification check after #101 and the cancelled final-run preparation | #104 |
