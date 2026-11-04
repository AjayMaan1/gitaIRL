# GitaIRL — Fidelity Redesign: High-Level Design & Implementation Plan

Phase 1 scope: C1–C6, H1–H7 (from AUDIT-INTERPRETATION-FIDELITY.md).
Phase 2 scope: M1–M12 and the remaining guardrails (G8 full glossary, G9 facts, G11 iconography, G12 golden set, G13 data).

---

## 1. Design principles

1. **Four layers, one direction.** Scripture (immutable, sourced) → Interpretation (locked, evidenced) → Content (variants) → Publication (certified). Nothing in a lower layer may be edited by a higher layer; nothing may be published that was not certified against the layer below it.
2. **Fail closed.** A missing, errored, or unparseable fidelity signal is a block, not a warning. `--force` can skip operational steps only.
3. **Gate, then rank.** Fidelity is a pass/fail gate. Engagement scores rank only what passed. They are never averaged.
4. **Certify what renders.** The exact on-screen/caption text is hashed after QA; render and upload refuse on mismatch.
5. **Translation ≠ interpretation.** A credited literal translation always appears before any paraphrase, on every surface.
6. **One identity.** Every artifact carries `verseRef` and `sourceHash`; every stage asserts them.
7. **Additive, versioned schema.** Existing flat fields consumed by Remotion stay; new fields are added under `schemaVersion: 2`. Legacy outputs are readable, marked `legacy`, never republished without re-certification.

---

## 2. Target pipeline

```
 fetch ──► base JSON (scripture layer, ±2 ctx, speaker role, unit)      [WP1, WP3, WP7]
   │        output/{ch}/{vs}/gita_verse.json   + latest_gita_verse.json
   ▼
 lock ──► lockedMeaning v2 (per-expert sources, evidence quotes, nullable tension)   [WP3, WP7]
   │        status: locked | needs_review  ──► needs_review BLOCKS until human approves
   ▼
 research (now AFTER lock, consumed by generation)                         [WP3]
   ▼
 strategy (hook types minus statistical_anchor; tone constraints)          [WP8]
   ▼
 generate variants (literalTranslation passed through; no self-rating)     [WP4, WP5]
   ▼
 field-level rewrite (--fix)  ◄── MOVED BEFORE review; rewrites ctx/emphasis [WP6]
   ▼
 expert panel (foreground, schema-validated) ──► fidelity.gate per variant [WP5]
   ▼
 entailment + lint + integrity (against source text, not only the anchor) [WP6, WP10]
   ▼
 select (vetoed variants hidden; hard error if chosen)                     [WP5]
   ▼
 qa_content ──► qa-certificate.json (hash of rendered fields)              [WP6]
   ▼
 images ─► render (verify_certificate.py gate) ─► narration (no persona; STT diff) [WP9]
   ▼
 upload (pre_post_check re-verifies certificate) ─► tracker advances HERE  [WP1]
```

---

## 3. Schema design (all additive; `schemaVersion: 2`)

