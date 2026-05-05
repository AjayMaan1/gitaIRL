# Text Handling and Source Retrieval in GitaIRL

This document explains how text is retrieved, interpreted, and transformed through the GitaIRL pipeline—from raw Sanskrit scripture to Instagram-ready content.

---

## Table of Contents

1. [Source Data Retrieval](#1-source-data-retrieval)
2. [Text Interpretation Framework](#2-text-interpretation-framework)
3. [Content Generation Process](#3-content-generation-process)
4. [Data Flow Architecture](#4-data-flow-architecture)
5. [Quality Control and Validation](#5-quality-control-and-validation)

---

## 1. Source Data Retrieval

### Primary Data Source

**GitHub Repository:** `vedicscriptures/bhagavad-gita`  
**Location:** `https://github.com/vedicscriptures/bhagavad-gita`

All verse data is fetched from this open-source dataset, which provides:

- **Sanskrit text** (Devanagari script)
- **Transliteration** (IAST/romanized Sanskrit)
- **9 English translations** from different scholars
- **22+ commentaries** (English, Hindi, and Sanskrit)
- **Chapter metadata** (themes, summaries, verse counts)

### Data Retrieval Process

**Script:** `scripts/fetch_gita_verse.py`

#### What Gets Fetched

For each verse, the system retrieves:

```python
# API Endpoints
SLOK_URL = "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/slok/bhagavadgita_chapter_{ch}_slok_{sl}.json"
CHAPTER_URL = "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/chapter/bhagavadgita_chapter_{ch}.json"
```

#### Retrieved Data Structure

```json
{
  "slok": "Sanskrit text with line breaks",
  "transliteration": "romanized Sanskrit",
  "speaker": "धृतराष्ट्र | संजय | अर्जुन | श्रीभगवान्",
  
  "siva": {
    "author": "Swami Sivananda",
    "et": "English translation",
    "ec": "English commentary",
    "ht": "Hindi translation",
    "hc": "Hindi commentary"
  },
  "prabhu": { ... },
  "purohit": { ... },
  "san": { ... },
  "adi": { ... },
  "gambir": { ... },
  "sankar": { ... },
  "raman": { ... },
  "abhinav": { ... }
}
```

### Translation Sources

| Scholar | Tradition | What They Provide |
|---------|-----------|-------------------|
| **Swami Sivananda** | Integral Yoga | Practical spiritual guidance |
| **Swami Prabhupada** | Gaudiya Vaishnavism | Devotional interpretation |
| **Shri Purohit Swami** | Classical | Literary English rendering |
| **Dr. S. Sankaranarayan** | Academic | Scholarly precision |
| **Swami Adidevananda** | Vishishtadvaita | Qualified non-dualism |
| **Swami Gambirananda** | Advaita Vedanta | Non-dualistic philosophy |
| **Sri Shankaracharya** | Advaita | Ancient commentary (8th century) |
| **Sri Ramanuja** | Vishishtadvaita | Ancient commentary (11th century) |
| **Sri Abhinavagupta** | Kashmir Shaivism | Tantric perspective |

### Commentary Sources

Each scholar provides:
- **English Translation (et):** Direct word-for-word rendering
- **English Commentary (ec):** Explanation of meaning and implications
- **Hindi Translation (ht):** For regional audience
- **Hindi Commentary (hc):** Detailed explanation in Hindi
- **Sanskrit Commentary (sc):** Traditional bhashya texts

### Chapter Context

For each verse, the system also retrieves:
- **Chapter name** (Sanskrit and English)
- **Chapter theme** (Karma Yoga, Bhakti Yoga, Jnana Yoga, etc.)
- **Chapter summary** (overall teaching arc)
- **Yoga path classification** (18 chapters mapped to 4 major paths)

### Sequential Verse Tracking

**File:** `scripts/data/verse-tracker.json`

Tracks the daily progression through all 701 verses:

```json
{
  "current_chapter": 2,
  "current_verse": 47,
  "cycle": 1,
  "last_run": "2026-04-14",
  "history": [
    {"date": "2026-04-13", "chapter": 2, "verse": 46},
    {"date": "2026-04-12", "chapter": 2, "verse": 45}
  ]
}
```

**Skip Ranges:** Narrative verses (1.1–2.10) are skipped during sequential traversal because they contain battlefield description rather than spiritual teaching.

**Special Date Overrides:**

| Date | Verse | Reason |
|------|-------|--------|
| Jan 1, Jan 26 | BG 2.47 | Duty without attachment (Republic Day) |
| Jan 14 | BG 8.24 | Makar Sankranti / Uttarayana path |
| Jun 21 | BG 6.5 | International Yoga Day |
| Jul (Guru Purnima) | BG 4.34 | Approach a teacher |
| Aug (Janmashtami) | BG 4.7-4.8 | Krishna's birth |
| Oct (Dussehra) | BG 11.33 | Victory of dharma |
| Nov (Diwali) | BG 10.11 | Destroy darkness |
| Dec (Gita Jayanti) | BG 1.1 or 4.7 | Birthday of the Gita |

---

## 2. Text Interpretation Framework

**Reference:** See `INTERPRETATION-FRAMEWORK.md` for complete details.

### Core Principle: Meaning-First Content Generation

**Lock the meaning first, then derive everything from it.**

Before any Instagram content is created, a 4-expert interpretation panel establishes what the verse actually teaches. This locked meaning becomes an invariant constraint.

### Stage 1.5: The Meaning Lock

**Script:** `scripts/lock_verse_meaning.py`

#### The 4-Expert Panel

| Expert | Tradition | Lens | Question |
|--------|-----------|------|----------|
| **The Scholar** | Advaita Vedanta (Shankaracharya) | Philosophical truth | What is the absolute principle here? |
| **The Devotee** | Vishishtadvaita (Ramanujacharya) | Relational/heart truth | What does this say about connection and surrender? |
| **The Pragmatist** | Karma Yoga (Tilak/Vivekananda) | Action truth | What does this tell you to do? |
| **The Psychologist** | Modern psychological lens | Inner truth | What does this say about the human mind/ego? |

#### Process Flow

```
1. All 4 experts analyze the verse in PARALLEL (Claude CLI calls)
   ↓
2. Each expert provides:
   - meaning_statement (2-3 sentences)
   - key_concept (1 phrase)
   - not_this (what the verse does NOT mean)
   - confidence (1-10 score)
   ↓
3. Synthesis phase: Find what ALL experts agree on
   ↓
4. Output: Locked Meaning object
```

#### Locked Meaning Output

```json
{
  "anchorMeaning": "40-50 word core teaching agreed by 3-4 experts",
  "universalPrinciple": "10-15 word timeless truth",
  "meaningBoundary": "What this verse does NOT mean (prevents drift)",
  "tension": "The paradox or counterintuitive truth in the verse",
  "expertConsensus": "4/4 or 3/4",
  "consensusNote": "Where experts agree or diverge",
  "expertStatements": [ ... ],
  "approved_areas": ["Career", "Relationships", ...],
  "rejected_areas": ["areas where teaching is a forced fit"],
  "locked": true
}
```

**Consensus Requirements:**
- **4/4:** All experts agree (different words, same truth) → proceed
- **3/4:** Three agree, one diverges → proceed with caution
- **2/4 or less:** Split interpretation → flag for manual review

### Life Area Suitability Scoring

After locking meaning, the system scores whether the verse naturally applies to each life area:

**Scoring Questions (1 point each, 0-4 total):**
1. Does the anchor meaning survive in this area WITHOUT modification?
2. Would a traditional commentator accept this application?
3. Does the verse's tension translate naturally to this area?
4. Does this area add genuine new understanding?

**Threshold:** Score 3-4 = approved, 0-2 = rejected

**Example:** A verse about battlefield duty (BG 1.x) might score:
- Career/Professional: 4/4 ✓ (duty under pressure)
- Relationships: 1/4 ✗ (forced fit)
- Self-Awareness: 3/4 ✓ (recognizing dharma)

---

## 3. Content Generation Process

### Stage 3a: Generate Text Variants

**Script:** `scripts/generate_text_variants.py`

Content variants are NOT different interpretations. They are **different emotional entry points to the same locked meaning.**

#### Variant Angles (6 default, 12 full mode)

| Angle | Emotional Entry | What Changes | What Stays |
|-------|----------------|--------------|------------|
| **Career/Professional** | Agency | "You have control over your effort" | The teaching |
| **Relationships** | Connection | "What this means for how you relate" | The teaching |
| **Self-Awareness** | Recognition | "The realization moment" | The teaching |
| **Modern Life** | Integration | "The Tuesday morning version" | The teaching |
| **Psychology** | Clarity | "Why your mind works this way" | The teaching |
| **Short-Form** | Impact | "The sharpest possible version" | The teaching |

#### Tonal Strategies (How the Hook Sounds)

**Selected by:** `scripts/select_daily_strategy.py` (explore/exploit bandit)

| Strategy | Tone | Example |
|----------|------|---------|
| **Mirror** | Hyper-specific relatable moments | "You texted back immediately. They took six hours." |
| **Reversal** | Challenge conventional wisdom | "Being present is terrible advice. Here's what actually works." |
| **Therapist** | Clinical psychological insights | "Your brain replays that conversation because it's trying to solve a problem that doesn't have a solution." |

#### Hook Types (What Format the Hook Uses)

**Selected by:** `scripts/classify_hook_type.py` (12 structural formats)

1. **Paradox** — "X is Y, but also Z"
2. **Micro Scenario** — Specific moment described
3. **Confession** — "I used to believe..."
4. **Pattern Interrupt** — Counter-intuitive statement
5. **Open Question** — Rhetorical question hook
6. **Direct Address** — "You do X every day..."
7. **Counterintuitive** — Surprise fact
8. **Cliffhanger** — Setup without resolution
9. **Nobody Talks** — "Nobody tells you..."
10. **Statistical Anchor** — Data point hook
11. **Emotional Timestamp** — "That moment when..."
12. **What If Reframe** — Alternative perspective

### Content Constraints (Traced to Locked Meaning)

Every field in every variant must be **traceable to the locked meaning:**

| Field | Must Be |
|-------|---------|
| **hookQuestion** | Entry point that surfaces the tension |
| **overallSummary** | Direct expression of anchorMeaning in angle's language |
| **takeaway** | Derivable from universalPrinciple |
| **dailyLifeExample** | Illustrates the same principle (not a different one) |
| **applyToday** | Action that enacts the universalPrinciple |

### Prompt Structure for Content Generation

```python
prompt = f"""You are generating Instagram content for Bhagavad Gita verse {verse_id}.

LOCKED MEANING (invariant constraint):
Anchor: {locked_meaning['anchorMeaning']}
Principle: {locked_meaning['universalPrinciple']}
Boundary: {locked_meaning['meaningBoundary']}
Tension: {locked_meaning['tension']}

APPROVED LIFE AREAS: {approved_areas}
(Do NOT force-fit rejected areas)

ANGLE: {angle} ({emotional_entry})
TONAL STRATEGY: {strategy} (mirror / reversal / therapist)
HOOK TYPE: {hook_type}

SANSKRIT:
{sanskrit_lines}

TRANSLATIONS (9 available):
{all_translations}

COMMENTARIES:
{all_commentaries}

Generate content that:
1. Stays faithful to the locked meaning
2. Uses the angle as an emotional entry point (NOT a different teaching)
3. Applies the tonal strategy to the hook
4. Uses the specified hook type format
5. Follows word budgets: hook 6-18w, summary 35-55w, takeaway 8-25w, example 25-50w, action 8-14w
6. No hyphens anywhere

Return JSON with: hookQuestion, overallSummary, takeaway, dailyLifeExample, applyToday
```

---

## 4. Data Flow Architecture

### Pipeline Stage Flow

```
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1: FETCH VERSE                                            │
├─────────────────────────────────────────────────────────────────┤
│ Input:  verse-tracker.json (ch, vs)                             │
│ Source: GitHub vedicscriptures/bhagavad-gita                    │
│ Output: gita_verse.json                                         │
│         ├─ Sanskrit text (Devanagari + transliteration)         │
│         ├─ 9 English translations                               │
│         ├─ 22+ commentaries (en/hi/sa)                          │
│         ├─ Chapter context (theme, summary, yoga path)          │
│         └─ Speaker (Krishna/Arjuna/Sanjaya/Dhritarashtra)      │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1.5: LOCK MEANING                                         │
├─────────────────────────────────────────────────────────────────┤
│ Input:  gita_verse.json                                         │
│ Process: 4-expert panel (parallel Claude API calls)             │
│         1. Scholar (Advaita) interprets                         │
│         2. Devotee (Vishishtadvaita) interprets                 │
│         3. Pragmatist (Karma Yoga) interprets                   │
│         4. Psychologist (modern) interprets                     │
│         → Synthesis finds consensus                             │
│         → Score life area suitability                           │
│ Output: lockedMeaning object added to gita_verse.json           │
│         ├─ anchorMeaning (40-50 words)                          │
│         ├─ universalPrinciple (10-15 words)                     │
│         ├─ meaningBoundary (what it's NOT)                      │
│         ├─ tension (paradox/surprise)                           │
│         ├─ approved_areas (Career, Relationships, ...)          │
│         └─ expertConsensus (4/4, 3/4, or flag)                  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 2: STRATEGY SELECTION (PARALLEL)                          │
├─────────────────────────────────────────────────────────────────┤
│ Input:  gita_verse.json + lockedMeaning                         │
│ Process: 3 classifiers run simultaneously                       │
│         1. Hook strategy (mirror/reversal/therapist)            │
│         2. Hook type (paradox/scenario/confession/etc.)         │
│         3. Reel structure (punchy/story/revelation/etc.)        │
│ Output: strategy.json                                           │
│         ├─ activeStrategy: "mirror"                             │
│         ├─ hookType: "paradox"                                  │
│         └─ reelStructure: "punchy"                              │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 3: GENERATE TEXT VARIANTS                                 │
├─────────────────────────────────────────────────────────────────┤
│ Input:  gita_verse.json + lockedMeaning + strategy.json         │
│ Process: For each approved area:                                │
│         → Build prompt with:                                    │
│           • Locked meaning as constraint                        │
│           • 9 translations for reference                        │
│           • 22+ commentaries for depth                          │
│           • Angle emotional entry point                         │
│           • Tonal strategy + hook type                          │
│         → Claude Opus 4.6 generates variant                     │
│         → Validate adherence to locked meaning                  │
│ Output: text-variants.json (6 or 12 variants)                   │
│         Each variant contains:                                  │
│         ├─ hookQuestion (6-18 words)                            │
│         ├─ overallSummary (35-55 words)                         │
│         ├─ takeaway (8-25 words)                                │
│         ├─ dailyLifeExample (25-50 words)                       │
│         └─ applyToday (8-14 words)                              │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 3b: EXPERT PANEL REVIEW                                   │
├─────────────────────────────────────────────────────────────────┤
│ Input:  text-variants.json + lockedMeaning                      │
│ Process: 7 experts × 6 variants = 42 parallel reviews           │
│         Experts:                                                │
│         1. Vedantic Scholar (20%) — fidelity to teaching        │
│         2. Psychologist (15%) — emotional resonance             │
│         3. Social Media Expert (15%) — engagement potential     │
│         4. Modern Practitioner (15%) — practical relevance      │
│         5. First-Time Viewer (15%) — accessibility              │
│         6. Cultural Consultant (10%) — cultural sensitivity     │
│         7. Meaning Guardian (veto) — adherence to locked meaning│
│ Output: expert-reviews.json (weighted scores per variant)       │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 4: CONTENT QA GATE                                        │
├─────────────────────────────────────────────────────────────────┤
│ Input:  selected variants                                       │
│ Checks: 30+ validation rules:                                   │
│         ✓ Word budgets not exceeded                             │
│         ✓ No hyphens anywhere                                   │
│         ✓ No vague language (things, stuff, something)          │
│         ✓ Cross-variant uniqueness (no copy-paste)              │
│         ✓ Reel flow coherence (hook → summary → action)         │
│         ✓ Sanskrit terms explained inline                       │
│         ✓ Meaning adherence score > 6/10                        │
│ Output: PASS → proceed | FAIL → regenerate                      │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 5: 3-PASS COMPRESSION                                     │
├─────────────────────────────────────────────────────────────────┤
│ Pass 1 (Surgeon): Kill throat-clearing, one idea per sentence   │
│ Pass 2 (Poet): Verb-up weak sentences, remove filler words      │
│ Pass 3 (Reader): Check coherence, verify meaning preserved      │
│ Output: Compressed variants (clarity + brevity without drift)   │
└─────────────────────────────────────────────────────────────────┘
```

### File System Layout

```
output/
├── latest_gita_verse.json          # Current verse (Remotion reads this)
├── {chapter}/
│   └── {verse}/
│       ├── gita_verse.json         # Base verse + lockedMeaning
│       ├── verse-research.md       # Deep analysis doc
│       ├── text-variants.json      # 6-12 generated variants
│       ├── expert-reviews.json     # Panel scores
│       ├── gita_verse_v1.json      # Selected variant 1
│       ├── gita_verse_v2.json      # Selected variant 2
│       ├── images/                 # AI-generated images
│       ├── gita-daily-v1-final.mp4 # Rendered reel
│       ├── gita-story-v1.png       # Story asset
│       └── versions-comparison.md  # Side-by-side review

scripts/data/
├── verse-tracker.json              # Sequential position tracker
├── chapter-metadata.json           # 18 chapters, 701 verses
├── engagement-targets.json         # Performance benchmarks
└── content-calendar.json           # Theme variety constraints
```

---

## 5. Quality Control and Validation

### Meaning Adherence Rules

Every content field must be traceable to the locked meaning:

| Rule | Check |
|------|-------|
| **overallSummary** | Must directly express anchorMeaning in the angle's language |
| **takeaway** | Must be derivable from universalPrinciple |
| **dailyLifeExample** | Must illustrate the SAME principle, not a different one |
| **applyToday** | Must be an action that enacts the universalPrinciple |

### 3 Integrity Checks

Run on every variant before publishing:

1. **Krishna Voice Test** (1-10): "If Krishna said this variant aloud, would it sound like him?"
2. **Gita-Dependent Test**: "If you removed all Gita references, does the point still need the verse?" (Flag if verse is decorative, not foundational)
3. **Seeker Trust Test** (1-10): "Would a sincere spiritual seeker feel this accurately represents the teaching?"

**Hard fail** if any score < 5. **Warning** if < 7.

### Word Budgets (at 3.5 words/second reading pace)

| Field | Budget | Constraint |
|-------|--------|------------|
| hookQuestion | 6-18 words | <80 chars, 3s display |
| overallSummary | 35-55 words | Hard 55w ceiling |
| takeaway | 8-25 words | Tight enough for mic drop |
| dailyLifeExample | 25-50 words | Specific scenario, not generic |
| applyToday | 8-14 words | Strong verb, doable in 60 seconds |

### Meaning Guardian (Expert Panel Veto)

The Meaning Guardian (25% weight in expert panel) has veto power:
- Checks every variant against the locked meaning
- `meaning_adherence < 6/10` = automatic flag regardless of other scores
- Reviews: Does summary express the anchor? Does takeaway derive from the principle? Does example illustrate the same teaching?

### What This Framework Prevents

- **Meaning drift:** Different angles teaching different things
- **Decorative spirituality:** Gita verse used as flavor text for generic self-help
- **Brevity at meaning's expense:** Compression that changes what the verse teaches
- **False teachings:** Simplifications that create inaccurate doctrinal claims
- **Disconnected reels:** Slides that don't flow as one coherent experience

---

## Data Sources Summary

| Data Type | Source | Format | Count |
|-----------|--------|--------|-------|
| **Sanskrit Verses** | vedicscriptures/bhagavad-gita | Devanagari + transliteration | 701 verses |
| **English Translations** | Same repo | JSON (et field) | 9 per verse |
| **English Commentaries** | Same repo | JSON (ec field) | 9-22 per verse |
| **Hindi Translations** | Same repo | JSON (ht field) | 5-10 per verse |
| **Sanskrit Commentaries** | Same repo | JSON (sc field) | 3-5 per verse |
| **Chapter Metadata** | Same repo | JSON | 18 chapters |
| **Locked Meanings** | Generated via 4-expert panel | JSON | 1 per verse |
| **Content Variants** | Generated via Claude Opus 4.6 | JSON | 6-12 per verse |

### Source Authority Hierarchy

1. **Sanskrit text** — authoritative (Gita Press edition via vedicscriptures repo)
2. **Ancient commentaries** (Shankaracharya, Ramanuja) — primary interpretation
3. **Modern translations** (Sivananda, Prabhupada, Gambirananda) — English rendering
4. **Locked meaning** — synthesized consensus of expert panel
5. **Generated content** — constrained by locked meaning

---

## Key Takeaways

1. **All text originates from the vedicscriptures/bhagavad-gita GitHub dataset** — 9 translations, 22+ commentaries, for all 701 verses.

2. **Interpretation happens in Stage 1.5 via a 4-expert panel** that synthesizes philosophical (Advaita), devotional (Vishishtadvaita), practical (Karma Yoga), and psychological (modern) lenses into a locked meaning.

3. **Content generation is constrained by the locked meaning** — all 6-12 variants must teach the same truth, expressed through different emotional entry points.

4. **Quality control is multi-layered**: meaning adherence checks, word budgets, integrity tests, expert panel reviews, and QA gates.

5. **The pipeline is designed to prevent meaning drift** — the locked meaning acts as an invariant constraint that all downstream content must honor.

---

For implementation details, see:
- `INTERPRETATION-FRAMEWORK.md` — Complete meaning-first framework
- `PIPELINE-FLOW.md` — Step-by-step pipeline diagrams
- `README.md` — Quick start and architecture overview
