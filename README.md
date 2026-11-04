# GitaIRL

AI-powered daily Bhagavad Gita verse pipeline for Instagram Reels. One verse. Seven candidate angles, two produced. Daily.

Generates silent reels (15-35s), Instagram stories, teaser stories, cover photos, and captions from 701 verses across 18 chapters, sequentially cycling through the entire Bhagavad Gita.

## Pipeline Overview (Review Chain v3)

```
Fetch ──► Lock ──► Strategy ──► Generate ──► SCREEN ──► REVIEW ──► Select ──► Content QA ──► Images ──► Render ──► QA ──► Post
 identity  Philologist gate                 lint +      Fidelity Judge         certificate       Visual     certificate
 (schema   + Scholar/Devotee/Pravachana     source      + Red Team (gate)      (hash of the      Editor     verified
  v2 base)  lenses, blind agreement,        entailment  pairwise audience      on-screen text)   + Image QA before render
            evidence-weighted consensus,    (repair =   rank (no weights                                    and upload
            always resolves (no human)      regenerate) on gates)
```

### Fidelity model (see `DESIGN-REVIEW-CHAIN-V3.md`, `AUDIT-INTERPRETATION-FIDELITY.md`)

- **Truth before taste.** Deterministic lint and source entailment (claims judged against the translations with the
  anchor withheld) run before any reviewer reads the text. Repair means regenerate with the issues as feedback; no
  LLM ever edits text.
- **Gate, then rank.** One blind **Fidelity Judge** (0–4 anchored scale: `meaning_adherence`, `doctrinal_accuracy`,
  `context_fit`, `seeker_trust`; stricter on hazard verses) and a **Red Team** that quotes every possible misreading
  (accepted hit = veto). Two audience personas (cold viewer, home viewer) rank the survivors **pairwise**.
- **Lock by evidence, not headcount.** Philologist checks the literal translation against the Devanagari; Scholar
  (Shankara), Devotee (Ramanuja) and Pravachana (Chinmaya / Gita Press Hindi) lenses must quote their sources; a
  blind agreement judge clusters the statements; weighted agreement ≥ 2.0 locks, otherwise a conservative lock
  (adjudicated or literal fallback) is produced automatically. Contested verses (`contested-verses.json`) add a
  Dvaita/Gaudiya lens and require a school-neutral anchor.
- **No human in the loop.** Conflicts resolve by code (re-ground → adjudicate → literal fallback; repair loops).
- **Reviewers must qualify.** `scripts/qualify_reviewers.py` measures every gate role on the golden set per prompt
  hash; an unqualified gate cannot gate (only conservative angles remain selectable).
- **Certify what renders.** `qa-certificate.json` hashes the on-screen text; render and upload refuse on mismatch.
- `FIDELITY_MODE=shadow` logs instead of blocking; `JUDGE_CMD` routes blind judge roles to a second model.

Verification: `bash scripts/run_verification.sh` (offline, stub LLM) → `reports/`. Tests: `python3 -m pytest tests`.
Offline end-to-end (stub LLM, placeholder images, ffmpeg preview render): `bash scripts/verify_local.sh` — see `E2E-REPORT.md`.

## Architecture

