# Daily Bhagavad Gita -- AI Reel Pipeline

Generates the **Daily reel** (English-first, data-driven slide flow), **story images**, **teaser stories**, **cover photos**, and **Instagram captions**. 6 content variants per verse. One verse. Daily.

## Quick Start — Automated Pipeline

The full pipeline runs as a single Claude Code skill or Python automation:

```
/daily-verse          # Full pipeline: fetch → content → QA → images → render → present
python3 scripts/daily_pipeline.py   # Automated Steps 1-2 and 4-7
```

**Primary composition:** `GitaVerseDaily` — data-driven reel, 15-35 seconds.
Flow is NOT hardcoded — it reads `props.reelFlow` to decide which slides to show, in what order.

**4 standard reel structures** (auto-classified per verse):
- **Punchy:** hook → english → applyToday (short, practical verses)
- **Problem Solver:** hook → english → [commentary] → applyToday (Karma Yoga, duty)
- **Revelation:** hook → english → commentary → applyToday (metaphysical, famous verses)
- **Story:** hook → english → applyToday (emotional, devotional)

Sanskrit is always shown **inline on the English slide** (title + Devanagari verse + yoga name + English translation). No standalone Sanskrit slide.

**3 short-form structures** (v6 variant, under 20s):
- **Short Mirror:** hook → punchline → verseStamp
- **Sanskrit Drop:** hook → punchline → verseStamp
- **Gut Punch:** setup → punchline → verseStamp

English + daily-life content = ~70% of screen time. Sanskrit inline on English slide for authenticity. No front-loaded branding.

**Hook system (two orthogonal axes):**

Hooks are controlled by two independent dimensions, both auto-selected per verse:

| Axis | What it controls | Options | Selected by |
|------|-----------------|---------|-------------|
| **Hook Type** (structure) | Mechanical format of the hook | 12 types: paradox, pattern_interrupt, confession, micro_scenario, open_question, direct_address, counterintuitive, cliffhanger, nobody_talks, statistical_anchor, emotional_timestamp, what_if_reframe | `classify_hook_type.py` (verse + angle) |
| **Hook Strategy** (tone) | Voice/framing of the hook | mirror, reversal, therapist | `select_daily_strategy.py` (rotation + performance bandit) |

A "paradox" hook can be written in mirror tone, reversal tone, or therapist tone. Both axes have explore/exploit bandits that promote top performers after 10+ samples.

---

## Reference: Verse Count by Chapter

| Ch | Name | Sanskrit | Yoga | Verses |
|----|------|----------|------|--------|
| 1 | अर्जुनविषादयोग | Arjuna Visada Yoga | Arjuna's Dilemma | 47 |
| 2 | सांख्ययोग | Sankhya Yoga | Transcendental Knowledge | 72 |
| 3 | कर्मयोग | Karma Yoga | Path of Selfless Action | 43 |
| 4 | ज्ञानकर्मसन्न्यासयोग | Jnana Karma Sannyasa Yoga | Path of Knowledge & Action | 42 |
| 5 | कर्मसन्न्यासयोग | Karma Sannyasa Yoga | Path of Renunciation | 29 |
| 6 | आत्मसंयमयोग | Atma Samyama Yoga | Path of Meditation | 47 |
| 7 | ज्ञानविज्ञानयोग | Jnana Vijnana Yoga | Knowledge & Wisdom | 30 |
| 8 | अक्षरब्रह्मयोग | Akshara Brahma Yoga | Path to the Supreme | 28 |
| 9 | राजविद्याराजगुह्ययोग | Raja Vidya Raja Guhya Yoga | Sovereign Knowledge | 34 |
| 10 | विभूतियोग | Vibhuti Yoga | Divine Glories | 42 |
| 11 | विश्वरूपदर्शनयोग | Vishwarupa Darshana Yoga | Cosmic Vision | 55 |
| 12 | भक्तियोग | Bhakti Yoga | Path of Devotion | 20 |
| 13 | क्षेत्रक्षेत्रज्ञविभागयोग | Kshetra Kshetrajna Vibhaga Yoga | Field & Knower | 35 |
| 14 | गुणत्रयविभागयोग | Gunatraya Vibhaga Yoga | Three Gunas | 27 |
| 15 | पुरुषोत्तमयोग | Purushottama Yoga | The Supreme Being | 20 |
| 16 | दैवासुरसम्पद्विभागयोग | Daivasura Sampad Vibhaga Yoga | Divine & Demonic | 24 |
| 17 | श्रद्धात्रयविभागयोग | Shraddhatraya Vibhaga Yoga | Three Faiths | 28 |
| 18 | मोक्षसन्न्यासयोग | Moksha Sannyasa Yoga | Liberation & Renunciation | 78 |
| **Total** | | | | **701** |

Sequential, 1 verse/day = ~1 year 11 months per cycle. After 18.78, loop back to 1.1.

---

## Step 0: Create Daily Output Folder

```
cd ~/IdeaProjects/gitaIRL
TODAY=$(date +%Y-%m-%d)
mkdir -p output/$TODAY
```

All output to `output/$TODAY/`. Keep `output/latest_gita_verse.json` updated for Remotion.

### Verse Tracker

Maintain `scripts/data/verse-tracker.json`:
```json
{
  "current_chapter": 2,
  "current_verse": 47,
  "cycle": 1,
  "last_run": "2026-04-10",
  "history": [
    { "date": "2026-04-09", "chapter": 2, "verse": 46 },
    { "date": "2026-04-10", "chapter": 2, "verse": 47 }
  ]
}
```

The fetch script reads this, increments, wraps at chapter end (verse > `verses_count` -> next chapter, verse 1), wraps at Gita end (chapter > 18 -> chapter 1, verse 1, cycle++).

---

## Step 1: Fetch Data

```
cd ~/IdeaProjects/gitaIRL && python scripts/fetch_gita_verse.py
```

### Primary source: vedicscriptures Bhagavad Gita API

**Endpoint:** `GET https://bhagavadgitaapi.in/slok/{ch}/{sl}`

Returns:
```json
{
  "_id": "BG2.47",
  "chapter": 2,
  "verse": 47,
  "speaker": "श्रीभगवान्",
  "slok": "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन...",
  "transliteration": "karmanye vadhikaraste...",
  "tej": { "author": "Swami Tejomayananda", "ht": "..." },
  "siva": { "author": "Swami Sivananda", "et": "...", "ec": "..." },
  "purohit": { "author": "Shri Purohit Swami", "et": "..." },
  "chinmay": { "author": "Swami Chinmayananda", "hc": "..." },
  "san": { "author": "Dr.S.Sankaranarayan", "et": "..." },
  "adi": { "author": "Swami Adidevananda", "et": "..." },
  "gambir": { "author": "Swami Gambirananda", "et": "..." },
  "madhav": { "author": "Sri Madhavacharya", "sc": "..." },
  "anand": { "author": "Sri Anandgiri", "sc": "..." },
  "rams": { "author": "Swami Ramsukhdas", "ht": "...", "hc": "..." },
  "raman": { "author": "Sri Ramanuja", "sc": "...", "et": "..." },
  "abhinav": { "author": "Sri Abhinav Gupta", "sc": "...", "et": "..." },
  "sankar": { "author": "Sri Shankaracharya", "ht": "...", "sc": "...", "et": "..." },
  "jaya": { "author": "Sri Jayatritha", "sc": "..." },
  "vallabh": { "author": "Sri Vallabhacharya", "sc": "..." },
  "ms": { "author": "Sri Madhusudan Saraswati", "sc": "..." },
  "srid": { "author": "Sri Sridhara Swami", "sc": "..." },
  "dhan": { "author": "Sri Dhanpati", "sc": "..." },
  "venkat": { "author": "Vedantadeshikacharya Venkatanatha", "sc": "..." },
  "puru": { "author": "Sri Purushottamji", "sc": "..." },
  "neel": { "author": "Sri Neelkanth", "sc": "..." },
  "prabhu": { "author": "A.C. Bhaktivedanta Swami Prabhupada", "et": "...", "ec": "..." }
}
```

