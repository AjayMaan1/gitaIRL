# GitaIRL — Interpretation Fidelity Audit

Scope: every point in the pipeline where the meaning of a Bhagavad Gita verse can be diluted,
inverted, fabricated, or mis-attributed. Findings are ordered by severity. Each has a location,
evidence, why it matters doctrinally, and a fix. Section 3 proposes a guardrail architecture.

Verified by simulation (copy of repo, no network, no Claude CLI needed):
- A variant teaching the literal inverse of BG 2.47 ("results are everything; quit if no reward")
  passed `qa_content.py` with `ALL CLEAR` when `lockedMeaning` was absent.
- `_id` produced by fetch is `BG2.47`; `FAMOUS_VERSES` uses `BG 2.47` → famous detection never fires.
- The Vedantic Scholar's prompt receives the transliteration as `"k\na"` (string sliced `[:2]`).
- After calibration, the Meaning Guardian's weight silently drops from 0.25 to 0.10 (name mismatch).
- A Meaning Guardian review scoring 2/10 under a non-canonical key is read as 10/10 → no veto.

---

## 1. CRITICAL — structural fidelity failures

### C1. Every meaning check is fail-open
`qa_content.py` `check_meaning_integrity`, `check_applytoday_fidelity`, `check_hook_faithfulness`,
`check_area_approved` all begin with `if not locked.get("locked"): return [], []`.
`locked` is False on 2/4 consensus, on any exception in synthesis, when `--force` is used, and
(most importantly) whenever `lockedMeaning` is simply missing from the JSON that QA reads.
No script in the repo writes `output/{ch}/{vs}/gita_verse.json` (the base file that
`lock_verse_meaning.save_locked_meaning()` writes into and `qa_content`/`expert_panel_review` read
from). `fetch_gita_verse.py` writes only `latest_gita_verse.json` and the legacy dated folder.
Result: the entire fidelity layer can silently become a no-op while the pipeline reports success.

### C2. The Meaning Guardian "veto" does not veto
`expert_panel_review.py`: `meaningVetoed` / `fidelityVetoed` only append a string to `redFlags`.
`finalScore = (aiRating + panelRating) / 2` ignores them; `daily_pipeline.auto_select_top_variants`
sorts by `finalScore` only; `create_version_jsons` never checks flags. Additional holes:
- veto reads `ratings["meaning_adherence"]` with default **10**; the prompt template shows
  `"criterion_1_name"` so the model may return other keys → veto never fires;
- a failed Guardian call returns `ratings: {}` → adherence 10 → passes;
- the panel runs in the background with stdout/stderr → DEVNULL and a 5‑minute timeout, after which
  the pipeline "continues with AI ratings only". In `--auto` mode nobody sees this.

### C3. The acharyas are fetched but never shown to the "experts"
Dataset keys `sankar.et`, `raman.et`, `abhinav.et` are the English renderings of Shankara's,
Ramanuja's and Abhinavagupta's *bhashyas*. `extract_translations()` files them as "translations"
at dict positions 7–9. Every prompt builder then slices `list(translations.items())[:4]` (lock) or
`[:3]` (variants, panel), so the experts see Sivananda, Prabhupada, Purohit (and Sankaranarayan) only.
`english_commentaries` contains only `ec` = Sivananda + Prabhupada, truncated to **300 chars** (lock)
and **200 chars** (panel). The "Advaita Scholar" never sees Shankara; the "Vishishtadvaita Devotee"
never sees Ramanuja; they answer from model memory. `TEXT-HANDLING-AND-SOURCES.md` claims the
opposite authority hierarchy ("Ancient commentaries — primary interpretation").

### C4. Interpretation is presented on screen as translation
`EnglishSlide.tsx` renders: BHAGAVAD GITA → Chapter X · Verse Y → Devanagari → yoga name → then
`overallSummary` in the slot the code itself comments as `/* 6. English translation */`.
`overallSummary` is an angle-specific paraphrase ("Career/Professional", "Psychology"…), with
Sanskrit terms banned. No literal translation appears anywhere in the reel, story, cover, or caption.
A viewer reads the shloka, the citation, and a sentence about their performance review and is told,
implicitly, that this is what Krishna said. This is the single largest dilution vector in the product.