```
scripts/                        Python pipeline (50+ scripts)
  daily_pipeline.py             CLI over the async DAG (flow/pipeline.py); identity from fetch, tracker commit last
  flow/                         DAG scheduler (dag.py), bounded async LLM client (llm.py), nodes (pipeline.py), render
  fetch_gita_verse.py           Verse fetching (schema v2 base JSON, sources, literal translation, units)
  verse_context.py              Verse identity, speaker/unit awareness, pipeline state
  fidelity.py                   Fail-closed gate, review schema, lint, certificate
  lock_verse_meaning.py         Lock v3: Philologist gate, evidence-weighted lenses, blind agreement, always resolves
  screen_variants.py            Lint + source entailment before any reviewer; repair = regenerate
  review_variants.py            Fidelity Judge + Red Team (gate), pairwise audience rank
  reviewers.py                  Role registry (reviewers.json), thresholds/weights/qualification
  qualify_reviewers.py          Gate roles must pass the golden set per prompt hash
  run_golden_set.py             25 verses incl. 19 controversial: misreadings rejected, authentic approved
  check_entailment.py           Claims vs source translations (anchor withheld)
  verify_certificate.py         Render/upload gate
  run_verification.sh           One-shot verification -> reports/
  generate_narration.py         Narration from certified text only (persona TTS retired)
  llm.py                        Single LLM entry point (CLAUDE_CMD override for tests)
  classify_hook_type.py         12 hook type classifier
  select_angles.py              Angle Fit judge: which 2 angles fit this verse (top-K selection)
  image_providers.py            Direct image APIs (Gemini API, Cloudflare, …) with daily caps, before the browser
  select_daily_strategy.py      Tonal strategy bandit
  classify_reel_structure.py    Reel structure selection
  generate_text_variants.py     6-variant content generation
  expert_panel_review.py        7-expert weighted review
  expert_panel_images.py        3-expert image prompt review
  generate_daily_images.py      Gemini image generation (Playwright)
  generate_instagram_caption.py Caption + hashtag generation
  qa_content.py                 Content QA gate
  qa_render.py                  Render QA: assets, dimensions, duration, certificate, contact sheet + vision, pre-post checks
  qa_image_vision.py            Image QA before render: deterministic + vision review per image, feedback for regeneration
  build_review_page.py          review.html per run (angle fit, reels, contact sheets, stills, captions, QA)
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

## Review roles (Review Chain v3)

Registry: `scripts/data/reviewers.json` — `kind` decides what a number means (gate → threshold, vote → tier, rank → weight).

| Role | Kind | Owns |
|---|---|---|
| Philologist | gate | which translation is shown as literal (pada-artha vs Devanagari) |
| Scholar (Advaita) / Devotee (Vishishtadvaita) / Pravachana (Hindi commentaries) / Contested (Dvaita, contested verses only) | vote (tiers 1.0 / 1.0 / 0.8 / 1.0) | lock consensus, weighted by verified quotes |
| Agreement judge | blind judge | clusters statements without lens names |
| Synthesizer | writer (consensus / conservative) | anchor, principle, boundary, nullable tension |
| Application lens | advisory | suggested angles, tension; rules decide areas |
| Writer | writer | the 7 variants |
| Entailment | gate (blind) | claims vs translations |
| Fidelity Judge | gate (blind, 0–4) | meaning 3/4, doctrine 3/4, context 2/3, seeker trust 3 |
| Red Team | adversarial | quoted misreadings; accepted hit vetoes |
| Cold viewer / Home viewer | rank (0.5 / 0.5, pairwise) | rankScore |
| Visual Editor + Image QA | writer / gate | image prompts; rendered pixels vs iconography rules |

Retired (archived under `scripts/archive/`): Meaning Guardian, Vedantic Scholar, Growth, Practitioner, Viewer, Cultural
Bridge personas; Surgeon/Poet/Reader rewrite passes; Pragmatist/Psychologist as voters; Art Director / Iconography /
Visual Strategist prompt panel; Krishna-persona TTS. Engagement calibration touches rank weights only (30 posts, lr 0.15).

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

The orchestrator is an async DAG (`scripts/flow/`, see `ARCHITECTURE-AUDIT.md`): one process, one event loop,
stages imported, LLM calls bounded by one global semaphore, resume by fingerprint.

```bash
# Full pipeline (6 variants, interactive selection)
python3 scripts/daily_pipeline.py

# Auto mode (zero manual steps; top 4 eligible variants)
python3 scripts/daily_pipeline.py --auto

# Specific verse (tracker untouched)
python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto

# Resume: just re-run the same command. Finished nodes are skipped (fingerprint = version + inputs + upstream).
python3 scripts/daily_pipeline.py --auto

# Re-run one node and everything downstream
python3 scripts/daily_pipeline.py --auto --force-node review

# Stop after a node (legacy step names still work: content-qa, prompts, images, ...)
python3 scripts/daily_pipeline.py --auto --stop-after qa_content

# Plan / graph
python3 scripts/daily_pipeline.py --dry-run
python3 scripts/daily_pipeline.py --graph          # mermaid

