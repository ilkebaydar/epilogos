# AI log — chore-freeze-docs
Member: Muhammed Yunus Doğru · WBS: freeze (course documents) · PR: #102

**Roles in this work**
- Yunus: planned the freeze step with the course assistant; reviewed every result; approves every
  push and PR.
- Claude Code agent: made the merges, ran the checks and presented each step to Yunus for approval.
  The documents themselves were written by the team on their own branches; no document text was
  changed here.

## Prompts

### P1 — 2026-12-24 · Claude Code (claude-opus-5-5)
**Prompt (word for word):**
> Freeze step 1: bring the course documents into project-template. The course assistant confirmed this
> plan.
>
> 1. New branch from origin/project-template: chore/freeze-docs.
> 2. Merge these branches into it with normal merge commits (no squash, no rebase, so their history
>    and authors stay), in this order:
>    origin/docs/charter, origin/docs/project-plan, origin/docs/requirement-analysis,
>    origin/docs/design-spec.
>    Do NOT merge origin/docs/requirements-spec: requirement-analysis already contains all its commits.
>    Do NOT merge origin/docs/test-spec: it goes to main after the freeze.
>    Do not change any document text. If a merge conflicts, stop and show me.
> 3. Check:
>    - only files under docs/ changed (plus tests/.gitkeep from the charter)
>    - every image the documents link to exists in docs/images
>    - ruff and the full test run still pass
> 4. Show me the merge list and the changed files. After my yes:
>    - push
>    - open the PR to project-template with İlke, Enes and Furkan as reviewers
>    - title: "docs: bring the course documents into project-template for the freeze"
>    - description: list the four branches and their tags (charter-v1.0, project-plan-v1.0,
>      requirements-spec-v1.0 / requirements-analysis-v1.0, design-spec-v1.0), and say why
>      requirements-spec and test-spec are left out.
> Commits authored by Yunus, no AI lines. Add an AI log for this branch like the others.

**Result:**
- `chore/freeze-docs` from `project-template` `f050b07`, with four `--no-ff` merge commits in the
  given order: `docs/charter` (`db2e42a`), `docs/project-plan` (`a6999d7`),
  `docs/requirement-analysis` (`47f77af`), `docs/design-spec` (`7fae93f`). No conflicts.
- The branch was first built on `35e0bb4`. Before it was pushed, PR #89 was merged and the same
  prompt was sent again, so the branch was built again from the new `project-template` tip
  `f050b07`, with the same four branch tips and the same result.
- Before merging, checked that `docs/requirements-spec` (`278a1ec`) is fully contained in
  `docs/requirement-analysis`, and that each tag is on the branch merged for it.
- Changed: `docs/Charter.MD`, `docs/Project_Plan.md`, `docs/RequirementsSpec.md`,
  `docs/DesignSpec.md`, 19 images in `docs/images/`, and `tests/.gitkeep`. Nothing else.

**Kept / changed / rejected:** kept as asked; no document text changed (each file is identical to
its branch tip).

**Checks:** every changed file is byte-identical to the branch it came from; all 19 image links
(all in the Requirements Spec) resolve to files in `docs/images/`, and every image there is used;
the Design Spec and the Plan draw their diagrams in Mermaid. `ruff check .` clean; full suite
1806 passed, 45 skipped (one Windows-only test deselected; it also fails on project-template).

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-24 | Muhammed Yunus Doğru | freeze | Claude Code / claude-opus-5-5 | 88 | 18530 | 5594517 / 168330 | $2.84 API-equivalent (ccusage estimate; used through the Claude subscription) | `npx ccusage@latest session`, session `35f57e4d`, read 2026-12-24 12:09 (UTC+3) minus the 05:50 reading (total 275184307 − 269402842 = 5781465). Same session also covered rebasing and pushing PR #101, its PR-number commit and waiting on PR #89 | #102 |