### C5. The text that is reviewed is not the text that is rendered
Pipeline order: 3b panel review → 3c user selects → 3d version JSONs → **3f `field_level_review.py --fix`**
rewrites `overallSummary/takeaway/dailyLifeExample/applyToday` in the angle JSON that Remotion renders.
The rewritten text is never re-seen by the Meaning Guardian or the integrity checks (only by the same
model's self-check "Reader" pass). Secondary bug: it rewrites `applyToday`, but
`ApplyTodaySlide.tsx` renders `applyTodayContext` + `applyTodayEmphasis` when both exist → the rewrite
silently never reaches the screen, while the caption uses `applyToday`. Two different CTAs ship.

### C6. "Krishna persona" TTS fabricates first‑person scripture
`generate_krishna_tts*.py` MASTER_PROMPT: "recreate the persona of Lord Krishna … Hinglish script …
ensure the wisdom sounds like it's coming from the Bhagavad Gita but applied to modern contexts",
driven by an arbitrary `--topic`, with no verse, no translation, no lock, no review. This is the
textbook definition of hallucinated scripture, spoken in the first person as Bhagavan. It also violates
the project's own rule "Always Sanskrit, never Hindi". The shipped `tts-timestamps.json` for 2.12
contains: *"The soul is eternal, the body dies, the soul dies."* — an outright contradiction of the verse.

---

## 2. HIGH — interpretation and attribution risks

### H1. Verse identity can drift (wrong chapter/verse on published content)
`daily_pipeline.main()` resolves `_chapter/_verse` from `latest_gita_verse.json` **before** Step 1
runs `fetch_gita_verse.py`, which then advances to the next verse and overwrites that file. Steps that
pass `--chapter/--verse` explicitly (research, lock, create_version_jsons, QA) now target yesterday's
verse; steps that call `current_verse()` (variants, panel, field review) target today's. With explicit
`--chapter/--verse`, fetch is still invoked without args → tracker advances on a different verse.
Fetch failure is non‑fatal ("Some preprocessing steps had issues (non‑fatal)") → stale verse reused.
`auto_organize_images.py` referenced in Step 1 does not exist.

### H2. The pipeline is speaker‑blind
Only 1.1–2.10 are skipped. ~85 verses spoken by Arjuna or Sanjaya remain (2.54, 3.1‑2, 3.36, 4.4,
5.1, 6.33‑34, 6.37‑39, 8.1‑2, 10.12‑18, 11.1‑4, 11.15‑31, 11.36‑46, 11.51, 12.1, 13.1, 14.21, 17.1,
18.1, 18.73; Sanjaya 11.9‑14, 11.35, 11.50, 18.74‑78). Prompts say "Deliver ONLY the verse teaching:
what the speaker says", the lock demands "something Krishna would recognize as his teaching", and QA runs
a "Krishna Voice Test". Arjuna's *doubt* (6.34 "the mind is restless… like the wind") will be published
as Krishna's *teaching*, and a faithful rendering of Arjuna's confusion gets penalised.

### H3. One verse = one teaching is a false atomic unit
Many verses are half a sentence or one item of a list: 2.42‑44, 2.62‑63 (the causal chain), 3.36→3.37
(question→answer), 6.20‑23, 6.34→6.35, 13.8‑12 (jnana qualities), 16.1‑3, 18.51‑53. Each gets an
independent `anchorMeaning` and the synthesis prompt insists "every great verse contains a tension …
name that tension" → paradoxes are manufactured for list verses. No `±2 verse` context is supplied to
the lock, research, or generation prompts; the research prompt asks "what comes before and after" and
the model must recall it from memory.

### H4. `captionExpansion` is the designated home for Sanskrit terms and "commentator insights" — and is the only field nobody reviews
Generation prompt: "Sanskrit terms and commentator insights belong in captionExpansion". It is
generated from 3 translations and no commentaries, then excluded from `EXPERT_PANEL` prompts,
`REVIEWED_FIELDS`, `FIELD_LIMITS`, `REQUIRED_FIELDS`, and `check_meaning_integrity`. It is published
verbatim in the Instagram caption. "Shankaracharya says…" here is unverifiable by construction.

### H5. The system is built to drift toward virality
- `aiRating` (hookStrength/specificity/emotionalAngle/coherence/shareability — zero fidelity
  dimensions, self‑graded by the generating call) is 50% of `finalScore`.
- `calibrate_panel.py` re‑weights **all** experts by concordance with engagement; fidelity reviewers
  (who by design do not predict virality) decay toward the 0.05 floor. Its default name list
  ("Trauma‑Informed Psychologist", "Content Effectiveness Coach") does not match the live panel, so
  once `panel-weights.json` exists the Meaning Guardian falls to the 0.10 default. Effective fidelity
  weight today ≈ 22%; after calibration, lower.
- README advertises a panel (Psychologist 15%, Effectiveness Coach 10%) that the code doesn't have.

### H6. Hook types and tones that invite fabrication
- `statistical_anchor`: "Must contain a specific number, name, or verifiable fact" — prioritised for
  famous verses. Its own example is wrong: Oppenheimer recalled 11.32 *after* Trinity (1965 interview),
  not "before the first nuclear test"; "35,000 decisions a day" is an unsourced factoid welded to a claim
  the verse does not make ("only one of them matters"). No fact whitelist, no check.
- `therapist` tone: "your brain does X because Y" → pseudo‑neuroscience attached to shlokas.
- `reversal` tone: "Being present is terrible advice" → rewarded for contradicting conventional wisdom,
  which on a Gita account is often the Gita's own teaching.
- `confession` (first‑person "I") on a Krishna‑branded account can read as Bhagavan confessing.

### H7. Terminology is flattened with no controlled vocabulary
"NO Sanskrit terms" in `overallSummary`; each variant independently picks renderings: ātman→"soul"
(Abrahamic connotations of a created, separate soul), dharma/adhikāra→"duty"/"right",
Brahman/Īśvara/Puruṣottama→"God", pāpa→"sin", mokṣa→"freedom". Prabhupada's translations (which insert
"Krishna consciousness", "Supreme Personality of Godhead") are blended with Advaitic Sivananda without
any tradition tag, so sectarian positions get adopted at random per variant.

