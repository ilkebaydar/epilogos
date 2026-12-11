# AI usage log (course requirement)

The instructors measure how we use AI. Every branch has its own log file here, named after the
branch without `feat/`: `feat/wbs-1.1-db-schema` → `wbs-1.1-db-schema.md`. One file per branch means
nobody edits the same file, so there are no merge conflicts.

## What goes in a log file

1. **Prompts** — the important prompts, copied word for word (not every message). An important prompt
   is one that produced or changed a design, a schema, a whole module or a hard bug fix.
   For each: date, tool/model, the prompt, what the AI produced, and what you kept, changed or rejected
   and why. Never paste secrets, `.env` values or real meeting data into a prompt or into this file.
2. **Token usage** — one row per work session, numbers copied exactly from the tool, never estimated.

## Template (copy into a new file)

```markdown
# AI log — wbs-<id>-<module>
Member: <full name> · WBS: <id> · PR: <link when opened>

## Prompts

### P1 — 2026-12-11 · Claude Code (<model>)
**Prompt:**
> <the prompt, word for word>

**Result:** <what the AI produced, one or two lines>
**Kept / changed / rejected:** <what you did with it and why>

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-11 | <name> | <id> | Claude Code / <model> | … | … | … | … | `npx ccusage@latest session` | #… |
```

## Where to read token numbers

| Tool | Command or screen |
|---|---|
| Claude Code | `/usage` in the session, or `npx ccusage@latest session` / `daily` |
| Codex | `npx ccusage@latest codex session` |
| Antigravity | the context/quota meter (Settings → Appearance → Advanced) |
| Anything else | the tool's own usage page; write `n/a` if it shows nothing |

At the end of the project each member adds a **Total** row to each of their logs and, if the tool can
export it, a JSON file in `usage/<member-name>.json` (e.g. `npx ccusage@latest daily --json`).
