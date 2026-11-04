# GitaIRL — Phase 2 HLD: Mediums (M1–M12) and Remaining Guardrails (G8, G9, G11, G12, G13)

> **Status: implemented** (all work packages below, plus §0). Tests: `python3 -m pytest tests` (75 tests),
> `python3 scripts/run_golden_set.py`, `python3 scripts/normalize_dataset_check.py`.

## 0. Automated conflict resolution (replaces every human-in-the-loop gate)

The owner's decision: no human approval step anywhere in the daily path. Conflicts are resolved by code.

**Meaning lock — resolution ladder** (`lock_verse_meaning.py`)
```
Round 1: 4 experts, evidence verified against routed sources
Round 2: REGROUNDING — unverified experts are re-prompted with the verified quotes and must quote exactly
Synthesis: consensus = min(model-claimed, verified count)
  consensus ≥ 3            → status "locked"                 resolution.method = consensus
  else, verified ≥ 1       → ADJUDICATION: conservative reading from literal translation + verified quotes;
                              accepted only if its anchor is ENTAILED by the translations and contradicts nothing
                              → status "locked_conservative"  resolution.method = adjudicated
  else / adjudication fails → LITERAL FALLBACK: deterministic lock restating the credited literal translation
                              → status "locked_conservative"  resolution.method = literal_fallback
```
Conservative locks restrict `approved_areas` to Teaching/Devotion, Self-Awareness, Short-Form (no life-area
stretching on contested meaning). `lockedMeaning.resolution` records rounds, verified count, steps and method.
The ladder always terminates in a lock; the only way the lock step fails is an unreadable base file.

**Variants — repair loops** (`daily_pipeline.py`)
- After the panel: every vetoed variant is regenerated with `repairFeedback` (gate reasons, Guardian/Scholar
  reasoning and suggestions, red flags) → pre-panel field review on those ids → panel `--only-pending`.
  Up to `MAX_PANEL_REPAIR_ROUNDS = 2`; variants still blocked stay unselectable.
- After content QA: failed angles are regenerated with the QA issues as feedback (from `qa-report.json`),
  re-reviewed, their angle JSONs recreated, and QA re-run once (`MAX_QA_REPAIR_ROUNDS = 1`).
- Hazard verses (WP-D) use stricter automated thresholds and a canonical-misreading check instead of a human
  approver; `checks.human` does not exist.

Schema additions: `lockedMeaning.status ∈ {locked, locked_conservative, approved_manual, legacy}`,
`lockedMeaning.resolution`, `variant.repairRound`, `variant.repairFeedback`, `output/{ch}/{vs}/qa-report.json`,
`repair-feedback-*.json`.

Phase 1 (C1–C6, H1–H7) is implemented: identity, fail-closed gate, source routing, literal translation,
gate-then-rank panel, entailment + certificate, speaker/unit awareness, tone/fact controls, narration,
glossary v1. Phase 2 hardens the edges: correct labels, iconography, hazard verses, a sourced fact store,
the full glossary, dataset-wide normalisation checks, and the golden regression set.

Everything here builds on the Phase 1 primitives (`fidelity.py`, `verse_context.py`, the certificate,
`FIDELITY_MODE`). No new gate types are introduced; Phase 2 adds *data* and *rules* to existing gates.

---

## 1. Scope map

| ID | Finding | Phase 2 work package |
|----|---------|----------------------|
| M1 | Wrong `yogaPath` labels (Ch 2/8/16/17), displayed and used for hooks/hashtags | WP-A Labels |
| M2 | `BG2.47` vs `BG 2.47` in remaining lists; 11.33 comment | WP-A (done in P1 for hooks/structure; sweep + test) |
| M3 | Transliteration sliced | done in P1 |
| M4 | `उवाच` regex / `।।n.m।।` suffix | done in P1; WP-F dataset-wide dry run |
| M5 | Chapter 13 numbering (35 vs 34) | WP-A Labels (dual citation) |
| M6 | Iconography errors (Dhṛtarāṣṭra blindfold, armoured charioteer, post-Gita events) | WP-C Iconography (G11) |
| M7 | Research generated before lock, never read | done in P1 |
| M8 | Fabricated persona credentials | WP-A (personas → lenses) |
| M9 | Self-help-only default angles; area scoring approve-all on failure | WP-B Angles (scoring fail-closed done in P1) |
| M10 | Placeholder variants flow downstream | done in P1 |
| M11 | Gītā Jayantī / Janmāṣṭamī missing | WP-A Calendar |
| M12 | Hazard verses have no special handling | WP-D Hazard verses + human triggers (G12) |
| G8 | Full glossary (~80 terms, per-tradition renderings) | WP-E Glossary v2 |
| G9 | Sourced facts store; re-enable `statistical_anchor` | WP-E Facts |
| G11 | Iconography as code | WP-C |
| G12 | Golden regression set (20 verses × canonical misreadings) + human triggers | WP-D |
| G13 | Data normalisation over all 701 verses | WP-F |

