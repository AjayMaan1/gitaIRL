# Gita IRL: System Design Document

**Last updated:** 2026-04-13
**Status:** Production (daily pipeline running since April 2026)

---

## 1. System Overview

Gita IRL is an automated content pipeline that generates daily Instagram Reels from Bhagavad Gita verses. It produces 2-4 rendered video variants per verse, each targeting a different emotional angle (career, relationships, self-awareness, etc.), along with Instagram stories, teasers, cover photos, and captions.

**Channel:** @GitaIRL (Instagram), English-speaking audience
**Content cadence:** 1 verse/day, sequential through all 701 verses (~23 months per cycle)
**Output per verse:** 2-4 reels + stories + teasers + covers + captions (8-16 assets)
**Pipeline runtime:** ~17-27 minutes (single manual interaction: variant selection)

### Core Design Principles

1. **Text is cheap, rendering is expensive.** Generate many text variants, render only the best.
2. **Expert QA before rendering.** Catch theological errors, cultural missteps, and weak hooks before committing GPU time.
3. **English is the hero.** Sanskrit is present for authenticity but always secondary. Parchment ivory + muted gold palette.
4. **Silent reels.** No music, no voiceover. Text and visuals carry the content.
5. **Data-driven structure.** Reel slide sequence reads from `reelFlow` JSON, not hardcoded.

---

## 2. Architecture

```
                         /daily-verse (Claude Code skill)
                                |
                    daily_pipeline.py (orchestrator)
                                |
    +-----------+-------+-------+-------+-------+-----------+
    |           |       |       |       |       |           |
  FETCH     STRATEGY  TEXT    QA    IMAGES   RENDER    PRESENT
  (API)    (bandit)  (Opus)  (gate) (Gemini) (Remotion) (rating)
    |           |       |       |       |       |           |
    v           v       v       v       v       v           v
 verse.json  strategy  6-12   pass/  images/ mp4/png  comparison
             + struct  variants fail  per     per       + captions
                       + panel       slide   version
```

### Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Orchestration | Python 3 + Claude Code skill | Pipeline control, parallelism |
| Text generation | Claude Opus 4.6 API | Variant generation, expert panel simulation |
| Image generation | Gemini Imagen (via Playwright browser automation) | Verse-specific images |
| Video rendering | Remotion 4 (React + TypeScript) | Data-driven video composition |
| Watermark removal | `remove-ai-watermarks` (NCC template matching) | Clean Gemini outputs |
| Image processing | Pillow, OpenCV, NumPy | QA checks, watermark detection |
| Browser automation | Playwright (Chromium) | Gemini web chat for images |

### Entry Points

| Entry point | Use case |
|-------------|----------|
| `/daily-verse` | Full pipeline via Claude Code skill |
| `python3 scripts/daily_pipeline.py` | Full pipeline via CLI |
| `python3 scripts/daily_pipeline.py --auto` | Zero-interaction mode (auto-selects top 4) |
| Individual scripts | Manual step-by-step control |

---

## 3. Pipeline Stages

### Stage 1: Fetch and Preprocess (parallel, ~2 min)

**Scripts:** `fetch_gita_verse.py`, `content_calendar.py`, `generate_content_insights.py`, `weekly_consistency_check.py`

**Input:** `scripts/data/verse-tracker.json` (current chapter/verse position)
**Output:** `output/latest_gita_verse.json`, `output/YYYY-MM-DD/gita_verse.json`

**Data source:** `bhagavadgitaapi.in` API (9 English translations, 22+ commentaries)
**Fallback:** GitHub raw dataset (`vedicscriptures/bhagavad-gita`)

The verse tracker auto-advances sequentially (ch1.v1 through ch18.v78, then loops). Special dates override the sequence (e.g., Janmashtami -> BG 4.7-4.8).

Content calendar enforces variety: blocks 3+ day streaks of the same theme, structure, or hook type.

### Stage 2: Strategy Selection (parallel, ~10s)

**Scripts:** `select_daily_strategy.py`, `classify_hook_type.py`, `classify_reel_structure.py`