Field abbreviations: `et` = English translation, `ec` = English commentary, `ht` = Hindi translation, `hc` = Hindi commentary, `sc` = Sanskrit commentary.

**Also fetch chapter context:** `GET https://bhagavadgitaapi.in/chapter/{ch}`

Returns: `chapter_number`, `verses_count`, `name` (Sanskrit), `translation`, `transliteration`, `meaning.en`, `meaning.hi`, `summary.en`, `summary.hi`.

### Fallback source: GitHub raw dataset

If the API is down, fetch directly from:
`https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/slok/bhagavadgita_chapter_{ch}_slok_{sl}.json`

Note: the GitHub dataset only has chapters 10-11 in the `slok/` directory at present. For other chapters, use the chapter-level file at:
`https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/chapter/bhagavadgita_chapter_{ch}.json`
and extract the verse from the array.

### Output

Saves to `output/latest_gita_verse.json` with enriched structure (raw API data + chapter metadata + computed fields).

Copy to date folder: `cp output/latest_gita_verse.json output/$TODAY/gita_verse.json`

> **If `speaker` is blank or unexpected:** Cross-reference with the Mahabharata text. Most verses are spoken by Krishna (`श्रीभगवान्`), but Arjuna (`अर्जुन`), Sanjaya (`सञ्जय`), and Dhritarashtra (`धृतराष्ट्र`) also speak. The speaker determines intro image selection and framing.

---

## Step 2: Deep Research

Fetch meanings from multiple sources. Save as `output/$TODAY/research.md`.

### Known sources (always fetch):

1. **Swami Sivananda commentary** (primary English): from API field `siva.et` + `siva.ec`
2. **Prabhupada (ISKCON)**: from API field `prabhu.et` + `prabhu.ec` -- also cross-reference with `https://vedabase.io/en/library/bg/{ch}/{sl}/`
3. **Shankaracharya**: from API field `sankar.et` -- Advaita perspective
4. **Ramanuja**: from API field `raman.et` -- Vishishtadvaita perspective
5. **Swami Chinmayananda**: from API field `chinmay.hc` -- modern practical interpretation
6. **Swami Gambirananda**: from API field `gambir.et` -- Gita Press tradition
7. **Holy-Bhagavad-Gita.org**: `https://www.holy-bhagavad-gita.org/chapter/{ch}/verse/{sl}`
8. **GitaSuperSite (IIT Kanpur)**: `https://www.gitasupersite.iitk.ac.in/srimad?ch={ch}&set=1&session=1&sl={sl}`

### Web search (MANDATORY -- at least 7 searches):

1. `"bhagavad gita" "{ch}.{sl}" meaning explanation commentary`
2. `"{transliterated first words}" bhagavad gita meaning`
3. `bhagavad gita chapter {ch} "{yoga_name}" verse {sl} explanation`
4. `"bhagavad gita" {ch}.{sl} word by word meaning padaarth`
5. `"{key_concept}" krishna arjuna mahabharata story`
6. `"{key_concept}" bhagavad gita practical application daily life`
7. `bhagavad gita {ch}.{sl} "{philosophical_school}" interpretation` (rotate between Advaita, Vishishtadvaita, Dvaita, ISKCON)

Follow the trail 2-3 levels deep. Find 5-10 sources with real insights.

### Research format (`output/$TODAY/research.md`):

```markdown
# Om -- Bhagavad Gita Research -- [Date]
**Chapter [number]: [Sanskrit Name] ([English Name]) -- Verse [number]**
**Speaker: [name]**

## Full Sanskrit Text (Devanagari)
[slok field, preserving line breaks and danda markers]

## Transliteration
[transliteration field]

## Word-by-Word Meanings (Padaarth)
[Break each Sanskrit compound word into components with meaning.
Use the Shankaracharya/Gambirananda commentaries as primary source.
Format: **word** (transliteration) -- meaning]

## Line-by-Line Meaning
### Line 1: [Sanskrit line]
[Translation + "The deeper meaning:" explanation]
### Line 2: [Sanskrit line]
[Translation + "The deeper meaning:" explanation]

## Philosophical Perspectives (minimum 3)
### Advaita (Shankaracharya): [1-2 sentence core interpretation]
### Vishishtadvaita (Ramanuja): [1-2 sentence core interpretation]
### Dvaita/Bhakti (Prabhupada/Madhva): [1-2 sentence core interpretation]
### Practical (Chinmayananda/Sivananda): [1-2 sentence core interpretation]

## Chapter Context
[Where does this verse sit in the Krishna-Arjuna dialogue? What was the question? What comes before and after?]

## Yoga Path Classification
[Which path does this verse primarily address?]
- Karma Yoga (selfless action)
- Bhakti Yoga (devotion)
- Jnana Yoga (knowledge/wisdom)
- Dhyana Yoga (meditation)
- Raja Yoga (discipline/renunciation)

## Related Mahabharata Story
[Search for a story from the Mahabharata or Puranas connected to this verse's theme.
Focus on: Arjuna's battlefield moments, Krishna's leelas, Pandava experiences, Bhishma/Drona stories.
If none fits naturally: "No directly related story identified." -- do NOT force it.]

## Modern Application
[How does this verse apply to everyday life? What practical wisdom does it offer?]

## One-Line Takeaway

## Sources
```

---

## Step 3: Write Props -- Stanzas, Arc, Images

Read `output/latest_gita_verse.json` AND `output/$TODAY/research.md`. Update `output/latest_gita_verse.json` with all fields below.

### Complete Props JSON Schema

```json
{
  "_id": "BG2.47",
  "chapter": 2,
  "verse": 47,
  "chapterName": "सांख्ययोग",
  "chapterNameEnglish": "Sankhya Yoga",
  "chapterMeaning": "Transcendental Knowledge",
  "yogaPath": "Karma Yoga",
  "speaker": "Sri Krishna",
  "speakerSanskrit": "श्रीभगवान्",
  "date": "2026-04-10",

  "sanskritLines": [
    "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन ।",
    "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ॥"
  ],
  "transliteration": "karmanye vadhikaraste ma phaleshu kadachana | ma karmaphalaheturbhurma te sangostvakarmani ||",
  "hindiMeaning": "",

  "hookQuestion": "Ever noticed the anxiety is always about the result, never the work itself?",
  "hookType": "micro_scenario",
  "hookTypeLabel": "Micro-Scenario (Mirror)",
  "hookStrategy": "mirror",
  "hookShort": "The anxiety was never about the work.",
  "punchline": "You obsess over outcomes. Krishna says: do the work, drop the result.",
  "setup": "You refreshed your inbox 47 times waiting for praise on a project you already finished.",
  "overallSummary": "You obsess over outcomes you can't control and ignore the one thing you can: how you show up.",
  "takeaway": "Today, do the work because it matters, not because of what you'll get.",
  "dailyLifeExample": "You spent weeks on that presentation. Now you're refreshing your inbox every 5 minutes waiting for praise. Krishna says: that's the trap.",
  "applyToday": "Do one thing today purely for its own sake.",
  "applyTodayContext": "The outcome is not yours to control.",
  "applyTodayEmphasis": "Do one thing today purely for its own sake.",

  "stanzas": [
    {
      "id": "s1",
      "label": "The Teaching",
      "sanskritLines": [
        "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन ।",
        "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ॥"
      ],
      "simplifiedEnglish": "You have the right to work, but never to the fruit of work. Don't let the desire for results be your motivation. And don't let this become an excuse to do nothing."
    }
  ],

  "structuralArc": null,

  "imageSet": [
    "library/krishna/charioteer-1.png",
    "library/krishna/flute-sunset.png",
    "library/scenes/golden-chariot-battlefield.png"
  ],

  "theme": "saffron",

  "translations": {
    "sivananda": "Your right is to work only, but never to its fruits...",
    "prabhupada": "You have a right to perform your prescribed duty...",
    "purohit": "Thy concern is with the action alone..."
  },

  "reelFlow": [
    {"type": "hook", "durationSeconds": 3},
    {"type": "english"},
    {"type": "applyToday", "durationSeconds": 4}
  ],

  "commentaryHighlight": {
    "author": "Swami Chinmayananda",
    "text": "The verse is not asking you to be indifferent to results -- it is asking you to not be enslaved by them."
  }
}
```

