# GitaIRL — End-to-end verification report

Date: 2026-10-30 · Sandbox: 4 vCPU Linux, Python 3.12, ffmpeg 6 · No network, no Claude CLI, no Gemini,
no Remotion packages. Everything below was run with the project's stub LLM (`tests/stub_claude.py`), the
**local placeholder image provider** (`GITA_IMAGE_PROVIDERS=local`) and the **ffmpeg preview renderer**
(`GITA_RENDER_MODE=ffmpeg`). Both offline paths are explicit opt-ins added for CI/sandbox use and are labelled as
such in the artifacts (`render-mode.json`, render-QA warning "PREVIEW RENDER — do not post").

---

## 1. Synchronous `subprocess.run` audit — what was refactored and what remains

**Before** (`scripts/archive/daily_pipeline_v2_steps.py` + stage scripts, baseline commit `aa0d779`):
every stage was `subprocess.run(capture_output=True)` with a 1200 s timeout; stages shelled into other
stages (3 levels deep); every LLM call was `subprocess.run(["claude","-p",prompt])`; 106 LLM spawns per verse,
~100 strictly serial; `ThreadPoolExecutor` over Playwright sync pages; `&`+`wait` in bash for 16 Remotion
processes.

**After** — one process, one event loop (`scripts/flow/`):

| call site | was | now | status |
|---|---|---|---|
| orchestrator → stages | 14 × `subprocess.run`, blocking | `asyncio.create_subprocess_exec` (`_script`), awaited, full output to `logs/*.log`; stages with importable functions (lock, generate, screen, review, select, visual editor, image QA, render QA) run in-process | **done** |
| LLM calls (all stages) | `subprocess.run` per call, unbounded, serial inside stages | one `AsyncLLM` (semaphore 12, budget, telemetry by role); legacy modules routed through the sync bridge; fan-out inside screen/review/select/lock | **done** |
| vision calls (image QA, contact sheet) | new in this pass; first version bypassed the bridge | routed through the bridge (`vision_json`), same semaphore/telemetry (`image_qa`, `sheet_qa` tags) | **done** |
| repair loops | 3 copies, each re-spawning `generate_text_variants.py` → `screen_variants.py` → `review_variants.py` | 1 in-process helper (`_regenerate_fresh` / `_screen_loop` / `_judge`) | **done** |
| Remotion | `render_all_versions.sh`: 16 background `npx`, exit 0 on failure | per angle: Node-API script (1 bundle, 1 browser) or CLI fallback, awaited, exit codes honoured, bounded slots | **done** (Node path unverified here — no Remotion in sandbox) |
| Gemini web | `ThreadPoolExecutor` over sync Playwright pages (not thread-safe) | single tab, sequential by decision, invoked per angle as an async subprocess so render/QA of the previous angle overlap | **done** |

Remaining synchronous calls (all intentional):

| file:line | call | why it is fine |
|---|---|---|
| `llm.py:73/157` | `claude -p` / vision via `subprocess.run` | only when a stage script runs **standalone** (outside the DAG); under the DAG the bridge replaces these |
| `flow/llm.py:_sync_complete` | direct call | only if a legacy module issues a sync LLM call **on the main loop thread**; telemetry tags it `(sync)`; the e2e run shows **0** such calls |
| `qa_render.py`, `pre_post_check.py` | `ffprobe`/`ffmpeg` | 1–5 s leaf tools inside an `asyncio.to_thread` / async subprocess |
| `fidelity.py:499` | `git rev-parse` | 5 ms, certificate provenance |
| `screen_variants.py:82` | `generate_text_variants.py` | standalone `--repair` CLI path only; the DAG uses `_screen_loop` |
| `flow/pipeline.py:establish_identity` | one fetch before the loop starts | 0.3 s, needed to know the verse dir before the DAG exists |
| `smoke_test.py`, `tests/conftest.py` | test tooling | — |

Stages still invoked as (async) subprocesses, with their measured cost in the e2e run: fetch 0.9 s,
strategy×3 0.5 s, qa_content 0.4 s, image_prompts 0.2 s, captions 0.2 s, present_variants (interactive only),
track_user_preferences 0.1 s, generate_daily_images (by design), weekly_consistency 0.3 s. Total ≈ 3 s; converting
them to imports is maintainability (Phase 2), not speed.

