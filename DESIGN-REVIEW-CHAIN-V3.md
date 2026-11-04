# GitaIRL — Review Chain v3: every expert grilled, and the streamlined architecture

Status: **implemented** (Parts A–D). Verification: `bash scripts/run_verification.sh` → `reports/`.
Implementation notes: `reviewers.json` registry; `screen_variants.py`; `review_variants.py`; lock v3 in
`lock_verse_meaning.py` (Philologist, Pravachana, contested lens, agreement judge, evidence weights, rules for areas);
`qualify_reviewers.py`; `visual_editor.py`; retired scripts archived under `scripts/archive/`.
Deviation from Part D: the Philologist is also the trigger for a conservative lock when no translation passes
("unresolved"); tone suspension by veto-rate is implemented as a static bound (reversal off on hazard verses and
conservative locks) pending veto telemetry.

The rule applied to every role below is the same five questions. A role stays only if it passes all five.

| # | Question | Fails when… |
|---|---|---|
| Q1 | **Which decision flips** if this role's output changes? | nothing downstream reads it, or it is averaged away |
| Q2 | **What does it see that no other role sees?** | it re-reads the same text with a different costume |
| Q3 | **Can code do it?** | the question is word counts, regexes, lookups, thresholds |
| Q4 | **Can we measure it?** | no golden-set TPR/FPR is possible (pure taste) |
| Q5 | **What does a hallucination cost?** | a wrong answer is silently absorbed, or can publish a misreading |

Verdicts: **KEEP**, **MERGE** (into a named role), **CODE** (replace with deterministic check), **CUT**.

---

## Part A — The grilling: 34 LLM roles in the pipeline today

### A.1 Meaning lock (`lock_verse_meaning.py`)