### 3.1 Base verse JSON — `output/{ch}/{vs}/gita_verse.json`
```jsonc
{
  "schemaVersion": 2,
  "_id": "BG2.47",                       // canonical: no space. verse_id(ch, vs) helper everywhere
  "chapter": 2, "verse": 47,            // unchanged (Remotion)
  "verseRef": {
    "id": "BG2.47",
    "unit": ["BG2.47"],                  // ["BG2.62","BG2.63"] for multi-verse units
    "unitLabel": "2.47",                 // "2.62–63" on screen
    "numberingScheme": "vedicscriptures-701"
  },
  "speaker": "Sri Krishna",              // unchanged
  "speakerRole": "teacher",              // teacher | questioner | narrator
  "verseMode": "teaching",               // teaching | question | praise | narration | resolution
  "answeredIn": null,                    // "BG6.35" for question verses

  "sanskritLines": ["...", "..."],       // cleaned: no उवाच line, no ।।2.47।। suffix
  "attributionLine": "श्रीभगवानुवाच",      // kept separately for display if wanted
  "transliteration": "...",

  "literalTranslation": {                // NEW — the text that sits under the Devanagari
    "text": "Your right is to action alone, never to its fruits...",
    "author": "Swami Gambirananda", "sourceKey": "gambir", "tradition": "Advaita"
  },

  "sources": {                           // replaces translations/commentaries (old keys kept for compat)
    "verseTranslations":   [{"key":"siva","author":"Swami Sivananda","tradition":"Advaita/Integral","text":"..."}, ...],
    "bhashyaTranslations": [{"key":"sankar","author":"Sri Shankaracharya","tradition":"Advaita","text":"..."},
                            {"key":"raman","author":"Sri Ramanuja","tradition":"Vishishtadvaita","text":"..."},
                            {"key":"abhinav","author":"Sri Abhinavagupta","tradition":"Kashmir Shaiva","text":"..."}],
    "englishCommentaries": [{"key":"siva",...},{"key":"prabhu","tradition":"Gaudiya Vaishnava",...}],
    "sanskritCommentaries":[...], "hindiTranslations":[...], "hindiCommentaries":[...]
  },
  "context": {                           // NEW — ±2 verses, fetched at the same time
    "previous": [{"id":"BG2.45","sanskritLines":[...],"literalTranslation":"..."}, {"id":"BG2.46",...}],
    "next":     [{"id":"BG2.48",...}, {"id":"BG2.49",...}]
  },
  "sourceHash": "sha256(...)",           // over sanskritLines + literalTranslation + sources

  "chapterName": "सांख्ययोग", "chapterNameEnglish": "Sankhya Yoga",   // displayed instead of yogaPath
  "shatka": "Karma (1–6)",               // optional correct path tag
  "yogaPath": "...",                     // retained for hashtags only (Phase 2 corrects values)

  "lockedMeaning": { /* 3.2 */ },
  "fidelity": { "state": "unlocked|needs_review|locked", "humanApproval": null }
}
```

### 3.2 `lockedMeaning` v2
```jsonc
{
  "version": 2,
  "status": "locked",                    // locked | needs_review | approved_manual
  "locked": true,                        // kept for compat; derived from status
  "verseRef": "BG2.47", "sourceHash": "…", "verseMode": "teaching",
  "anchorMeaning": "…", "universalPrinciple": "…", "meaningBoundary": "…",
  "tension": null,                       // NULLABLE. No manufactured paradox.
  "expertConsensus": "4/4",
  "expertStatements": [{
      "expert": "The Scholar", "tradition": "Advaita Vedanta",
      "sourcesSeen": ["sankar","gambir","siva"],
      "meaning_statement": "…", "key_concept": "…", "not_this": "…",
      "evidence": [{"sourceKey":"sankar","quote":"…"}],   // REQUIRED
      "evidenceVerified": true,                            // quote fuzzy-matched against source text
      "confidence": 8 }],
  "approved_areas": [...], "rejected_areas": [...],
  "humanApproval": {"required": false, "by": null, "at": null, "note": null}
}
```
Rules: `status=locked` requires ≥3 statements with `evidenceVerified=true` agreeing; otherwise `needs_review`, which **blocks** generation until `lock_verse_meaning.py --approve --by <name> [--edit]` is run.

### 3.3 Variant (in `text-variants.json` and angle JSON)
```jsonc
{
  "id": "psychology", "angle": "Psychology",
  "verseRef": "BG2.47", "sourceHash": "…", "lockHash": "sha256(lockedMeaning)",
  "hookQuestion": "…", "overallSummary": "…", "takeaway": "…", "dailyLifeExample": "…",
  "applyTodayContext": "…", "applyTodayEmphasis": "…",   // CANONICAL
  "applyToday": "…",                                      // DERIVED on write (helper), never edited directly
  "captionExpansion": "…",                                // now a reviewed field
  "literalTranslation": { … copied from base … },

  "fidelity": {
    "gatePassed": false,
    "vetoed": true,
    "vetoReasons": ["meaning_guardian_veto", "entailment_contradiction"],
    "guardian":   {"meaning_adherence": 4, "principle_traceability": 5, "integrity": 6},
    "scholar":    {"doctrinal_accuracy": 5, "philosophical_depth": 6},
    "entailment": {"claims": [{"text":"…","kind":"scriptural","label":"CONTRADICTED","evidence":"…"}], "pass": false},
    "integrity":  {"speaker_voice": 7, "gita_dependent": 8, "seeker_trust": 5},
    "lint":       {"pass": true, "hits": []},
    "reviewedTextHash": "sha256(on-screen fields at review time)"
  },
  "scores": { "panelEngagement": 8.1, "rankScore": 8.1 },   // rankScore present ONLY if gatePassed
  "panelReviews": [...]                                      // schema-validated (3.4)
}
```
`aiRating` is removed from the generation prompt and from all scoring.