---

## 2. End-to-end run — BG 2.47, two angles, reels generated

`python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto` (offline overrides as above):

```
OK  fetch 0.9s · preflight 0.7s · lock 2.7s (locked, 3/3) · strategy 0.5s · generate 0.7s (7 variants)
OK  screen 2.5s (7/7 pass, judged during screening) · review 1.5s (7 eligible) 
OK  select 0.4s  → Angle Fit: self-awareness fit=4, teaching-devotion fit=4 (top 2 of 7)
OK  qa_content 0.4s (2 certified) · captions 0.2s · image_prompts 0.2s (12 prompts) · visual_editor 0.2s
OK  assets 69–115s: 11 images (12 prompts, 1 deduped) · image QA 12/12 pass · 2 reels rendered · render QA 2/2 pass
OK  qa_render → review.html · commit (tracker untouched: explicit verse)
TOTAL 73–125 s · LLM calls 94 · failures 0 · max in-flight 12
```

Artifacts per angle (`output/2/47/{angle}/`): `gita-irl-final.mp4` (h264, 1080×1920, 30 fps, 20.4 s / 21.1 s,
muted), `gita-story.png`, `gita-story-teaser.png`, `cover.png` (1080×1080), `contact-sheet.jpg`, `image-qa.json`,
`qa-certificate.json`, `render-mode.json`; verse level: `review.html`, `render-qa.json`, `flow-manifest.json`,
`run-history.jsonl`, `logs/`.

Time split of that run: text chain **3–4 s**, visual prep **<1 s**, assets **69–115 s** — of which the ffmpeg
*preview* encode is 52–88 s per angle on this 4-vCPU box (two angles encoding concurrently). That number is the
sandbox's stand-in for Remotion, not a measurement of the production renderer.

Resume check: an immediate second run → **15 nodes skipped, 1 ran (advisory preflight), 0 LLM calls, 0 s.**

---

## 3. Did we reduce the time? Measurements

### 3.1 Text chain: original snapshot vs DAG, same stub, same verse, fresh state (3 runs each)

| | LLM process spawns | wall (stub, ~0.1 s/call) | wall at simulated **0.5 s/call** latency |
|---|---|---|---|
| original (`aa0d779`) | **106** | 12–27 s (high variance) | **68–70 s** |
| DAG (this tree) | **80** (−26; +7 angle-fit, +4 visual editor that previously never ran) | 5–8 s | **12.6–13.2 s** |

The latency-scaled number is the meaningful one: wall ≈ serial depth × latency, so **serial depth dropped from
≈ 118 to ≈ 16 LLM round-trips (≈ 5.3×)**. At a real `claude -p` latency of ~8 s that is ≈ 15 min → ≈ 2.5 min
for the text chain. Gains come from: batched claim extraction (56 → 21 calls), judges running during screening,
parallel pairwise/angle-fit/visual-editor, lock tail in parallel, writer concurrency.

### 3.2 Images: scope and path
4 angles → **2 angles** (Angle Fit judge), 25 prompts → **12** (11 after dedupe, stanza slide library-first when a
library exists). Providers before the browser: Gemini API (iconography slides) / Cloudflare SDXL-lightning 9:16
(modern scenes), daily caps, lazy browser launch. In the sandbox the local provider took ~1 s/image; with real
providers expect ~10–20 s/image (API) vs 60–100 s (web).

### 3.3 Render + QA (structure verified, production timing not measurable here)
Per angle, pipelined behind the next angle's images: image QA (12 vision calls fanned out) → render → render QA.
Production path = Node API renderer (1 bundle, 1 browser, minimal right-sized public dir, pre-rendered grain tile,
crf 20 / x264 fast / cores concurrency). The manual image review and reel-watching are replaced by automated
vision QA + a contact sheet + `review.html`.

### 3.4 Test suite as a proxy for process overhead
11 min 43 s (first session) → **3 min 25 s** for a larger suite (107 vs 87 tests) — the same subprocess chains,
fewer LLM spawns.

