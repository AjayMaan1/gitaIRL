# Daily Gita Verse — Manual Content Creation

**Note:** This is the MANUAL workflow for writing content yourself. For the AUTOMATED workflow with AI-generated variants and expert panel review, use:
```bash
python3 scripts/daily_pipeline.py                    # optimized: 6 variants, pauses for selection (~18 min)
python3 scripts/daily_pipeline.py --auto             # auto-select top 4 variants (zero manual steps)
python3 scripts/daily_pipeline.py --full-mode        # 12 variants, 4-6 final versions (~28 min)
python3 scripts/daily_pipeline.py --skip-panel       # skip expert panels (saves 3-5 min)
python3 scripts/daily_pipeline.py --skip-final-cut   # skip post-render holistic review
python3 scripts/daily_pipeline.py --include-created   # include already-created angles
python3 scripts/daily_pipeline.py --resume-from images  # resume after prompt review
```

The automated pipeline handles hook type classification, tonal strategy, expert panel review (text + images), variant selection, final cut review, and weekly consistency checks automatically. The manual workflow below is for when you want complete creative control.

---

Generate today's Bhagavad Gita verse with English explanations and image prompts (manual workflow).

## Step 1: Fetch today's verse, generate research, select strategy

Run all from the project root:
```bash
python3 scripts/fetch_gita_verse.py &
python3 scripts/select_daily_strategy.py &
python3 scripts/weekly_consistency_check.py &
wait
python3 scripts/generate_verse_research.py  # deep analysis → output/{ch}/{v}/verse-research.md
python3 scripts/creation_history.py --chapter <CH> --verse <VS>  # view already-created angles for this verse
```

**Weekly consistency check** scans the last 7 days for:
- Hook type streaks (same type 3+ days in a row)
- Theme color monotony (same theme 3+ days)
- Angle distribution skew (same angle dominating)
- Strategy/structure repetition

If it flags warnings, factor them into your choices in Step 3 (pick angles/types that break the streak).

Read the output to confirm which verse was fetched and which strategy/hook types were selected.

## Step 2: Read the verse research and data

