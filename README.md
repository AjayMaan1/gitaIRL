# GitaIRL

AI-powered daily Bhagavad Gita verse pipeline for Instagram Reels. One verse. Six variants. Thirty assets. Daily.

Generates silent reels (15-35s), Instagram stories, teaser stories, cover photos, and captions from 701 verses across 18 chapters, sequentially cycling through the entire Bhagavad Gita.

## Pipeline Overview

```
Fetch Verse ──> Strategy ──> Content Gen ──> QA Gate ──> Images ──> Render ──> Final QA ──> Post
   (2 min)      (10s)        (5-7 min)      (30s)     (5-9 min)   (5 min)    (2-3 min)
```

### Stage 1: Fetch + Preprocess (parallel)
Pulls the next sequential verse from the Bhagavad Gita API (9 English translations, 22+ commentaries). Runs content calendar checks and engagement insights in parallel.

### Stage 2: Strategy Selection (parallel)
Three classifiers run simultaneously:
- **Hook Strategy** (tone): mirror / reversal / therapist (explore/exploit bandit)
- **Hook Type** (structure): 12 formats (paradox, micro_scenario, confession, pattern_interrupt, open_question, direct_address, counterintuitive, cliffhanger, nobody_talks, statistical_anchor, emotional_timestamp, what_if_reframe)
- **Reel Structure**: 4 standard + 3 short-form structures

### Stage 3: Content Generation
Claude generates 6 content variants across different angles (career, relationships, self-awareness, modern life, psychology, short-form). A 7-expert panel reviews all 42 combinations in parallel with weighted scoring.

### Stage 4: Content QA Gate
Strict validation: no hyphens, word count limits, cross-variant uniqueness, reel flow coherence, no vague language.

### Stage 5: Image Generation
3-expert image panel reviews prompts, then Gemini generates images via Playwright browser automation (always sequential). Automatic watermark removal. Library fallback on failure.

### Stage 6: Render
Remotion renders all assets in parallel: 6 reels + 6 stories + 6 teasers + 6 covers = 30 assets.

### Stage 7: Final QA + Present
Technical render QA (30+ checks), 3-perspective final cut review (viewer proxy, text readability, arc coherence), version rating, and platform assignment.

## Architecture

```
scripts/                        Python pipeline (50+ scripts)
  daily_pipeline.py             Master orchestrator
  fetch_gita_verse.py           Verse fetching + tracker
  classify_hook_type.py         12 hook type classifier
  select_daily_strategy.py      Tonal strategy bandit
  classify_reel_structure.py    Reel structure selection
  generate_text_variants.py     6-variant content generation
  expert_panel_review.py        7-expert weighted review
  expert_panel_images.py        3-expert image prompt review
  generate_daily_images.py      Gemini image generation (Playwright)
  generate_instagram_caption.py Caption + hashtag generation
  qa_content.py                 Content QA gate
  qa_render.py                  Render QA (30+ asset checks)
  final_cut_review.py           3-perspective holistic review
  calibrate_panel.py            Expert weight calibration
  render_all_versions.sh        Parallel Remotion rendering
  data/
    chapter-metadata.json       18 chapters, 701 verses
    verse-tracker.json          Current position in sequential cycle
    engagement-targets.json     Performance benchmarks
    content-calendar.json       Theme/structure variety constraints

remotion-template/              React/TypeScript video rendering
  src/
    GitaVerseDaily.tsx          Primary data-driven reel composition
    GitaVerseCover.tsx          Cover photo (1080x1080)
    config.ts                   Centralized video config
    themes.ts                   6 color themes
    components/
      EnglishSlide.tsx          Title + inline Sanskrit + karaoke
      HookSlide.tsx             12-format hook display
      KaraokeCaption.tsx        Word-by-word at 3.5 wps
      ApplyTodaySlide.tsx       Actionable CTA (ends reel)
      KenBurnsImage.tsx         Content-aware pan/zoom
      FilmGrainOverlay.tsx      7% animated grain
      + 12 more components

library/                        578 curated images (~560MB)
  krishna/                      Krishna poses and moods
  arjuna/                       Arjuna character art
  scenes/                       Mood-matched backgrounds
  modern/                       Contemporary daily-life imagery
  generated/                    AI-generated per-verse images
```

## Reel Structures

| Structure | Flow | Used For |
|-----------|------|----------|
| Punchy | hook > english > applyToday | Short practical verses |
| Problem Solver | hook > english > [commentary] > applyToday | Karma Yoga, duty |
| Revelation | hook > english > commentary > applyToday | Metaphysical, famous verses |
| Story | hook > english > applyToday | Emotional, devotional |
| Short Mirror | hook > punchline > verseStamp | Short-form (<20s) |
| Sanskrit Drop | hook > punchline > verseStamp | Famous shlokas |
| Gut Punch | setup > punchline > verseStamp | Practical short-form |

## Expert Panel System

**Text Review (Stage 3):** 7 experts, 42 parallel reviews per run

| Expert | Weight |
|--------|--------|
| Vedantic Scholar | 20% |
| Psychologist | 15% |
| Social Media Expert | 15% |
| Modern Practitioner | 15% |
| First-Time Viewer | 15% |
| Cultural Consultant | 10% |
| Effectiveness Coach | 10% |