### 3.4 Panel review contract — `scripts/schemas/review.schema.json`
Per expert: `reviewer` must equal the expert name; `ratings` must contain exactly the expert's criteria keys, integers 1–10; `overall_rating` number; `flags` array of strings from the expert's allow-list (+ `hook_type_mismatch`); `suggestions` array. One retry on schema failure, then `reviewFailed=true`. A failed **Meaning Guardian** or **Vedantic Scholar** review ⇒ variant `gatePassed=false`, reason `fidelity_reviewer_unavailable`.

### 3.5 Certificate — `output/{ch}/{vs}/{angle}/qa-certificate.json`
```jsonc
{
  "verseRef": "BG2.47", "angle": "psychology", "sourceHash": "…", "lockHash": "…",
  "renderedFieldsHash": "sha256(json.dumps(fields, sort_keys=True))",
  "fields": ["hookQuestion","overallSummary","takeaway","dailyLifeExample","applyTodayContext",
             "applyTodayEmphasis","captionExpansion","punchline","setup","sanskritLines",
             "literalTranslation.text","literalTranslation.author","verseRef.unitLabel"],
  "checks": {"guardian":"pass","entailment":"pass","integrity":"pass","lint":"pass","fieldLimits":"pass"},
  "certifiedAt": "…", "certifiedBy": "qa_content.py@<git-sha>"
}
```
Consumers: `render_all_versions.sh` (via `verify_certificate.py`), `pre_post_check.py`, `upload_*.py`, `generate_narration.py`.

### 3.6 Pipeline state — `output/{ch}/{vs}/pipeline-state.json`
`{"verseRef":"BG2.47","sourceHash":"…","steps":{"fetch":"ok","lock":"ok",…},"trackerCommitted":false}`.
Every step calls `assert_identity(ch, vs)` against it before doing anything.

### 3.7 New data files
- `scripts/data/source-registry.json` — key → author, tradition, kind (verseTranslation | bhashya | commentary), language.
- `scripts/data/verse-units.json` — `[{"unit":["BG2.62","BG2.63"],"label":"2.62–63","reason":"single causal chain"}, …]`.
- `scripts/data/speaker-overrides.json` — verse → `verseMode` where the default role mapping is wrong (e.g. 11.15–46 → praise, 18.73 → resolution).
- `scripts/data/glossary.json` (v1, ~20 terms) — term → allowed renderings, disallowed renderings, gloss.
- `scripts/data/drift-phrases.json` — hard-fail phrases.
- `scripts/schemas/*.schema.json` — review, lockedMeaning, variant, certificate.

---

## 4. Logic changes by work package (Phase 1)

### WP1 — Verse identity & persistence (H1, enables C1)
- `fetch_gita_verse.py`: accept `--chapter/--verse` from the pipeline; `--no-advance` flag; write the **base JSON to `verse_dir`** and `latest`; fetch ±2 context verses; compute `sourceHash`; emit `{"verseRef": …}` on the last stdout line.
- `daily_pipeline.py`: resolve `_chapter/_verse` **after** Step 1 from the base JSON; pass `--chapter/--verse` to every script; fetch failure is fatal; remove the non-existent `auto_organize_images.py`; tracker advance moves to the final summary step (`fetch --commit-tracker`) so a failed run never skips a verse.
- New `scripts/verse_context.py`: `load_base(ch, vs)`, `verse_id(ch, vs)`, `assert_identity(ch, vs, data)`; all scripts import it instead of ad-hoc `current_verse()` fallbacks.

### WP2 — Fidelity gate module (C1, C2)
- New `scripts/fidelity.py`: `FidelityError`, `require_locked(base)`, `validate_review(review, expert)`, `compute_gate(variant) → GateResult`, `is_vetoed(variant)`, `write_certificate()`, `verify_certificate()`.
- `qa_content.py`: meaning checks no longer `return [], []` when unlocked — they raise `FidelityError("lock missing")`. Claude errors/parse errors → issues, not warnings. Missing keys → issue (no default 10).
- `--force` renamed semantics: `--force-ops` (calendar, images, thumbnails). No flag bypasses lock, gate, or certificate.

