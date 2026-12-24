# AI log — wbs-1.3-crypto
Member: Abdul Akhundzada · WBS: 1.3 · PR: https://github.com/ilkebaydar/epilogos/pull/24

**Roles in this work**
- Abdul: directed the work; chose strict key handling (no fallback key); reviewed every result;
  approved every commit, push and PR.
- Claude Code agent: wrote the tests and `app/core/crypto.py`, checked compatibility with
  `app/api/jira.py`, and presented each step to Abdul for approval.

## Prompts

### P1 — 2026-12-12 · Claude Code (claude-opus-5-5)
**Prompt:**
> start WBS-1.3 crypto

**Result:** Branch `feat/wbs-1.3-crypto` from `origin/project-template`. Found that İlke's fallback
in `app/api/jira.py` derives a key from `SECRET_KEY` or a fixed seed when `JIRA_ENCRYPTION_KEY` is
empty, and one of her tests relies on it; asked how the real module should behave.
**Kept / changed / rejected:** See P2.

### P2 — 2026-12-12 · Claude Code (claude-opus-5-5)
Context: options were strict (always raise), a dev fallback like İlke's, or a fallback only in
`APP_ENV=test`.
**Prompt:**
> Strict: always raise (Recommended)

**Result:** Test-first `tests/unit/test_crypto.py` (13 tests), then `app/core/crypto.py`:
`encrypt`/`decrypt` with Fernet and the key from `get_settings()` only; `CryptoConfigError` for a
missing or malformed key in every environment; `DecryptionError` (a `ValueError`) for a changed
key or damaged data with a "re-enter the Jira token" message; errors raised `from None` so no key
or token reaches a traceback; nothing logged. One test of İlke's (`…encrypts_without_env_key`)
needs one line removed; verified locally and reverted, message sent through Abdul.
**Kept / changed / rejected:** Kept. After #17 was merged, the NFR-02 test was added
(`tests/security/test_jira_token_storage.py`): it saves a token through the real endpoint into
PostgreSQL and scans the row, the responses and the logs; a deliberately broken `encrypt` made it
fail, so it does catch a leak.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | Abdul Akhundzada | 1.3 | Claude Code / claude-opus-5-5 | see `wbs-7.1-masking.md` | — | — | — | shared interval with WBS-7.1, recorded once there | #24 |
