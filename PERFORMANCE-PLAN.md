# GitaIRL — End-to-end speed review

**Status: Tiers 0, 1 and 2 implemented** (see the status table at the end). Image generation remains
single-tab sequential by decision. The analysis below is kept as the rationale; §8 records what was done
and what was deliberately not.

Goal: make one daily run as fast as possible **without lowering the quality of what gets posted**. This
document breaks the run into every process, models where the time goes, and lists each lever with its
time saving, quality risk, effort, and how to verify it. Nothing here is implemented; §6 is the
decision list for review.

Baseline = the pipeline as it is now (async DAG, Phase 0 fixes). Image generation is single-tab
sequential by decision and stays so.

---

## 0. Measure first (one real run)

Every estimate below is parametrised on three numbers we cannot measure in the sandbox (no Claude CLI,
no Gemini, no node). One real run of the new orchestrator produces all of them:

```
python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto
cat output/pipeline-health.json          # per-node seconds + LLM telemetry (calls, llm-seconds, max in-flight)
grep -E "Found generated image|Saved to|Attempt" output/2/47/logs/generate_daily_images.log
```

| symbol | meaning | expected (please replace) |
|---|---|---|
| **L** | wall time of one `claude -p` call = CLI boot + model | 6–10 s (boot alone 1.5–3 s) |
| **G** | wall time of one Gemini web image incl. DOM waits, polling, watermark check, delay; excluding regenerations | 60–100 s |
| **r** | fraction of images that need a second generation (watermark not removable) | 0.1–0.3 |
| **B / Rr / Rs** | Remotion bundle / one reel render / one still | 20–60 s / 40–90 s / 4–8 s |

`llm-seconds / calls` in the health file is **L**; `max in-flight` tells whether the semaphore or the
provider is the limit.

---

## 1. Where the time goes now (4 selected angles, 7 generated variants, no repairs)

"Depth" = the longest chain of serial LLM calls inside the node; with the global semaphore ≥ 8 the node's
wall time ≈ depth × L (plus CPU/IO).

| node | what runs | LLM calls | depth | est. wall | notes |
|---|---|---|---|---|---|
| fetch | dataset read, schema v2 | 0 | – | 0.3 s | |
| preflight | weekly consistency (‖ lock) | 0 | – | 0.5 s | advisory, off the critical path |
| lock | philologist → 3–4 lenses ‖ → [reground ‖] → agreement → synthesize → anchor-entailment → [conservative retry ×2] → application lens | 9–13 | **6–9** | 50–90 s | the only node where depth is intrinsic |
| strategy | 3 scripts, serial | 0 | – | 0.7 s | |
| generate | 7 writers | 7 | **3** | 25 s | `MAX_CONCURRENT = 3` inside the legacy module |
| screen | per variant: 6 × claim-extraction → scriptural judge → applicative judge | 56 | **8** | 65 s | per-variant fan-out done; inside a variant still serial |
| review | judge ‖ red team → [adjudicate] → pairwise (20) | 34 | **3** | 25 s | |
| select | version JSONs, history | 0 | – | 0.3 s | |
| qa_content | deterministic lint/hash | 0 | – | 0.7 s | |
| image_prompts | static templates | 0 | – | 0.3 s | `--dynamic` (Gemini) is off; keep it off |
| visual_editor | 1 call per angle ‖ | 4 | 1 | 8 s | |
| captions | deterministic | 0 | – | 0.5 s | ‖ with the visual branch |
| **images** | **22 unique prompts**, sequential | 0 | – | **22 × G × (1+r) ≈ 25–40 min** | **dominant**. 25 prompts for 4 angles; only the stanza slide dedupes |
| render | bundle → 4 reels + 12 stills in cores/2 slots | 0 | – | B + ≈ 4–7 min | was 16 bundles + 16 Chromes |
| qa_render | ffprobe/PIL | 0 | – | 5 s | |
| commit | tracker | 0 | – | 0.2 s | |

**Text stages ≈ 3–4 min · images ≈ 25–40 min · render ≈ 5–8 min → ≈ 35–50 min per run.**