### WP3 — Source routing & evidenced lock (C3, + research reorder)
- `extract_sources()` replaces `extract_translations/extract_commentaries` using `source-registry.json`; legacy `translations`/`commentaries` keys still emitted for compat.
- `lock_verse_meaning.py`: per-expert routing (Scholar ← sankar `et`+`sc`, gambir, siva; Devotee ← raman `et`, adi, prabhu `ec`; Pragmatist ← siva `ec`, purohit, san; Psychologist ← all verse translations). No truncation. Prompts require `evidence[]`; `verify_evidence()` normalises whitespace/diacritics and fuzzy-matches (`SequenceMatcher ≥ 0.85`) against the routed source; unverified evidence ⇒ confidence capped at 3. Synthesis consensus counts only verified statements. `tension` may be `null`.
- `generate_verse_research.py` moves after lock; its output is passed to `generate_text_variants` as `RESEARCH NOTES` (bounded to ~600 words).

### WP4 — Two-tier text (C4)
- `select_literal_translation(sources)` — deterministic priority `gambir → siva → san → adi → purohit`; strip leading `2.47` numerals; store credit.
- Remotion: `types.ts`/`schema.ts` add optional `literalTranslation`, `verseRef.unitLabel`, `chapterNameEnglish`. `EnglishSlide.tsx`: Devanagari → **literal translation (credited, smaller serif)** → label "In today's words" → `overallSummary` karaoke. `InstagramStory`, `Cover`, `VerseStampSlide` add the credit line. Header shows `chapterNameEnglish`, not `yogaPath`.
- `generate_instagram_caption.py`: caption = hook → CTA → transliteration → literal translation + credit → summary → expansion → `BG x.y` → hashtags.
- Generation prompt: "You are not translating. The literal translation is shown to the viewer; your summary explains it in this angle's language. Never assert 'Krishna says X' unless X is in the literal translation." (enforced by WP6.)

### WP5 — Gate-then-rank panel (C2, H5, H4-partial)
- `expert_panel_review.py`: runs in the foreground (pipeline waits); prompts include `literalTranslation` and `captionExpansion`; every review passes `validate_review`; Guardian/Scholar failure blocks the variant; `fidelity.gate` computed; `rankScore` only for passing variants, from engagement-side experts; `aiRating` dropped from generation and scoring.
- `present_variants.py`: vetoed variants shown in a separate "BLOCKED" section with reasons, not selectable. `auto_select_top_variants` and both `create_version_jsons` implementations raise on a vetoed/blocked ID.
- `calibrate_panel.py`: `FIXED_WEIGHT_EXPERTS = {Meaning Guardian, Vedantic Scholar, Cultural Bridge Consultant}`; calibrates only engagement experts; weights file carries `panelVersion`; loader ignores mismatched versions; unit test asserts name parity with `EXPERT_PANEL`.

### WP6 — Entailment, rewrite ordering, certification (C5, H4, H7-lite)
- New `scripts/check_entailment.py`: (1) claim extraction per field, tagging `scriptural` (asserts what the verse/Krishna says) vs `applicative`; (2) scriptural claims judged against `literalTranslation` + all `verseTranslations` **only** (the anchor is withheld from this pass to break the closed loop) → ENTAILED / NEUTRAL / CONTRADICTED with quote; (3) applicative claims judged against anchor + boundary → CONSISTENT / NEUTRAL / CONTRADICTS. Fail on any CONTRADICTED/CONTRADICTS and on scriptural NEUTRAL. Deterministic add-ons: commentator-name provenance (name present ⇒ quote must fuzzy-match a fetched commentary), drift-phrase lint, `Krishna (says|teaches|tells)` regex requires an ENTAILED scriptural claim in that sentence.
- Pipeline reorder: `field_level_review.py --fix` runs right after generation and before the panel; it rewrites `applyTodayContext`/`applyTodayEmphasis` (not `applyToday`); `REVIEWED_FIELDS` += `captionExpansion`. Any later edit to an angle JSON invalidates its certificate (hash mismatch).
- `qa_content.py`: add `captionExpansion` to `FIELD_LIMITS`/`REQUIRED_FIELDS`; run entailment; on success write `qa-certificate.json`.
- `render_all_versions.sh`: `python3 scripts/verify_certificate.py --chapter --verse --angle` before each render; non-zero aborts. `pre_post_check.py` and uploaders call the same verifier.

