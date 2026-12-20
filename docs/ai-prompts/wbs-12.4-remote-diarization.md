# AI log — wbs-12.4-remote-diarization
Member: Furkan Kural · WBS: 12.4 · PR: https://github.com/ilkebaydar/epilogos/pull/66

## Prompts

### P1 — 2026-12-20 · Claude Code (Opus 5.5)
**Prompt:**
````text
Önce AGENTS.md ve docs/CONTRACTS.md dosyalarını oku. Ben Furkan. "Remote diarization" işinin bana ait kısmını yap: Render'daki site INFERENCE_MODE=cloud olarak kalacak, yalnızca speaker diarization benim bilgisayarımın GPU'sunda çalışacak ve Render ona bir HTTPS tunnel üzerinden ulaşacak.

KURALLAR
- Güncel origin/project-template üzerinden başla. Branch açmadan önce (önerim: feat/wbs-12.4-remote-diarization) ve her commit, push ve PR'dan önce bana sor.
- Yalnızca benim dosyalarımı ve app/core/config.py ile .env.example içindeki yeni ayarları değiştir. stages.py, tasks.py, runners.py, render.yaml, CONTRACTS.md, templates ve static dosyalarına dokunma; sahiplerinin ne değiştirmesi gerektiğini listele.
- Önce testleri yaz, fail ettiklerini göster, sonra kodu yaz. Unit test'ler network, GPU veya DB kullanmasın.
- Token, ses içeriği veya transcript metnini asla ekrana veya log'a yazma. .env içindeki gizli değerleri okuma.
- DIARIZATION_URL boşken bütün modlar bugünkü gibi çalışmalı.
- Kod, yorumlar, commit mesajları ve dokümanlar İngilizce olsun; benimle Türkçe konuş.

AYARLAR
- DIARIZATION_URL (varsayılan boş), DIARIZATION_TOKEN (SecretStr, varsayılan boş), DIARIZATION_DEVICE (cpu | cuda, varsayılan cpu).
- URL var ama token yoksa configuration error ver. localhost dışında https zorunlu olsun.

1) BİLGİSAYARDAKİ SERVİS: scripts/diarize_server.py (FastAPI, INFERENCE_MODE=local ile çalışır)
- POST /jobs (ses dosyası, isteğe bağlı 1-20 arası num_speakers, client'ın verdiği job id) hemen 202 dönsün. GET /jobs/{id} queued | running | done | failed durumunu, bitince turns listesini dönsün. DELETE /jobs/{id} de olsun. GET /health hiçbir ayrıntı vermesin.
- /health dışındaki her route Bearer token istesin ve token constant time karşılaştırılsın. Token yoksa servis açılmasın. Yalnızca 127.0.0.1 adresini dinlesin. OpenAPI docs sayfaları kapalı olsun.
- Aynı job id iki kez gelirse iş iki kez çalışmasın. Aynı anda tek iş çalışsın ve event loop'u bloklamasın. Upload boyutunu dosya akarken sınırla, kuyruk uzunluğunu da sınırla.
- Gelen dosyayı güvenilmez say: mevcut korumalı extract_audio ile aç. Client'tan gelen hiçbir değeri dosya yolunda kullanma. Sesi başarıda, hatada ve servis açılışında sil; eski sonuçları süresi dolunca temizle.
- Mevcut diarize() fonksiyonunu kullan. Modeli açılışta bir kez, DIARIZATION_DEVICE üzerinde yükle. cuda istenmiş ama yoksa açık bir hatayla dur.

2) RENDER TARAFI: app/pipeline/diarize.py
- diarize(audio_path, num_speakers) imzası değişmesin. Cloud modda DIARIZATION_URL doluysa audio.wav dosyasını .mka içinde FLAC olarak sıkıştır (INPUT_GUARD bunu kabul ediyor), gönder, sonra kısa isteklerle durumu sor. Hiçbir istek işin tamamını beklemesin, çünkü tunnel'lar isteği yaklaşık 100 saniyede kesiyor.
- Job id'yi sesin hash'i ve kişi sayısı ipucundan üret; böylece retry aynı işi kullansın.
- Retry sayısı ve toplam süre sınırlı olsun. Dönen turns verisini doğrula. Token'ı taşıyan isteklerde redirect takip etme.
- Bilgisayar kapalı, ulaşılamaz veya çok yavaşsa ya da bozuk veri dönerse: gizli bilgi içermeyen bir warning yaz ve [] dön. Bu durumda assign_speakers speaker=None bırakır ve iş kişisiz olarak tamamlanır.
- Belleği düşük tut: Render'da 512 MB var. Dosyayı stream et, Render'da torch veya pyannote import etme.

3) app/pipeline/transcribe.py
- Remote diarization açıkken kısa segment'ler, kişiler belli olmadan birleştirilmesin. assign_speakers sonrasında kullanılmak üzere, farklı kişileri asla birleştirmeyen pure bir merge_short_segments(segments) fonksiyonu sun.

4) DOĞRULAMA
- .venv ile ruff check . ve bütün pytest'i çalıştır.
- Sonra gerçek servisi tmp/venv-gpu ile (PyTorch CUDA orada kurulu) localhost'ta, HF_HUB_OFFLINE=1 ve PYANNOTE_METRICS_ENABLED=false ile çalıştır. tmp/ami/audio/ES2004a.Mix-Headset.wav dosyasını gerçek client ile gönder; süreyi ve bulunan kişi sayısını raporla. Beklenen: 4 kişi.
- Şunları da gerçekten dene: yanlış token, kapalı servis, iş sürerken kapanan servis, aynı işin iki kez gönderilmesi.
- Tailscale kurma, tunnel açma, Render'a dokunma. Buna hazır olduğunda bana söyle.

5) BİTİRİŞ
- Windows PowerShell için servisi başlatma ve durdurma adımlarını kısaca yaz.
- Enes ve Yunus'un yapması gereken değişiklikleri dosya ve fonksiyon adlarıyla tam listele.
- Neyi test ettiğini, neyin fail ettiğini ve neyi doğrulayamadığını raporla.
````

**Result:** tests first (35 failed, 57 errors and one file that could not be imported, before the code), then `scripts/diarize_server.py`, the remote client in `app/pipeline/diarize.py`, `compress_audio` in `preprocess.py`, the public `merge_short_segments` in `transcribe.py`, and the three settings. Checked over localhost with the real model on an RTX 5080: AMI meeting ES2004a (17.5 min, 33.6 MB WAV, 10.5 MB FLAC) came back in 18.3 s with 4 speakers. A wrong token, a service that is off, a service killed during a job, and the same job sent twice were tried for real as well. Not checked: a real tunnel, Render, and the whole job chain (the stage is still skipped in cloud mode until `stages.py`, `tasks.py` and `runners.py` change).
**Kept / changed / rejected:** the audio is sent as a raw body and not as a form, because FastAPI stores a whole form before it checks the token or the size. The client asks for the job before it uploads, so a wrong token costs no upload and a retry finds the finished job. `Settings` no longer prints its input in validation errors: it would have put the token and the other keys in the log.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-20 | Furkan Kural | 12.4 | Claude Code / Opus 5.5 | 4.7K | 82.1K | 5.2M / 210.3K | $4.38 | usage report of the session (Claude desktop app), read before the PR | #66 |