Two things to be clear about:

1. Before the per-angle filename fix only the *first* angle's 6–7 images were generated; the other three
   angles silently reused them. The honest cost of 4 angles with correct images is ~3.5× the old Gemini
   time. The old "~18–28 min" was partly buying speed with wrong pictures.
2. Repairs are a long tail: each round = writer (1) + screen (2–8) + judge (1–2) serial ≈ 60–90 s, and the
   QA repair round adds another. On a bad day the text stages double.

---

## 2. LLM transport — affects every text stage

| id | lever | saves | quality risk | effort | verify |
|---|---|---|---|---|---|
| **A1** | Call the model through the Anthropic SDK (`AnthropicBackend` in `flow/llm.py`, already written) instead of spawning `claude -p` | boot × depth ≈ 2–3 s × ~20 = **40–60 s** per run, more with repairs; also removes process-spawn jitter | none (same model, explicit `max_tokens`/temperature) | low | `qualify_reviewers.py` TPR/FPR unchanged per prompt hash |
| | **Cost caveat:** `claude -p` bills to the Claude Code subscription; the SDK bills per token. ~110 calls × ~6 k tokens ≈ 0.7 M tokens/day. Decide on cost, not speed. | | | | |
| **A2** | If the CLI stays: measure boot (`time claude -p "ok"`). If MCP servers / hooks are configured they load on every call — run the pipeline with a minimal config (`--strict-mcp-config --mcp-config` with an empty server list, no tools) *(verify flags against your CLI version)* | up to most of the boot cost | none | low | same |
| **A3** | Route mechanical roles to a faster model: claim extraction (split text into atomic claims) and, possibly, the pairwise audience personas → Haiku-class; keep writers, Fidelity Judge, Red Team, lenses on the strong model. `reviewers.json` already names every role; add `model` per role | extraction is 43 of 106 calls; Haiku-class ≈ 2–3× faster → screen depth time −40–60 % | **low for extraction** (mechanical) · **medium for personas** (taste) · do **not** route judges | low | **you already own the harness**: `qualify_reviewers.py` + `run_golden_set.py` measure TPR/FPR per prompt hash; any routed role must re-qualify |
| **A4** | Concurrency 8 → 12–16 once the provider is the limit (stub shows `max in-flight = 8` saturated) | only where nodes are wider than 8 (screen, pairwise) | none | trivial | watch 429s in telemetry |

---

## 3. Text stages, node by node

### lock (depth 6–9)
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| B1 | Run `application_lens` ‖ `anchor_entailed` (both need only the synthesis) | 1 × L | none | low |
| B2 | Philologist gate ‖ lens statements (lenses currently wait for the chosen literal translation) | 1 × L | **medium** — lenses would see the pre-philology literal; only safe if `build_verse_context` gives lenses the *sources*, not the literal (it gives both) | low |
| B3 | Lock is already skipped on re-runs by fingerprint (`sourceHash`). Multi-verse units (`verse-units.json`) lock once per unit head — confirm the tracker always runs the head, so the lock is never recomputed for members | 50–90 s on unit members | none | check only |

### generate (depth 3 → 1)
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| C1 | Remove `MAX_CONCURRENT = 3` inside `generate_text_variants`; the global semaphore governs | 2 × L ≈ 15–20 s | none | trivial |
| C2 | Generate 1–2 **spare** variants (8–9 instead of 7) so a vetoed/rejected one rarely triggers a repair round; select from survivors | removes most repair tails (60–90 s each) | none for fidelity (more candidates, same gates); +15 % tokens | low |

### screen (56 calls, depth 8 → 2)
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| **D1** | Inside `run_entailment`: extract claims for the 6 fields **in parallel**, then scriptural ‖ applicative judges | depth 8 → 2: **≈ 45 s** | none — identical prompts | low (make `run_entailment` async or use a thread pool inside) |
| D2 | One extraction call per variant returning claims tagged by field (6 → 1 call) | 56 → 21 calls; fewer repeated preambles; depth 3 → 2 | **low-medium**: the model sees all fields at once; schema must carry `field` per claim; golden-set screen layer must match | low | 
| D3 | In repair rounds, re-extract only fields whose text changed (per-field hash) | 3–5 calls per repaired variant | none | low |
| D4 | If lint alone already puts a variant at `reject` (issues > `screenRepairableIssues`), skip entailment — it is regenerated regardless | 2–8 calls per reject | none | trivial |