**Two orthogonal hook axes (independent selection):**

| Axis | Controls | Options | Selection method |
|------|----------|---------|-----------------|
| Hook Strategy (tone) | Voice/framing | mirror, reversal, therapist | Explore/exploit bandit |
| Hook Type (structure) | Mechanical format | 12 types (paradox, micro_scenario, confession, etc.) | Verse + angle classification |

**Four reel structures (auto-classified per verse):**

| Structure | Flow | When used |
|-----------|------|-----------|
| Punchy | hook -> english -> applyToday | Short practical verses (default) |
| Problem Solver | hook -> english -> [commentary] -> applyToday | Karma Yoga, duty, ethics |
| Revelation | hook -> english -> commentary -> applyToday | Metaphysical, famous verses |
| Story | hook -> english -> applyToday | Emotional, devotional |

**Three short-form structures (v6 variant, under 20s):**

| Structure | Flow |
|-----------|------|
| Short Mirror | hook -> punchline -> verseStamp |
| Sanskrit Drop | hook -> punchline -> verseStamp |
| Gut Punch | setup -> punchline -> verseStamp |

Both bandits promote top performers after 10+ samples per arm.

### Stage 3: Content Generation (~5-7 min, one interactive pause)

**Scripts:** `generate_text_variants.py`, `expert_panel_review.py`, `present_variants.py`, `create_version_jsons.py`, `field_level_review.py`

**3a. Text variant generation** (Claude Opus 4.6, ~3 min)
- Default: 6 variants across Career, Relationships, Self-Awareness, Modern Life, Psychology, Short-Form
- Full mode (`--full-mode`): 12 variants across all 12 angle categories
- Each variant includes: hookQuestion, overallSummary, takeaway, dailyLifeExample, applyToday, AI rating (5 dimensions), estimated duration

**3b. 7-expert panel review** (~1.5-2 min, full parallel batch)
- All expert x variant reviews launch simultaneously (e.g., 42 reviews for 6 variants)
- Failed reviews excluded from consensus (not averaged as 5.0)
- Output: consensus rating, red flags, top suggestions, final score = (AI + Panel) / 2

| Expert | Weight | Focus |
|--------|--------|-------|
| Vedantic Scholar | 20% | Theological accuracy, Sanskrit integrity |
| Trauma-Informed Psychologist | 15% | Emotional safety, psychological depth |
| Social Media Growth Expert | 15% | Hook power, retention prediction |
| Modern Spiritual Practitioner | 15% | Relatability, practical clarity |
| Cultural Bridge Consultant | 10% | Cultural respect, appropriation avoidance |
| First-Time Viewer Proxy | 15% | Beginner clarity, immediate value |
| Content Effectiveness Coach | 10% | Message clarity, actionability |

**3c. User selects 2-4 variants** (THE ONLY MANUAL STEP)

**3d. Version JSONs created**, field-level review auto-rewrites weak fields.

### Stage 4: Content QA Gate (must pass, ~30s)

**Script:** `qa_content.py --strict --side-by-side`

Hard checks:
- No hyphens or dashes in any text (hard fail)
- Cross-version uniqueness (hooks, takeaways, examples must differ)
- Within-version repetition (hook vs summary vs takeaway overlap)
- Reel flow coherence (slides match available content, applyToday ends reel)
- Vague language and scholarly framing detection

Pipeline blocks until QA passes.

### Stage 5: Image Generation (~5-9 min)

**Scripts:** `generate_image_prompts.py`, `qa_image_prompts.py`, `expert_panel_images.py`, `generate_daily_images.py`, `generate_instagram_caption.py`

**5a. Generate image prompts** (static keyword matching by default, `--dynamic` for Gemini text API)
**5a-qa. Auto-fix vague prompts** (detects generic prompts, rewrites using dailyLifeExample)
**5b. 3-expert image panel** (Art Director 40%, Iconography Expert 30%, Visual Strategist 30%; auto-rewrites prompts scoring below 6/10)
**5c. Generate images via Gemini** (Playwright browser automation, `--sequential` mode, watermark auto-removal)
**5d. Captions generated in parallel** with Gemini image generation