**Image Review (Stage 5):** Art Director (40%), Iconography Expert (30%), Visual Strategist (30%)

**Final Cut (Stage 7):** Viewer Proxy (40%), Text Readability (30%), Arc Coherence (30%)

Weights auto-calibrate after 7+ posts via `calibrate_panel.py`.

## Trading System (NEW)

**Angel One SmartAPI Integration + Paper Trading**

Harvests real market data and generates trading signals via multi-factor analysis.

### Quick Start (2 Terminals)

**Terminal 1: Comprehensive Harvester** (24/7 signals)
```bash
python3 comprehensive_harvester.py
```

**Terminal 2: Trading API** (REST endpoints on :8000)
```bash
python3 trading_api.py
```

Check results:
```bash
curl http://localhost:8000/trades/pnl
```

### Features

- ✅ Real-time LTP from Angel One SmartAPI
- ✅ Market depth (bid-ask spread analysis)
- ✅ Technical indicators (SMA, momentum, volatility)
- ✅ Multi-factor confidence scoring (0-100%)
- ✅ Paper trades (zero financial risk)
- ✅ SQLite trade persistence
- ✅ P&L calculation & tracking

### Data Harvested Per Symbol

- Real LTP + OHLC
- Volume & Open Interest
- Bid-Ask prices & quantities
- 1-hour historical candles
- Technical indicators (SMA, momentum, volatility)
- Liquidity assessment
- Confidence score

### API Endpoints

```bash
# Health check
GET http://localhost:8000/health

# Get real price
GET http://localhost:8000/data/ltp/SBIN-EQ/3045

# Place paper trade
POST http://localhost:8000/trades/place
{"symbol": "SBIN-EQ", "side": "BUY", "qty": 1, "price": 1067.50}

# View P&L
GET http://localhost:8000/trades/pnl

# Trade history
GET http://localhost:8000/trades/history
```

### Files

| File | Purpose |
|------|---------|
| `comprehensive_harvester.py` | Advanced harvester (quote + depth + candles) |
| `hybrid_harvester.py` | Simple harvester (LTP only) |
| `trading_api.py` | FastAPI server (REST endpoints) |
| `angel_one_client.py` | Angel One data client |
| `paper_broker.py` | Paper trading engine |
| `trading.db` | SQLite trade database |

See `README_HARVESTING.md` for detailed guide.

---

## Gita Content Pipeline

### Quick Start

### Prerequisites
- Python 3.13+
- Node.js 18+
- Playwright (for Gemini image generation)
- Google Gemini API key

### Setup

```bash
# Clone
git clone git@github.com:AjayMaan1/gitaIRL.git
cd gitaIRL

# Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

# Remotion
cd remotion-template
npm install
cd ..

# Environment
cp .env.example .env   # Add your GEMINI_API_KEY
```

### Run

```bash
# Full pipeline (6 variants, interactive selection, ~18 min)
python3 scripts/daily_pipeline.py

# Auto mode (zero manual steps)
python3 scripts/daily_pipeline.py --auto

# Full mode (12 variants, ~28 min)
python3 scripts/daily_pipeline.py --full-mode

# Skip expert panel (saves 3-5 min)
python3 scripts/daily_pipeline.py --skip-panel

# Resume from a specific stage
python3 scripts/daily_pipeline.py --resume-from images
```

Or use the Claude Code skill:

```
/daily-verse
```

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Content Generation | Claude Opus 4.6 API |
| Image Generation | Google Gemini (Playwright automation) |
| Video Rendering | Remotion 4.0 (React/TypeScript) |
| Image Processing | Pillow, NumPy, OpenCV |
| Browser Automation | Playwright |
| Watermark Removal | remove-ai-watermarks (NCC + reverse alpha) |

## Output Per Verse

```
output/YYYY-MM-DD/
  gita_verse.json                  Base verse data
  gita_verse_v{1-6}.json          6 content variants
  images/                          AI-generated images
  gita-daily-v{1-6}-final.mp4    6 rendered reels
  gita-story-v{1-6}.png          6 Instagram stories
  gita-story-teaser-v{1-6}.png   6 teaser stories
  cover-v{1-6}.png               6 cover photos (1080x1080)
  instagram-captions.md            Captions + hashtags + CTAs
  versions-comparison.md           Side-by-side with ratings
```

30 assets per verse. 701 verses. ~1 year 11 months per full cycle.

## Design Principles

- **English is the hero.** Sanskrit shown inline as muted accent on the English slide.
- **Silent video.** No music, no voiceover. Visual + text only.
- **applyToday ends the reel.** No outro slide. The actionable CTA is the last thing viewers see.
- **Each slide adds new information.** No repetition between hook, summary, takeaway.
- **Clarity over brevity.** Name concepts directly (eternal soul, impermanence). Never sacrifice meaning for word count.
- **No hyphens.** Anywhere. Ever.
- **Always Sanskrit, never Hindi** for scriptural text.
- **20-25s target duration.** Can stretch to 30-35s only when content demands it.
