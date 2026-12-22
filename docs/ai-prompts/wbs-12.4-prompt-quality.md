# AI log — wbs-12.4-prompt-quality
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `feat/wbs-12.4-prompt-quality` · PR: #87

Planned: W9 (2026-12-21 – 2026-12-24) · Delivered: 2026-12-23

Started from #81 (2 of 9 action items on a cloud-mode meeting were work done in the meeting itself)
and the AMI results of #69 (low decision precision in both modes). Instead of a second model that
checks the items (#81), the extraction prompt was reviewed as a whole. Prompts below are word for
word (Turkish, as given).

## Prompts

### P1 — 2026-12-22 · Claude Code (claude-opus-5-5)
**Prompt:**
> bence biz genel olarak promptumuzun kalitesine bakalım önce. bir de local ve cloud için ayrı promptlar mı olsa daha iyi tek bir sistem promptu mu? genel olarak promptu iyileştirebiliyorsak ona bakalım önce

**Result:** a review of `app/pipeline/prompts/extraction.py` against the #69 numbers. Advice: keep
one prompt for both modes (the #67 change improved both in the same direction; two prompts would
double the measuring; the mode differences are already handled in code). Six findings: no
definition of a decision; in-meeting work not covered; cloud transcripts have no speaker labels but
every few-shot example has them; temperature (claimed unset — wrong, see P3); weak title and
description guidance; duplicates across chunks (left alone before the freeze).
**Kept / changed / rejected:** kept one prompt. The rest was narrowed in P2.

### P2 — 2026-12-22 · Claude Code (claude-opus-5-5)
**Prompt:**
> 3 olmasın çünkü tunnel bağlanınca cloud mode içinde de speaker'lar tanımlanacak. ayrıca temprature önerin de çok katı o da olmasın. ama diğerleri olabilir. tek sorun şu ki promptu bizim örneklerle çok daraltıp modeli halisünasyona sokacak şeyler yapmamak önemli

**Result:** a draft with three changes (in-meeting work, a decision definition, title and
description wording), no new few-shot lines and general wording, so the model is not narrowed to
our own examples.
**Kept / changed / rejected:** rejected the speaker-label item (remote diarization will label cloud
transcripts too) and the temperature change.

### P3 — 2026-12-22 · Claude Code (claude-opus-5-5)
**Prompt:**
> o zaman temperature de ekleyelim ama çok katı olmasın. bunu da 12.4 prompt quality diye açalım haklısın

**Result:** checking `app/services/llm_client.py` showed `DEFAULT_TEMPERATURE = 0.1` is already
sent with every request (since WBS-8.0); the earlier claim that it was unset was wrong.
**Kept / changed / rejected:** temperature left at 0.1, so the before/after numbers only measure the
prompt. Branch named `feat/wbs-12.4-prompt-quality`, like the earlier prompt fix #67 (WBS-12.4).

### P4 — 2026-12-22 · Claude Code (claude-opus-5-5)
**Prompt:**
> şimdi şöyle, in the meeting itself gibi spesifik bir söylem beklemek ya da decision is demek filan bu sefer de karar çıkaramaz hale getirmez mi bizi

**Result:** the phrase tests only check the prompt text, the model never sees them; the real risk
is in the prompt. The decision rule was softened: it starts with what a decision is, kept broad,
and excludes only a proposal nobody agreed to and a status update (the draft also excluded facts,
explanations and restated action items). A merge condition was set: decision recall may drop by at
most one match, and precision must not fall; otherwise rule 4 comes out.
**Kept / changed / rejected:** kept the softened rule and the merge condition.

### P5 — 2026-12-22 · Claude Code (claude-opus-5-5)
**Prompt:**
> commitlemedim daha. gemini birçok öneri yaptı ama bana mantıklı gelenler şöyle:
>
> 1. En Büyük Eksik: evidence / source_quote Alanı Yok
> Bir önceki mesajda konuştuğumuz faithfulness garantisi için şemaya mutlaka transkriptten birebir alıntı alanı eklemelisin.
>
> Neden: Şu an model "description" üretirken detayı uydursa ya da yanlış kişiye atasa, arkadaki kodun bunu yakalama şansı yok.
>
> Çözüm: Her action_item ve decision nesnesine "source_quote": "..." alanı ekle. Çıktıyı aldıktan sonra Python tarafında bu alıntının orijinal transkriptte geçip geçmediğini kontrol et (in veya fuzzy match). Bu, özellikle Qwen 2.5 7B gibi küçük modellerde halüsinasyonu anında yakalamanı sağlar.
>
> Madde 6 (Speaker / Assignee): 3. örnekte Speaker 1: ... Zeynep, ... diyor, sonra Speaker 2 cevap veriyor. Modelin konuşmacı etiketleriyle (Speaker 2) gerçek isimleri (Zeynep) doğru eşleştirmesi güzel ama gerçek toplantılarda bu eşleşme her zaman net olmayabilir. Kurala "if ambiguous, prefer null over guessing" gibi bir güvence eklemek precision'ı korur. Bir de zaten Türkçe isim koymaya gerek yok örneklerde, İngilizce toplantılarla demoyu yapacağız.

**Result:** rule 6 got "If it is not clear who will do the work, use null rather than guessing"
(test first); the few-shot names became English (Mark, Anna, Sarah, Tom, Alex), which also removes
"Can", an English verb, as a name. `source_quote` was not added.
**Kept / changed / rejected:** kept the null rule and the English names. Rejected `source_quote`
for now: faithfulness was already 1.00 (cloud) and 0.87 (local), so the problem is items that the
meeting did say but that are not follow-up work, which a quote check does not catch; a 7B model
often does not quote word for word, so the check would also drop correct items; and it changes the
schema in `docs/CONTRACTS.md` two days before the freeze. Listed as future work with #81.

## Measurement

Same setup as #69 (`scripts/eval_extraction.py`), only the prompt differs; results in the PR
description of #87. Summary, same judge (`qwen/qwen3.8-27b`) for both prompts:

- cloud (`gpt-oss-120b`, 3 meetings): action precision 50% → 57%, decision precision 32% → 38%,
  recall one match lower each, faithfulness 1.00 → 1.00;
- local (`qwen2.5:7b`, 12 meetings): action precision 30% → 45%, decision precision 37% → 44%,
  action recall +2 matches, decision recall equal, faithfulness 0.98 (6 meetings).

The merge condition from P4 holds in both modes, so rule 4 stays. The local runs were first started
with the judge `openai/gpt-oss-20b`, as in #69, but its daily token limit was still used by the
previous day's runs; `qwen/qwen3.8-27b` has its own limit and already had local results for the
current prompt, so it judged both prompts.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-22 – 2026-12-23 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | n/a | n/a | n/a | n/a | not separable: the same session also covered #85, #83, #86, the Project Plan and #69 | #87 |
