# Text System Overview: How GitaIRL Handles Sacred Scripture

A high-level summary of how GitaIRL transforms Bhagavad Gita verses from Sanskrit scripture into Instagram content while preserving doctrinal accuracy.

---

## The Core Challenge

**How do you create engaging social media content from 2,000-year-old Sanskrit scripture without diluting or distorting its meaning?**

GitaIRL solves this through a **meaning-first architecture**: lock the teaching first, then generate multiple expressions of that same teaching.

---

## The Three-Layer System

### Layer 1: Source Retrieval (Stage 1)
**Where the text comes from**

```
GitHub Repository → 9 Translations → 22+ Commentaries → Structured JSON
```

- **Single authoritative source**: `vedicscriptures/bhagavad-gita` GitHub repo
- **9 English translations** from diverse scholarly traditions:
  - Advaita Vedanta (Shankaracharya, Gambirananda)
  - Vishishtadvaita (Ramanuja, Adidevananda)
  - Bhakti (Prabhupada)
  - Academic (Sankaranarayan)
  - Classical (Purohit Swami, Sivananda)
- **22+ commentaries** in English, Hindi, and Sanskrit
- **701 verses** across 18 chapters, sequentially cycled

**Output:** `gita_verse.json` — base verse data with all translations and commentaries

---

### Layer 2: Interpretation Lock (Stage 1.5)
**What the verse actually teaches**

```
4 Experts (parallel) → Synthesis → Locked Meaning → Life Area Scoring
```

#### The 4-Expert Panel

| Expert | Tradition | Question |
|--------|-----------|----------|
| **Scholar** | Advaita Vedanta | What is the absolute principle? |
| **Devotee** | Vishishtadvaita | What about connection and surrender? |
| **Pragmatist** | Karma Yoga | What does this tell you to do? |
| **Psychologist** | Modern lens | What about the human mind/ego? |

**Each expert provides:**
- `meaning_statement` (2-3 sentences)
- `key_concept` (1 phrase)
- `not_this` (what the verse does NOT mean)
- `confidence` (1-10 score)

**Synthesis produces:**
- `anchorMeaning` (40-50 words): core teaching ALL experts agree on
- `universalPrinciple` (10-15 words): one-sentence timeless truth
- `meaningBoundary` (2-3 sentences): what this verse does NOT mean
- `tension` (1 sentence): the paradox or counterintuitive truth
- `expertConsensus` (4/4, 3/4, or flag for review)

**Life Area Scoring:**  
Each area (Career, Relationships, Self-Awareness, etc.) is scored 0-4 on whether the teaching naturally applies there. Score 3-4 = approved, 0-2 = rejected (prevents forced-fit content).

**Output:** `lockedMeaning` object added to `gita_verse.json` — this becomes the invariant constraint

---

### Layer 3: Content Generation (Stage 3)
**How the teaching is expressed**

```
Locked Meaning → 6-12 Variants → Expert Panel Review → Selection → QA
```

#### Same Diamond, Different Facets

Variants are **NOT** different interpretations. They are **different emotional entry points to the same locked meaning.**

| Angle | Emotional Entry | Example |
|-------|----------------|---------|
| Career | Agency | "You have control over your effort" |
| Relationships | Connection | "What this means for how you relate" |
| Self-Awareness | Recognition | "The realization moment" |
| Modern Life | Integration | "The Tuesday morning version" |
| Psychology | Clarity | "Why your mind works this way" |
| Short-Form | Impact | "The sharpest possible version" |

#### Traceability Rules

Every field must be traceable to the locked meaning:

| Field | Must Be |
|-------|---------|
| `hookQuestion` | Surfaces the **tension** from locked meaning |
| `overallSummary` | Expresses the **anchorMeaning** in angle's language |
| `takeaway` | Derives from the **universalPrinciple** |
| `dailyLifeExample` | Illustrates the **same principle** (not a different one) |
| `applyToday` | Action that enacts the **universalPrinciple** |

#### Quality Control Gates

1. **7-Expert Panel Review** (42 parallel reviews)
   - Vedantic Scholar (20%)
   - Psychologist (15%)
   - Social Media Expert (15%)
   - Modern Practitioner (15%)
   - First-Time Viewer (15%)
   - Cultural Consultant (10%)
   - **Meaning Guardian (veto power)**: `meaning_adherence < 6/10` = automatic flag

2. **3 Integrity Checks**
   - Krishna Voice Test: "Would Krishna say this?" (1-10)
   - Gita-Dependent Test: "Is the verse foundational or decorative?"
   - Seeker Trust Test: "Would a sincere seeker trust this?" (1-10)
   - Hard fail if any score < 5