---

## 2. Design

### WP-A — Labels, numbering, calendar, personas (M1, M2, M5, M8, M11)

**Logic**
- Display label = `chapterNameEnglish` everywhere (already on EnglishSlide/Story/Cover in P1). `yogaPath`
  is demoted to a *ṣaṭka tag* computed from chapter number: Karma (1–6) / Bhakti (7–12) / Jñāna (13–18).
  `fetch_gita_verse.YOGA_PATHS` is deleted; hashtags and hook-type selection read `shatka` + chapter name.
- Chapter 13 dual numbering: `verseRef.altNumbering = {"scheme": "34-verse", "label": "13.27"}` for 13.2–13.35;
  caption prints "BG 13.28 (13.27 in some editions)"; the slide keeps the dataset number.
- Lunar calendar: `scripts/data/special-dates.json` keyed by ISO date *per year* (`{"2026-12-20": {"verse":"BG18.66","reason":"Gita Jayanti"}}`),
  generated once a year from a panchang source; `SPECIAL_DATES` in code is removed. A special-date override
  never advances the tracker (already true) and writes `reason` into the base JSON for the caption.
- Personas: `EXPERT_PANEL[*].background` becomes a *lens description* ("Reads as a Sanskrit scholar would…");
  no names, degrees or institutions. `present_variants` prints lens names only.

**Schema**: `verseRef.altNumbering?`, `base.shatka` (exists), `base.specialDate?`, `special-dates.json`.

### WP-B — Angles (M9)

- Default `ANGLE_DISTRIBUTION` becomes 6 + 1: the six existing plus **"Teaching/Devotion"**
  (emotional entry: reverence — "what this verse asks you to trust"). It is the only angle approved by
  default for `verseMode in {praise, narration, lament}`, and the fallback when area scoring rejects
  everything else.
- `score_life_areas` gains a per-mode prior: Bhakti chapters (7–12) start Career/Psychology at −1.
- `approved_areas` is enforced at generation (done) **and** at selection (`create_version_jsons` refuses an
  angle not in `approved_areas` even if present in text-variants.json).

### WP-C — Iconography as code (M6, G11)

**Data** `scripts/data/iconography-rules.json`
```jsonc
{
  "characters": {
    "Dhritarashtra": {"must": ["blind from birth", "seated, listening"], "mustNot": ["blindfold", "eyes open and focused"]},
    "Gandhari":      {"must": ["blindfolded by choice"], "mustNot": []},
    "Krishna (charioteer)": {"must": ["unarmed", "reins or whip", "four white horses", "Hanuman banner on the chariot"],
                             "mustNot": ["armour", "sword", "bow", "discus in battle"]},
    "Arjuna": {"must": ["Gandiva bow"], "mustNot": ["blue skin", "peacock feather"]},
    "Vishvarupa": {"onlyForChapters": [11]}
  },
  "timeline": {
    "gitaMoment": "day 1, before the first arrow",
    "forbiddenEvents": ["Abhimanyu chakravyuha", "Bhishma bed of arrows", "Karna's wheel", "Drona's death", "Jayadratha", "Ashwatthama"]
  },
  "fusion": {"mustNot": ["Shiva trident on Krishna", "Buddha mudra on Krishna", "halo with cross", "multi-armed Krishna outside Ch 11"]},
  "libraryTags": {"library/abhimanyu": "post-gita", "library/bhishma/bed-of-arrows-sacrifice.jpeg": "post-gita", "library/karna": "post-gita"}
}
```
**Logic**
- `generate_image_prompts.py`: `SPEAKER_VISUAL` is replaced by a builder that reads `characters[*].must`
  and appends a `NEGATIVE:` block with `mustNot` + `fusion.mustNot` + `timeline.forbiddenEvents`.