---

### Rule 1: Stanza Construction for a Single Shloka

Each Gita verse (shloka) is typically a 2-line Sanskrit couplet (two padas). Unlike Hukamnama which varies from 4-10+ lines, Gita shlokas are compact and uniform.

**Standard shloka (2 lines):** Keep as a single stanza. One image, one `simplifiedEnglish` block (2-3 sentences).

**Long verse or anushtubh with 4 padas:** If the verse has 4 distinct lines (some do), split into 2 stanzas of 2 lines each, only if the meaning naturally divides.

**Rule of thumb:** One shloka = one stanza. Do NOT split a 2-line shloka into two stanzas -- there is not enough content. The single-stanza format means a shorter reel (~30-35 seconds) which is ideal for Instagram Reels engagement.

---

### Rule 2: Multi-Verse Grouping (Special Episodes)

For shlokas that are part of a famous sequence (e.g., 2.13-2.25 on the soul, 12.13-12.20 on the ideal devotee), optionally group 2-3 consecutive verses into one reel as a "special episode":

1. **Group only if:** Consecutive verses form one continuous thought AND the combined content does not exceed 6 Sanskrit lines.
2. **When grouping:** Each verse becomes its own stanza. This enables the `structuralArc` feature.
3. **Frequency:** At most once per chapter. Daily default is single-verse.
4. **Mark in tracker:** `"grouped": true, "verses": [13, 14, 15]`

---

### Rule 3: Per-Stanza Image Selection

Build the `imageSet` array. Format: `[intro-1, intro-2, stanza-1, ..., arc-image(if applicable)]`.

**Part A -- Intro images (first 2):** Based on the verse's speaker.

| Speaker | Intro-1 | Intro-2 |
|---------|---------|---------|
| Sri Krishna (श्रीभगवान्) | `library/krishna/` (pick 2 -- rotate across days) | -- |
| Arjuna (अर्जुन) | `library/arjuna/` (pick 2) | -- |
| Sanjaya (सञ्जय) | `library/sanjaya/sanjaya-narrating-1.png` | `library/sanjaya/sanjaya-narrating-2.png` |
| Dhritarashtra (धृतराष्ट्र) | `library/dhritarashtra/blind-king-1.png` | `library/dhritarashtra/blind-king-2.png` |

**Part B -- Stanza images:** One image per stanza, mood-matched from the deeper meaning in research.

| Verse mood / theme | Image description | File |
|---------------------|-------------------|------|
| War / duty / action / resolve | Chariot on battlefield, warriors | `library/scenes/kurukshetra-battlefield.png` |
| Death / impermanence / soul | Sunset over field, fading light | `library/scenes/sunset-battlefield.png` |
| Surrender / devotion / love | Krishna with devotees, warm glow | `library/krishna/krishna-devotees-warm.png` |
| Knowledge / wisdom / teaching | Krishna speaking, golden light | `library/krishna/charioteer-teaching.png` |
| Cosmic / infinite / divine form | Vishwarupa / cosmic starfield | `library/scenes/vishwarupa-cosmic.png` |
| Inner peace / meditation / stillness | Lotus on still water, dawn | `library/scenes/lotus-still-water.png` |
| Detachment / renunciation | Mountain hermitage, mist | `library/scenes/mountain-hermitage-mist.png` |
| Nature / creation / divine play | Peacock feather, forest, river | `library/scenes/peacock-forest-river.png` |
| Moral conflict / confusion | Dark clouds over battlefield | `library/scenes/dark-clouds-battlefield.png` |
| Joy / liberation / transcendence | Golden sunrise, birds in flight | `library/scenes/golden-sunrise-birds.png` |
| Discipline / austerity / tapas | Fire/flame, focused warrior | `library/scenes/sacred-fire-focus.png` |
| Grace / divine protection | Krishna's hand raised, blessing | `library/krishna/blessing-hand.png` |

**Part C -- Arc image (last 1):** Only if `structuralArc` is present (multi-verse specials). Use `library/scenes/golden-sunrise-birds.png` (liberation) or `library/scenes/kurukshetra-aerial.png` (big picture).

**Example imageSet for standard single-verse reel (1 stanza, no arc):**
```json
"imageSet": [
  "library/krishna/charioteer-1.png",
  "library/krishna/flute-sunset.png",
  "library/scenes/kurukshetra-battlefield.png"
]
```

### Image Library Structure

```
library/
  krishna/
    charioteer-1.png         # Krishna as charioteer, profile
    charioteer-2.png         # Krishna as charioteer, wide
    charioteer-teaching.png  # Speaking to Arjuna, golden light
    flute-sunset.png         # Playing flute, pastoral
    flute-moonlight.png      # Playing flute, night
    blessing-hand.png        # Hand raised in blessing
    cosmic-form-1.png        # Vishwarupa partial
    cosmic-form-2.png        # Vishwarupa full
    krishna-devotees-warm.png # With devotees, warm tones
    krishna-arjuna-close.png  # Intimate conversation
    krishna-smile.png         # Gentle smile, close-up
    butter-child.png          # Bal Krishna (for lighter verses)
  arjuna/
    warrior-bow-1.png        # With Gandiva, heroic
    warrior-bow-2.png        # Drawing bow, battlefield
    kneeling-surrender.png   # Surrendering to Krishna
    conflicted-despair.png   # Head in hands, chariot
    meditating.png           # In meditation pose
  sanjaya/
    sanjaya-narrating-1.png  # Sanjaya speaking to Dhritarashtra
    sanjaya-narrating-2.png  # Alternative angle
  dhritarashtra/
    blind-king-1.png         # On throne, concerned
    blind-king-2.png         # Listening to Sanjaya
  scenes/
    kurukshetra-battlefield.png     # Wide battlefield view
    kurukshetra-aerial.png          # Aerial / drone-style
    sunset-battlefield.png          # Golden hour over Kurukshetra
    dark-clouds-battlefield.png     # Storm clouds, tension
    golden-chariot-battlefield.png  # Krishna-Arjuna chariot, golden
    vishwarupa-cosmic.png           # Cosmic form / starfield
    lotus-still-water.png           # Lotus on calm lake, dawn
    mountain-hermitage-mist.png     # Mountain retreat, misty
    peacock-forest-river.png        # Nature, peacock feather motif
    golden-sunrise-birds.png        # Sunrise with flying birds
    sacred-fire-focus.png           # Yajna fire / focused light
    conch-shell-glow.png            # Panchajanya conch, dramatic
    chakra-sudarshana.png           # Sudarshana chakra, spinning light
    banyan-tree.png                 # Ancient banyan (Ch 15 metaphor)
    ocean-waves.png                 # Ocean (Gita ocean metaphors)
```