3. **Content QA Gate** (30+ checks)
   - Word budgets enforced (hook 6-18w, summary 35-55w, etc.)
   - No hyphens anywhere
   - No vague language ("things", "stuff", "something")
   - Cross-variant uniqueness
   - Reel flow coherence

4. **3-Pass Compression**
   - Pass 1 (Surgeon): structural cleanup
   - Pass 2 (Poet): language tightening
   - Pass 3 (Reader): verify meaning preserved

**Output:** `gita_verse_v1.json`, `gita_verse_v2.json`, etc. — final content ready for image generation

---

## Data Flow Summary

```
┌─────────────────────────────────────────────────────────────┐
│ LAYER 1: SOURCE RETRIEVAL                                   │
├─────────────────────────────────────────────────────────────┤
│ Input:  verse-tracker.json (ch, vs)                         │
│ Source: GitHub vedicscriptures/bhagavad-gita                │
│ Output: gita_verse.json                                     │
│         • Sanskrit (Devanagari + transliteration)           │
│         • 9 English translations                            │
│         • 22+ commentaries (en/hi/sa)                       │
│         • Chapter context (theme, summary, yoga path)       │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ LAYER 2: INTERPRETATION LOCK                                │
├─────────────────────────────────────────────────────────────┤
│ Input:  gita_verse.json                                     │
│ Process: 4-expert panel (parallel) → synthesis              │
│ Output: lockedMeaning                                       │
│         • anchorMeaning (40-50 words)                       │
│         • universalPrinciple (10-15 words)                  │
│         • meaningBoundary (what it's NOT)                   │
│         • tension (paradox/surprise)                        │
│         • approved_areas / rejected_areas                   │
│         • expertConsensus (4/4, 3/4, or flag)               │
└─────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────┐
│ LAYER 3: CONTENT GENERATION                                 │
├─────────────────────────────────────────────────────────────┤
│ Input:  gita_verse.json + lockedMeaning                     │
│ Process: Generate 6-12 variants (constrained by locked      │
│          meaning) → 7-expert panel review → QA → compress   │
│ Output: gita_verse_v{1-6}.json                              │
│         • hookQuestion (6-18 words)                         │
│         • overallSummary (35-55 words)                      │
│         • takeaway (8-25 words)                             │
│         • dailyLifeExample (25-50 words)                    │
│         • applyToday (8-14 words)                           │
│         ALL traceable to locked meaning                     │
└─────────────────────────────────────────────────────────────┘
```

---

## What This System Prevents

| Problem | How GitaIRL Prevents It |
|---------|-------------------------|
| **Meaning drift** | Locked meaning as invariant constraint |
| **Decorative spirituality** | Gita-Dependent Test flags if verse is just flavor text |
| **False teachings** | 4-expert panel consensus + Meaning Guardian veto |
| **Brevity at meaning's expense** | 3-pass compression with meaning preservation check |
| **Forced-fit content** | Life area suitability scoring rejects unnatural applications |
| **Generic self-help** | Traceability rules require specificity to THIS verse |
| **Disconnected slides** | Reel flow coherence check in QA gate |

---

## Key Design Principles

### 1. **Meaning-First Architecture**
Lock what the verse teaches before generating any content. All downstream work is constrained by this locked meaning.

### 2. **Multi-Source Validation**
9 translations + 22+ commentaries + 4-expert panel = triangulation of meaning. No single interpretation dominates.

### 3. **Emotional Entry Points, Not Different Teachings**
"Career" and "Relationships" variants teach the same truth, just approached from different emotional angles.

### 4. **Traceability at Every Step**
Every field in every variant must be derivable from the locked meaning. No orphaned content.

### 5. **Veto Power at Key Gates**
- Meaning Guardian (expert panel): veto if `meaning_adherence < 6/10`
- Content QA Gate: hard fail on 30+ validation rules
- 3 Integrity Checks: fail if Krishna Voice < 5 or Seeker Trust < 5

### 6. **Compression Without Drift**
3-pass compression (Surgeon → Poet → Reader) improves clarity while verifying meaning preserved.

---

## File System Architecture

```
output/
├── latest_gita_verse.json          # Current verse (Remotion reads this)
├── {chapter}/
│   └── {verse}/
│       ├── gita_verse.json         # Layer 1: source data + lockedMeaning
│       ├── verse-research.md       # Deep analysis document
│       ├── text-variants.json      # Layer 3: 6-12 generated variants
│       ├── expert-reviews.json     # Panel scores per variant
│       ├── gita_verse_v1.json      # Layer 3: final selected variant
│       ├── gita_verse_v2.json      # Layer 3: final selected variant
│       └── versions-comparison.md  # Side-by-side review

scripts/data/
├── verse-tracker.json              # Sequential position tracker
├── chapter-metadata.json           # 18 chapters, 701 verses
└── engagement-targets.json         # Performance benchmarks
```