---

## 4. Regression results (all green)

| check | result |
|---|---|
| `pytest tests` | **107 passed** (87 original + 20 new: scheduler, selection, providers, assets pipeline) |
| `scripts/run_verification.sh` — reviewer qualification | entailment / fidelity_judge / red_team / philologist **TPR 1.00, FPR 0.00** on the golden set (new entailment prompt hash `9dc6419c63d8a1a7`) |
| golden set, screen layer | 25 verses, **0 unexpected verdicts** |
| golden set, gate layer (controversial) | 19 verses, **0 unexpected verdicts** |
| dataset normalisation | OK |
| smoke test | 19 passed, 0 failed, 8 skipped (scripts absent from the snapshot) |
| `scripts/verify_local.sh` | e2e + artifacts + resume + report + unit tests: **OK** |

Bugs found and fixed *by* these runs (not by review): cancellation not propagating through advisory nodes;
`select`/`commit` re-running on no-change re-runs; vision calls bypassing the LLM bridge; `hashlib` import;
`lock` fingerprint self-invalidating.

---

## 5. Not verifiable in this sandbox — verify on your machine first

1. **Remotion Node-API renderer** (`remotion-template/scripts/render-angle.mjs`): needs `npm i -D @remotion/bundler
   @remotion/renderer` at your `remotion` version; falls back to the CLI automatically. Run one angle and compare the
   mp4 with your previous output (grain tile vs procedural grain, crf 20).
2. **Gemini API / Cloudflare providers** against live endpoints (model ids and free-tier quotas change; the code
   tolerates 400/404/429 and falls through).
3. **`claude -p` vision** for image QA: the CLI must be allowed to read files (`GITA_CLI_VISION_FLAGS`, default
   `--allowedTools Read`); or use `GITA_LLM_BACKEND=anthropic`.
4. **Re-qualify** gate roles with the real model (`scripts/qualify_reviewers.py`) — the entailment prompt changed.
5. Restore from your working copy: `generate_images_gemini_web.py`, `reference_image_map.json`, `library/`,
   Remotion `package.json`/`index.ts`/components.

---

## 6. Commands to verify locally

```bash
# ── A. Offline, reproduces this report (python3 + ffmpeg only; ~3 min) ───────────────────────────────
bash scripts/verify_local.sh                 # e2e BG 2.47 → artifacts, resume check, --report, unit tests
bash scripts/verify_local.sh --bench         # + original-vs-DAG depth benchmark (needs git history)
bash scripts/verify_local.sh --full          # + full pytest + run_verification.sh (golden set, smoke)   ~10 min
open /tmp/gita-verify/output/2/47/review.html          # (xdg-open on Linux) reels, contact sheets, QA, captions

# ── B. Individual pieces ──────────────────────────────────────────────────────────────────────────────
python3 -m pytest tests -q                                  # 107 tests
python3 -m pytest tests/test_flow_dag.py tests/test_select_angles.py tests/test_image_providers.py -q --noconftest
bash scripts/run_verification.sh                            # qualification + golden set + tests + smoke → reports/
python3 scripts/daily_pipeline.py --graph                   # DAG as mermaid
python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto --dry-run
python3 scripts/daily_pipeline.py --report 10               # time breakdown of the last runs
python3 scripts/image_providers.py                          # provider quota status for today
grep -n "subprocess\.run" scripts/*.py scripts/flow/*.py    # the remaining sync calls listed in §1

# ── C. Real run (after §5) ────────────────────────────────────────────────────────────────────────────
export GEMINI_API_KEY=...  CF_ACCOUNT_ID=...  CF_API_TOKEN=...
cd remotion-template && npm i -D @remotion/bundler @remotion/renderer && cd ..
python3 scripts/qualify_reviewers.py                        # real model; gates will not gate until this passes
python3 scripts/daily_pipeline.py --auto                    # today's verse, 2 angles
python3 scripts/daily_pipeline.py --report                  # real per-stage numbers (replace the estimates)
GITA_RENDER_LEGACY=1 python3 scripts/daily_pipeline.py --auto --force-node assets    # compare with the old renderer
```