### WP7 — Speaker & unit awareness (H2, H3)
- `fetch`: `speakerRole` from dataset speaker; `verseMode` from role + `speaker-overrides.json`; unit lookup in `verse-units.json` (fetch all verses in the unit, concatenate `sanskritLines`, set `unitLabel`); `_increment_verse` steps over whole units.
- `lock`: mode-specific templates — `question`: "What is Arjuna asking, what confusion does it voice, where is it answered?" (`answeredIn` required, answer verse's translation supplied); `praise`/`narration`: describe, don't prescribe. Tension nullable; `classify_hook_type` handles `tension=null`.
- Generation: mode-specific field instructions ("Arjuna asks…" framing; the teaching may only be stated from `answeredIn`, which is supplied).
- Integrity: "Krishna Voice Test" → "Speaker Voice Test" parameterised by `speakerRole`.
- Remotion: header "Chapter 2 · Verses 62–63" via `unitLabel`; `VerseStampSlide` shows the full unit's first line rather than `sanskritLines[1]`.

### WP8 — Hook/tone fabrication controls (H6)
- `statistical_anchor` behind `ENABLE_STATISTICAL_ANCHOR=false` (Phase 2 adds `facts.json`); correct/delete the Oppenheimer example.
- Hook lint in `qa_content`: digits or capitalised proper nouns (non-Gita) in `hookQuestion` ⇒ fail unless whitelisted.
- Tone constraints appended to `STRATEGY_PROMPTS`: *therapist* — "no mechanistic brain/neuroscience claims; describe experience, not anatomy"; *reversal* — "reverse a popular belief, never the verse; the anchor meaning is the ground you stand on"; *confession* — "the 'I' is the viewer; never a divine or scriptural 'I'".

### WP9 — Narration without a persona (C6)
- Archive `generate_krishna_tts*.py` MASTER_PROMPT path. New `generate_narration.py` takes a **certified** angle JSON only; allowed script = optional Sanskrit recitation → "Translation, [author]:" + `literalTranslation.text` → `overallSummary` (third person). First-person pronouns permitted only inside the verbatim translation. No Hinglish in Phase 1.
- New `verify_audio_transcript.py`: Whisper STT → normalised WER vs script ≤ 0.10, else fail; result recorded in the certificate (`checks.audio`).

### WP10 — Terminology v1 (H7)
- `glossary.json` v1 (ātman, dharma, karma, adhikāra, phala, saṅga, buddhi, yoga, jñāna, bhakti, mokṣa, Brahman, Īśvara, guṇa, prakṛti, puruṣa, māyā, yajña, saṃnyāsa, tyāga) + `drift-phrases.json`; lint in `qa_content` (hard fail on disallowed/drift, warn on ambiguous).
- Prompts receive tradition tags; instruction: "Where translations disagree, follow the literal translation; do not adopt tradition-specific vocabulary (e.g. 'Krishna consciousness', 'Supreme Personality of Godhead') unless it appears in the literal translation."

---

## 5. Implementation plan

### 5.1 Sequencing & dependencies
```
Week 1   WP1 identity/persistence ──► WP2 fidelity module ──► WP3 source routing + lock v2
Week 2   WP4 two-tier text (Remotion + caption)   ║   WP5 gate-then-rank panel      (parallel)
Week 3   WP6 entailment + reorder + certificate   ║   WP7 speaker/unit awareness    (parallel)
Week 4   WP8 hooks/tones, WP9 narration, WP10 glossary v1 ──► integration, shadow run, enforce
```
Effort (single engineer, elapsed): WP1 2d · WP2 1d · WP3 2d · WP4 2d · WP5 2d · WP6 3d · WP7 3d · WP8 1d · WP9 2d · WP10 1d · integration/tests 3d ≈ 22 working days. Two engineers ≈ 3 weeks (Remotion/caption work splits cleanly from Python).

### 5.2 Per-WP acceptance criteria
| WP | Done when |
|----|-----------|
| 1 | Running `daily_pipeline.py` twice on consecutive days produces two different, correctly labelled verse dirs; `assert_identity` is called in every script; fetch failure exits 2; tracker advances only after summary. |
| 2 | The audit's "inverted 2.47" fixture **fails** `qa_content.py` with `lock missing` when unlocked, and with `entailment_contradiction`/`guardian_veto` when locked. |
| 3 | Lock prompt for the Scholar contains Shankara's full `et`; ≥3 verified evidence quotes required for `status=locked`; `needs_review` blocks `generate_text_variants`. |
| 4 | EnglishSlide snapshot shows credited literal translation above the summary; caption contains transliteration + translation + credit; no slide shows `yogaPath`. |
| 5 | A review JSON without `meaning_adherence` is rejected and retried; a Guardian 2/10 yields `gatePassed=false`; `--auto` cannot select it; calibration leaves fidelity weights untouched; name-parity test passes. |
| 6 | Editing any rendered field after QA makes `render_all_versions.sh` abort; `captionExpansion` with "Shankaracharya says…" and no matching quote fails; field rewrite happens before the panel. |
| 7 | BG 6.34 produces a `question` lock with `answeredIn=BG6.35`; BG 2.62–63 renders as one unit with label "2.62–63"; `tension=null` accepted end-to-end. |
| 8 | No `statistical_anchor` assigned; hook with a number fails lint; tone constraints present in prompts. |
| 9 | Persona TTS entrypoint removed; narration script generated only from a certified JSON; STT WER check recorded in certificate. |
| 10 | Summary containing "your soul's energy manifests" fails lint; glossary loaded by `qa_content` and injected into prompts. |

### 5.3 Testing strategy
- **Unit (pytest, no LLM):** `verse_id`, speaker/unit mapping, `extract_sources` against three recorded dataset fixtures (Krishna / Arjuna / Sanjaya verse), evidence fuzzy-match, certificate hash, review-schema validation, calibrate name parity, literal-translation selection.
- **Contract tests with a stub LLM:** `CLAUDE_CMD` env var points to `tests/stub_claude.py` returning canned JSON (valid, invalid-schema, wrong-key, contradictory) — exercises gate logic deterministically.
- **Regression fixtures:** the audit's inverted‑2.47 variant; a "soul dies" narration script; a caption with an unsourced commentator quote; a stale‑verse pipeline run.
- **Remotion:** still-render snapshot for EnglishSlide/Story/Cover with and without `literalTranslation` and with a two-verse unit.
- **Seed golden set (5 verses) now, full 20 in Phase 2:** 2.47, 6.34, 18.66, 2.62–63, 9.22.

### 5.4 Rollout
1. **Shadow mode (3–5 verses):** gates compute and log (`fidelity.*`, certificate) but don't block; compare against manual judgement; tune entailment prompt and WER threshold.
2. **Enforce:** flip `FIDELITY_ENFORCE=true`; `--force` loses fidelity bypass.
3. **Migration:** extend `migrate_output_structure.py` to add `schemaVersion`, `verseRef`, `sourceHash`, `literalTranslation`, `sources` to existing outputs; mark old `lockedMeaning` as `status: legacy` (no evidence) — legacy verses need re-lock before any republish.
4. **Rollback:** schema is additive; Remotion falls back to current layout when `literalTranslation` is absent; gates can be set to shadow via env var.

### 5.5 Decisions (resolved)
1. **Literal translation:** Gambhirananda by default, Sivananda as fallback (`source-registry.json` → `literalTranslationPriority`; further fallbacks only for verses missing both). No rotation.
2. **Chapter 13 numbering:** dataset numbering on screen; caption and `verseRef.altNumbering.display` read "13.28 (13.27 in some editions)".
3. **Hinglish narration:** dropped. Narration is built only from certified text (`generate_narration.py`).
4. **Confession hooks:** kept, with the constraint that the "I" is the viewer's voice, never Krishna's (prompt + integrity check).
5. **No human-in-the-loop for `needs_review`.** Replaced by the automated resolution ladder in `lock_verse_meaning.py`
   (re-grounding → adjudication → literal fallback) and by the repair loops in `daily_pipeline.py` (blocked variants
   are regenerated with reviewer feedback; QA failures are regenerated with the QA issues). `--approve` survives
   only as an optional override tool. See DESIGN-FIDELITY-PHASE2.md §0.

---

## 6. Phase 2 (outline)
- **M1/M13** chapter-name display + corrected ṣaṭka tags; **M2** verse_id unification (done in WP1, extend to all lists); **M3** fixed in WP5; **M4/M5** `उवाच` regex, `।।n.m।।` strip, Ch 13 note; **M6/G11** `iconography_rules.json` applied in prompt generation and image QA, library timeline tags, fallback exclusion; **M7** research consumed (done WP3); **M8** persona descriptions → lenses; **M9** default "Teaching/Devotion" angle, fail-closed area scoring; **M10** drop failed variants; **M11** lunar special dates; **M12/G12** hazard-verse human triggers + 20-verse golden regression set.
- **G8** full glossary (~80 terms) with per-tradition renderings; **G9** `facts.json` whitelist and re-enable `statistical_anchor`; **G13** data normalisation tests on a full 701-verse dry fetch.