Minimum 35-40 images. Generate with AI image tools (Midjourney/DALL-E) in consistent painterly/cinematic style. All 1080x1920 (9:16 portrait) for Reels.

---

### Rule 4: structuralArc (multi-verse specials only)

Only for grouped multi-verse reels (Rule 2) where 2-3 consecutive shlokas form a clear argumentative structure. Omit for standard single-verse reels (the vast majority).

```json
"structuralArc": {
  "movements": [
    {
      "label": "The Problem",
      "lines": "Verse 2.62",
      "text": "Attachment to sense objects breeds desire. Desire breeds anger."
    },
    {
      "label": "The Chain",
      "lines": "Verse 2.63",
      "text": "Anger clouds judgment. Clouded judgment destroys memory. Lost memory destroys wisdom."
    },
    {
      "label": "The Fall",
      "lines": "Verse 2.63b",
      "text": "And when wisdom is destroyed — you are finished."
    }
  ]
}
```

Arc labels for Gita context: `The Problem` / `The Teaching` / `The Path` / `The Warning` / `The Promise` / `The Question` / `The Answer` / `The Practice` / `The Result` / `The Essence`.

---

### Rule 5: Write Simplified English (per stanza)

Write `overallSummary` as a **hook-style insight** -- shown on the English slide after the hook. Drop the viewer into the teaching immediately:

- Start with a contradiction: "We chase happiness in results -- Krishna says happiness was in the doing all along."
- Start with a relatable situation: "Every time you've frozen before a hard decision -- that was Arjuna's moment."
- Start with a surprising claim: "Krishna doesn't tell Arjuna to be peaceful. He tells him to fight."
- **NOT:** "This verse teaches us..." or "In the Bhagavad Gita, Krishna says..."
- Max 2 sentences. End with something that makes them lean in.

Write `takeaway` as **one bold sentence** -- shown in the Explained reel before stanzas. Actionable or reflective:
- "Next time you're paralyzed by 'what if it fails' -- do it anyway, and let go of the outcome."
- "Sit with this: you are not your thoughts, not your body, not your success or failure."
- For metaphysical verses: "Everything you see is a wave. Krishna says: I am the ocean."

For each stanza, write `simplifiedEnglish` as **2-3 sentences**. Used in both the AI reel (karaoke-style) and the Explained reel (staggered reveal). Each sentence as a **standalone punchy line**, not a connected paragraph.

**Two modes -- decide per stanza:**

**Mode A (Practical):** When the verse has a clear life application (Karma Yoga, ethics, action).
- Use real-life examples: "Think about the last time you did something just to get credit. How did it feel when you didn't? Krishna says: that's the trap."
- Connect to modern experience: "It's like working on a project but refreshing your inbox every five minutes for praise."
- Ground it in the Sanskrit: "The word here is 'nishkama' -- action without craving. Not indifference. Full effort, zero attachment."

**Mode B (Pure Explanation):** When the verse is metaphysical, cosmological, or about the nature of the soul/Brahman.
- Explain clearly: "Krishna is saying the soul cannot be cut, burned, wetted, or dried. It exists beyond the physical."
- Do NOT force relatability. "Like when your phone dies" does NOT work for verses about the eternal soul.

**Do NOT add "For your day:" in the video text** -- save application lines for the caption file only.

---

### Rule 6: Theme Color Selection

Pick based on verse mood / yoga path:

| Theme | Color Palette | When to use |
|-------|---------------|-------------|
| **saffron** | Deep orange, warm gold, amber | Karma Yoga, duty, action, courage, battlefield verses |
| **gold** | Rich gold, divine yellow, cream | Divine love, grace, Krishna's glory, blessings, Vibhuti |
| **blue** | Deep blue, sapphire, Krishna blue | Devotion (Bhakti), surrender, longing, Krishna-centric verses |
| **teal** | Teal, sage green, aqua | Peace, meditation (Dhyana), inner calm, equanimity |
| **purple** | Deep violet, indigo, twilight | Metaphysical, soul/Brahman, impermanence, Jnana Yoga |
| **crimson** | Deep red, maroon, burgundy | War, conflict, moral crisis, Arjuna's despair (Ch 1-2 early) |

Default to **saffron** if ambiguous. Use **blue** for any verse where Krishna speaks about himself directly.

---

## Step 3b: Generate Image Prompts

After writing props, generate verse-specific image prompts for Gemini:

```
cd ~/IdeaProjects/gitaIRL
python scripts/generate_image_prompts.py
```

Outputs `output/$TODAY/image-prompts.md` with one prompt per slide:
- **Intro 1 (ESTABLISHING SHOT):** Speaker close-up with weight and gravitas
- **Intro 2 (CONTEXT SHOT):** Wide battlefield/setting that grounds the viewer
- **Hook (EMOTIONAL ANCHOR):** Moody atmospheric image behind the summary text — dark, cinematic, with center space for text overlay
- **Stanza (THE TEACHING VISUALIZED):** The KEY image — visually represents what the verse actually says, not generic spirituality. Literal first, then poetic.
- **Arc (RESOLUTION):** Only for multi-verse specials. Wide/aerial shot of completion.

The prompts are tuned for:
- Consistent style: Indian classical art × cinematic concept art (Pahari miniature palette)
- Verse-connected: imagery drawn from the actual Sanskrit meaning, not stock spiritual scenes
- Story arc: each slide builds on the last (speaker → world → emotion → teaching)
- Overlay-ready: hook and stanza images leave dark space for text overlays

**Workflow:** Open `image-prompts.md`, copy each prompt into Gemini Imagen, generate at 1080×1920 portrait, save to `output/$TODAY/images/`.

### Dynamic Image Prompts (default)

By default, `generate_image_prompts.py` launches a Gemini web chat session (via Playwright browser automation) with the actual verse content (hook, summary, stanzas, daily life example, takeaway) and asks it to generate verse-specific visual concepts. This replaces the old hardcoded keyword matching and produces images that feel relatable to the specific text on screen.

Each image prompt now includes the actual on-screen text (`THE TEXT ON THIS SLIDE: "..."`) so Gemini Imagen generates images that visually match the words the viewer reads.

The dynamic mode falls back gracefully to static keyword matching if Playwright is not installed or the browser session fails. Use `--static` to force the old behavior. Requires a logged-in Google session in the Chrome automation profile.

```bash
python scripts/generate_image_prompts.py                # dynamic (Gemini web chat → visuals)
python scripts/generate_image_prompts.py --static       # static (hardcoded keyword matching)
```

### Diagnostic Logging (Gemini API)

Both `generate_daily_images.py` and `generate_images_batch.py` emit `[LOG]` lines during image generation for debugging failures:

```
[LOG] Model: imagen-4.0-generate-001 | Aspect: 9:16 | Prompt length: 342 chars
[LOG] Prompt preview: Generate a high-resolution portrait...
[LOG] API attempt 1/3...
[LOG] Response received: 1 image(s) returned
[LOG] Saved to hook-2-11.png (1,234,567 bytes)
```

On failure, logs include: exception type, exception detail, HTTP status code, and response body (first 500 chars). On safety filter blocks, logs all available response attributes for debugging.