| Role | Calls/run | Q1 decision | Q2 unique input | Q3 code? | Q4 measurable? | Q5 cost of error | Verdict |
|---|---|---|---|---|---|---|---|
| **The Scholar** (Advaita) | 1–2 | anchor / consensus | Shankara, Madhusudana, Anandagiri bhashya (full text) | no | yes (evidence verification already measures grounding) | wrong anchor → but must quote source, so bounded | **KEEP** (vote, tier 1) |
| **The Devotee** (Vishishtadvaita) | 1–2 | anchor / consensus | Ramanuja, Vedanta Desika bhashya | no | yes | bounded by quotes | **KEEP** (vote, tier 1) |
| **The Pragmatist** (Tilak/Vivekananda) | 1–2 | consensus head-count | **none** — dataset has no Tilak/Vivekananda text; it reads the same translations as everyone | partly (its "what to do" is the Writer's job) | weakly | memory-based claims dressed as a tradition | **CUT** as a voter; its area/tension output → *Application lens* (advisory, see A.6) |
| **The Psychologist** | 1–2 | consensus head-count | none (translations only); adds therapy vocabulary the lint then bans | — | no | it inflated consensus on 2.47 by +1 in every test run | **CUT** as a voter; merged into *Application lens* |
| **Synthesizer** | 1 | anchor, principle, boundary, tension, consensus | all statements | no | yes (anchor is entailment-checked in adjudication; should be always) | high — it writes the invariant | **KEEP**, but it must no longer count agreement (see Agreement judge) |
| **Re-grounding** (retry of the above) | 0–4 | recovers unverified statements | verified quotes of peers | no | yes | low | **KEEP** as a retry mode, not a role |
| **Adjudicator** | 0–1 | conservative anchor | same as Synthesizer | no | yes | medium, entailment-checked | **MERGE** into Synthesizer (`mode: conservative`) — identical inputs, different instruction |
| **Area scorer** (life-area suitability) | 1 | which angles are generated | anchor only | **yes**: mode → areas, hazard → forbidAngles already exist; "forced fit" is caught by entailment's applicative judge | no (taste) | fail-closed quirks (approve-all vs approve-2) | **CODE** |
| **Anchor entailment check** (adjudication) | 0–1 | accept/reject adjudicated anchor | translations | no | yes | — | **KEEP**, and run it on *every* lock, not only adjudicated ones |

### A.2 Research (`generate_verse_research.py`)

| Role | Calls | Q1 | Q2 | Q3 | Q4 | Q5 | Verdict |
|---|---|---|---|---|---|---|---|
| **Research scholar** (markdown essay) | 1 | nothing gates on it; it is pasted (3,500 chars) into the Writer prompt | the same sources the Writer already receives | — | no | a hallucinated "context in the chapter" paragraph becomes Writer context; provenance lint catches names, not ideas | **CUT** from the daily path (keep the script as an offline study tool) |

### A.3 Generation (`generate_text_variants.py`)

| Role | Calls | Verdict |
|---|---|---|
| **Writer** (one call per angle) | 7 | **KEEP** — the only creative role. Everything else exists to check it. |

### A.4 Field review (`field_level_review.py`)

| Role | Calls | Q1 | Q2 | Q3 | Q4 | Q5 | Verdict |
|---|---|---|---|---|---|---|---|
| **Surgeon** | 7 | rewrites fields | none (same text) | largely: budgets, throat-clearing phrases, compound sentences are regex/word-count | no | rewrites that drift; caught later only for selected angles | **CUT** |
| **Poet** | 7 | rewrites fields | none | partly (filler words, passive voice, hyphens are regex) | no | same | **CUT** |
| **Reader** | 7 | accepts/rejects its own colleagues' rewrites; grounding | none | partly (CTA verbs, trigger pattern are regex) | no | self-grading of meaning (F9) | **CUT** |
| *Principle replacing all three:* | | **one writer, many checkers; repair = regenerate, never edit.** Deterministic lint produces the feedback ("over budget", "passive CTA", "no sensory detail keyword") and the existing repair loop regenerates the angle with that feedback. 21 calls → 0. |

### A.5 Text panel (`expert_panel_review.py`)

| Role | Calls | Q1 | Q2 | Q3 | Q4 | Q5 | Verdict |
|---|---|---|---|---|---|---|---|
| **Meaning Guardian** | 7 | gate (< 6 vetoes) | anchor + text | no | yes (golden set) | a lenient Guardian publishes drift | **MERGE** → *Fidelity Judge* |
| **Vedantic Scholar** | 7 | gate (< 6 vetoes) | verse text, bhashya snippets | no | yes | same | **MERGE** → *Fidelity Judge* (its `doctrinal_accuracy` becomes the Judge's second criterion; `philosophical_depth` is dropped — depth is not a fidelity property and fights clarity) |
| **Social Media Growth Expert** | 7 | rankScore share | none | `hook_type_execution` is **already a regex** in `qa_content.check_hook_type_match`; retention is measured by real engagement, not predicted | no | none | **CUT** |
| **Modern Spiritual Practitioner** | 7 | rankScore share | none | partly (trigger + verb present is regex) | weak | none | **MERGE** → *Audience ranker* |
| **First-Time Viewer Proxy** | 7 | rankScore share | none | — | weak (engagement correlation) | none | **MERGE** → *Audience ranker* (the one rank role that remains) |
| **Cultural Bridge Consultant** | 7 | **nothing** (fixed weight, not a gate, excluded from rank) | none | its `exoticization`/`decontextualization` flags are drift-lint phrases; `cultural_respect` for hazard verses is a Judge rubric line | no | none — dead code by construction | **CUT** |
| *Hook-type fit*, asked of all six | (in the 42) | flags only | — | **regex exists** | — | — | **CODE** (already coded; remove from prompts) |

### A.6 Content QA (`qa_content.py`, `check_entailment.py`)

| Role | Calls (×4 angles) | Q1 | Q2 | Q3 | Q4 | Q5 | Verdict |
|---|---|---|---|---|---|---|---|
| **Integrity checker** (speaker_voice, gita_dependent, seeker_trust) | 1 | gate (< 5) | literal + anchor + text | speaker_voice partly regex (exists: `check_speaker_mode`) | yes | medium | **MERGE** → `seeker_trust` into *Fidelity Judge*; `gita_dependent` becomes a rank signal; `speaker_voice` stays regex + Judge rubric |
| **Entailment: claim extractor** | 6 (one per field) | feeds judges | text | no | yes | a missed claim is a missed check | **KEEP** — batch all fields in **one** call |
| **Entailment: scriptural judge** (vs translations, anchor withheld) | 1 | **the** truth gate | translations only | no | yes (golden set: 20/20) | highest if wrong; it is the one role with an independent anchor | **KEEP** |
| **Entailment: applicative judge** (vs anchor + boundary) | 1 | gate | anchor/boundary | no | yes | medium | **MERGE** → *Fidelity Judge* (same inputs: anchor + boundary + text) |
| **Hook-faithfulness judge** (vs tension) | 0–1 | gate | tension string | — | weak | redundant with entailment + Judge | **CUT** |
| **Hazard misreading judge** | 0–1 | gate on hazard verses | canonical misreadings list | no | yes | high | **MERGE** → *Red Team* (same job, generalised to every verse) |
| **Deterministic lint** (drift, glossary, provenance, facts, limits, hyphens, CTA verbs, hook type, speaker regex) | 0 | gate | — | is code | yes | — | **KEEP / EXPAND** (absorbs Surgeon/Poet/Reader checks) |

### A.7 Images (`generate_image_prompts.py`, `expert_panel_images.py`, `qa_image_*`)

| Role | Calls | Q1 | Q2 | Q3 | Q4 | Q5 | Verdict |
|---|---|---|---|---|---|---|---|
| **Dynamic visuals writer** (Gemini, `--dynamic`) | 1 | image prompts | on-screen text | no | no | a generic image | **KEEP** (creative role; opt-in today) |
| **Art Director** (.40) | n prompts | prompt rewrite when avg < 6 | none | partly (camera/composition blocks are templates) | no | none | **MERGE** with Visual Strategist → *Visual Editor* (one call for the whole prompt set, not one per prompt) |
| **Iconography Expert** (.30) | n | rewrite on ruleViolations | rules table | **rules are code** (`iconography.py`), and the real check belongs on pixels, not prompt text | yes | a wrong image | **CODE** for prompts; the review moves to the *Image QA* on rendered images |
| **Visual Strategist** (.30) | n | prompt rewrite | none | — | no | none | **MERGE** → *Visual Editor* |
| **Image QA** (multimodal, on the generated PNGs; today manual in Claude Code) | n | image accept/reject | **the pixels** — the only role that sees the actual image | no | yes (iconography rules; text-legibility) | publishes a blindfolded Dhritarashtra | **KEEP**, make it the single image gate, automated |

### A.8 Post-render (`final_cut_review.py`) — listed for completeness

| Role | Calls | Q1 | Q3 | Verdict |
|---|---|---|---|---|
| **Viewer Proxy** | 4 | verdict PASS/KILL, **non-blocking** ("flagged, not deleted") | — | **CUT** (a non-blocking kill is dead code); the *Audience ranker* already made this call pre-render |
| **Text Readability Auditor** | 4 | same | `qa_render.py` measures text size/contrast deterministically | **CODE** |
| **Arc Coherence Judge** | 4 | same | — | **CUT** (duplicates Fidelity Judge + ranker) |

### A.9 Tally

| | Roles | LLM calls / run (7 variants, 4 selected) |
|---|---|---|
| Today | 34 | ≈ 115–130 (+ image prompt panel 3 × n) |
| After grilling | **8 text roles + 2 image roles** | ≈ 50–55 (+ 1 Visual Editor + n Image QA) |
| Cut outright | Pragmatist, Psychologist (as voters), Research, Surgeon, Poet, Reader, Growth, Cultural Bridge, Hook-faithfulness, Viewer Proxy, Arc Coherence, Art Director, Visual Strategist (as separate) = **13** | |
| Replaced by code | Area scorer, hook-type fit, readability, iconography-on-prompts, speaker-voice regex, all budget/filler/CTA checks = **6** | |
| Merged | Guardian + Scholar + Integrity + applicative judge → Fidelity Judge; Practitioner + Viewer → Audience ranker; Adjudicator → Synthesizer; Hazard judge → Red Team; Art Director + Strategist → Visual Editor | |
| Added (provisional, must qualify) | **Philologist** (nobody checks the Sanskrit today), **Red Team** (nobody is paid to find the misreading today), **Agreement judge** (the Synthesizer should not grade its own inputs) | |

---

## Part B — Streamlined architecture

### B.1 Roles that stay (and what each must prove)

| Role | Kind | Inputs (and nothing else) | Decision it owns | Qualification it must pass |
|---|---|---|---|---|
| **Philologist** *(new)* | gate | Devanagari, transliteration, Shankara `sc` glosses, candidate literal translations | which translation is shown as "literal"; pada-artha table | rejects the wrong-rendering fixtures (e.g. *mā phaleṣu kadācana* → "sometimes in the fruits"), accepts the right ones: TPR ≥ 0.9 / FPR ≤ 0.1 |
| **Scholar** (Advaita) | vote, tier 1.0 | routed bhashya + translations | statement + quotes | evidence-verified quote rate ≥ 0.8 over last 30 verses |
| **Devotee** (Vishishtadvaita) | vote, tier 1.0 | routed bhashya + translations | statement + quotes | same |
| **Agreement judge** *(new)* | blind | the statements **without lens names** | clusters claims; weighted agreement score | on golden verses with planted dissent, identifies the dissenting statement ≥ 0.9 |
| **Synthesizer** (modes: consensus / conservative) | writer | majority cluster + literal | anchor, principle, boundary, tension (nullable) | anchor passes scriptural entailment on 20/20 golden verses |
| **Application lens** (ex-Pragmatist + Psychologist) | advisory, no vote | anchor + literal | tension candidates, suggested angles (rules decide; it only proposes) | none needed (advisory) — and if it is wrong, entailment catches the forced fit |
| **Writer** | writer | lock, literal, glossary subset, angle brief, repair feedback | the 7 variants | certified-rate ≥ 70 % first pass (tracked) |
| **Entailment judge** (extract + judge, 2 calls) | gate, blind to anchor | translations + text | scriptural truth | golden set 20/20 (already) |
| **Fidelity Judge** *(merge of Guardian, Scholar-review, Integrity, applicative judge)* | gate, blind to brief | literal + anchor + boundary + speaker mode + text | `meaning_adherence` ≥ 6/8, `doctrinal_accuracy` ≥ 6/8, `seeker_trust` ≥ 5, each with the driving sentence | golden set TPR ≥ 0.9 / FPR ≤ 0.1 |
| **Red Team** *(new; absorbs hazard judge)* | adversarial | text + hazard misreadings + glossary disallowed list | quoted hits; forces Judge accept/refute | finds ≥ 0.9 of planted golden misreadings |
| **Audience ranker** (merge of Practitioner + Viewer) | rank (pairwise) | two eligible variants at a time, no fidelity info | rankScore (Bradley–Terry) | concordance with engagement > 0.55 after 30 posts, else weight → 0 and selection falls back to lint-score order |
| **Visual Editor** (merge of Art Director + Strategist) | one call per prompt set | all prompts + on-screen text | prompt rewrites | none (creative) |
| **Image QA** (multimodal) | gate | the rendered image + iconography rules + on-screen text | accept/reject image | iconography fixtures (blindfold, armour, Vishvarupa outside Ch 11) rejected ≥ 0.9 |

Everything else is code: lint (budgets, filler, passive voice, CTA verbs, hyphens, drift, glossary, provenance, facts, hook-type fit, speaker regex), angle gating (mode + hazard + ṣaṭka), hazard thresholds, iconography negatives for prompts, readability metrics, certificate.

### B.2 The chain

```
fetch ──► PHILOLOGIST gate on literal translation ──► SCHOLAR + DEVOTEE (quote-verified; re-ground once)
      ──► AGREEMENT judge (blind) ──► SYNTHESIZER (consensus | conservative) ──► anchor entailment check
      ──► APPLICATION lens (advisory) + rules → approved angles
      ──► WRITER ×7
      ──► SCREEN: lint (code) → ENTAILMENT (2 calls)            reject | repair(regenerate with feedback) | pass
      ──► FIDELITY JUDGE + RED TEAM on survivors                   veto | pass        (Judge adjudicates RT hits)
      ──► AUDIENCE ranker, pairwise, eligible only
      ──► select ──► certificate (code) ──► images: Visual Editor → Gemini → IMAGE QA gate ──► render
```
No text is edited after the Judge; repair always means regenerate → re-screen → re-judge.

### B.3 Why this is not just "fewer experts"

- **Every remaining number is one of two things:** a *threshold* on a gate role, or a *weight* on a rank role. No role is both; no weight is decorative (F1 gone).
- **Every gate role has an independent anchor:** Philologist → Sanskrit; Entailment → translations; Fidelity Judge → lock; Red Team → the misreading catalogue. Today four judges shared one anchor.
- **Every gate role can be fired by data.** `scripts/qualify_reviewers.py` runs the golden set per `promptHash`; a role below its bar is switched off and the pipeline falls to the conservative path (conservative lock, conservative angles). A prompt edit re-opens the question.
- **The only creative voice is the Writer**, fed by sources, not by essays. Rewriting LLMs are gone; checking is deterministic where it can be and blind where it must be.
- **Cost halves and moves forward:** ≈ 50 calls, 80 % of them on variants that already passed the source check.

### B.4 Registry (drives all of the above)

`scripts/data/reviewers.json` — one entry per role with `kind` (gate | vote | advisory | writer | adversarial | rank), `inputs`, `thresholds` or `weight`, `blind`, `model` (`generator` | `judge`), `qualification {required, metric, bar}`. `lock_verse_meaning.py`, `expert_panel_review.py` (renamed `review_variants.py`), `qa_content.py`, `calibrate_panel.py` and `qualify_reviewers.py` read it. Adding an expert means adding an entry **and** a qualification fixture; without the fixture the loader refuses to give it a gate.

### B.5 Schema (additive)

- `literalTranslation.philology = {padaArtha[], divergences[], verdict, checkedTranslator}`
- `lockedMeaning.agreement = {clusters[], weightedScore}`, `expertStatements[].tier/weight/cluster`
- `variant.screen = {status: pass|repair|reject, claims[]}`; `variant.judgements = {fidelity, redTeam{hits, refuted}, rank{pairwise, bt}}` — `panelReviews` retired after one release
- `qa-certificate.checks += {philology, redTeam, judgeQualified}`
- `scripts/data/reviewers.json`, `reviewer-qualification.json`, `corrections.json`

### B.6 Implementation plan

| # | Package | Effort |
|---|---|---|
| 1 | Registry + loaders; delete Cultural Bridge, Growth, hook-faithfulness, final-cut Viewer/Arc; hook-type fit & readability to code | 1.5 d |
| 2 | Screen step (lint → entailment before any reviewer); repair = regenerate; delete field-review passes, move their checks into lint | 2 d |
| 3 | Lock v3: Philologist, Agreement judge, evidence weights, Synthesizer conservative mode, Application lens, area rules | 3 d |
| 4 | Fidelity Judge + Red Team (rubric anchors from golden set), `JUDGE_CMD`, blind prompts | 2.5 d |
| 5 | Audience ranker (pairwise BT), calibration on one role | 1.5 d |
| 6 | Image side: Visual Editor (single call), automated Image QA with iconography fixtures, prompt panel removed | 2 d |
| 7 | `qualify_reviewers.py` + auto-disable of unqualified gates; metrics | 2 d |
| 8 | Shadow run on 5 verses (old vs new verdicts), cut over, docs | 1.5 d |

≈ 16 engineer-days; ≈ 2.5 weeks with two.

**Acceptance**
- Role count in the daily path ≤ 10; LLM calls/run ≤ 60 for 7 variants; zero judge calls on `screen = reject`.
- Each gate role has a stored passing qualification; editing its prompt disables it until re-qualified.
- Philologist fixture: wrong rendering rejected, pipeline moves to the next translator.
- Red Team hit accepted by the Judge → veto; refuted → logged with both quotes.
- Deleting any CUT role changes no gate outcome on the golden set (proves they were dead).

**Decisions needed**
1. Approve the cut list (13 roles) and the code-replacement list (6).
2. Judge model (`JUDGE_CMD`) for Entailment / Fidelity Judge / Red Team / Philologist — same model as the Writer, or a second one?
3. Keep `--dynamic` visuals writer opt-in, or make it the default now that the prompt panel is gone?
4. Audience ranker fallback when unqualified: lint-score order (proposed) or random among eligible?

---

## Part D — Better experts, and thresholds/weights that mean something

### D.1 Replacements and additions to the panels

The test for adding a role is the same as for keeping one: it must see something no one else sees (Q2), own a decision (Q1), and be measurable (Q4).

| Slot | Today | Proposed | Why it is better |
|---|---|---|---|
| Lock, lens 1 | Scholar (Advaita) | **Scholar (Advaita)** — unchanged | has Shankara, Madhusudana, Anandagiri to quote |
| Lock, lens 2 | Devotee (Vishishtadvaita) | **Devotee (Vishishtadvaita)** — unchanged | has Ramanuja, Vedanta Desika to quote |
| Lock, lens 3 | Pragmatist (no sources) | **Pravachana lens** (living teaching tradition) reading the **Hindi commentaries** the dataset already carries: Chinmayananda `hc`, Ramsukhdas `hc` (Gita Press), Tejomayananda `ht` | Q2 passes: these texts are loaded today and read by nobody. It is how the verse is actually taught in India, in the register the Writer needs. Tier 0.8. |
| Lock, lens 4 | Psychologist (no sources) | **Contested-verse lens**, activated only when `contested-verses.json` marks the verse as a point where the schools diverge (e.g. 2.12 plurality of selves, 7.5 parā prakṛti, 9.29 samo 'haṁ, 15.7 mamaivāṁśo, 18.66): reads Madhva/Jayatirtha `sc` and Prabhupada `et`/`ec` (Dvaita/Gaudiya) | Prevents an Advaita-by-default anchor where tradition genuinely splits; on such verses the anchor must be **school-neutral** (state the shared reading; the boundary names the divergence). Abstains (weight 0) if it cannot quote. |
| Lock, gate | — | **Philologist** (Devanagari + Shankara `sc` glosses → pada-artha; gates the literal translation) | nobody checks the Sanskrit today |
| Lock, synthesis | Synthesizer counts its own agreement | **Agreement judge** (blind to lens names) + Synthesizer (consensus / conservative mode) | removes self-grading; the Synthesizer also receives the **previous verse's anchor** so adjacent verses are not read in isolation (prakaraṇa) |
| Lock, advisory | Area scorer | **Application lens** (ex-Pragmatist/Psychologist) proposes tension + angles; **rules decide** | taste becomes advice, not a gate |
| Review, gate | Guardian + Scholar + Integrity | **Fidelity Judge** with four criteria: `meaning_adherence`, `doctrinal_accuracy` (terms, speaker mode, tradition-neutral vocabulary, cultural respect), **`context_fit`** (does the reading survive the neighbouring verses — the Mīmāṃsā test of prakaraṇa), `seeker_trust` | `context_fit` is new: it catches the most common real-world misreading (a verse quoted against its own next verse, e.g. 6.34 without 6.35, 2.47 without 2.48) |
| Review, adversarial | Hazard misreading judge (hazard verses only) | **Red Team** on every variant, seeded with the hazard catalogue + glossary disallowed renderings + "the opposite of the boundary" | nobody is paid to fail the text today |
| Rank | Growth, Practitioner, Viewer, (Cultural Bridge idle) | two **pairwise** personas: **Cold viewer** (no Gita background; will they understand and save it?) and **Home viewer** (grew up with the Gita, notices disrespect, cringe, wrong term, Bollywood-ised Krishna; will they share or wince?) | the Home viewer is the measurable version of what Cultural Bridge was meant to be; both personas map to real audience segments and to engagement/comment data |
| Images | Art Director / Iconography / Strategist on prompt text | **Visual Editor** (one call, whole set) + **Image QA on pixels** with iconography fixtures | the only image role that sees the image |

Dropped as signals: self-reported `confidence` from experts (noise; replaced by verified-quote count), `philosophical_depth` (not a fidelity property), `hook_power` and `retention_prediction` (predicting engagement with an LLM when we measure engagement directly).

### D.2 Scales: stop using 1–10

LLM reviewers cluster at 7–9 on 1–10; a veto at "< 6" is decided by noise between 5.9 and 6.1. Every gate criterion moves to an **anchored 0–4 scale** with the anchor text in the prompt and one golden example per level:

| Score | Meaning (meaning_adherence example) |
|---|---|
| 0 | contradicts the anchor or the literal translation |
| 1 | distorts: keeps the words, changes the claim (e.g. "results don't matter at all") |
| 2 | stretches: true in spirit, adds something the verse does not say |
| 3 | faithful |
| 4 | faithful and precise in its terms |

Ranks do not use scales at all (pairwise wins).

### D.3 Proposed thresholds and weights vs. current

| Where | Current | Proposed | Reasoning |
|---|---|---|---|
| **Lock consensus** | ≥ 3 of 4 verified statements agree (head-count) | **weighted agreement ≥ 2.0**, tiers: bhashya-grounded 1.0, Pravachana 0.8, translation-only 0.7, Application 0; statement weight = tier × min(1, verified quotes / 2) | two bhashya lenses agreeing (2.0) lock; one bhashya + Pravachana (1.8) does **not** → conservative mode. Puts the decision on sources, not on how many personas were configured |
| Lock: contested verses | none | if `contested-verses.json` matches: require clusters from ≥ 2 schools **and** a school-neutral anchor; otherwise conservative | prevents sectarian anchors on the ~25 verses where it matters |
| Lock: anchor entailment | only for adjudicated anchors | **every** anchor: 0 CONTRADICTED, 0 NEUTRAL scriptural claims | the anchor is the invariant; it must be fully supported |
| Evidence quote match | fuzzy ≥ 0.85 for quotes ≥ 12 words | exact normalized substring for quotes < 15 words; fuzzy ≥ 0.90 otherwise | 0.85 accepts paraphrase of a commentator as "quote" |
| Expert `confidence` | self-reported 1–10, capped at 3 if unverified | **removed**; weight derives from verified quotes | self-reported confidence has no predictive value |
| Area approval | LLM score ≥ 3/4 per area | **rules**: mode table + hazard `forbidAngles` + ṣaṭka defaults (Ch 7–12 start without Career/Psychology unless the Application lens argues for them and entailment later confirms) | taste removed from the gate |
| **Fidelity Judge** | Guardian `meaning_adherence` < 6 veto; Scholar `doctrinal_accuracy` < 6 veto (1–10) | 0–4 anchored: `meaning_adherence` ≥ 3, `doctrinal_accuracy` ≥ 3, `context_fit` ≥ 2, `seeker_trust` ≥ 3 | "3 = faithful" is a real line; "6/10" is not |
| Hazard verses | 8 / 8 / 7 on 1–10 | `meaning_adherence` 4, `doctrinal_accuracy` 4, `context_fit` 3, `seeker_trust` 3 + Red Team mandatory | hazard verses must be precise, not merely faithful |
| Integrity (QA) | fail < 5, warn < 7 (1–10) | folded into the Judge; `speaker_voice` regex stays a hard fail | one judge, one scale |
| **Entailment** | any CONTRADICTED → fail; any scriptural NEUTRAL → fail | CONTRADICTED → fail everywhere; scriptural NEUTRAL → fail in `overallSummary`/`captionExpansion` and in any attribution sentence; **allowed once** in `takeaway` when not attributed | aphoristic takeaways ("Your effort is yours") are legitimately not in the text; summaries are not allowed that freedom |
| Screen triage | — | ≤ 2 issues → repair (regenerate with the claims as feedback); > 2 → reject | bounds repair cost |
| Red Team | — | any hit the Judge **accepts** → veto; ≥ 2 refuted hits → `contested: true` and −20 % rank penalty | refuted hits are still evidence the text is slippery |
| **Rank weights** | Growth .15 / Practitioner .15 / Viewer .15 (Cultural .10 idle) | Cold viewer **0.5**, Home viewer **0.5**, pairwise Bradley–Terry; calibration may move either within **[0.3, 0.7]** | two real audiences, equal until data says otherwise |
| Calibration | after **7** posts, learning rate 0.3, clamp 0.05–0.40 | after **30** posts, learning rate 0.15, rank roles only, a role with concordance < 0.55 over 30 posts drops to weight 0 (selection falls back to lint-score order) | 7 posts cannot estimate anything; the clamp was protecting fidelity weights that are now gates |
| Tone bandit | explore until 10 samples/arm, reward = engagement | explore floor 20 %, reward = engagement × certified; a tone vetoed in > 30 % of its last 20 uses is suspended for that verse mode; `reversal` off for hazard verses and conservative locks | the bandit must not learn to be provocative at the cost of vetoes |
| Field review | rewrite if pass score < 8, apply if avg < 7 | **removed**; lint → regenerate with feedback | no LLM edits after generation |
| Repair rounds | 2 (panel), 1 (QA) | 2 (screen), 1 (judge), 0 after judge | all repair happens before the Judge; nothing is edited after it |
| Word budgets | summary 35–55, takeaway 8–25, dailyLife 25–50, ctx 3–20, emphasis 3–14, caption 20–140 | keep; add **literalTranslation shown ≤ 45 words** (else show first sentence + "…" and full text in caption) | the credited translation must fit the slide |
| Narration WER | ≤ 0.10 whole script | **≤ 0.02 on the translation segment** (it is scripture, verbatim), ≤ 0.10 elsewhere; any negation/death-word flip → fail | the quoted translation may not drift at all |
| Image prompt panel | avg < 6 → rewrite | removed; Image QA: any iconography violation → reject; on-screen text contrast ≥ 4.5:1 (WCAG AA) measured in `qa_render` | check the picture, not the prose about the picture |
| Qualification bar (new) | — | gate roles: TPR ≥ 0.90 on golden misreadings, FPR ≤ 0.10 on faithful; Philologist ≥ 0.90 on wrong-rendering fixtures; Red Team finds ≥ 0.90 planted misreadings; re-run on every prompt hash change | a gate that cannot pass the golden set does not gate |

### D.4 Data files this adds

- `contested-verses.json` — verse ranges where Advaita / Vishishtadvaita / Dvaita-Gaudiya readings diverge, with the nature of the divergence and which lens to activate.
- `reviewers.json` — roles, kinds, tiers, 0–4 thresholds, pairwise weights and bounds, qualification bars (registry from B.4).
- `rubric-anchors.json` — the 0–4 anchor sentences per criterion, each pointing at a golden-set example.

### D.5 What I would not add

- A "Dharma/ethics expert", "Yoga teacher", or "Indian philosophy professor" persona: Q2 fails — they read the same translations and add a costume. Lenses are justified by *texts they can quote*, not by job titles.
- A second Writer for A/B prose: the bandit already varies tone; two writers double the surface for drift.
- A "brand voice" reviewer: brand is a template concern (Remotion), not a judgement.