### review (34 calls, depth 3)
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| E1 | Pairwise budget: 20 calls at width 20 is already 1 × L with concurrency ≥ 20 (A4); otherwise 3 × L | ≤ 2 × L | none | config |
| E2 | Replace pairwise with 2 listwise ranking calls (one per persona, randomised order) | 18 calls, ~tokens −80 % | **medium** — listwise is more position-biased; rank decides *which* eligible variant is picked, never fidelity, so the risk is taste, and you can A/B it against pairwise on past runs | low |
| E3 | Pipeline per variant: judge a variant the moment it passes the screen instead of waiting for the slowest variant's repair | hides the repair tail (≈ 60 s when it happens) | none | medium (dynamic tasks in the node) |

### repairs (long tail)
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| F1 | C2 (spares) + D3 + E3 together make a repair cost ≈ 2 × L instead of ≈ 8 × L | 40–70 s per round | none | — |
| F2 | Repair-feedback quality: the writer receives only the top 12 notes; include the *quoted* sentence that drove the judge so the second attempt lands — fewer second rounds | avoids a whole round | none | low |

### Text stages after Tier-0/1 levers: **≈ 1.5–2 min** (lock 5 × L, generate 1 × L, screen 2 × L, review 3 × L, visual editor 1 × L ≈ 12 × L + CPU).

---

## 4. Images — the dominant stage (sequential by decision)

Per image today (`generate_daily_images.generate_image_once` + `generate_clean_image`):

```
goto new chat ~2 s · wait input ≤30 s · [upload reference ~5–8 s] · inject+send ~1 s
poll every 5 s until <img> (model 30–90 s, +2.5 s avg quantisation, +3 s extra sleep in one branch)
download + upscale ~2 s · watermark detect 1–3 s · [remove 2 passes ~5 s] · DELAY 4 s
× (1 + r) regenerations
```

### 4.1 The decision that matters: how many images do we actually need?
Today's selection renders **4 angles × 6–7 images**, but the channel posts **1–2 reels/day** ("optimized
for 1–2 final versions"). Generating full image sets for angles that are never posted is where most of the
25–40 min goes.

| id | option | images | saves | quality risk |
|---|---|---|---|---|
| **I1a** | Generate images only for the **top-K by rankScore** (K = 1 or 2); the other selected angles get story/cover PNGs from library images so you can still compare text | 22 → 6–12 | **50–75 %** of the stage | none for the posted reel; you lose full previews of the non-posted angles |
| I1b | Generate all angles but **in rank order**, and let `render` start per angle (see I2) so the best reel is ready first; stop early if you are happy | same total, much earlier first result | none |
| I1c | Share the **apply_today** visual across angles (the text differs, the visual is "the moment of action") | −3 images | low-medium: the apply slide would not reflect the angle's scenario |
| I1d | English slide: 1 image + Ken Burns instead of 2–3 crossfading images | −4 to −8 images | **medium**: the english slide is 10–16 s; variety is part of its design |
| **I1e** | **Library-first for the stanza/speaker slide**: the curated library (578 images, Krishna/Arjuna by mood) serves the scriptural slide; Gemini only paints the scene/daily-life/hook images | −1 per angle (−4) and removes the slide most exposed to iconography errors | arguably *raises* quality/consistency; fewer `qa_image_experts` flags | 