### Image-Prompt Match QA (standalone pipeline step)

After all images are generated, `qa_image_match.py` checks each image against its prompt using Gemini web chat via Playwright browser automation. It uploads each image to a fresh Gemini chat, sends the evaluation prompt, and parses the scored response. The check scores 5 dimensions (1-5 each):

| Dimension | Weight | What it checks |
|---|---|---|
| subject_match | 30% | Correct main subject (person, object, scene) |
| mood_match | 25% | Correct emotional tone |
| scene_match | 20% | Correct setting/environment |
| composition_match | 15% | Correct framing/angle |
| style_match | 10% | Correct visual style |

Pass thresholds are slide-type aware: hook/daily_life need 3.2+, speaker 3.0+, stanza/context 2.8+, arc 2.5+.

Runs as a standalone step in pipeline Step 6 (non-blocking, warnings only). Each image check takes ~30-60s via browser automation. Results are cached per date (`.match-qa-cache.json`) so re-runs skip already-checked images.

```bash
python scripts/qa_image_match.py                              # check today's images
python scripts/qa_image_match.py --image path.png --prompt "..." # single image
python scripts/qa_image_match.py --skip-cache                 # re-check all images
```

Requires Playwright and a logged-in Google session in the Chrome automation profile.

### Watermark Removal (automatic in pipeline)

Gemini-generated images have a visible 4-pointed sparkle watermark. The pipeline automatically removes it using reverse alpha blending before rendering.

```bash
# Runs automatically during image generation, or manually:
cd ~/IdeaProjects/gitaIRL
.venv/bin/python3 scripts/remove_gemini_watermark.py --file output/$TODAY/images/hook-2-11.png --no-backup
```

Uses the `remove-ai-watermarks` library (NCC template matching + reverse alpha blending). Near-zero quality loss for full-res Gemini PNGs. Images where detection fails are flagged for manual removal at https://pilio.ai/gemini-watermark-remover.

---

## Step 4: Content QA Gate

```bash
python3 scripts/qa_content.py --strict --side-by-side
```

Checks all 6 versions for:
- Hyphens/dashes (hard fail -- never use in generated text)
- Word count limits per field
- Vague language and scholarly framing ("This verse teaches us...")
- Cross-version uniqueness (hooks, takeaways, examples must be different)
- Within-version repetition (hook vs summary vs takeaway overlap)
- Reel flow coherence (slides match available content)
- Passive voice, filler words ("just", "things", "something")

**Must pass before proceeding to image generation.**

### QA after rendering

```bash
python3 scripts/qa_render.py --fix --thumbnails
```

Checks 30+ assets: all renders exist, valid file sizes, duration sanity (v6 under 22s), resolution 1080x1920, no unexpected audio, cross-version visual diversity. `--fix` auto-rerenders broken assets. `--thumbnails` extracts frame 0 at Instagram grid size (161x286).

### Font size reference -- Daily Reel (from `config.ts`):

| Element | Size |
|---------|------|
| Hook text | 52-76px (dynamic by char count: `FONT_SIZES.hook`) |
| English slide title ("BHAGAVAD GITA") | 62px (`ENGLISH_SLIDE.brandFontSize`), 0.118em spacing |
| English slide chapter/verse ref | 39px (`ENGLISH_SLIDE.refFontSize`), 0.12em spacing |
| English slide inline Sanskrit | 58px (`ENGLISH_SLIDE.sanskritFontSize`), 1.29 line-height |
| English slide yoga name | 32px (`ENGLISH_SLIDE.attributionFontSize`) |
| English slide hero (karaoke) | 45px (`ENGLISH_SLIDE.captionFontSize`), weight 400, white |
| KaraokeCaption (english/punchline) | 60px (`FONT_SIZES.english`) |
| Setup slide text | 64px (`FONT_SIZES.setup`) |
| Labels | 42px (`FONT_SIZES.label`) |

### Fonts

- **Primary Sanskrit:** Noto Serif Devanagari -- serif, legible at all sizes
- **English headings:** Cormorant Garamond -- elegant serif, matches spiritual tone
- **English body/captions:** Inter -- clean sans-serif for readability

---

## Step 5: Render All Versions (6 reels + 6 stories + 6 teasers + 6 covers)

```bash
cd ~/IdeaProjects/gitaIRL
bash scripts/render_all_versions.sh
```

This renders **30 assets** in parallel: 6 reels (v1-v6) + 6 Instagram stories + 6 teaser stories + 6 cover photos.

### GitaVerseDaily — Data-driven reel composition

The slide sequence is **NOT hardcoded**. It reads `props.reelFlow` (an array of `SlideConfig` objects) to decide which slides to show, in what order, with what durations.

**Available slide types and their components:**

| Slide Type | Duration | Content | Component |
|------------|----------|---------|-----------|
| **hook** | 3s | `hookQuestion` — structurally shaped by `hookType` (12 formats: paradox, micro_scenario, etc.) and tonally filtered by `hookStrategy` (mirror/reversal/therapist). Large text, no branding. Frame 0 = the hook. | `HookSlide` |
| ~~**sanskrit**~~ | ~~2-5s~~ | ~~Standalone Sanskrit slide~~ — **REMOVED.** Sanskrit is now shown inline on the English slide. | `SanskritText` (unused as standalone) |
| **english** | auto | `overallSummary` karaoke at 3.5 words/sec. **HERO content.** Shows large "BHAGAVAD GITA" title (62px gold), chapter/verse ref (39px), gold separator line (650px), inline Sanskrit verse in Devanagari (58px amber), yoga name (32px), then white English karaoke (45px, weight 400, no pill) below. Sacred golden header, white body on cinematic background. | `EnglishSlide` (title + Sanskrit + yoga name + `KaraokeCaption`) |
| **dailyLife** | 5s | `dailyLifeExample` — modern scenario, "IN YOUR DAILY LIFE" label. | `DailyLifeSlide` |
| **applyToday** | 4s | Two-section layout: `applyTodayContext` (muted italic lead-in) + separator + `applyTodayEmphasis` (bold key phrase). "TRY THIS TODAY" label. Ends the reel (not outro). Falls back to single `applyToday` block for old data. | `ApplyTodaySlide` |
| **commentary** | 5s | `commentaryHighlight` — scholar's key insight. For metaphysical verses only. | `CommentarySlide` |
| **outro** | 3s | Verse ref (BG X.Y) + Om + follow CTA. **Legacy, not used in standard structures.** All structures end with `applyToday`. | `OutroSlide` |
| **punchline** | auto | `punchline` — karaoke at 3.5 words/sec. Used in short-form v6 reels. | `KaraokeCaption` |
| **setup** | 5s | `setup` — static text micro-scenario. Used in Gut Punch short-form. | `SetupSlide` |
| **verseStamp** | 3s | Chapter/verse reference + `applyToday`. Closing slide for short-form. | `VerseStampSlide` |

### Reel structures (auto-classified by `classify_reel_structure.py`)

| Structure | Flow | When used |
|-----------|------|-----------|
| **Punchy** | hook → english → applyToday | Short practical verses, default for most |
| **Problem Solver** | hook → english → [commentary] → applyToday | Karma Yoga, duty, ethics |
| **Revelation** | hook → sanskrit → english → commentary → applyToday | Metaphysical, famous verses |
| **Story** | hook → sanskrit → english → applyToday | Emotional, devotional verses |
| **Short Mirror** | hook → punchline → verseStamp | v6 short-form (<20s) |
| **Sanskrit Drop** | hook → sanskrit(1.5s) → punchline → verseStamp | v6 short-form, famous verses |
| **Gut Punch** | setup → punchline → verseStamp | v6 short-form, practical verses |