Read `output/{chapter}/{verse}/verse-research.md` for the synthesized analysis. Then read `output/latest_gita_verse.json`. Pay attention to:
- The `translations` object (9 English translations from classical scholars)
- The `commentaries` object (22+ scholarly commentaries)
- The `sanskritLines` and `transliteration`
- The `speaker`, `chapterNameEnglish`, `yogaPath`
- The `chapterMeaning` and `chapterSummary` for context
- The `activeStrategy` (today's tonal filter: mirror/reversal/therapist)
- The `preferredHookTypes` (performance-driven type preferences, may be empty)

Synthesize your understanding of the verse from all available translations and commentaries.

## Step 3: Generate English explanations

Using your understanding of the verse, generate ALL of these fields and write them into `output/latest_gita_verse.json` using the Edit tool.

### Fields to generate:

**`hookQuestion`** (under 80 characters)
A relatable life question or observation that makes someone stop scrolling. This is frame 0 of the reel.

**The hook has TWO independent axes:**

**Axis 1 — Hook Type (structural format):** Determines the mechanical shape of the hook. Classify the verse first using `python3 scripts/classify_hook_type.py`, then write the hook to match the assigned type. The 12 types:

| Type | When to use | Example |
|------|------------|---------|
| **Paradox** | Verses with inherent tension (Karma Yoga: act + detach) | "Krishna tells a warrior to fight. Then tells him to detach from fighting." |
| **Pattern Interrupt** | Verses that redefine common concepts (meditation, knowledge) | "You've been meditating wrong your entire life." |
| **Confession** | Bhakti/surrender, Arjuna's despair, Story structure | "I spent 3 years trying to control outcomes. This verse showed me why." |
| **Micro-Scenario** | Anxiety/attachment verses, relatable daily moments | "3 AM. You can't sleep. Your brain is replaying that conversation from six months ago." |
| **Open Question** | Metaphysical/Jnana verses, no obvious answer (NEVER yes/no) | "What if the thing you're chasing was never going to make you happy?" |
| **Direct Address** | Life transitions, relationship angles, strong share trigger | "This is for anyone who stayed too long in something they outgrew." |
| **Counterintuitive** | Nishkama Karma, surrender verses, advice that sounds wrong | "The most productive thing you can do today is stop trying." |
| **Cliffhanger** | Emotionally charged content, use sparingly | "There's one line in the Gita that explains why every relationship you've had..." |
| **Nobody Talks** | Famous verses where the popular quote is incomplete | "Nobody talks about what Krishna says right after 'do your duty.'" |
| **Statistical Anchor** | Culturally significant verses, Revelation structure | "This one verse has been quoted by Oppenheimer, Einstein, and Thoreau." |
| **Emotional Timestamp** | Bhakti/devotion, self-worth verses, deep mirror | "At some point you stopped believing you deserved peace. This verse is about that moment." |
| **What-If Reframe** | Suffering/fear/attachment verses, psychological shift | "What if your anxiety isn't a problem to solve but a signal to listen to?" |

**Axis 2 — Tonal Strategy (voice):** Determines how the hook sounds. Read `activeStrategy` from the JSON:

| Strategy | Voice | Rewrite example for same verse |
|----------|-------|-------------------------------|
| **Mirror** | "You know that feeling when..." Second person, hyper-specific, recognition | "You texted back immediately. They took six hours." |
| **Reversal** | "Everyone gets this wrong..." Confident, provocative, secret-sharing | "Being present is terrible advice. Here's what actually works." |
| **Therapist** | "Your brain does this because..." Clinical but warm, insight | "Your brain replays that conversation because it's trying to solve a problem that doesn't have a solution." |

**Hook rules:**
- NEVER: "This verse teaches us..." or "In the Bhagavad Gita, Krishna says..."
- Must work as a standalone question/statement without any Gita context
- Write `hookType` and `hookTypeLabel` fields alongside `hookQuestion`

**`overallSummary`** (2-3 sentences, STRICT 35-50 word limit, hard ceiling 55 words)
This is the English slide text — displayed word-by-word as karaoke at 3.5 wps. Over 50 words = the English slide alone exceeds 15 seconds. Deliver ONLY the verse teaching: what the speaker says and what it means. Do NOT include life examples, philosophical extensions, or analogy lists here — those go in `captionExpansion`. Plain English, direct, modern language. No scholarly framing.

**`takeaway`** (1 bold sentence)
Something someone could remember all day. Actionable or deeply reflective.
- "Next time you're paralyzed by 'what if it fails' — do it anyway, and let go of the outcome."
- "Sit with this: you are not your thoughts, not your body, not your success or failure."

**`simplifiedEnglish`** (per stanza, 30-50 words each)
2-3 punchy sentences per stanza. Each sentence should be a standalone line, not a connected paragraph.
This renders on screen as word-by-word karaoke at 3.5 wps, so keep it SHORT and SIMPLE.

RULES:
- Plain modern English only. Write like a wise friend explaining over coffee, not a scholar lecturing.
- NO Sanskrit terms (no kṛpayā, no nishkama, no dehatma buddhi, no technical vocabulary)
- NO commentator names or references (no Prabhupada, no Madhusūdana, no Shankaracharya)
- NO scholarly analogies from commentaries (no drowning man parable, no rope/snake metaphor)
- Sanskrit terms and commentator insights belong in captionExpansion, NOT here
- If the verse is metaphysical, explain the concept in plain words without jargon

Classify the verse:
- **Mode A (Practical)** — verses about action, duty, ethics, Karma Yoga:
  Use real-life examples. "Think about the last time you did something just to get credit."
  Connect to modern experience. "It's like working on a project but refreshing your inbox every five minutes."
- **Mode B (Metaphysical)** — verses about soul, Brahman, cosmic nature:
  Explain clearly without forcing daily-life parallels.
  "Krishna is saying the soul cannot be cut, burned, wetted, or dried."
  Do NOT use forced analogies like "Like when your phone dies."

**`dailyLifeExample`** (2-3 sentences, STRICT 35-50 word limit)
A specific modern scenario that connects the verse to today. Work stress, relationship anxiety, decision paralysis, social media comparison, career pressure, parenting struggles, etc. This may be used as the hero slide (word-by-word karaoke at 3.5 wps), so over 50 words = the slide alone exceeds 15 seconds.

**`applyTodayContext`** (1 sentence, the setup/lead-in that frames the emphasis)
Sets up the emotional context before the key phrase. Renders smaller and muted italic on screen.
"The outcome is not yours to control."
"Your intellectual justifications are often just fear in disguise. Next time you are not ready,"

**`applyTodayEmphasis`** (1 sentence, the key question or directive — MUST start with capital letter)
The line viewers remember and screenshot. Renders LARGE and BOLD on screen.
"Do one thing today purely for its own sake."
"Ask yourself: Am I explaining or am I avoiding?"

These two fields are composed into `applyToday` automatically for backward compatibility.

**`captionExpansion`** (3-6 sentences, optional but encouraged)
The rich emotional layer that does not fit on the reel screen. Life examples, philosophical extensions, "here is why this matters." This goes in the Instagram caption only, NOT in the video. Write as if continuing the `overallSummary` for readers who want depth. This is where vivid imagery, analogy lists, and deeper reflection belong.

**`commentaryHighlight`** (object with `author` and `text`)
Pick the single most insightful 1-2 sentences from the available English commentaries. Choose the one that best connects to modern life or offers a surprising perspective.

### Decide reel flow

Every reel tells a story: **Problem -> Answer -> Solution.** The Gita has the answer. The reel shows how to apply it.

**Target: 20-25 seconds total.** Can stretch to 30-35s max if absolutely required, but not routinely. Completion rate is the #1 Instagram algorithm signal. Shorter reels that get watched to the end massively outperform longer ones that get skipped.

The main content slide is either `english` (verse teaching from `overallSummary`) or `dailyLife` (relatable scenario from `dailyLifeExample`). The one NOT shown in the reel goes in the Instagram caption. Pick the structure based on the variant's angle, then write the `reelFlow` array into the JSON.

---

#### Structure: Teaching (default for Career, Self-Awareness, Philosophical angles)

Hook with the problem -> Explain the Gita's answer -> Give an action step.

```json
[
  {"type": "hook", "durationSeconds": 3},
  {"type": "english"},
  {"type": "applyToday", "durationSeconds": 4}
]
```

`english` slide uses `overallSummary` with word-by-word karaoke. Duration auto-calculated from word count at 3.5 wps.

---

#### Structure: Relatable (default for Relationships, Psychology, Modern Life angles)

Hook with emotional recognition -> Show the relatable scenario -> Give an action step.

```json
[
  {"type": "hook", "durationSeconds": 3},
  {"type": "dailyLife"},
  {"type": "applyToday", "durationSeconds": 4}
]
```

`dailyLife` slide uses `dailyLifeExample` with word-by-word karaoke. Duration auto-calculated from word count at 3.5 wps. The `overallSummary` goes in the Instagram caption instead.

---

#### Structure: Punchy (Short-Form angle)

Tight and fast. 18-20s reel that hits hard.

```json
[
  {"type": "hook", "durationSeconds": 3},
  {"type": "english"},
  {"type": "applyToday", "durationSeconds": 3}
]
```

---

#### Overriding structure at selection time

These are defaults. At selection time (in the pipeline or manual review), append `:dailyLife` or `:english` to any variant ID to override its default structure:

- `psychology:english` — forces the Teaching flow for a Psychology variant
- `career-professional:dailyLife` — forces the Relatable flow for a Career variant
- `relationships` (no suffix) — uses the angle default (Relatable)

---

#### Optional: Commentary slide

If `commentaryHighlight` is present and a scholar insight strengthens the reel, you can insert `{"type": "commentary", "durationSeconds": 5}` before `applyToday`. Only if total stays under 25s.

---

### Hard rules

1. **Always** start with `hook`, always end with `applyToday` (applyToday ends the reel, NOT an outro slide)
2. **Always Sanskrit, never Hindi** — use Sanskrit for all Indic language references
3. **No standalone Sanskrit slides** — Sanskrit appears inline on the English slide as a muted accent, not as a separate page
4. **Hook is 3s** — the text must be visible by frame 8 (0.27s). Immediacy wins.
5. **Target 20-25s total** — can stretch to 30-35s max if absolutely required
6. Only include slides that have content — don't add `dailyLife` if you didn't write a `dailyLifeExample`
7. Don't add `commentary` if `commentaryHighlight` is null
8. `english` and `dailyLife` durations are auto-calculated from word count — never set `durationSeconds` for them
9. `imageSet` order must match `reelFlow` order

### Anti-patterns (avoid these)

- **Majority-text slides**: Instagram suppresses reels that are mostly text overlays. Keep text concise, let images breathe.
- **Branding in first 3s**: Never start with a logo or channel name. The hook must be content, not branding.
- **Padded durations**: If the verse is short, make the reel short. Don't add slides just to fill time.

### Theme selection

Set the `theme` field based on verse mood:
- `saffron`: Karma Yoga, duty, action, courage, battlefield
- `gold`: Divine love, grace, Krishna's glory, blessings
- `blue`: Devotion (Bhakti), surrender, longing, Krishna-centric
- `teal`: Peace, meditation (Dhyana), inner calm, equanimity
- `purple`: Metaphysical, soul/Brahman, impermanence, Jnana Yoga
- `crimson`: War, conflict, moral crisis, Arjuna's despair
Default to `saffron` if ambiguous.

## Step 4: Classify and QA, then copy to daily folder

Run classification and QA:
```bash
python3 scripts/classify_reel_structure.py        # auto-classify reel structure
python3 scripts/classify_hook_type.py             # show hook type recommendations per angle
python3 scripts/qa_content.py                     # validate content (hyphens, lengths, hook type match)
```

Verify the hook type match: QA will flag if the `hookQuestion` doesn't structurally match the assigned `hookType`. If flagged, rewrite the hook to match its type (see the type table in Step 3).

Copy the updated JSON to the verse folder (the pipeline does this automatically via `create_version_jsons.py`).

## Step 5: Image prompts

```bash
python3 scripts/generate_image_prompts.py
```

## Step 5b: Image Prompt Expert Panel (3 experts)

```bash
python3 scripts/expert_panel_images.py --fix
```

Runs a 3-expert panel (Art Director 40%, Iconography Expert 30%, Visual Strategist 30%) on every image prompt BEFORE Gemini rendering. Catches:
- Generic meditation scenes that don't match the verse
- Incorrect Krishna/Arjuna iconography
- Missing dark zone instructions for text overlay
- Weak composition that won't stop scrolling

The `--fix` flag auto-rewrites prompts scoring below 6/10. Review the panel report at `output/{chapter}/{verse}/image-prompt-panel-review.json`.

If any prompt scores below 4/10 even after rewrite, the script exits with error — manual review required.

## Step 6: Review prompts + pick reference images

**This is the quality gate. Catch bad prompts here, not after 3 minutes of Gemini rendering.**

Read the image prompt files in `output/{chapter}/{verse}/image-prompts-{angle}.json`. For each prompt, judge through 4 lenses:

| Lens | What to check |
|------|--------------|
| **Meaning match** | Does the visual concept depict what the verse teaches? |
| **Iconographic accuracy** | Krishna/Arjuna details correct? No anachronisms? |
| **Reel composition** | Dark top 40% for text, dark bottom 25% for captions, centered subject? |
| **Emotional fit** | Mood matches the slide's job? Hook = gut-punch. Teaching = awe. |

**If a prompt is wrong, rewrite it** directly in `image-prompts.json` before generation.

**Then pick a reference image from the library for each slide:**

| Slide type | Search folder | Look for |
|-----------|--------------|---------|
| hook | `library/scenes/` | Image matching the hook's emotion |
| stanza (Krishna) | `library/krishna/` | Match the verse mood |
| stanza (Arjuna) | `library/arjuna/` | Match the verse mood |
| daily_life | `library/modern/` | Match the daily life scenario |
| context/arc | `library/scenes/` | Match the chapter setting |

View 2-3 candidates per slide. Write picks to `output/{chapter}/{verse}/reference-picks.json`.

## Step 6b: Review slide content (BEFORE image generation)

Print ALL slide content as a clear slide-by-slide breakdown for each version:

1. **Hook slide text** (hookQuestion)
2. **English slide text** (overallSummary — must be 35-50 words)
3. **Apply slide text** (applyTodayContext + applyTodayEmphasis)
4. **Daily life text** (dailyLifeExample, if the reel flow includes it)
5. **Caption expansion** (captionExpansion — this goes in Instagram caption, NOT the reel)

Then proceed directly to image generation. Do NOT pause or ask for confirmation.

## Step 7: Generate images + captions + verify

```bash
python3 scripts/generate_daily_images.py --sequential &
python3 scripts/generate_instagram_caption.py --json &
wait
```

**Always use `--sequential`** for images (single browser tab). Parallel mode causes threading errors. Captions run in parallel since they don't depend on images.

**After generation, view every image** in `output/{chapter}/{verse}/{angle}/images/`. Quick check only:
1. No baked-in text (instant reject)
2. Right subject matches the prompt
3. Dark zones intact for text overlay

If any fail, write corrected prompts to `image-prompts-corrected.json` and re-run with `--force`.

Then run `/render-verse` to render the final video.

## Pipeline summary (manual workflow)

```
Step 1:  Fetch + strategy + consistency check        [PARALLEL, ~30s]
Step 1a: Generate verse research document            [~1-2min]
Step 2:  Read verse research + data                  [SEQUENTIAL]
Step 3:  Generate English explanations (manual)      [MANUAL]
Step 4:  Classify + QA + copy to daily folder        [SEQUENTIAL]
Step 5:  Generate image prompts                      [~10s]
Step 5b: 3-expert image prompt panel (auto-rewrite)  [API, ~2-3min]
Step 6:  Review prompts + pick references            [MANUAL]
Step 6b: Review slide content with user              [MANUAL]
Step 7:  Generate images + captions (parallel)       [~3min, sequential images]
Step 8:  /render-verse (render + QA + final cut)     [~5min]
```

After posting + getting engagement data (24-48h), run panel calibration:
```bash
python3 scripts/calibrate_panel.py          # correlate panel scores with engagement
python3 scripts/calibrate_panel.py --report # view current calibration state
```