### 4.2 Per-image mechanics (no product change)
| id | lever | saves / image | risk | effort |
|---|---|---|---|---|
| **I2** | **Render per angle as soon as that angle's images are done** (DAG fan-out by angle: `images[a] → render[a]`). Gemini is network-wait, Remotion is CPU — they overlap perfectly. Total ≈ images + render of the *last* angle instead of images + render of all | **≈ 4–6 min per run** | none | medium (per-angle nodes) |
| I3 | Poll every 2 s instead of 5 s; drop the extra `sleep(3)` before the late re-check | ≈ 3–4 s | none | trivial |
| I4 | Reference-image upload only for iconography-bearing slides (speaker/stanza); skip for modern/daily-life scenes | 5–8 s on ~60 % of images ≈ 1–2 min/run | low-medium: style consistency of scenes; the visual editor's continuity note still applies | low |
| I5 | Put "no text, no logos, no watermark" in every first prompt (now only on retries) | lowers **r** → each avoided regeneration saves a full G | none | trivial |
| I6 | Skip `upscale_to_instagram` when the download is already ≥ 1080 px | ~1 s | none | trivial |
| I7 | Move watermark detection/removal off the critical path: start the next image's chat while the previous image is checked in a thread (no second tab; same single generation at a time) | 2–8 s | none | low |
| I8 | Keep `DELAY_BETWEEN_IMAGES = 4 s` — it is the rate-limit courtesy that keeps the single tab alive | – | – | – |

### 4.3 A faster *provider*, still sequential
| id | lever | saves | risk | effort |
|---|---|---|---|---|
| **I9** | `google-genai` **API** as the first provider (`GEMINI_API_KEY`; AI Studio has a rate-limited free tier for the image models — verify current quota/model id), web UI as fallback when quota is exhausted, library as last resort. One request at a time, no DOM waits, returns in ~10–20 s, **no visible watermark** (SynthID only) → the detect/remove/regenerate loop disappears on that path | per image G ≈ 75 s → ≈ 15 s: with 22 images ≈ **20 min**; even covering half the images with quota saves ~10 min | low: same model family; check a day of outputs side by side | low (provider class ~60 lines; the node already has the fallback order) |

### Images after Tier-0 (I2, I3, I5, I6, I7) with all 4 angles: ≈ 22 × 65 s ≈ **24 min**, render hidden.
### With I1a (K = 2): ≈ **12 min**. With I9 and quota for the day: ≈ **6 min**.

---

## 5. Render and the rest

| id | lever | saves | risk | effort |
|---|---|---|---|---|
| **J1** | Bundle once (implemented in `flow/render.py`; verify on your machine) | (4N−1) × B ≈ 5–10 min of work that also thrashed the CPU | none | done |
| J2 | Tune `slots × remotion --concurrency ≈ cores`; on an 8-core box 2 slots × 4 tabs | avoids oversubscription; 10–30 % | none | config |
| J3 | Stills through one browser (Node API `renderStill` with a shared `browserInstance`, or `npx remotion still` for the 3 stills of an angle back-to-back in one slot) | 12 × Chrome launch ≈ 30–45 s | none | low-medium |
| J4 | Reel only for the angles you will post; stills for all (ties to I1a) | 2–3 × Rr ≈ 2–4 min | none | config |
| J5 | Remotion `--concurrency` per render = half the cores; `--image-format jpeg` (default) — no change to `--crf` | – | quality-neutral only if unchanged | – |
| K1 | Stage subprocesses (`fetch`, `strategy`×3, `qa_content`, `image_prompts`, `captions`, `qa_render`): ~0.3–1 s each. Importing them (Phase 2) is maintainability, not speed | ≈ 3 s | none | medium |
| K2 | Test suite: 11 min 43 s with a zero-latency stub because every test shells through the chain. Phase 2 (stages as functions) lets tests call functions in-process; mark the LLM-chain tests `slow` | dev time, not run time | none | medium |

---

## 6. Decision list

**Tier 0 — zero quality impact, small effort (propose to do first)**
C1 generate concurrency · **D1** screen fan-out inside a variant · D3 re-extract only changed fields ·
D4 skip entailment on lint-reject · B1 lock parallel tail · A4 concurrency · I3 poll interval ·
I5 first-prompt watermark guard · I6 skip needless upscale · I7 check off critical path · J2/J3 render slots & stills ·
**I2** render per angle behind images (medium effort, largest zero-risk win).
*Expected: text 3–4 min → ≈ 2 min; render hidden (−4–6 min); images −2–3 min.*