Image generation uses reference images from the library for style consistency. Each slide gets a verse-specific image (not stock spiritual imagery).

### Stage 6: Render (parallel, ~5 min)

**Script:** `render_all_versions.sh`

True parallel rendering: all reels + stories + teasers + covers launch simultaneously as background processes.

**Remotion compositions:**

| Composition | Format | Purpose |
|------------|--------|---------|
| GitaVerseDaily | 1080x1920 video | Primary data-driven reel |
| InstagramStory | 1080x1920 image | Story image |
| InstagramStoryTeaser | 1080x1920 image | Teaser story |
| GitaVerseCover | 1080x1080 image | Instagram grid cover |

### Stage 7: QA and Present (~2-3 min)

**Scripts:** `qa_render.py`, `final_cut_review.py`, `pre_post_check.py`

**7a. Render QA:** 30+ checks per asset (existence, file size, duration, resolution 1080x1920, no audio tracks, cross-version visual diversity). `--fix` auto-rerenders broken assets. Selective re-QA only checks fixed assets.

**7b. Final Cut Review:** Post-render holistic evaluation through 3 perspectives (Viewer Proxy 40%, Text Readability 30%, Arc Coherence 30%). Versions scoring below 5/10 flagged as KILL.

**7c. Rate and present:** Each version rated 1-10 on hook strength, daily life specificity, emotional angle, coherence, shareability. Platform recommendations assigned.

### Stage 8: Post and Log (manual)

**Scripts:** `log_performance.py`, `calibrate_panel.py`

User posts manually to Instagram. Engagement metrics logged after 24-48 hours. After 7+ posts, `calibrate_panel.py` adjusts expert weights based on prediction accuracy.

---

## 4. Data-Driven Reel Architecture

The slide sequence is NOT hardcoded. `GitaVerseDaily.tsx` reads `props.reelFlow` (an array of `SlideConfig` objects) to decide which slides to show, in what order, with what durations.

### Slide Types

| Slide | Duration | Component | Content |
|-------|----------|-----------|---------|
| hook | 3s | HookSlide | `hookQuestion` (large text, no branding) |
| english | auto (3.5 wps) | EnglishSlide | Title + inline Sanskrit + yoga name + English karaoke |
| applyToday | 4s | ApplyTodaySlide | Context + emphasis ("TRY THIS TODAY") |
| commentary | 5s | CommentarySlide | Scholar's key insight |
| dailyLife | 5s | DailyLifeSlide | Modern scenario ("IN YOUR DAILY LIFE") |
| punchline | auto (3.5 wps) | KaraokeCaption | One-liner karaoke (short-form) |
| setup | 5s | SetupSlide | Static text micro-scenario (short-form) |
| verseStamp | 3s | VerseStampSlide | Chapter/verse ref + applyToday closing |

### English Slide Layout (the hero slide)

```
[BHAGAVAD GITA]                    62px gold #D4AF37 serif
[CHAPTER 2 . VERSE 12]            39px gold at 80%
[--- gold line ---]                650px wide, 1px
[Sanskrit verse in Devanagari]     58px amber #E5C07B at 85%
[Jnana Yoga]                       32px gold italic at 70%

[English karaoke HERO]             45px white, weight 400, 3.5 wps
```

Sanskrit is always inline on the English slide. Never a standalone Sanskrit slide.

### Cinematic Overlays

- Film grain: 7% opacity, animated per-frame
- Vignette: 10% intensity, 0.7 radius
- Per-slide gradient overlay (5-stop, WCAG AA enforced)
- White flash between hook and next slide (2-frame)
- Ken Burns: content-aware motion per slide type
- Cross-dissolve: variable per transition (hard cut out of hook, slow dissolve for reflective)

### Theme Colors

| Theme | When to use |
|-------|-------------|
| saffron | Karma Yoga, duty, action, courage (default) |
| gold | Divine love, grace, Krishna's glory |
| blue | Devotion (Bhakti), surrender, Krishna-centric |
| teal | Peace, meditation (Dhyana), equanimity |
| purple | Metaphysical, soul/Brahman, Jnana Yoga |
| crimson | War, conflict, moral crisis |