# Edit image prompts by hand before generation
python3 scripts/daily_pipeline.py --manual-prompt-review   # then re-run without the flag
```

Per-run artifacts: `output/{ch}/{vs}/flow-manifest.json` (node fingerprints/status), `pipeline.log`,
`logs/*.log` (full output of every subprocess stage), `output/pipeline-health.json` (incl. LLM telemetry).

**Angles produced per verse: 2** (`reviewers.json → selection.top`, or `--top N`). The Angle Fit judge
(`scripts/select_angles.py`) scores every eligible variant for fit to the verse; the top 2 by
(verse_fit, audience rank) get images and a render. `--auto` accepts the recommendation; interactive mode shows
it and lets you override.

**Images**: direct API providers first (`IMAGE-PROVIDERS.md`), routed per slide — iconography-bearing slides
(speaker, stanza, hook, english) to the **Gemini API**, modern scenes (daily life, apply today) to **Cloudflare**
(SDXL-lightning, native 9:16) — each with a daily cap; the stanza/speaker slide from the curated library; then the
single-tab Gemini web path for whatever is left. Image generation is sequential by design.

**After images, per angle and pipelined** (`assets` node): vision image QA (`qa_image_vision.py`, rejected images
regenerated once with the reviewer's note) → render via the Remotion Node API (`remotion-template/scripts/
render-angle.mjs`: one bundle, one browser, minimal right-sized public dir, pre-rendered grain tile) → render QA
(`qa_render.py`: asset checks, contact sheet + vision legibility check, pre-post checks). Angle 1 is reviewed and
rendered while angle 2's images generate. `output/{ch}/{vs}/review.html` is the single go/no-go page.
`GITA_RENDER_LEGACY=1` uses `render_all_versions.sh`; `python3 scripts/daily_pipeline.py --report` prints the
per-run time breakdown.

**LLM**: `GITA_LLM_BACKEND=anthropic` switches from the `claude -p` CLI to the SDK (per-token billing);
`reviewers.json → models` routes individual roles (e.g. claim extraction) to a faster model — re-run
`scripts/qualify_reviewers.py` after any routing or prompt change.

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

## Autonomous Closed Loop & Continuous Learning (Phase 1)

GitaIRL includes a complete, self-improving autonomous loop (see `AUTONOMOUS-REEL-ENGINE.md`, `FEEDBACK-LOOP.md`, `HLD-AUTONOMOUS-REEL-ENGINE.md`):

```
  ┌────────────────────────────────────────────────────────────────────────┐
  │                      AUTONOMOUS FEEDBACK CYCLE                         │
  │                                                                        │
  │  Daily Generation ──► Manifest QA Gate ──► Slot Publish (Graph API)    │
  │          ▲                                           │                 │
  │          │                                           ▼                 │
  │   Adaptive Playbook ◄── Thompson Arms ◄── DuckDB Analytics & Metrics   │
  │   (Guided Prompts)      (Tone / Hook / CTA)  (Reach, Saves, Shares)    │
  └────────────────────────────────────────────────────────────────────────┘
```

- **DuckDB Analytics Warehouse (`scripts/warehouse/`):** Ingests account metrics, reach, shares, saves, and comments across 24h/48h/72h horizons with zero external database dependencies.
- **Thompson Sampling Multi-Armed Bandit (`scripts/learn/arms.py`):** Learns optimal tone assignments, visual styles, and CTA variants based on normalized retention and engagement rewards.
- **Failure Mining & Guided Rewrites (`scripts/learn/qa_guidance.py`):** Automatically mines recurring reviewer, judge, and red-team vetoes to synthesize dynamic prompt guidance bullets that prevent repeated errors.
- **Winner Exemplar Banks (`scripts/learn/exemplars.py`):** Stores high-performing published angles and injects them as few-shot exemplars for future generations.
- **Automated Systemd Operations (`ops/systemd/`):** 24/7 autonomous operation without daemons using systemd user timers (`gitairl-run.timer`, `gitairl-publish-slot.timer`, `gitairl-learn-nightly.timer`).
- **Guardrails & Kill-Switch (`scripts/guard.py`):** Hash-addressed playbook freezing, safety boundary checks, and immediate circuit breakers.