**Tier 1 — verifiable with the harness you already have (`qualify_reviewers.py`, `run_golden_set.py`)**
**A1/A2** SDK or trimmed CLI boot (decide on cost model) · **A3** model routing for claim extraction ·
D2 one extraction call per variant · C2 spare variants · E3 per-variant pipelining · F2 sharper repair feedback.
*Expected: text ≈ 1.5 min, repairs ≈ 2 × L.*

**Tier 2 — product decisions (quality trade-offs or scope), your call**
**I1a** images only for top-K angles · **I1e** library-first for the stanza/speaker slide · **I9** Gemini API
provider first, web fallback · I4 reference images only where iconography matters · E2 listwise ranking ·
I1c/I1d fewer images per reel.

### Projected run time (4 angles unless stated)

| configuration | text | images | render | total |
|---|---|---|---|---|
| today (after the per-angle fix) | 3–4 min | 25–40 min | 5–8 min | **35–50 min** |
| Tier 0 | ≈ 2 min | ≈ 24 min | hidden (+1.5 min last angle) | **≈ 27 min** |
| Tier 0 + 1 | ≈ 1.5 min | ≈ 24 min | hidden | **≈ 26 min** |
| + I1a (K = 2) | ≈ 1.5 min | ≈ 12 min | hidden | **≈ 14 min** |
| + I1e (library stanza) | ≈ 1.5 min | ≈ 10 min | hidden | **≈ 12 min** |
| + I9 (API quota for the day) | ≈ 1.5 min | ≈ 4–6 min | hidden | **≈ 7–9 min** |

Images are the stage to decide on; everything else is engineering.

---

## 7. Quality guardrails for any of the above

* Text: every routed/merged prompt gets a new prompt hash → `qualify_reviewers.py` must pass for that hash
  before the role may gate (already enforced by `is_qualified`). Run `run_golden_set.py --gate
  --controversial-only` before and after; TPR/FPR must not regress.
* Images: keep `qa_image_experts.py` context generation for a week of side-by-side (web vs API, reference vs
  none, library vs generated stanza) before switching defaults.
* Render: `qa_render.py` (dimensions, duration, certificate, imageSet) is advisory today; make it a gate once
  it has run clean for a week.
* Telemetry to add before tuning: per-image timings in `generate_daily_images.py` (`generated_in`, `attempts`,
  `watermark`), and per-tag latency histogram in `AsyncLLM` (calls and seconds are there; add p50/p95).


---

## 8. Implementation status