---

## 5. Component Catalog

### Pipeline Scripts (active, called by daily_pipeline.py)

| Script | Stage | Purpose |
|--------|-------|---------|
| `daily_pipeline.py` | All | Main orchestrator with parallelism |
| `fetch_gita_verse.py` | 1 | Fetch verse from API + advance tracker |
| `content_calendar.py` | 1 | Enforce theme/structure variety (3-day streak limit) |
| `generate_content_insights.py` | 1 | Generate insights from performance data |
| `weekly_consistency_check.py` | 1 | 7-day repetition detection |
| `select_daily_strategy.py` | 2 | Hook strategy selection (explore/exploit bandit) |
| `classify_hook_type.py` | 2 | Hook type per verse+angle (12 structural formats) |
| `classify_reel_structure.py` | 2 | Reel structure + A/B test candidates |
| `generate_text_variants.py` | 3a | Claude Opus 4.6 text generation (6 or 12 variants) |
| `expert_panel_review.py` | 3b | 7-expert weighted consensus review |
| `present_variants.py` | 3c | Display variants with ratings + panel data |
| `create_version_jsons.py` | 3d | Format selected variants into version JSONs |
| `field_level_review.py` | 3f | Per-field content review (3 experts, auto-rewrite) |
| `qa_content.py` | 4 | Content QA gate (hyphens, uniqueness, coherence) |
| `generate_image_prompts.py` | 5a | Generate Gemini image prompts per slide |
| `qa_image_prompts.py` | 5a-qa | Auto-detect and fix vague prompts |
| `expert_panel_images.py` | 5b | 3-expert image prompt review + auto-rewrite |
| `generate_daily_images.py` | 5c | Generate images via Gemini + watermark removal |
| `remove_gemini_watermark.py` | 5c | Reverse alpha blending watermark removal |
| `generate_instagram_caption.py` | 5d | Caption generation for all versions |
| `qa_images.py` | 6 | Image technical QA (dimensions, luminance, watermarks) |
| `render_all_versions.sh` | 6 | True parallel rendering (reels + stories + covers) |
| `qa_render.py` | 7a | Render QA (30+ checks, auto-fix, selective re-QA) |
| `final_cut_review.py` | 7b | Post-render holistic review (3 perspectives) |
| `pre_post_check.py` | 7c | Final pre-posting validation |
| `log_performance.py` | 8 | Engagement + retention tracking |
| `calibrate_panel.py` | 9 | Expert weight optimization from performance data |
| `track_user_preferences.py` | 8 | Selection preference learning |

### Remotion Components

| Component | File | Purpose |
|-----------|------|---------|
| GitaVerseDaily | `GitaVerseDaily.tsx` | Primary data-driven reel composition |
| GitaVerseCover | `GitaVerseCover.tsx` | Cover photo (1080x1080) |
| InstagramStory | `InstagramStory.tsx` | Story image composition |
| InstagramStoryTeaser | `InstagramStoryTeaser.tsx` | Teaser story composition |
| EnglishSlide | `EnglishSlide.tsx` | Title + inline Sanskrit + karaoke |
| HookSlide | `HookSlide.tsx` | Hook question, large text |
| KaraokeCaption | `KaraokeCaption.tsx` | Word-by-word highlight (3.5 wps) |
| ApplyTodaySlide | `ApplyTodaySlide.tsx` | "TRY THIS TODAY" CTA |
| CommentarySlide | `CommentarySlide.tsx` | Scholar commentary |
| DailyLifeSlide | `DailyLifeSlide.tsx` | Modern scenario |
| SetupSlide | `SetupSlide.tsx` | Static micro-scenario (short-form) |
| VerseStampSlide | `VerseStampSlide.tsx` | Chapter/verse closing (short-form) |
| KenBurnsImage | `KenBurnsImage.tsx` | Content-aware pan/zoom background |
| FilmGrainOverlay | `FilmGrainOverlay.tsx` | 7% animated film grain |
| VignetteOverlay | `VignetteOverlay.tsx` | 10% vignette |

