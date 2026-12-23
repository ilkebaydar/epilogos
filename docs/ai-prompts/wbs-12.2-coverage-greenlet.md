# AI log — wbs-12.2-coverage-greenlet
Member: Mehmet Enes Tekgöz · WBS: 12.2 · PR: https://github.com/ilkebaydar/epilogos/pull/93

## Prompts

### P1 — 2026-12-23 · Claude Code (Opus 5.6)
**Prompt:**
> yapıp yunusa pr aç. küçük bi ayarsa projenin çalışmasını etkilemeyecekse

(About issue #91: coverage reports the async API code as untested.)

**Result:** `[tool.coverage.run] concurrency = ["greenlet", "thread"]` in `pyproject.toml`. All test
steps of the CI with the CI's tracer: total coverage 93.38 % (CI on `662f448`) → 96.59 % (same
commit plus the setting); 1685 tests passed, 1 skipped; `ruff check` clean.
**Kept / changed / rejected:** Kept. No application code changed.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-23 | Mehmet Enes Tekgöz | 12.2 | Claude Code / Opus 5.5 + Opus 5.6 | 5.5: 1.9M; 5.6: 1.1M | 5.5: 1.6M; 5.6: 268.5K | 5.5: 918.1M / 6.6M; 5.6: 109.8M / 1.6M | $320.74 for both (5-hour limit 2%, weekly 22%) | usage report 2026-12-23T16:35Z ("may leave out earlier messages that haven't loaded"); whole session, cumulative: includes the earlier rows of this session ($318.76 latest), count only the latest, once | #93 |