| id | lever | status |
|---|---|---|
| A1 | Anthropic SDK backend | **done, opt-in**: `GITA_LLM_BACKEND=anthropic` (+ `ANTHROPIC_API_KEY`, `GITA_MODEL`, `GITA_JUDGE_MODEL`). Default stays the CLI because of the cost model. |
| A2 | trim CLI boot | not code: measure `time claude -p ok`; run with a minimal MCP config if servers are configured |
| A3 | model routing per role | **done, off by default**: `reviewers.json → models.{extraction, angle_fit, pairwise}` or `GITA_MODEL_EXTRACTION=…`; any routed role must re-qualify |
| A4 | concurrency 12 | **done** (`--concurrency`, default 12) |
| B1 | application lens ‖ anchor check | **done** (`lock_verse_meaning.try_mode`) |
| B2 | philologist ‖ lenses | **not done** (medium risk: lenses would see the pre-philology literal) |
| C1 | writer concurrency | **done** (`GITA_WRITER_CONCURRENCY`, default 12; global semaphore governs) |
| C2 | spare variants | **not needed**: 7 candidates for 2 slots is already ample spare |
| D1 | judges in parallel inside a variant | **done** (`run_entailment`) |
| D2 | one extraction call per variant | **done, default on** (`GITA_ENTAILMENT_BATCH=0` restores per-field). Changes the entailment prompt hash → re-run `qualify_reviewers.py` with the real model before the first enforcing run. |
| D3 | re-extract only changed fields | **done** (`screen.claimCache` per field hash) |
| D4 | skip entailment on lint reject | **done** (`screen_one`) |
| E1 | pairwise width | covered by A4 |
| E2 | listwise ranking | **not done** (taste risk; pairwise kept). Cost is 20 calls at depth 1. |
| E3 | judge while repairs regenerate | **done** (`_screen_loop(judge_early=True)`) |
| F2 | sharper repair feedback | feedback already quotes the driving sentence; unchanged |
| **I1a** | images only for top-K angles | **done: K = 2 by default** (`reviewers.json selection.top`, `--top`). The **Angle Fit judge** (`select_angles.py`, role `angle_fit`) scores every eligible variant for fit to the verse; code picks top-K by (verse_fit, rankScore); hazard verses / conservative locks need fit ≥ 3 outside the conservative angles. Decision recorded in `text-variants.json["selection"]`. |
| I1b | best angle first | **done** (`assets` produces angles in selection order) |
| I1c/I1d | fewer images per reel | **not done** (product trade-off; revisit after measuring) |
| **I1e** | library-first stanza/speaker | **done** (`GITA_LIBRARY_FIRST_SLIDES=stanza,speaker`; empty to disable). No-op until `library/` is present. |
| **I2** | render per angle behind images | **done** (`assets` node: `images[a]` sequential → `render_angle(a)` as a task) |
| I3 | poll 2 s | **done** |
| I4 | reference upload only where iconography matters | **not done** (style-consistency risk; flag for review) |
| I5 | clean-image guard on first prompt | **done** (`CLEAN_SUFFIX`; API providers include it too) |
| I6 | skip needless upscale | **not done** (`upscale_to_instagram` lives in the missing `generate_images_gemini_web.py`) |
| I7 | watermark check off the critical path | **not done** (small gain, touches the browser loop) |
| **I9** | direct API providers before the browser | **done**: `image_providers.py` — Gemini API, Cloudflare Workers AI, Pollinations (opt-in); daily caps; ledger; browser launched lazily only if something is left. See IMAGE-PROVIDERS.md. |
| J1 | bundle once | per angle now (needed for I2): 2 bundles for 2 angles, the second overlapped with image generation |
| J2 | slots / concurrency | **done** (`GITA_RENDER_SLOTS`, `GITA_REMOTION_CONCURRENCY`) |
| J3 | stills via one browser | **not done** (needs the Node API) |
| J4 | reel only for posting angles | subsumed by K = 2 |
| K1/K2 | Phase-2 imports, test speed | not done (maintainability) |

Measured with the stub (text chain, 7 variants): **LLM calls 106 → 80**, wall 9–10 s → 5.6 s; image prompts
25 → 12 (2 angles), of which ~2 library-first and the rest via API quota before any browser is opened.


---

## 9. After the images: render and QA (proposals for review)

What happens after `assets` today, and where the time goes:

| step | kind | time today | notes |
|---|---|---|---|
| bundle (per angle) | CPU | 20–60 s first, ~5–15 s warm (webpack cache) **+ copying `remotion-template/public/`** | if the 560 MB `library/` sits under `public/`, every bundle copies it — check `du -sh remotion-template/public` |
| reel render (1080×1920, 30 fps, ~25 s = 750 frames) | CPU/Chrome | 40–120 s | per-frame cost is dominated by full-frame CSS filters (sepia+saturate+brightness+hue-rotate) on a transformed image, **animated film grain**, vignette, ambient gradient, 10 motes, light-leak transitions |
| 3 stills (story, teaser, cover) | Chrome | 3 × 5–8 s | each `npx remotion still` boots Node + Chrome and loads the bundle |
| h264 encode | CPU | 10–20 % of render | crf 18 default |
| `qa_render.py` | deterministic | 5 s | |
| `qa_image_experts.py` → **manual** vision review in Claude Code | human/agent | **5–15 min** | the real post-image cost |
| `final_cut_review.py` | LLM (missing) | 2–3 min | redundant with Fidelity Judge + Angle Fit |
| `pre_post_check.py` | deterministic | 5 s | |
| watching both reels before posting | human | 2–5 min | |

