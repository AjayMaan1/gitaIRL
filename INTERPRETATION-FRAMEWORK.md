# Interpretation Framework: Meaning-First Content Generation

> **Enforcement status (Phase 1 fidelity implementation).** Everything below is now *enforced in code*, not
> only described: the lock is evidenced and blocks on `needs_review` (`lock_verse_meaning.py`), the Meaning
> Guardian veto is a real gate (`fidelity.py`, `expert_panel_review.py`), every claim is checked against the
> source translations (`check_entailment.py`), and the exact rendered text is certified
> (`qa-certificate.json`, verified by render and upload). See `DESIGN-FIDELITY-PHASE1.md` for the schema and
> `AUDIT-INTERPRETATION-FIDELITY.md` for why. Differences from the original text of this document:
> `tension` may be `null`; the "Krishna Voice Test" is a "Speaker Voice Test" (Arjuna/Sanjaya verses are never
> presented as Krishna's teaching); the generator's self-rating no longer exists; `captionExpansion` is reviewed.

This document defines how GitaIRL generates faithful, engaging content from Bhagavad Gita verses. Every script in the pipeline references this framework as the canonical guide for content quality.

## Core Principle

**Lock the meaning first, then derive everything from it.**

Before any content variants are generated, a 4-expert interpretation panel establishes what the verse actually teaches. This locked meaning becomes an invariant constraint: all downstream content must teach the same truth, expressed through different emotional entry points.

## The Meaning Lock (Stage 1.5)

### 4-Expert Panel

| Expert | Tradition | Lens | Question |
|--------|-----------|------|----------|
| The Scholar | Advaita Vedanta (Shankaracharya) | Philosophical truth | What is the absolute principle here? |
| The Devotee | Vishishtadvaita (Ramanujacharya) | Relational/heart truth | What does this say about connection and surrender? |
| The Pragmatist | Karma Yoga (Tilak/Vivekananda) | Action truth | What does this tell you to do? |
| The Psychologist | Modern psychological lens | Inner truth | What does this say about the human mind/ego? |

### Locked Meaning Output

- **anchorMeaning** (40-50 words): The verse's core teaching as agreed by 3-4 experts
- **universalPrinciple** (10-15 words): One sentence truth that feels timeless and complete
- **meaningBoundary** (2-3 sentences): What this verse does NOT mean. Prevents drift.
- **expertConsensus**: 3/4 or 4/4 agreement level. Below 3/4 flags for manual review.

## Same Diamond, Different Facets

Variants are not different interpretations. They are different emotional entry points to the same locked meaning.

| Angle | Emotional Entry | What Changes | What Stays |
|-------|----------------|--------------|------------|
| Career/Professional | Agency | "You have control over your effort" | The teaching |
| Relationships | Connection | "What this means for how you relate" | The teaching |
| Self-Awareness | Recognition | "The realization moment" | The teaching |
| Modern Life | Integration | "The Tuesday morning version" | The teaching |
| Psychology | Clarity | "Why your mind works this way" | The teaching |
| Short-Form | Impact | "The sharpest possible version" | The teaching |

## Meaning Adherence Rules

Every field in every variant must be traceable to the locked meaning:

- **overallSummary**: Must directly express the anchorMeaning in the angle's language
- **takeaway**: Must be derivable from the universalPrinciple
- **dailyLifeExample**: Must illustrate the same principle, not a different one
- **applyToday**: Must be an action that enacts the universalPrinciple

## Grounding Rules (Lived-Experience Standard)

Every piece of viewer-facing content must pass the "kitchen at midnight" test: could you overhear this being said in a real moment of someone's life?

### Hook Grounding
- Every hook type must reference a recognizable daily action or feeling, not abstract concepts
- The verse's tension is the engine; the viewer's Tuesday afternoon is the fuel
- If a hook sounds like it belongs on a lecture stage, it needs rewriting
- Both structural rules AND grounding rules must be satisfied

### dailyLifeExample: Show, Don't Explain
- SHOW the moment as a camera would see it, don't EXPLAIN what the principle means
- Include at least one sensory detail (what it looks, sounds, or feels like)
- The reader must SEE a specific person from their own life
- BAD: "That friend who reads self help books but never changes." (explains)
- GOOD: "That friend who highlights every page of Atomic Habits. Dog eared, tabbed, annotated. Still hits snooze six times every morning." (shows)

### applyToday: Trigger + Action
- Every CTA must include: (1) a trigger moment, when to do it, and (2) a concrete action, what to do
- BANNED: "Notice...", "Observe...", "Reflect on...", "Be mindful of...", "Consider...", "Think about..."
- REQUIRED: specific trigger ("Next time you...") + doable action or sharp question
- Test: if the viewer does this, will something DIFFERENT happen in the next 5 minutes?

### takeaway: Quotable Standard
- Must work as a standalone line on a black background
- Rhythm and parallel structure matter: short sentences land harder
- Must be distilled wisdom, not a restatement of the summary
- Test: would someone screenshot this and send it to a friend at 1 AM?

## 3 Integrity Checks

Run on every variant before publishing:

1. **Krishna Voice Test**: "If Krishna said this variant aloud, would it sound like him?" (1-10)
2. **Gita-Dependent Test**: "If you removed all Gita references, does the point still need the verse?" Flag if the verse is decorative, not foundational.
3. **Seeker Trust Test**: "Would a sincere spiritual seeker feel this accurately represents the teaching?" (1-10)

Hard fail if any score < 5. Warning if < 7.

## 3-Pass Compression

After content is generated, each variant's text fields pass through 3 sequential compression stages:

### Pass 1: The Surgeon (Structural)
- Kill throat-clearing: "It is important to note...", "In other words...", "This essentially means..."
- One sentence, one idea
- Flag fields exceeding word budgets
- Remove redundant restatements

### Pass 2: The Poet (Language)
- Verb-up weak sentences: "There is a need for detachment" becomes "Detach."
- Replace passive voice with active
- Cut filler words: "just", "things", "something", "really", "actually", "basically"
- Ensure no hyphens or dashes anywhere

### Pass 3: The Reader (Coherence)
- Read as newcomer: where does clarity break?
- Check: does hook's emotional entry connect to the application?
- Check: do all fields feel like one arc, not disconnected slides?
- Verify meaning adherence to locked meaning after rewrites
- If any rewrite from Pass 1/2 broke meaning, flag and restore

Auto-apply rewrites only if all three passes confirm meaning preserved.

## Word Budgets (Reel Timing)

At 3.5 words/second reading pace on Instagram:

| Field | Budget | Constraint |
|-------|--------|------------|
| hookQuestion | 6-18 words | <80 chars, 3s display |
| overallSummary | 35-55 words | Hard 55w ceiling |
| takeaway | 8-25 words | Tight enough for mic drop |
| dailyLifeExample | 25-50 words | Specific scenario, not generic |
| applyToday | 8-14 words | Strong verb, doable in 60 seconds |

## Meaning Guardian (Expert Panel Review)

The expert panel review includes a Meaning Guardian (25% weight) with veto power:
- Checks every variant against the locked meaning
- meaning_adherence < 6/10 = automatic flag regardless of other scores
- Reviews: Does summary express the anchor? Does takeaway derive from the principle? Does the example illustrate the same teaching?

## What This Framework Prevents

- **Meaning drift**: Different angles teaching different things
- **Decorative spirituality**: Gita verse used as flavor text for generic self-help
- **Brevity at meaning's expense**: Compression that changes what the verse teaches
- **False teachings**: Simplifications that create inaccurate doctrinal claims
- **Disconnected reels**: Slides that don't flow as one coherent experience

## Pipeline Integration

```
Fetch verse (Stage 1)
    |
Lock meaning via 4-expert panel (Stage 1.5)  <-- NEW
    |
Strategy selection (Stage 2)
    |
Generate variants constrained to locked meaning (Stage 3)
    |
Expert panel review with Meaning Guardian veto (Stage 4)
    |
3-pass compression: Surgeon > Poet > Reader+Grounding (Stage 5)
    |
QA with 3 integrity checks (Stage 6)
    |
Image generation + render (Stage 7-8)
```
