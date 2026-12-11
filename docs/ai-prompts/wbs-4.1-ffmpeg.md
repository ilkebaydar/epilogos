# AI log — wbs-4.1-ffmpeg
Member: Furkan Kural · WBS: 4.1 · PR: https://github.com/ilkebaydar/epilogos/pull/9

## Prompts

### P1 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt** (given with the personal brief `furkan.md`, `AGENTS.md` and `CONTRACTS.md`):
````text
@"C:\Users\furka\Downloads\AGENTS.md" @"C:\Users\furka\Downloads\furkan.md" @"C:\Users\furka\Downloads\CONTRACTS.md"


Read `furkan.md`, complete Section 0, and then start with Activity 1 (WBS-4.1).

Follow these strict rules:
- Keep everything strictly local: do NOT `git push`, do NOT open a PR, and do NOT send anything to GitHub.
- Create the local branch from `origin/project-template` as specified in Section 0 (`feat/wbs-4.1-ffmpeg`).
- Do NOT make any `git commit` yet, do NOT `git push`, and do NOT create any additional branches beyond that local branch from `origin/project-template`.
- Only edit my owned pipeline files and their corresponding unit tests (`app/pipeline/types.py`, `app/pipeline/preprocess.py`, and related unit tests); do not modify files owned by other teammates without telling me first.
```[cite: 3]
````

**Result:** `app/pipeline/types.py` (AudioChunk, RawSegment, SpeakerTurn, MediaInfo as in CONTRACTS
§2.1) and `app/pipeline/preprocess.py` (`probe`, `extract_audio`, `split_wav`), written after
`tests/unit/test_types.py` and `tests/unit/test_preprocess.py`. The FFmpeg tests generate their
own MP4/MKV/WAV/video-only/95-minute files with lavfi, so no real recording is used.
**Kept / changed / rejected:** kept. Commits were held back on purpose until the later pipeline
activities and an independent review were done.

### P2 — 2026-12-11 · Claude Code (Opus 5.5)
**Prompt** (an independent review, pasted; excerpt with the parts about WBS-4.1 — the full prompt
is in `wbs-6.3-benchmark.md`):
````text
An independent review was conducted (read-only). Address the findings below in order. First verify each finding against my code; if you find any item incorrect or unnecessary, state why and do NOT apply it. Rules: edit only files I own; do NOT push, do NOT open a PR, and do NOT create a PR/branch workflow beyond what is specified; ask `"Commit as <name> <email>? (yes/no)"` before every commit; do NOT add AI signatures to commit messages; do NOT alter commit dates; work test-first.

Note: the branch/working tree is in `C:\dev\dersler\softeng\proje\epilogos`. Nothing is committed yet (everything is untracked). This clone has no push blocker (pre-push hook), yet still do NOT push.

## A. Small code fixes before committing

1. **ffmpeg/ffprobe input hardening (`preprocess.py`):** Add `-protocol_whitelist file` and `-format_whitelist wav,matroska,webm,mov,mp4,m4a` for user-uploaded files (in `probe` and `extract_audio` commands, before `-i`). Write a test for this (e.g., command-line arguments and rejecting an HLS/m3u8 text file). Rationale: NFR-05/NFR-18, defense against network/local file access via a crafted playlist.
2. **`probe` duration fallback:** If `format.duration` is missing, fall back to the video/audio stream `duration`, and if still missing, to `tags.DURATION`. Prevent a valid MKV from being rejected just because duration is missing in the header. Write a test for this.
````

**Result:** FFmpeg input guard (`-protocol_whitelist file`, `-format_whitelist ...` before `-i`)
in `probe` and `extract_audio`; duration fallback to the stream duration and the Matroska
`DURATION` tag. Checked first against the real FFmpeg 9.1: it already refuses a playlist renamed
to `.mp4`, but a real `.m3u8` file was read without the guard. The tests fail when the guard is
removed.
**Kept / changed / rejected:** kept both. Changed: the playlist test checks that nothing is read
(FFmpeg's error text differs by version) instead of matching the word "whitelist".

### P3 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt:**
````text
B1 ve B2'yi sonra yapacağım şimdilik buraya kadar yaptıklarımı github'a yükleyeceğim, ekip arkadaşlarımın şu ana kadar push'larken, pr açarken vs nasıl bir yol çizdiklerini analiz et Sonra da bana yüklerken öneriler sun, sen hiçbir push, pr açma tarzı bir şey yapma sadece terminale yazılacak komutları adım adım listele
````

**Result:** analysis of the team's flow (branch per WBS from `project-template`;
test → feat → docs commits; PR body with Planned/Delivered and What/Tested/Notes; one approval,
green CI; merges by the repository owner) and a step-by-step command list.
**Kept / changed / rejected:** kept; changed by P4.

### P4 — 2026-12-12 · Claude Code (Opus 5.5)
**Prompt:**
````text
geçmişte dediğim push, pr yasağı vs şimdilik kalkıyor. Söylediğin planı aşağıdakileri katarak uygula:

1. Reviewer'a İlke'yi de ekle. Önerilen Enes ve Yunus. Ama şimdiye kadarki tüm onayları ve merge'leri İlke yaptı. `--reviewer itu-itis24-tekgozm21,YunusDogru,ilkebaydar` olsun.
2. E-posta adresim de kullanıcı adım da gözükebilir sıkıntı yok (furkan-kural şeklinde)
3. `Delivered` tarihi: PR'ı hangi gün açıyorsan o günün tarihi olmalı (şu an 12 Aralık). Dürüst tarih kuralı bu.
4. PR metinleri ölçülmeyenleri yazmalı. B1/B2'yi çalıştırmadığın için şunlar PR'larda net olmalı: NFR-07'nin uzun kayıtla ölçülmediği ve sayıların `language=en` değişikliğinden önceki koşulardan geldiği.
````

**Result:** branch rebased on `origin/project-template`; test commit checked red on its own in a
clean worktree (ImportError), feat commit green on its own; this log; push and PR with the three
reviewers; the PR states what was not measured.
**Kept / changed / rejected:** kept.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-12 | Furkan Kural | 4.1 | Claude Code / Opus 5.5 | 362 | 257.8K | 37.8M / 448.1K | n/a | `/usage` screen, whole session (covers WBS-4.1, 5.1, 6.1, 6.2, 6.3 and the review; not repeated in the other logs) | #9 |