### Data Files

| File | Location | Purpose |
|------|----------|---------|
| `verse-tracker.json` | `scripts/data/` | Current chapter/verse position + history |
| `chapter-metadata.json` | `scripts/data/` | Cached chapter info (names, verse counts) |
| `content-calendar.json` | `scripts/data/` | Scheduled verse selections |
| `content-insights.json` | `scripts/data/` | Performance-based content recommendations |
| `retention-insights.json` | `scripts/data/` | Retention/completion rate data |
| `engagement-log.json` | `scripts/data/` | Historical engagement metrics |
| `engagement-targets.json` | `scripts/data/` | Platform-specific metric targets |
| `user-preferences.json` | `scripts/data/` | Angle selection preference profile |
| `panel-weights.json` | `scripts/data/` | Calibrated expert weights |
| `gita-audio-library.json` | `scripts/data/` | YouTube audio source mappings (unused, audio disabled) |
| `reference_image_map.json` | `scripts/` | Keyword-to-library-image mapping |

### Fonts

| Font | Usage |
|------|-------|
| Noto Serif Devanagari | Sanskrit text (serif, legible at all sizes) |
| Cormorant Garamond | English headings (elegant serif) |
| Inter | English body/captions (clean sans-serif) |

---

## 6. Output Structure

```
output/YYYY-MM-DD/
  gita_verse.json                    Base verse data + enriched props
  gita_verse_v{1-N}.json            Selected variant JSONs
  text-variants.json                 All generated variants + panel reviews
  images/                            AI-generated images for this verse
  image-prompts.json                 Gemini image prompts (JSON)
  image-prompts.md                   Gemini image prompts (readable)
  reference-picks.json               Library reference images per slide
  gita-irl-v{1-N}-final.mp4         Rendered reels
  gita-story-v{1-N}.png             Instagram story images
  gita-story-teaser-v{1-N}.png      Teaser story images
  cover-v{1-N}.png                  Cover photos (1080x1080)
  instagram-captions.md              Captions for all versions
  versions-comparison.md             Ratings table + platform recommendations
  structure-candidates.json          A/B test structure candidates
  variants-review.md                 Panel review details
  image-prompt-panel-review.json     Image panel results
  final-cut-review.json              Holistic review results
  qa-frames/                         QA still renders + thumbnails
  logs/                              Pipeline execution logs
```

---

## 7. Design Constraints (Hard Rules)

These are enforced by `qa_content.py` and validated at every stage:

| Constraint | Enforcement | Reason |
|------------|-------------|--------|
| No hyphens or dashes in any generated text | Hard fail in QA | Brand style; clean reading on mobile |
| Always Sanskrit, never Hindi | Prompt instruction + QA check | Theological accuracy |
| Clarity over brevity | No word count caps | Verse meaning must not be sacrificed |
| No repetitive slides | QA checks slide uniqueness | Each frame must add new information |
| applyToday ends the reel | Reel flow validation | Not an outro; it is the final action |
| No standalone Sanskrit slides | Component design | Sanskrit inline on English slide only |
| English is the hero | Design system | Sanskrit small/muted accent |
| Silent reels | Render config | No music, no voiceover |
| Always `--sequential` for image gen | Pipeline flag | Parallel Playwright crashes |
| Reel duration 20-25s (max 30-35s) | Duration estimation | Retention optimization |

---

## 8. Performance Optimizations

All 15 optimizations are active by default. Key wins:

| Optimization | Savings |
|-------------|---------|
| True parallel rendering (all assets simultaneously) | 5-8 min |
| Parallel image generation (2 worker tabs) | 4-7 min |
| Skip manual prompt review (auto-QA instead) | 5-10 min |
| Full parallel expert panel (42 reviews at once) | 2-3 min |
| Static image prompts by default | 2-3 min |
| Selective re-QA (only re-check fixed assets) | 2-3 min |
| Caption generation overlaps with Gemini | ~10s |