### Render levers
| id | lever | saves | quality risk | effort |
|---|---|---|---|---|
| **R1** | **Node-API renderer per angle** (`@remotion/bundler` + `@remotion/renderer`: `bundle()` once, `renderMedia()` + 3 × `renderStill()` on one `openBrowser()`), called once per angle by `flow/render.py` instead of 4 CLI invocations | 3 Node+Chrome boots + 3 bundle loads ≈ **20–40 s / angle**; same browser pool for all four outputs | none | medium (one ~80-line `render-angle.mjs`) |
| **R2** | **Keep `public/` minimal**: copy only the current verse's images (`public/library/generated/<verse>/`), purge older verses; never have `library/` under `public/` | if the library is in there: **minutes per bundle**; otherwise seconds | none | low |
| **R3** | **Right-size images before render**: the Gemini web path upscales ("upscale_to_instagram"); decode cost per frame scales with source pixels. Store render copies at exactly 1080×1920 (or 1296×2304 for Ken Burns headroom) | 10–30 % of frame time | none visible (Ken Burns max zoom ≈ 1.1–1.2×) | low |
| **R4** | **Film grain as a pre-rendered tile**: `FILM_GRAIN.animate: true` re-rasterises noise every frame (an SVG `feTurbulence`/canvas noise is the single most expensive thing Chrome does per frame). Use a 512² tileable grain PNG, `background-repeat`, offset by a per-frame pseudo-random translate | often **30–50 % of frame time** | none at 7 % opacity after IG re-encoding | low |
| R5 | Colour grade via a blended overlay (semi-transparent warm gradient with `mix-blend-mode`) instead of a 4-function `filter` on the full-frame image; keep one combined `filter` string where a filter is kept | 10–20 % | near-identical look; A/B one reel | low |
| R6 | Remotion settings: `--concurrency` = cores (not cores/2) when RAM allows; `--x264-preset fast`/`veryfast`; `--crf 20` (IG re-encodes at far lower bitrate anyway); `--jpeg-quality 85` | 10–25 % | imperceptible after Instagram's re-encode; compare one reel | config |
| R7 | Render QA per angle **as soon as that angle's render finishes** (inside `render_angle`), not after both | hides QA behind the other angle's render | none | low |
| R8 | Proof render for iteration only: `--scale 0.5 --every-nth-frame 2` when you are tweaking the template, never for the posted file | dev time | – | config |

### QA levers
| id | lever | saves | quality risk | effort |
|---|---|---|---|---|
| **Q1** | **Automated image review before render, off the critical path**: as each image lands, a vision LLM call (Anthropic SDK image block, or `claude -p` reading the file) judges it against the brief `qa_image_experts.py` already prepares (slide expectation, on-screen text, iconography rules) + deterministic checks (dimensions, luminance under the text area, watermark). A failing image is regenerated *before* render instead of re-rendering afterwards. Runs while the next image generates → **~0 critical-path time**; replaces the 5–15 min manual review | **5–15 min of human time per run** | equal or better: every image is reviewed, consistently, against the same rules; keep a weekly spot check | medium |
| **Q2** | **Contact sheet instead of watching reels**: `ffmpeg select + tile` → one 2×4 JPEG per reel (frame at each slide start + mid-slide). One vision LLM call checks legibility/overlap/cut-off text; you glance at one image per reel instead of 25 s of video | 2–5 min human time; ~5 s compute | low: motion problems (transition glitches) are not visible on stills — keep `qa_render` duration/size checks and watch the reel once a week | low |
| Q3 | Merge `pre_post_check.py` into `qa_render.py` (one deterministic pass, per angle) | 1 step | none | low |
| Q4 | Retire `final_cut_review` (missing anyway): its questions (arc coherence, readability) are covered by Fidelity Judge + Angle Fit + Q2 | 2–3 min | none — it never gated | none |
| Q5 | **One review page per run**: `output/{ch}/{vs}/review.html` with both contact sheets, stills, captions and the Angle Fit reasons side by side → a single go/no-go | human minutes | none | low |

