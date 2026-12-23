# AI log — wbs-12.4-extraction-dedup
Member: İlke Başak Baydar · WBS: 12.4 · Branch: `feat/wbs-12.4-extraction-dedup` · PR: #96

Planned: W9 (2026-12-21 – 2026-12-24) · Delivered: 2026-12-23

Started from a 24-minute cloud-mode test meeting (with the diarization tunnel) on 2026-12-23: 8
action items, of which one was a reworded duplicate ("Work with Max to make transition" / "Work
with Max on transition"), one was a question answered in the meeting ("Check taxonomy"), one was a
general goal ("Improve other quality indicators") and one an ongoing responsibility ("Own
replication lag escalations"). Prompts below are word for word (Turkish, as given).

## Prompts

### P1 — 2026-12-23 · Claude Code (claude-opus-5-5)
**Prompt** (the two pasted blocks are left out, as the README asks: they are the meeting's
extracted items and another member's AI review of them, summarised in the intro above):
> şimdi şuna geçiyoruz. bizim demoda göstereceğimiz ana modumuz cloud mode olacak tunnelli haliyle birlikte. bugün öyle ayağa kaldırdık sistemi, bir sorun yaşamadık. bir tane de test yaptık. test sonuçlarını onun claude'undan kontrol ettik.
>
> [pasted: the 8 action items from the review page]
>
> bunlar sonuçlardı. sonuçlar için şöyle dedi:
>
> [pasted: the other member's AI review of the 8 items]
>
> . ben de şöyle düşündüm extraction kısmı için ve şöyle mesaj yazdım: "şöyle yapmayı deneyeceğim aynı görev iki kere tekrarlanıyorsa tek görev olarak yazıp priority'i high yapmak gibi. en azından biraz iyileştirebiliriz. bir de sorunun cevabı toplantıda verilmişse task olarak çıkarım yapmasın ve tek seferlik iş değil sorumluluksa task atama diye task kurallarını güncelleyebiliriz bi claude ile de konuşayım" ne diyorsun bu işe

**Result:** a review against the code. Duplicates are already merged, but only on an exact title,
so the fix belongs in `_merge_results`, not in the prompt. Raising the priority of a duplicate was
advised against: the repetition comes from overlapping chunks, not from urgency, and rule 7 asks
for "Medium" when the transcript gives no priority. The answered-question rule already exists
(rule 3). A "responsibility is not a task" rule could drop real items; a "general goal is not a
task" rule was suggested instead.
**Kept / changed / rejected:** priority raise rejected; the other points narrowed in P2.

### P2 — 2026-12-23 · Claude Code (claude-opus-5-5)
**Prompt:**
> o zaman önce bir branch açalım. 1. kısım için priority high yapmayalım o halde, deterministik çözümle devam edelim. 2. cevaplanan soruyu görev yapmamak kısmı için few soh örneğini düzenleyelim ama pr açıklamasında bununişe yarayıp yaramayacağının belirsiz olduğunu, bunun biraz da kullanılan modelin başarısına bağlı olduğunu belirtelim. 3. için de promptta değişiklik yapmayalım ama pr notunda durumun extraction açısından sınırlama yaratacağını, bunun human gözle ayıklanması gerektiğini söyleyelim olur mu

**Result:** tests first, then: action items are merged when their titles share at least 75% of
their content words (Jaccard, filler words such as "to", "on", "with" ignored) and the assignees
do not conflict; the priority is not raised by a merge. The planning few-shot example gained an
answered "Should I check...?" question with no item in the expected output. No new prompt rule.
**Kept / changed / rejected:** kept. The 0.75 threshold was chosen so that "Review frontend PR" /
"Review backend PR" (0.5) and "Fix bug" / "Fix login bug" (0.67) stay apart (tests cover both).

### P3 — 2026-12-24 · Claude Code (claude-opus-5-5)
**Prompt:**
> pr 96 için change request istemiş bi bakalım

**Result:** the review's two points were checked against the code and both hold. Different
tasks of one assignee merged at 0.75 or more ("finance team" / "marketing team", "login" /
"signup", "team A" / "team B" with "a" dropped as filler), and two titles without Latin letters or
digits merged because both word sets were empty. Tests first (the review's three pairs and a
Cyrillic pair failed), then: one title's content words must contain all of the other's as well as
reach 0.75, "a" is no longer a filler word, and titles without words merge only when their
normalised text is equal. "Work with Max to make transition" / "Work with Max on transition" still
merges.
**Kept / changed / rejected:** kept, as the reviewer suggested.

## Token usage

| Date | Member | WBS ID | Tool / model | Input tokens | Output tokens | Cache read / write | Est. cost or plan usage | Source of the numbers | PR |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-23 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 68 | 20,361 | 1,994,932 / 60,644 | n/a | Claude Code session file (session `57934e8c`, opened for this branch): `usage` of all 30 responses from 2026-12-23T20:27:27Z (P1) to 20:42:46Z (token count); this table row itself is not counted | #96 |
| 2026-12-24 | İlke Başak Baydar | 12.4 | Claude Code / claude-opus-5-5 | 26 | 7,538 | 725,103 / 17,159 | n/a | Claude Code session file (session `bac4d8c3`): `usage` of the 12 responses from 2026-12-23T22:17:54Z (P3) to 22:20:35Z (token count); this table row itself is not counted | #96 |