### EnglishSlide layout (title + Sanskrit + yoga name + English hero)

The English slide shows the verse's original Sanskrit form inline, with a large sacred title. Sacred golden text hierarchy on cinematic background. Gold separator line below chapter/verse ref. No glassmorphism pill on English text.

```
    [BHAGAVAD GITA]                          ← 62px, gold #D4AF37, serif, 0.118em spacing
    [CHAPTER 2 · VERSE 12]                   ← 39px, gold at 80%, 0.12em spacing, 5px below title
    [────── gold line ──────]                ← 650px wide, 1px, 20px below ref
    [Sanskrit verse in Devanagari]           ← 58px, amber #E5C07B at 85%, 1.29 line-height, 35px below line
    [Jnana Yoga]                             ← 32px, gold italic at 70%, 10px below verse

    [English karaoke — HERO]                 ← 45px, weight 400, white, no pill, word-by-word at 3.5 wps
```

Config in `VIDEO_CONFIG.ENGLISH_SLIDE`: brandTop=130, brandFontSize=62, refFontSize=39, dividerWidth=650, sanskritFontSize=58, sanskritLineHeight=1.29, attributionFontSize=32, captionBottom=520, captionFontSize=45, captionFontWeight=400. No pill (showPill=false). English text is white (#FFFFFF), not gold. Right margin 154px clears IG buttons.

### Cinematic overlays (applied to all slides)

- **Film grain:** 7% opacity, animated per-frame. Unifies AI-generated images under one aesthetic.
- **Vignette:** 10% intensity, 0.7 radius. Draws eye to center.
- **Per-slide gradient overlay:** 5-stop linear gradient from dark at top (text zone) → lighter center (image breathes) → dark at bottom (caption zone). Opacity varies per slide type with WCAG AA minimum (0.45) enforced on center band.
- **White flash:** 2-frame flash between hook and next slide (simulates camera flash, creates urgency).
- **Ken Burns:** Content-aware motion per slide type (zoom-in for hook, zoom-out for sanskrit, pan for dailyLife, etc.).
- **Cross-dissolve:** Variable per transition. Hard cut (3 frames) out of hook for energy; slow dissolve (10 frames) for reflective transitions. Scaled down 60% for short reels.

### Version system (6 variants per verse)

| Version | Angle | Structure |
|---------|-------|-----------|
| v1-v3 | Different content angles (workplace, psychology, self-awareness) | Primary structure (rank-1 candidate) |
| v4 | Deep psychological insight | Alternate structure (rank-2 candidate) |
| v5 | Relationship/personal | Alternate structure (rank-3 candidate) |
| v6 | Short-form (<20s), single most shareable insight | Short Mirror / Sanskrit Drop / Gut Punch |

### Step 5b: Render AI Reel (Legacy, optional)

```bash
npx remotion render src/index.ts GitaVerseAI "../output/$TODAY/gita-english-ai.mp4" --props="../output/latest_gita_verse.json" --codec=h264
```

Legacy composition. Uses intro slides + stanza-based structure. Not part of the daily pipeline.

### Step 5c: Render Explained Reel (Legacy, optional)

```bash
npx remotion render src/index.ts GitaVerseExplained "../output/$TODAY/gita-explained.mp4" --props="../output/latest_gita_verse.json" --codec=h264
```

Legacy composition. Uses Hook -> Context -> Essence -> Stanzas -> Commentary -> Full Sanskrit -> Outro. Not part of the daily pipeline.

---

## Step 6: Attach Gita Chanting Audio (for YouTube)

```
cd ~/IdeaProjects/gitaIRL
python scripts/attach_gita_audio.py
```

### Audio source strategy:

Maintain `scripts/data/gita-audio-library.json`:

```json
{
  "channels": [
    {
      "name": "Geeta Press Gorakhpur",
      "youtube_channel": "@GeetaPressGorakhpur",
      "type": "traditional_chanting",
      "priority": 1
    },
    {
      "name": "Sanskrit Channel",
      "youtube_channel": "@TheSanskritChannel",
      "type": "shloka_recitation",
      "priority": 2
    },
    {
      "name": "Isha Foundation",
      "youtube_channel": "@IshaFoundation",
      "type": "meditative_chanting",
      "priority": 3
    }
  ],
  "chapter_playlists": {
    "2": { "youtube_id": "PLAYLIST_ID", "title": "Chapter 2 Chanting" }
  },
  "verse_overrides": {
    "2.47": { "youtube_id": "VIDEO_ID", "title": "Karmanye Vadhikaraste", "start_sec": 0 }
  }
}
```

**Matching logic:**
1. Check `verse_overrides` for exact verse match first.
2. Check `chapter_playlists` for chapter-level chanting.
3. Fall back to generic Gita shloka chanting / flute meditation music.

Downloads audio via `yt-dlp`, trims to reel length, merges at 30% volume with 3s fade in/out.

Output: `output/$TODAY/gita-english-ai-with-audio.mp4`
Metadata: `output/$TODAY/gita-audio-meta.json`

To use a specific track: `python scripts/attach_gita_audio.py --youtube-id <ID>`

---

## Step 7: Render Cover Photos + Stories

Cover photos and story images are rendered automatically by `render_all_versions.sh` (Step 5). 6 covers + 6 stories + 6 teasers.

Cover photo layout (1080x1080 square for Instagram grid):
- Background: stanza mood image with dark overlay
- Top: "BHAGAVAD GITA" in gold/saffron
- Center: First line of Sanskrit shloka (large, Devanagari)
- Below: Chapter number + verse number badge
- Bottom: Date + channel handle

---

## Step 8: Generate Instagram Captions

```bash
python3 scripts/generate_instagram_caption.py --json
```

Generates `output/$TODAY/instagram-captions.md` with captions for all 6 versions. Each caption includes:
- Hook line (from version's `hookQuestion`)
- Verse reference + chapter/speaker context
- Full Sanskrit shloka in Devanagari
- Transliteration
- The Essence (takeaway)
- Simplified English explanation
- Commentary highlight (if present)
- CTA + pinned comment text
- Hashtags (auto-generated from verse metadata)

No hyphens or dashes in any generated text. Uses "Om" separators instead.

---

## Step 9: Generate YouTube Shorts Caption

Write `output/$TODAY/caption-youtube.txt`:

```
TITLE:
[Hook, under 80 chars, include "Gita Explained" + verse reference]
e.g. "Stop Chasing Results | Bhagavad Gita 2.47 Explained"
e.g. "You Are Not Your Body | Gita 2.20 Explained"
e.g. "Krishna's Warning About Anger | BG 2.63 Explained"

---

DESCRIPTION:
Bhagavad Gita Chapter [number], Verse [number] -- [Chapter Name English] ([Yoga Path]).
Speaker: [Speaker name].

[overallSummary in plain English -- 2-3 sentences]

[Full Sanskrit shloka in Devanagari]

[Transliteration]

Chapter [number]: [Sanskrit Name] ([English meaning])
Verse [number] of [total verses in chapter]

-- Save this for your morning reflection
-- Subscribe for daily Bhagavad Gita with meaning

Om Shanti Shanti Shanti

---

PLAYLIST:
Bhagavad Gita Explained

---

TAGS:
bhagavad gita, gita explained, bhagavad gita [ch].[sl], chapter [ch] verse [sl], [chapter name english], [yoga path], krishna, arjuna, mahabharata, gita meaning, sanskrit, hinduism, vedanta, gita shorts, spiritual shorts, daily gita, bhagavad gita with meaning, [key concept from verse], karma yoga, bhakti yoga, gita wisdom, dharma, krishna arjuna dialogue

---

CHAPTERS:
0:00 Today's Gita Verse -- Chapter [ch], Verse [sl]
0:04 The Insight
0:09 Full Sanskrit -- BG [ch].[sl]
0:15 [Stanza 1 label]
0:25 [Stanza 2 label, if multi-verse]
```

---

## Step 10: Upload to YouTube Shorts

```
cd ~/IdeaProjects/gitaIRL
python scripts/upload_youtube_short.py
```

Uploads `gita-english-ai-with-audio.mp4` to YouTube Shorts, scheduled to publish at **6:00 AM IST** (targeting morning spiritual seekers -- earlier than Hukamnama at 7:30 AM to avoid overlap if running both channels). Parses title, description, tags from `caption-youtube.txt`. Adds to **"Bhagavad Gita Explained"** playlist automatically.

Options:
- `--now` -- publish immediately instead of scheduling
- `--time "07:00"` -- custom publish time (IST)
- `--video path/to.mp4` -- specific video file

Output: `output/$TODAY/youtube-upload-meta.json` (video ID, URL, publish time).

---

## Step 11: Version Rating (Pre-post)

After all assets are rendered and QA'd, rate each version before choosing which to post. This happens during the "present to user" step in the `/daily-verse` skill.

**Rating criteria** (scored as a viewer who would see this while scrolling):

| Dimension | What to evaluate |
|-----------|------------------|
| Hook strength | Does it stop the scroll? Evaluate against the assigned `hookType` (e.g., paradox needs tension, micro_scenario needs vivid specificity, confession needs vulnerability). Does the tonal strategy (mirror/reversal/therapist) come through? |
| Daily life specificity | Is the scenario hyper-specific (name an archetype, a feeling, a moment) or generic ("think about your life")? |
| Emotional angle | Does the version find a fresh emotional entry point into the verse, or does it repeat a pattern the page has used before? |
| Coherence | Do hook, teaching, daily life, and takeaway feel like one arc, or disconnected slides? |
| Shareability | Would someone tag a friend or save this? Versions that name specific people ("that friend who...") score higher. |

**Rating scale:** 1-10. Record in `versions-comparison.md` under the "Pre-post Ratings" table.

**Platform recommendation:** Assign each version a recommended platform based on rating:
- Highest rated: Instagram (primary post)
- Emotional/relationship angle: TikTok (emotional hooks perform well there)
- Clean/intellectual angle: YouTube Shorts
- Short-form (v6): Instagram (second post, 4-6 hours later)
- Lowest rated: Carousel or skip

**Over time:** After posting, log actual engagement via `log_performance.py`. Compare pre-post ratings against real performance (saves, shares, completion rate). The system now tracks two independent hook dimensions: **hookStrategy** (tonal: mirror/reversal/therapist) and **hookType** (structural: paradox, micro_scenario, counterintuitive, etc.). Both have explore/exploit bandits in `select_daily_strategy.py` that automatically promote top performers once 10+ samples exist per arm. Use `--summary` to see which hook types and strategies have the best 3-second retention.

The `versions-comparison.md` in the output folder contains both the ratings table and the full content of each version for comparison.

---

## Step 12: Output Summary

```
output/YYYY-MM-DD/
  gita_verse.json                      <- base verse data + enriched props
  gita_verse_v{1-6}.json              <- 6 content variant JSONs
  images/                              <- AI-generated images for this verse
  image-prompts.json                   <- Gemini image prompts (JSON)
  image-prompts.md                     <- Gemini image prompts (readable)
  gita-daily-v{1-6}-final.mp4         <- 6 rendered reels (v6 = short-form)
  gita-story-v{1-6}.png               <- 6 Instagram story images
  gita-story-teaser-v{1-6}.png        <- 6 teaser story images
  cover-v{1-6}.png                    <- 6 cover photos (1080x1080)
  instagram-captions.md                <- Captions for all 6 versions
  versions-comparison.md               <- Side-by-side comparison with pre-post ratings
  structure-candidates.json            <- A/B test structure candidates (from Step 2)
  qa-frames/                           <- QA still renders + thumbnails
  logs/                                <- Pipeline execution logs
```

Total: **30 assets** per verse (6 reels + 6 stories + 6 teasers + 6 covers + 6 JSONs).

`output/latest_gita_verse.json` updated with all props.
`scripts/data/verse-tracker.json` incremented to next verse.

---

## Appendix A: Project Folder Structure

```
~/IdeaProjects/gitaIRL/
  gita-daily.md                        # This file — project documentation
  scripts/
    # Pipeline automation
    daily_pipeline.py                  # Automated Steps 1-2, 4-7 with parallelism
    fetch_gita_verse.py                # Step 1: Fetch from API + advance tracker
    select_daily_strategy.py           # Step 2: Select hook strategy (tone) + preferred hook types (structure)
    classify_hook_type.py              # Step 2: Classify hook type per verse+angle (12 structural formats)
    classify_reel_structure.py         # Step 2: Classify best reel structure + A/B test candidates
    content_calendar.py                # Step 1: Enforce theme/structure variety (3-day streak limit)
    generate_content_insights.py       # Step 1: Generate insights from performance data
    # Content QA
    qa_content.py                      # Step 4: Content QA gate (hyphens, word counts, uniqueness)
    qa_images.py                       # Step 5: Image QA (dimensions, luminance, watermarks)
    qa_image_match.py                  # Step 6: Image-prompt semantic match QA (Gemini Vision)
    qa_render.py                       # Step 7: Render QA (30+ assets, duration, resolution)
    pre_post_check.py                  # Step 7: Pre-post validation (caption, hashtags, assets)
    validate_version_json.py           # Validate version JSON schema
    # Image generation
    generate_image_prompts.py          # Generate Gemini image prompts per slide
    generate_daily_images.py           # Generate images via Gemini web chat (Playwright) + watermark removal
    generate_images_batch.py           # Batch generate library images via Gemini Imagen API + [LOG] diagnostics
    generate_images_gemini_web.py      # Generate images via Gemini web chat (Playwright) + reusable helpers for other scripts
    generate_verse_images.py           # Generate verse images (Gemini web + library fallback)
    generate_music_gemini_web.py       # Generate music via Gemini web chat
    generate_music_prompt.py           # Generate music prompts for verse audio
    auto_organize_images.py            # Auto-organize reference images
    remove_gemini_watermark.py         # Remove Gemini watermark via reverse alpha blending
    # Rendering
    render_all_versions.sh             # Render all 30 assets (6 reels + 6 stories + 6 teasers + 6 covers)
    # Captions + posting
    generate_instagram_caption.py      # Generate Instagram captions for all 6 versions
    log_performance.py                 # Log engagement metrics + retention data
    upload_youtube_short.py            # YouTube upload with scheduling
    attach_gita_audio.py               # Download + merge chanting audio (YouTube versions)
    # Engagement
    engagement_tracker.py              # Track engagement metrics over time
    # Testing
    smoke_test.py                      # Quick pipeline smoke test
    regression_test.py                 # Full regression test
    data/
      verse-tracker.json               # Current chapter/verse position
      content-insights.json            # Performance-based content recommendations
      retention-insights.json          # Retention/completion rate data
      engagement-log.json              # Historical engagement metrics
      gita-audio-library.json          # YouTube audio source mappings
      chapter-metadata.json            # Cached chapter info (names, verse counts, summaries)
  remotion-template/
    src/
      index.ts                         # Remotion entry point
      Root.tsx                         # Composition registry + default props
      config.ts                        # Centralized video config (timing, sizing, animation)
      types.ts                         # GitaVerseProps, SlideConfig, ThemeName, ThemeColors
      themes.ts                        # 6 theme color palettes (saffron, gold, blue, teal, purple, crimson)
      utils.ts                         # Devanagari numerals, hex→rgb, per-slide overlay builder
      schema.ts                        # Zod validation schema
      GitaVerseDaily.tsx               # Primary composition — data-driven reel from reelFlow
      GitaVerseAI.tsx                  # Legacy AI reel composition
      GitaVerseExplained.tsx           # Legacy Explained reel composition
      GitaVerseCover.tsx               # Cover photo composition (1080x1080)
      components/
        EnglishSlide.tsx               # Title + inline Sanskrit + yoga name + KaraokeCaption
        HookSlide.tsx                  # Hook question, verse badge, large text
        KaraokeCaption.tsx             # Word-by-word highlight animation (3.5 wps)
        SanskritText.tsx               # Devanagari rendering with transliteration
        KenBurnsImage.tsx              # Content-aware pan/zoom background
        DailyLifeSlide.tsx             # "IN YOUR DAILY LIFE" modern scenario
        ApplyTodaySlide.tsx            # "TRY THIS TODAY" actionable CTA
        CommentarySlide.tsx            # Scholar's commentary highlight
        SetupSlide.tsx                 # Static text micro-scenario (short-form)
        VerseStampSlide.tsx            # Chapter/verse ref + applyToday closing (short-form)
        OutroSlide.tsx                 # Follow CTA (Revelation structure only)
        FilmGrainOverlay.tsx           # 7% animated film grain
        VignetteOverlay.tsx            # 10% vignette, 0.7 radius
        InstagramStory.tsx             # Story image composition
        InstagramStoryTeaser.tsx       # Teaser story composition
        CarouselSlide.tsx              # Carousel post slide
        ArcSlide.tsx                   # Structural arc movements (multi-verse)
        IntroSlide.tsx                 # Legacy speaker + chapter badge
      fonts/
        NotoSerifDevanagari-*.ttf      # Sanskrit text (serif)
        CormorantGaramond-*.ttf        # English elegant serif headings
        Inter-*.ttf                    # English clean sans body
    package.json
    remotion.config.ts
  library/                              # Image assets
    krishna/                           # Krishna images by pose
    arjuna/                            # Arjuna images
    sanjaya/                           # Sanjaya images
    dhritarashtra/                     # Dhritarashtra images
    scenes/                            # Mood-matched scene images
    generated/                         # AI-generated images (Gemini Imagen)
  reference image/                     # Raw reference images for auto-processing
  output/
    latest_gita_verse.json             # Current props for Remotion (symlink to today's base)
    YYYY-MM-DD/                        # Daily output folders (30 assets each)
```

---

## Appendix B: Mapping from Hukamnama Pipeline to Gita Pipeline

| Hukamnama Concept | Gita Equivalent | Notes |
|-------------------|-----------------|-------|
| Ang (page number) | Chapter.Verse (e.g., 2.47) | Gita has structured chapter/verse; no page system |
| Raag | Yoga Path (Karma/Bhakti/Jnana/Dhyana) | Mood classification via yoga school |
| Writer (Guru/Bhagat) | Speaker (Krishna/Arjuna/Sanjaya/Dhritarashtra) | Determines intro images and framing |
| Gurmukhi | Sanskrit (Devanagari) | Different script, same sacred text treatment |
| Darpan viakhya | 22 scholar commentaries | Gita has richer commentary diversity |
| Sakhi (historical story) | Mahabharata story | Vast narrative corpus to draw from |
| SikhiToTheMax lookup | GitaSuperSite (IIT Kanpur) lookup | Cross-reference for missing data |
| Var format (Shlok + Pauree) | Single shloka (standard) vs. grouped verses (special) | Gita is more uniform -- most reels are single-verse |
| Rahau (refrain) | No equivalent | Gita shlokas don't have refrains |
| `"ਵਾਹਿਗੁਰੂ ਜੀ ਕਾ ਖਾਲਸਾ..."` closing | `"Om Shanti Shanti Shanti"` closing | Tradition-appropriate closing |
| Golden Temple images | Krishna/Kurukshetra images | Entirely different visual library |
| Kirtan audio | Shloka chanting / Gita recitation audio | Different music tradition |
| hukamnamasahib.com RSS | verse-tracker.json sequential | No external daily selection -- we control the schedule |
| 7:30 AM IST publish | 6:00 AM IST publish | Earlier slot to avoid channel overlap |

---

## Appendix C: Day 1 Checklist (Getting Started)

All items below are DONE. This checklist is preserved for reference.

1. [x] Set up `~/IdeaProjects/gitaIRL/` folder structure per Appendix A
2. [x] Initialize `scripts/data/verse-tracker.json` with `chapter: 1, verse: 1`
3. [x] Cache all 18 chapter metadata into `scripts/data/chapter-metadata.json`
4. [x] Generate image library (35+ images) -- see Rule 3 image library structure
5. [x] Set up Remotion project in `remotion-template/`
6. [x] Install Devanagari fonts (Noto Serif Devanagari) in Remotion
7. [x] Build `GitaVerseDaily.tsx` — primary data-driven reel composition
8. [x] Build `EnglishSlide.tsx` — heading + inline Sanskrit + divider + KaraokeCaption
9. [x] Build all slide components (Hook, Sanskrit, DailyLife, ApplyToday, Commentary, Setup, VerseStamp, Outro)
10. [x] Build `GitaVerseCover.tsx`, `InstagramStory.tsx`, `InstagramStoryTeaser.tsx`
11. [x] Write pipeline scripts (fetch, classify, QA content, QA images, QA render, captions, render all)
12. [x] Write `classify_reel_structure.py` with 4 standard + 3 short-form structures
13. [x] Set up Gemini Imagen API for image generation (+ watermark removal + library fallback)
14. [x] Set up Instagram account (@GitaIRL) for the Gita channel
15. [x] Run full pipeline end-to-end (30 assets per verse)
16. [x] QA: Devanagari rendering, safe zones, theme colors, karaoke timing, WCAG overlay contrast

---

## Appendix D: Special Dates Calendar

Certain verses should be posted on thematically appropriate dates. Override the sequential tracker on these days:

| Date | Verse | Reason |
|------|-------|--------|
| Gita Jayanti (Margashirsha Shukla Ekadashi, ~Dec) | 1.1 or 4.7 | Birthday of the Gita / "Whenever dharma declines" |
| Janmashtami (~Aug) | 4.7-4.8 | Krishna's birth -- "I manifest myself" |
| Dussehra (~Oct) | 11.33 | Victory of dharma -- "I am Time, destroyer of worlds" |
| Diwali (~Nov) | 10.11 | "I destroy the darkness born of ignorance" |
| Makar Sankranti (Jan 14) | 8.24 | The bright path / Uttarayana verse |
| Republic Day (Jan 26) | 2.47 | Duty without attachment -- national relevance |
| International Yoga Day (Jun 21) | 6.5 | "Elevate yourself through the power of your mind" |
| Guru Purnima (~Jul) | 4.34 | "Approach a teacher, inquire, serve" |
| New Year (Jan 1) | 2.47 or 3.35 | Fresh start -- duty / svadharma |

After a special date, resume sequential from where the tracker left off.
