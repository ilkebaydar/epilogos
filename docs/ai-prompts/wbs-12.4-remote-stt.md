# AI log — wbs-12.4-remote-stt
Member: Furkan Kural · WBS: 12.4 · PR: https://github.com/ilkebaydar/epilogos/pull/85

**Roles in this work**
- Furkan: set the goal, chose what to download and what to skip, approved the settings and the word-level matching, runs the service, talks to the owners of the other files.
- Claude Code agent: wrote the tests and the code, ran the measurements, reviewed the change.

## Prompts

### P1 — 2026-12-22 · Claude Code (Opus 5.6)
**Prompt:**
````text
Local transkripsiyona GPU seçeneği (#11)
GPU'da süre ve bellek ölçümü, atlanan 9 test (#19)
Uzaktan konuşmacı ayırmayı uzun kayıtla denemek (#66)

Bunlar benim işlerim
Diatrization'ını yanı sıra STT de benim bilgisayarda çalışan tunnel oluşturacağız, ayrıca diğer 2 issue'u da çöz
````

**Result:** `LOCAL_WHISPER_DEVICE=cuda` for faster-whisper; the service on the GPU computer also transcribes (same address, tunnel and token as the speakers), and the cloud provider takes over if it is off or fails; GPU time and memory in the benchmark. Measured on an RTX 5080 with Whisper small: AMI ES2004c (38.9 min) took 44.4 s + 31.6 s, a 90-minute recording joined from AMI meetings 106.2 s + 74.7 s. Through the public tunnel the 90 minutes took 229.7 s + 196.2 s, with 8 of 8 speakers (the number was given).
**Kept / changed / rejected:** no second service or tunnel. The transcript is deleted on the GPU computer as soon as the site has it. The service tries the GPU at start, because without the CUDA 12 cuBLAS library it only failed at the first recording.

### P2 — 2026-12-22 · Claude Code (Opus 5.6)
**Prompt:**
````text
peki şu anlık benim local'deki stt ile groq stt karşılaştır, doğruluk için, süre için ve çeşitli parametrelerle karşılaştır, bendeki halini nasıl en iyi seviyeye taşırız açıkla
````

**Result:** settings compared on three AMI meetings (70 min). large-v3 with the old settings was no better than small (WER 22.9 % and 22.5 %), because it invented text; without its own earlier text as context and with a more careful silence filter it reached 19.7 %.
**Kept / changed / rejected:** these two settings are in the code (`LOCAL_OPTIONS`). Groq was not measured: no key was used, so there is only an estimate from the same open model. Batched mode was faster but needs 9.8 GB of GPU memory: rejected.

### P3 — 2026-12-22 · Claude Code (Opus 5.6)
**Prompt:**
````text
peki şu anda sesi yazıya dökme ve kullanıcı belirleme ne düzeyde, bu işlemleri daha doğru bir hale getirme şansımız var mı varsa nasıl?
````
````text
Üçünü de ölç
````

**Result:** three ideas measured on the same meetings. Matching speakers word by word: 354 instead of 549 of 8,959 words given to the wrong person. A list of hint words: no gain. pyannote community-1 instead of 3.1: the same DER (13.8 % and 13.9 %).
**Kept / changed / rejected:** only the word-level matching was kept. The word times hold no text and are left out of every dump, so nothing unmasked can reach a checkpoint. The rules were chosen on the same three meetings, so the real gain may be a little smaller.

### P4 — 2026-12-22 · Claude Code (Opus 5.6)
**Prompt:**
````text
commit etmeden önce bi tekrar bakalım düzeltebileceğimiz bir şeyler var mı diye
````
````text
başkalarının dosyalarını değiştirme, bana söyle ben arkadaşlarıma mesaj atarım kendi dosyalarını düzeltmeleri için
````

**Result:** six problems found and fixed, among them a segment that could be split inside a word or a key, and a matching step that was slow for long meetings.
**Kept / changed / rejected:** the agent had also changed `config.py`, `.env.example`, `pyproject.toml` (Yunus) and `ci.yml` (Enes). These changes were taken out and sent to the owners as requests, so this branch needs Yunus's new settings before it can be merged.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-22 | Furkan Kural | 12.4 | Claude Code / Opus 5.6 | 12.3K | 125.4K | 27.2M / 351.9K | $10.84 (both models) | usage report of the session (Claude desktop app), read before the commit | #85 |
| 2026-12-22 | Furkan Kural | 12.4 | Claude Code / Haiku 5.5 | 30.5K | 2.8K | 0 / 0 | in the row above | same report | #85 |