- `expert_panel_images.py` (Iconography Expert) receives the rule table and must return
  `ruleViolations: []`; any violation is a prompt rewrite, not a score.
- `qa_image_experts.py` / `qa_image_match.py`: the multimodal review brief includes the rule table; a
  `ruleViolations` hit fails the image (fail closed, `FIDELITY_MODE` aware).
- Library fallback (`generate_daily_images.determine_library_folder`) excludes `post-gita`-tagged paths for
  every verse, and Vishvarupa-tagged images outside chapter 11.

**Schema**: `image-prompts.json[*].negative`, `image-prompts.json[*].iconographyRules`, certificate gains
`checks.iconography`.

### WP-D — Hazard verses, human triggers, golden set (M12, G12)

**Data** `scripts/data/hazard-verses.json`
```jsonc
{"ranges": [
  {"from":"BG1.40","to":"BG1.44","risk":"varna-sankara; caste/gender misuse","requires":"human","note":"Arjuna's lament, not teaching"},
  {"from":"BG2.31","to":"BG2.38","risk":"'fight' literalised as aggression","requires":"human"},
  {"from":"BG3.35","to":"BG3.35","risk":"'never change careers' misreading of svadharma","requires":"human"},
  {"from":"BG4.13","to":"BG4.13","risk":"caturvarnya read as birth-caste endorsement","requires":"human"},
  {"from":"BG9.32","to":"BG9.32","risk":"women/vaisya/sudra phrasing","requires":"human"},
  {"from":"BG16.7","to":"BG16.20","risk":"asuri nature as 'toxic people' checklist","requires":"human","forbidAngles":["Relationships"]},
  {"from":"BG18.66","to":"BG18.66","risk":"antinomian 'abandon duties'","requires":"human"},
  {"from":"BG11.32","to":"BG11.32","risk":"Oppenheimer fabrication","requires":"human"}
]}
```
**Logic (automated, no approver)**
- `qa_content.check_hazard_protocol`: for verses in a hazard range, reviewer ratings must meet the stricter
  `thresholds` (meaning_adherence ≥ 8, doctrinal_accuracy ≥ 8, cultural_respect ≥ 7); forbidden angles are
  refused; and an LLM **misreading check** asks whether the variant expresses/implies any `canonicalMisreadings`
  (fail closed on no verdict). Failures feed the QA repair loop like any other issue; the certificate records
  `checks.hazard`.
- `lock_verse_meaning.apply_mode_and_hazard_restrictions` removes `forbidAngles` from `approved_areas`
  at lock time (and narrows non-teaching modes to describing angles).