**Result:** 55 min -> 17-18 min for 2-4 versions (67% faster)

### Pipeline Modes

| Mode | Variants | Selection | Time |
|------|----------|-----------|------|
| Default | 6 | Manual (pick 2-4) | ~17-22 min |
| Full | 12 (`--full-mode`) | Manual (pick 4-6) | ~27-45 min |
| Auto | 6 | Auto (top 4 by score) | ~17-20 min |
| Auto + skip panel | 6 | Auto (top 4 by AI only) | ~15-17 min |

---

## 9. Reference Image Library

**Location:** `library/` (~1 GB, 578 images)

| Folder | Contents |
|--------|----------|
| `krishna/` | Krishna depictions by pose/mood |
| `arjuna/` | Arjuna depictions |
| `sanjaya/` | Sanjaya narrating |
| `dhritarashtra/` | Blind king |
| `scenes/` | Mood-matched settings (battlefield, meditation, cosmic, etc.) |
| `modern/` | Contemporary daily-life scenarios |
| `symbols/` | Sacred symbols and iconography |
| `generated/` | AI-generated images (fallback) |
| `_quarantine/` | Rejected images |

All images: 1080x1920 (9:16 portrait), consistent painterly/cinematic style.

Reference images are uploaded to Gemini as style guides during image generation, ensuring consistent character depiction and color palette across reels.

---

## 10. Feedback Loop

```
Post reel -> Log engagement (24-48h) -> Update insights
                                              |
                                              v
                                    calibrate_panel.py (after 7+ posts)
                                              |
                               +--------------+--------------+
                               |              |              |
                          Adjust expert   Rank hook     Rank hook
                          weights         types         strategies
                               |              |              |
                               v              v              v
                          panel-weights  select_daily   classify_hook
                          .json          _strategy.py   _type.py
```

The system tracks:
- 3-second retention, half-way retention, full completion rate
- Drop-off slide type (which slide loses viewers)
- Saves, shares, comments (engagement quality)
- Hook type and strategy performance correlation

After 7+ posts with engagement data, `calibrate_panel.py` adjusts expert weights so experts who better predict real engagement get more influence.

---

## 11. Special Dates Calendar

Sequential verse tracking is overridden on culturally significant dates:

| Date | Verse | Reason |
|------|-------|--------|
| Gita Jayanti (~December) | 1.1 or 4.7 | Birthday of the Gita |
| Janmashtami (~August) | 4.7-4.8 | Krishna's birth |
| Dussehra (~October) | 11.33 | Victory of dharma |
| Diwali (~November) | 10.11 | Light over darkness |
| International Yoga Day (June 21) | 6.5 | Mind as instrument |
| Guru Purnima (~July) | 4.34 | Approaching a teacher |

After a special date, sequential tracking resumes from where it left off.

---

## 12. Key Design Decisions

**Why 7 experts, not 3 or 12?**
Seven covers the essential lenses (theological, psychological, viral, relatable, cultural, beginner, pedagogical) without redundancy. Weights are calibrated from real engagement data after 7+ posts.

**Why text-first selection?**
Text generation costs ~$0.02 per variant. Video rendering costs ~3 min of GPU time per version. Generating 6-12 text variants and selecting 2-4 before rendering saves 47-60% pipeline time.

**Why silent reels?**
Trending audio must be added through Instagram's editor for algorithm boost. Baking audio into the MP4 loses this benefit. The pipeline renders silent video; audio is added at posting time (currently disabled until re-enabled).

**Why sequential image generation?**
Playwright browser automation for Gemini web chat is single-threaded. Parallel tabs cause threading errors. The `--sequential` flag is enforced.

**Why data-driven reel flow?**
Hardcoding slide sequences means changing structure requires code changes. With `reelFlow` as JSON, the same Remotion composition renders any structure (Punchy, Revelation, Story, etc.) just by changing the props.

**Why not Gemini API directly for images?**
Gemini Imagen API has safety filters that block many spiritual/mythological prompts. The web chat interface is more permissive and produces higher quality results for this domain.