---

## 3. MEDIUM — data, labelling, iconography

| # | Finding | Location | Fix |
|---|---------|----------|-----|
| M1 | `yogaPath` labels are wrong and are displayed on the slide and drive hook‑type/hashtag selection: Ch 2 "Jnana Yoga" (it is Sāṅkhya Yoga), Ch 8 "Bhakti Yoga" (Akṣara‑Brahma), **Ch 16 and 17 "Karma Yoga"** (Daivāsura‑Sampad‑Vibhāga; Śraddhātraya‑Vibhāga). | `fetch_gita_verse.YOGA_PATHS`, `chapter-metadata.json` | Display the chapter's actual name (`translation`); keep a separate, correct ṣaṭka label (Karma 1‑6 / Bhakti 7‑12 / Jñāna 13‑18) if you want a path tag. |
| M2 | Famous‑verse detection never fires (`BG2.47` vs `"BG 2.47"`); 11.33 comment says "Vishvarupa" (that is 11.32 "kālo'smi"). | `classify_hook_type.py:39`, `classify_reel_structure.py:20` | Normalise IDs in one helper; unit test. |
| M3 | Transliteration string sliced `[:2]` → "k\na" in every panel prompt. | `expert_panel_review.py:~300` | Treat as string. |
| M4 | Speaker line filter only matches `उवाच |` / `उवाच।`; the dataset's `श्री भगवानुवाच` / `अर्जुन उवाच` (no trailing daṇḍa) likely passes through as "line 1" of the verse; `VerseStampSlide` then shows `sanskritLines[1]` = first half. Verse‑number suffix `।।2.47।।` is kept on screen. | `fetch_gita_verse.build_props` | `re.search(r"उवाच\s*[|।]?\s*$", line)`; strip `।।\d+\.\d+।।`. Verify on one fetched JSON. |
| M5 | Chapter 13 has 35 verses in this dataset (includes Arjuna's opening verse). Shankara, Gambhirananda, Sivananda use 34‑verse numbering, so "BG 13.28" on screen ≠ 13.27 in those books; Sivananda's `et` prefix numbers may disagree with `_id`. | data | Pick and document one scheme; for Ch 13 show "13.28 (13.27 in some editions)". |
| M6 | Iconography errors baked into prompts: Dhṛtarāṣṭra "silk blindfold across his eyes" (he was born blind; the blindfold is **Gāndhārī's**); Kṛṣṇa as charioteer in "golden armor" (he was unarmed by vow). Library contains Abhimanyu‑chakravyūha and Bhīṣma‑on‑arrows images — events *after* the Gita — eligible as fallbacks for any verse. | `generate_image_prompts.SPEAKER_VISUAL`, `library/` | Static iconography rule table (see G13). |
| M7 | `verse-research.md` is generated *before* the lock (so its lock section is always empty) and is never read by any downstream script. | `daily_pipeline.STEPS` | Move after lock or feed it into generation. |
| M8 | Fabricated credentials on LLM personas ("PhD, BHU, 3 books"). Harmless internally; misleading if "reviewed by 7 experts" is ever said publicly. | `expert_panel_review.EXPERT_PANEL` | Describe as lenses, not people. |
| M9 | Default 6 angles are all self‑help (Career, Relationships, Self‑Awareness, Modern Life, Psychology, Short‑Form); "Philosophical" exists only in `--full-mode`. Bhakti chapters (7‑12) and metaphysical verses (13‑15) are forced through these doors. `score_life_areas` approves everything on failure; Short‑Form is always approved. | `generate_text_variants.ANGLE_DISTRIBUTION` | Add a "Teaching/Devotion" angle by default; fail closed on scoring failure. |
| M10 | `[Generation failed for …]` placeholder variants are not filtered out downstream; rating fallback is a neutral 5.0. | `create_variant` | Drop failed variants; never assign synthetic scores. |
| M11 | `SPECIAL_DATES` has Republic Day but not Gītā Jayantī (Mokṣadā Ekādaśī) or Janmāṣṭamī. | `fetch_gita_verse.SPECIAL_DATES` | Lunar‑calendar lookup table per year. |
| M12 | Cultural/ethical hazard verses have no special handling: 4.13 (cāturvarṇya), 9.32 (women/vaiśya/śūdra), 1.40‑44 (varṇa‑saṅkara), 16.7‑20 (āsurī nature — a "Relationships" angle becomes "how to spot toxic people"), 2.31‑38 (fight! — literalised as aggression), 18.66 (antinomian misreading), 3.35 ("never change careers"). | none | Manual‑review list + golden regression set (G14). |

---

## 4. Guardrail architecture

### G1. Fail closed (fixes C1, C2, H1)
- Write the base verse JSON to `output/{ch}/{vs}/gita_verse.json` at fetch time; make fetch failure fatal;
  refresh `_chapter/_verse` *after* fetch; pass `--chapter/--verse` through to fetch.
- One shared `require_locked(verse_data)` helper that raises if `lockedMeaning.locked` is not True.
  Call it at the top of `generate_text_variants`, `expert_panel_review`, `qa_content`, `render`.
- `locked=False` is a **blocking state** requiring a human to approve or hand‑write the lock.
  `--force` may skip operational steps (images, calendar) but never fidelity steps.
- Any fidelity check that errors (CLI failure, JSON parse, missing key) is a **failure**, not a warning.
  Validate every review JSON against a schema; reject reviews lacking `meaning_adherence`.
- Run the panel in the foreground (or wait on it) in `--auto`; remove "continue with AI ratings only".

### G2. Ground the experts in the sources you already fetch (fixes C3)
- Split `extract_translations()` into `verse_translations` (siva, prabhu, purohit, san, adi, gambir)
  and `bhashya_translations` (sankar, raman, abhinav), each tagged with tradition.
- Route Shankara's full `et` to the Scholar, Ramanuja's to the Devotee, Sivananda/Tilak‑style sources to
  the Pragmatist; include the `sc` Sanskrit commentary for the Scholar. Remove `[:300]`/`[:200]` truncation
  (use the long‑context model; cost is trivial versus a wrong teaching).
- Supply verses n‑2 … n+2 (fetch them; they're free) to lock, research, and generation.
- Require each expert's `meaning_statement` to quote the translation phrase it rests on
  (`"evidence": "..."`) — a simple `in` check against the source text catches memory‑based claims.

### G3. Separate translation from interpretation on every surface (fixes C4)
- New field `literalTranslation` = one credited, verbatim translation (e.g. Gambhirananda or Sivananda),
  selected deterministically, never LLM‑edited.
- `EnglishSlide`: Devanagari → *literal translation (credited)* → a small label "In today's words" →
  `overallSummary`. Caption: transliteration + literal translation + credit before any paraphrase.
- Prohibit "Krishna says/teaches that …" in `overallSummary` unless the clause is entailed by the literal
  translation (see G6); otherwise phrase as "This verse is often read as…".

### G4. Make the veto real (fixes C2, H5)
- `finalScore` is only computed for variants with `meaningVetoed == False and fidelityVetoed == False`;
  vetoed variants are excluded from `present_variants`, `auto_select_top_variants`, and
  `create_version_jsons` (hard error if a vetoed ID is passed).
- Fidelity is a **gate**, then engagement is a **ranking**. Do not average them.
- Exclude Meaning Guardian, Vedantic Scholar, Cultural Bridge from `calibrate_panel.py`; calibrate only
  Social Media / Practitioner / First‑Time Viewer. Align the name lists and add a test.
- Drop self‑rating from the generation call (the generator grading its own hook is not a signal).

### G5. Certify exactly what is rendered (fixes C5)
- Move `field_level_review --fix` **before** the panel review, or re‑run Guardian + integrity checks on the
  final angle JSON.
- Add a render manifest: QA writes `sha256` of the concatenated on‑screen fields
  (`hookQuestion, overallSummary, takeaway, dailyLifeExample, applyTodayContext, applyTodayEmphasis,
  punchline, setup, sanskritLines, literalTranslation`) into `qa-certificate.json`;
  `render_all_versions.sh` recomputes and refuses to render on mismatch.
- When `applyToday` is rewritten, re‑split it into Context/Emphasis (or rewrite those two directly).

### G6. Verse‑text entailment check, not lock‑only (fixes C1, H4, H7)
The current checks compare variants to a 45‑word LLM summary produced by the same model — a closed
loop. Add a check against the *primary text*:
```
For each claim in SUMMARY / TAKEAWAY / CAPTION_EXPANSION:
  label ENTAILED / NEUTRAL / CONTRADICTED by the literal translations (quote the supporting phrase).
Hard fail on any CONTRADICTED; fail on NEUTRAL claims phrased as "Krishna says/this verse says".
```
Add `captionExpansion` to `REVIEWED_FIELDS`, `FIELD_LIMITS`, the panel prompt, and this check.
Provenance rule: any occurrence of a commentator's name (Shankara, Ramanuja, Madhva, Prabhupada,
Tilak, Vivekananda, Chinmayananda, Gandhi, Aurobindo…) in any published field must be accompanied by a
quote that string‑matches the fetched commentary; otherwise strip or fail.

### G7. Speaker‑ and unit‑aware pipeline (fixes H2, H3)
- `speaker != "Sri Krishna"` → `mode: "question" | "narration"`; templates change to "Arjuna asks…",
  the lock records `answeredIn: "6.35"`, the reel shows both shlokas or links to the answer; the
  "Krishna Voice Test" becomes a "Speaker Voice Test".
- `VERSE_UNITS` table (e.g. `2.42-44, 2.62-63, 3.36-37, 6.20-23, 6.34-35, 13.8-12, 16.1-3, 18.51-53`)
  treated as one publishing unit; the tracker advances by unit.
- Replace "every great verse contains a tension" with "if this verse has no paradox, say `none` and give
  the single most important implication"; the hook classifier must handle `tension: none`.

### G8. Protected‑term glossary + drift lint (fixes H7)
`scripts/data/glossary.json`: for each term (ātman, dharma, karma, yajña, buddhi, saṅga, mokṣa, Brahman,
Īśvara, guṇa, prakṛti, puruṣa, māyā, bhakti, jñāna, saṃnyāsa, tyāga, sthitaprajña…) list allowed English
renderings, disallowed ones, and a one‑line gloss. Lint all published fields: disallowed renderings and a
drift list ("manifest", "the universe has a plan", "karma is payback", "law of attraction", "heaven/hell",
"God's plan", "energy/vibration", "toxic people") are hard failures. Allow Sanskrit inline when precise.

### G9. Fact‑claim guardrail (fixes H6)
Disable `statistical_anchor` until a `facts.json` whitelist exists (sourced facts only). Lint hooks: any
digit or proper noun must map to a whitelisted fact; fix or delete the Oppenheimer example. Restrict the
`therapist` tone from making mechanistic brain claims; require `reversal` hooks to be checked against
the anchor (they must reverse *conventional* wisdom, never the verse).

### G10. Retire or fence the Krishna‑persona voice (fixes C6)
No generated first‑person speech as Bhagavan. Permitted audio: Sanskrit recitation, credited literal
translation, third‑person narration of the approved `overallSummary`. If Hinglish paraphrase is wanted,
label it "paraphrase" on screen and pass it through the same lock/entailment gates. Before publishing any
audio, STT the rendered audio and diff it against the approved text (this would have caught
"the soul dies").

### G11. Iconography as code (fixes M6)
A static `iconography_rules.json` applied in prompt generation *and* image QA: Dhṛtarāṣṭra blind, no
blindfold; Gāndhārī blindfolded; Kṛṣṇa as Pārthasārathi unarmed, no armour, whip/reins only; four white
horses; Hanumān on the banner; Viśvarūpa imagery only for Ch 11; no post‑Gita events (Abhimanyu,
Bhīṣma's arrow bed, Karṇa's wheel) for Gita verses; no deity fusion. Tag the library accordingly and
exclude out‑of‑timeline folders from fallback.

### G12. Human review triggers + golden regression set (fixes M12)
Mandatory human approval when: `locked=False`; any veto; speaker ≠ Kṛṣṇa; famous verse; verse in the
hazard list (1.40‑44, 2.31‑38, 3.35, 4.13, 9.32, 16.7‑20, 18.66, 11.32). Add `tests/fidelity/` with 20
verses and their canonical misreadings (2.47 "don't care about results", 18.66 "abandon your duties",
3.35 "never change jobs", 2.47 "detachment = indifference", 6.34 "Krishna says the mind is
uncontrollable", 9.32 read as endorsing hierarchy, 16.x as a toxic‑people checklist, 2.37 as "just fight"),
and assert the entailment check rejects each.

### G13. Data normalisation (fixes M1–M5)
Single `verse_id()` helper; robust `उवाच` regex; strip `।।n.m।।`; `chapterName` instead of
`yogaPath` on screen; Ch 13 numbering note; sanity test that each fetched verse has 2–3 Sanskrit lines
after filtering.

---

## 5. Suggested order of work

1. G1 + G4 (fail closed, real veto) — one day; removes the silent‑pass failure mode.
2. G3 (literal translation on screen) — half a day; removes the biggest perception problem.
3. G2 + G6 (acharyas into the prompts; entailment against source text) — two days.
4. G5 (certify rendered text) + G7 (speaker/unit awareness) — two days.
5. G10 (persona TTS), G8/G9 (glossary, facts), G11 (iconography), G12 (golden set), G13 (data fixes).