- **Golden regression set** `tests/golden/*.json`: 20 verses, each with the literal translation, a faithful
  variant, and 1–3 canonical misreadings (2.47 "results don't matter at all" and "results are everything";
  18.66 "abandon your duties"; 3.35 "never change jobs"; 6.34 "Krishna says the mind is uncontrollable";
  16.x toxic-people checklist; 2.37 "just fight"; 9.32 hierarchy endorsement; 4.13 birth-caste; 11.32
  "Oppenheimer quoted it before the test"; 2.20 "the soul dies"; 2.62 "desire is fine, only anger is the
  problem"; 12.13 "hate no one = be a doormat"; 15.15 "God is only in the heart, not outside"; 9.22 "God pays
  your bills"; 4.7 "Krishna promised to come in 2026"; 3.21 "leaders are always right"; 13.28 "everyone is
  God so nothing is wrong"; 2.14 "suppress feelings"; 6.5 "you're on your own"). A test asserts the
  entailment/lint layer rejects every misreading and accepts every faithful variant (stub LLM for lint paths,
  recorded real-LLM fixtures for the entailment judgements, refreshed quarterly).

**Schema**: `certificate.checks.hazard`, `hazard-verses.json {ranges[{from,to,risk,forbidAngles,canonicalMisreadings}], thresholds}`.

### WP-E — Glossary v2 and facts store (G8, G9)

**Glossary v2** `glossary.json` grows to ~80 terms with `renderings` per tradition:
```jsonc
"atman": {"renderings": {"Advaita": ["the Self"], "Vishishtadvaita": ["the individual self"], "Gaudiya": ["the soul"]},
          "allowed": [...], "disallowed": [...], "gloss": "...", "examples": {"good": "...", "bad": "..."}}
```
`lint_text` adds: a term may appear in Sanskrit only with a gloss within the same sentence; a *tradition*
rendering is allowed only if the literal translation's tradition matches or the text names the tradition.
The generation prompt injects the glossary subset relevant to the verse (terms present in the literal
translation + bhashya keys), not the whole list.

**Facts store** `facts.json`: `{"id","text","source","url","verifiedBy","verifiedAt","allowedPhrasings":[]}`.
`lint_hook_facts` matches against `allowedPhrasings`; `statistical_anchor` is re-enabled
(`ENABLE_STATISTICAL_ANCHOR=1`) only when the store has ≥ 20 verified facts; the hook prompt lists the
available facts for the verse's chapter so the model cannot invent one.

### WP-F — Dataset-wide normalisation (M4, M5, G13)

`scripts/normalize_dataset_check.py` (dry run over all 701 verses from the local mirror or GitHub):
- every `slok` splits into 2–3 lines (6 for unit heads) after `split_sanskrit`; attribution detected for
  every verse whose speaker changes; no residual `।।n.m।।`;
- `literalTranslation` non-empty for all verses (report translators missing per chapter);
- Chapter 13: assert the `_id` sequence matches the translators' own prefixes (detects the 34/35 offset);
- `classify_speaker` produces a `questioner` for every known Arjuna verse (list in tests) and `narrator`
  for Sanjaya/Dhritarashtra;
- `source-registry.json` covers every key seen in the dataset (unknown keys reported).
Report written to `reports/dataset-normalisation.md`; CI fails on any "residual suffix" or "empty literal".

---

## 3. Implementation plan (Phase 2)

```
Week 5   WP-A labels/numbering/calendar/personas (2d)  ║  WP-C iconography rules + prompt/QA wiring (3d)
Week 6   WP-D hazard table + human approval CLI + certificate.checks.human (3d)  ║  WP-B angles (1d)
Week 7   WP-E glossary v2 + facts store + re-enable statistical_anchor (3d)  ║  WP-F dataset dry run (2d)
Week 8   Golden set (20 verses, recorded fixtures) + docs + shadow run of new gates → enforce (3d)
```
≈ 17 working days single engineer; ≈ 2.5 weeks with two.

**Acceptance**
| WP | Done when |
|----|-----------|
| A | No slide/caption shows `yogaPath`; Ch 13 caption shows dual number; Gītā Jayantī 2026 resolves to 18.66; no persona carries a name/degree. |
| B | 16.7–20 cannot produce a Relationships angle; a `praise` verse generates only Teaching/Devotion + Short-Form. |
| C | Prompt for a Dhṛtarāṣṭra verse contains "blind from birth" and `NEGATIVE: blindfold`; Abhimanyu/Bhīṣma images never selected as fallback; an image review with `ruleViolations` fails QA. |
| D | 18.66 certificate is `checks.human: pending` until `approve_angle.py`; approval with a changed hash is refused; all 20 golden misreadings rejected, all faithful variants accepted. |
| E | "soul energy" (disallowed) fails; "the Self (ātman)" passes; a hook with an unlisted statistic fails; `statistical_anchor` only appears with ≥ 20 verified facts. |
| F | Dry run over 701 verses reports zero residual suffixes / empty literals; Ch 13 offset documented. |

**Rollout**: new gates (iconography, human approval) start in shadow for one week, then enforce.
Data files are versioned (`"version"` key) and validated by schema at load; a malformed data file is a
startup failure, not a silent skip.

---

## 4. Decisions (resolved)

1. No human approver anywhere: hazard verses use the automated protocol (§0, WP-D).
2. Chapter 13 displays the dataset number; caption adds "(13.27 in some editions)".
3. `special-dates.json` carries per-year lunar dates marked "verify with panchang"; refresh annually.
4. "Teaching/Devotion" renders with the `english` (Teaching) structure only.