### Expected post-image critical path (2 angles)
today ≈ bundle + reel + 3 stills for the last angle (2–4 min) + manual image review (5–15 min) + watching (2–5 min) ≈ **10–25 min**
with R1–R4 + Q1–Q2 ≈ last angle render 1–2 min + contact-sheet glance 1 min ≈ **2–3 min**, with image review already done during generation.

### Per-run time breakdown — now recorded
`python3 scripts/daily_pipeline.py --report [N]` prints the last N runs: phases (text / visual prep / assets / qa),
every node, per-angle image and render seconds, per-image provider + seconds, LLM calls by role.
Source: `output/run-history.jsonl` (appended at the end of every run) and `images/.timings.jsonl`.


### §9 implementation status (this change set)

| id | status |
|---|---|
| R1 | **done**: `remotion-template/scripts/render-angle.mjs` (Node API: one bundle, one browser for reel + 3 stills); `flow/render.py` uses it, falls back to the CLI if `@remotion/bundler`/`@remotion/renderer` are not installed (`npm i -D @remotion/bundler @remotion/renderer` at the same version as `remotion`). Verified here only up to the fallback chain — no Remotion in the sandbox. |
| R2 | **done**: per-angle minimal public dir `{angle}/.public/` (this angle's images + grain tile + non-library public assets). Nothing else is bundled. |
| R3 | **done**: render copies downscaled to longest side ≤ `GITA_RENDER_MAX_SIDE` (2304 → 1296×2304 for Ken Burns headroom); originals untouched. |
| R4 | **done**: `FilmGrainOverlayTiled.tsx` (pre-rendered 512² tile, per-frame offset) wired into `GitaVerseDaily.tsx`; tile generated by `scripts/make_grain_tile.py` into the public dir automatically. Your original `FilmGrainOverlay.tsx` is untouched — revert the import to compare. |
| R5 | not done (touches `KenBurnsImage`/`SlideRenderer`, not in the snapshot) |
| R6 | **done**: `--concurrency` = cores, `--crf 20`, `--x264-preset fast`, `--jpeg-quality 85` (env: `GITA_REMOTION_CONCURRENCY`, `GITA_RENDER_CRF`, `GITA_X264_PRESET`, `GITA_JPEG_QUALITY`) |
| R7 | **done**: `qa_render.py --angle` runs inside `render_angle` right after each render |
| R8 | config only (`--scale` is a flag of render-angle.mjs) |
| Q1 | **done**: `scripts/qa_image_vision.py` — deterministic checks + one vision call per image (fanned out), per angle, right after that angle's images and **while the next angle generates**; rejected images are regenerated once with the reviewer's `avoid` note (`generate_daily_images.py --only …`); still-rejected → advisory warning. `--no-vision-qa` / `GITA_IMAGE_VISION_QA=0` for deterministic only. |
| Q2 | **done**: `qa_render.py` builds `{angle}/contact-sheet.jpg` (ffmpeg, 8 frames 4×2) and one vision call judges legibility/overlap/blank frames; failure = render QA issue. |
| Q3 | **done**: `pre_post_check.run_all_checks_verse` is part of `qa_render.py` |
| Q4 | done by omission: `final_cut_review` is not in the DAG |
| Q5 | **done**: `scripts/build_review_page.py` → `output/{ch}/{vs}/review.html` (angle fit table, reel, contact sheet, stills, caption, image QA + render QA per angle), built by the `qa_render` node |
| telemetry | `assets` records per-angle images / image_qa / render seconds; `render-angle.mjs` prints `RENDER_TIMINGS` (bundle, reel, stills) into `logs/render-node-{angle}.log`; `--report` shows them |

Vision calls use the LLM backend: SDK → image content blocks; CLI → `claude -p --allowedTools Read` with the file
paths in the prompt (`GITA_CLI_VISION_FLAGS` to adjust). The test stub answers both prompts.