---

## Pipeline Timing

| Stage | Duration | Parallelism |
|-------|----------|-------------|
| **Fetch verse** | 30s | GitHub API |
| **Lock meaning** | 2 min | 4 experts (parallel) |
| **Strategy selection** | 10s | 3 classifiers (parallel) |
| **Generate variants** | 3 min | 6-12 variants (parallel) |
| **Expert panel review** | 2 min | 42 reviews (7 × 6, parallel) |
| **User selection** | 1 min | Manual |
| **QA + compression** | 2 min | Sequential |
| **Total (text only)** | ~11 min | Max parallelism |

Followed by:
- Image generation: 5-8 min (sequential, Gemini browser automation)
- Video rendering: 5 min (parallel, Remotion)
- Final QA: 3 min (sequential)
- **Total pipeline: ~25 min**

---

## Example: BG 2.47 Data Flow

### Layer 1: Source Retrieval
```
Verse: BG 2.47
Sanskrit: "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन..."
Speaker: Sri Krishna
Chapter: 2 (Sankhya Yoga / Jnana Yoga)

9 translations fetched:
- Sivananda: "Thy right is to work only, but never to the fruits thereof..."
- Prabhupada: "You have a right to perform your prescribed duty..."
- [7 more translations]

22+ commentaries fetched:
- Shankaracharya: [philosophical analysis]
- Ramanuja: [devotional interpretation]
- [20+ more commentaries]
```

### Layer 2: Interpretation Lock
```
4-Expert Panel:
- Scholar: "The absolute principle is karma yoga — action without attachment to results"
- Devotee: "Surrender of results to the divine, performing duty as worship"
- Pragmatist: "Focus on effort, not outcomes — the only thing you control"
- Psychologist: "Detachment from results reduces anxiety and outcome-dependence"

Synthesis:
anchorMeaning: "You have the right to do your work, but never to the fruits it produces. Do not work for results, nor should you attach yourself to inaction. This teaching liberates you from outcome-dependence while preserving the imperative to act."

universalPrinciple: "Control effort, not outcomes."

meaningBoundary: "This does NOT mean you shouldn't plan or have goals. It means you don't tie your peace to whether those goals materialize. It's not apathy — it's freedom from compulsive result-seeking."

tension: "You must act with full commitment, yet remain completely detached from results."

expertConsensus: 4/4
approved_areas: Career, Self-Awareness, Modern Life, Psychology
rejected_areas: Relationships (forced fit)
```

### Layer 3: Content Generation (Career Angle)
```
hookQuestion: "You worked 60 hours. Your coworker worked 30. They got promoted."

overallSummary: "The Gita says you control your effort, not outcomes. Your work is your responsibility. Results depend on factors beyond you — timing, politics, luck. Peace comes from doing your best, not from whether it pays off. This isn't apathy. It's freedom from outcome-dependence."

takeaway: "Control effort, not outcomes."

dailyLifeExample: "You prep for a pitch for weeks. The client goes with a competitor because of a pre-existing relationship. The preparation wasn't wasted — you did your part. The result wasn't yours to control."

applyToday: "Today, focus on one task you can execute well. Let the result go."

Integrity Checks:
- Krishna Voice: 8/10 ✓
- Gita-Dependent: Yes ✓ (verse is foundational)
- Seeker Trust: 9/10 ✓

Meaning Guardian: meaning_adherence 9/10 ✓

QA Gate: PASS ✓
```

---

## References

- **Full framework details**: See `INTERPRETATION-FRAMEWORK.md`
- **Visual diagrams**: See `TEXT-DATA-FLOW.md`
- **Complete source documentation**: See `TEXT-HANDLING-AND-SOURCES.md`
- **Pipeline architecture**: See `README.md` and `PIPELINE-FLOW.md`

---

## TL;DR

**GitaIRL transforms Sanskrit scripture into Instagram content through a three-layer system:**

1. **Source Retrieval** — Fetch verse from GitHub repo with 9 translations and 22+ commentaries
2. **Interpretation Lock** — 4-expert panel establishes what the verse teaches (locked meaning)
3. **Content Generation** — Generate 6-12 variants as different emotional entry points to the same locked meaning

**The locked meaning acts as an invariant constraint.** All content must be traceable to it. Multiple quality gates (expert panels, QA checks, integrity tests) ensure doctrinal accuracy while maintaining Instagram engagement.

**Result:** Content that is both faithful to the Bhagavad Gita's teachings and accessible to modern audiences.
