# GitaIRL — Architecture & Performance Audit: execution model

Scope: how the pipeline *executes* — process model, concurrency, data flow between stages, failure
semantics — across text generation, image generation, rendering and QA. The content-level design
(which LLM roles exist, fidelity gates) is well documented in `DESIGN-REVIEW-CHAIN-V3.md` and is **not**
re-audited here; this document is about the machinery those roles run on.

Method: static read of all 50+ scripts, then an instrumented offline run of the pipeline against the
bundled stub LLM (`tests/stub_claude.py`) to count process spawns and measure wall time. All numbers
below are reproducible with `/tmp/bench.py`-style runs described in §5. The uploaded snapshot is
partial (no `remotion-template/package.json`, several referenced scripts absent) — see §1.6.

**Status: Phase 0 + Phase 1 implemented** (see §8 at the end). `scripts/daily_pipeline.py` is now a CLI over the
DAG in `scripts/flow/`; the step-ladder version is archived as `scripts/archive/daily_pipeline_v2_steps.py`.
Image generation stays single-tab sequential by decision (parallel tabs were tried upstream and fail).

---

## 0. Executive summary

| | Today | Proposed |
|---|---|---|
| Process model | 1 orchestrator → 14 script subprocesses → each spawns `claude -p` per LLM call; up to **3 levels of nesting** | 1 process, 1 event loop; stages imported; 1 bounded async LLM client |
| LLM calls per verse (happy path) | **106** process spawns, **~100 strictly serial** | same calls, **critical path ≈ 18 → 12** |
| Text stages wall (stub LLM) | 22–28 s | **10 s** (same work + the visual editor that was silently skipped) |
| Text stages wall (est. real `claude -p` @ ~8 s/call) | ~13–15 min | **~2.5 min** (≈1.6 min after Phase 2) |
| Image generation | Playwright **sync** API + threads (not thread-safe) → forced `--sequential`; identical filenames across angles → angles 2..N **silently reuse angle 1's images** | async Playwright actor, N tabs on one loop, per-angle filenames, prompt-hash cache, provider chain (API → web → library) |
| Render | `4×N` concurrent `npx remotion` (each re-bundles webpack + launches Chrome); **failures exit 0** | bundle once, bounded slots, exit codes honoured |
| Resume | `--resume-from <step-name>`, hand-maintained list | fingerprint-based; `python -m flow run` just continues |
| Failure policy | if/else ladders + `sys.exit(0/1/2)` per step | `Policy.GATE / ADVISORY` on the node; gate failure cancels downstream |
| Repair loop | **3 copies** (daily_pipeline, screen_variants, qa repair) | 1 helper |

Top 5 bugs found while auditing the execution model (none are content bugs):

1. **Cross-angle image overwrite/skip** — every angle writes `hook-{ch}-{vs}.png` into one shared
   `images/`; the generator skips existing files → a "career" reel shows the "psychology" daily-life scene.
2. **Render failures are swallowed** — `render_all_versions.sh` backgrounds jobs (`set -e` doesn't apply),
   counts failures, prints WARNING, **exits 0**. The orchestrator records PASS.
3. **Visual Editor is a silent no-op** — it reads `{angle}/image-prompts.json`; the generator writes
   `image-prompts-{angle}.json`. It writes `{"results": []}` and returns 0.
4. **Parallel image mode cannot work** — Playwright sync pages created on the main thread are driven
   from `ThreadPoolExecutor` workers (greenlet thread-affinity violation). Hence the hard-coded `--sequential`.
5. **7 scripts invoked by the orchestrator do not exist** (`content_calendar.py`, `qa_image_prompts.py`,
   `qa_images.py`, `qa_image_match.py`, `qa_render.py`, `final_cut_review.py`, `version_utils.py`); the
   "Render QA (30+ asset checks)" and "Image QA gate on rendered pixels" in the README are not executed.
   `generate_instagram_caption.py` crashes on `version_utils` (reproduced: test suite fails there).

---

## 1. Findings

### 1.1 Process model: subprocess-as-function-call

`daily_pipeline.py` is 1,284 lines whose core primitive is `run_cmd(["python3", script, ...])` with
`capture_output=True, timeout=1200`. Every stage is a separate interpreter that re-imports the same
modules, re-reads the same JSON, and parses argv. Stages in turn shell out:

```
daily_pipeline.py
 └─ screen_variants.py                      (subprocess)
     └─ generate_text_variants.py  --replace (subprocess, repair)
         └─ claude -p <prompt>               (subprocess, per variant)
```

`llm.call_claude()` is `subprocess.run(cmd + [prompt])` — the prompt is an **argv element**. Measured
prompts reach 17.6 KB with the trimmed test fixtures; real lock prompts embed full bhashya text. Linux's
per-argument limit is 128 KiB (`MAX_ARG_STRLEN`); this will fail on long commentaries with `E2BIG` and
nothing catches it. `claude -p` reads stdin when no prompt arg is given — use it.

Cost: each `claude -p` pays Node CLI boot (~1–3 s) *before* model latency, ×106 per verse. Output is
captured whole, so a 20-minute stage shows nothing until it ends; `run_cmd` prints the last 5 lines.

**Instrumented counts (stub LLM, BG 2.47, happy path, no repairs):**

| stage | LLM spawns | serial? | wall (stub) |
|---|---|---|---|
| lock_verse_meaning | 9 | partly (lenses parallel) | 1.2–2.5 s |
| generate_text_variants | 7 | 3 concurrent | 0.6–1.2 s |
| **screen_variants** | **56** (43 claim-extraction + 7 scriptural + 7 applicative) | **fully serial** | **8.5–15 s** |
| **review_variants** | **34** (7 judge + 7 red team + 20 pairwise) | **fully serial** | **5–7 s** |
| everything else | 0 | | |
| **total** | **106** | | **22–28 s** |

With a real model the two bold rows dominate: 90 serial calls × ~8 s ≈ 12 min. That is where the
README's "~18–28 min" goes — not in the model, in the *shape* of the calls.

### 1.2 Concurrency: three different models, none global

| where | mechanism | problem |
|---|---|---|
| `daily_pipeline.run_parallel` | `ThreadPoolExecutor(max_workers=len(tasks))` over subprocesses | only for 2–3 leaf scripts; no bound |
| `generate_text_variants` | `asyncio.run()` → `run_in_executor` → thread → `subprocess.run` | three layers to get a semaphore of 3; cannot be called from a running loop |
| `lock_verse_meaning` | `asyncio` + `run_in_executor(None, call_claude_json)` but `philology_gate` is *sync inside the coroutine* | mixed; blocks its own loop |
| `screen_variants`, `review_variants`, `check_entailment` | none | 90 serial calls |
| `generate_daily_images` | `ThreadPoolExecutor` over Playwright **sync** pages | not thread-safe → disabled in practice |
| `render_all_versions.sh` | `&` + `wait` | unbounded; 16 Chromes + 16 webpack bundles for 4 angles |

No single place knows how many LLM requests are in flight, what the budget is, or how many have failed.
A runaway repair loop has no ceiling except the 1200 s subprocess timeout.

### 1.3 Data flow: shared mutable files as the bus

State crosses process boundaries through files, mostly with non-atomic `open(...,"w"); json.dump`:

* `output/latest_gita_verse.json` — a **global mutable pointer** read/written by 18 scripts. The
  strategy step comment says it outright: *"Run SEQUENTIALLY: all three scripts rewrite
  latest_gita_verse.json in place (parallel execution raced on the same file and lost writes)"*. The
  orchestrator then copies 5 fields from the pointer back into the base JSON.
* `output/{ch}/{vs}/gita_verse.json` — mutated by fetch, lock, strategy-sync, images (`imageSet`).
* `text-variants.json` — read-modify-write by generate, screen, review, daily_pipeline (overrides),
  repair loops. A crash mid-write leaves a truncated file; only `verse-tracker.json` is written atomically.
* Path contracts are implicit strings in two places and drift (§0 bug 3; `qa_image_experts.py` still
  uses the date-based layout; `generate_daily_images` has three fallbacks for where prompts live).
* Angle directories are **discovered by globbing** (`list_angles`) rather than declared by `select`,
  so stale directories from a previous selection flow into QA, prompts and render.
* Day seed: `hash(date.today().isoformat())` — Python string hashing is salted per process
  (`PYTHONHASHSEED`), so the "daily" style rotation is random on every invocation, unreproducible.

### 1.4 Failure semantics: scattered and inconsistent

* Each `stepN_*` has its own if/else deciding blocking vs advisory, and `main()` maps step names to
  exit codes in another ladder. `--force` is threaded through every signature but used by few.
* `step5a_qa_prompts`: `if not success and elapsed == 0: fail(...)` — "crashed" is inferred from
  *elapsed time being zero*, which `run_cmd` can never produce (it measures real time). The check is dead.
* `render_all_versions.sh` exits 0 on partial failure (§0 bug 2); `step6_render` therefore cannot fail
  on a failed render, and `qa_render.py` (which would catch missing mp4s) does not exist.
* `step1_preprocess` runs `content_calendar.py`, which does not exist → `FileNotFoundError` branch →
  "Content calendar check (script not found)" → treated as *block* unless `--force`. The default daily run
  therefore cannot start without `--force`, which also disables other operational checks.
* Timeouts: one constant (1200 s) for every stage regardless of expected duration.

### 1.5 Duplication the process model forces

* The regenerate→screen→review repair loop exists three times (`daily_pipeline._regenerate`,
  `screen_variants.regenerate`, `daily_pipeline.repair_failed_qa_angles`), each re-spawning the others.
* `_feedback_from_reviews` logic in daily_pipeline mirrors what review_variants already knows.
* Every script re-implements `--chapter/--verse` resolution, identity assertion, and "new layout vs
  legacy date layout" branching (≈30% of `generate_daily_images.main`).

### 1.6 Snapshot integrity (not bugs in code you wrote, but blockers)

Missing from the upload: `remotion-template/package.json`, `src/index.ts`, `src/themes.ts`, `src/utils.ts`,
12 of 17 imported components; `scripts/generate_images_gemini_web.py` (imported by
`generate_daily_images.py` — **image generation cannot run as shipped**); `scripts/reference_image_map.json`;
`scripts/data/chapter-metadata.json` and `verse-tracker.json` (I reconstructed minimal versions to run
tests). If these exist upstream, ignore; if not, they are P0.

---

## 2. Design: async DAG orchestrator

### 2.1 Principles

1. **One process, one loop.** Stages are imported Python functions. Subprocesses exist only for true
   external tools (Remotion, Chromium, the LLM CLI until the SDK is adopted) and are `await`ed, never
   blocking.
2. **Nodes declare, the scheduler decides.** A node = `fn(ctx) -> dict`, `deps`, `policy`, `outputs`,
   `version`. The scheduler runs anything whose deps are done. No step numbers, no RESUME_POINTS list.
3. **Resources are actors, not globals.** The LLM client, the browser, and the render slots each own a
   semaphore/queue. A node *borrows* capacity; it never creates its own pool.
4. **Artifacts are the only thing that crosses a node.** Atomic writes, explicit paths from the
   `RunContext`, no pointer files. Identity (chapter, verse) lives in the context, not in a file.
5. **Resume by fingerprint.** `fp(node) = hash(version, fp(deps), key(ctx))`. A node is skipped when the
   manifest shows the same fp, its outputs exist, and no upstream node executed in this run. Bump
   `version` when a prompt template changes → exactly the affected nodes re-run.
6. **Failure policy is data.** `GATE` cancels downstream and fails the run; `ADVISORY` logs and continues.
   Fidelity gates are GATE; calendar/consistency/visual editor/captions/render QA are ADVISORY.

### 2.2 The graph

```mermaid
graph TD
  fetch[[fetch]] --> lock[[lock]] --> strategy(strategy) --> generate[[generate]]
  generate --> screen[[screen]] --> review[[review]] --> select[[select]] --> qa_content[[qa_content]]
  qa_content --> image_prompts[[image_prompts]] --> visual_editor(visual_editor) --> images[[images]]
  qa_content --> captions(captions)
  images --> render[[render]]
  captions --> render
  render --> qa_render(qa_render) --> commit[[commit]]
```
`[[ ]]` = GATE, `( )` = ADVISORY. `captions` now runs concurrently with the whole visual branch (it only
needs certified text); today it waits for prompts + visual editor.

Inside nodes the fan-out is explicit and bounded by the one client:

```
screen : gather(screen_one(v) for v in variants)                # 7-wide
review : gather(judge(v), red_team(v) for v in variants)        # 14-wide
         gather(pairwise(a,b) for a,b in pairs)                 # 20-wide
```

### 2.3 Components (`scripts/flow/`)

| file | role | lines |
|---|---|---|
| `dag.py` | `Flow`, `Node`, `Policy`; topological validation, cycle check, fingerprint skip, gate propagation, manifest, mermaid | ~230 |
| `llm.py` | `AsyncLLM` (semaphore, budget, retries, telemetry), `CliBackend` (stdin or argv), `AnthropicBackend` (optional SDK), `install_sync_bridge` so **unmodified** legacy modules route through the client | ~220 |
| `artifacts.py` | atomic JSON write, `fingerprint()` | ~70 |
| `pipeline.py` | the 15 nodes; `RunContext` replaces module globals + pointer file; one `_regenerate` helper for all repair loops | ~420 |
| `images.py` | image actor: `ImageProvider` protocol, async Playwright Gemini (retained), optional Gemini API, library fallback, prompt-hash cache, per-angle filenames | ~230 |
| `render.py` | bundle once, bounded `npx remotion` slots, in-process certificate check, exit codes honoured | ~110 |
| `__main__.py` | `python -m flow run|plan|graph` | ~60 |

### 2.4 What the reference run demonstrates (all against the stub, see §5)

* Full text chain `fetch → visual_editor`: **~10 s vs 22–28 s**, same 106 LLM calls **+4** (the visual
  editor now actually executes: `edited_files=4`).
* `max_in_flight` reported per run; the budget (`GITA_LLM_BUDGET`, default 600) is enforced globally.
* Re-run with no flags: every node `SKIP`, 0 LLM calls, 0.01 s.
* `--force review`: review and everything downstream re-run; upstream skipped.
* `STUB_JUDGE=veto`: review → repair round → `FAIL review: no variant survived`; `select`, `qa_content`,
  `image_prompts`, `visual_editor` → `cancelled (upstream gate failed)`; exit 1. Re-run after the fix
  resumes at `review` automatically.
* `qa_content` failure → one repair round via the shared helper → `certified=5 repair_rounds=1`.

### 2.5 Image generation (Gemini retained)

Keep the Playwright/Gemini-web path — it is the free path and the DOM helpers are already written. Change
the execution model, not the integration:

1. **Async Playwright, one loop, N pages as a lease queue.** Real parallel tabs without threads
   (`PlaywrightGeminiProvider`). Rate-limit sleep happens per tab *after* the lease is returned, so it
   doesn't block other tabs.
2. **Per-angle filenames** (`{angle}--hook-2-47.png`) and per-angle `images/` dirs. Fixes §0 bug 1.
3. **Prompt-hash cache**: hook/stanza prompts are often identical across angles → generate once, copy.
4. **Provider chain**: `GeminiApiProvider` (google-genai SDK; AI Studio has a rate-limited free tier for
   Gemini image models — verify current quota and model id before enabling, they change) → web → library.
   API output carries only the invisible SynthID mark, so the detect→remove→regenerate loop is skipped
   on that path; it remains for the web path. Enable with `GITA_IMAGE_API=1` + `GEMINI_API_KEY`.
5. CPU work (watermark detection/removal, library save, upscaling) runs in `asyncio.to_thread`.
6. Keep the browser session alive across `image_prompts --dynamic` and `images` (one actor, two
   consumers) instead of launching Chromium twice.

Alternatives, for completeness: Stable Diffusion / FLUX via a local GPU or a free-tier hosted endpoint
(Hugging Face Inference) give deterministic seeds and no watermark but need hardware or have tighter
quotas; Bing Image Creator automation has the same brittleness as Gemini web. The provider protocol makes
any of them a ~60-line class.

### 2.6 Rendering

`npx remotion bundle` once → every `render`/`still` takes the bundle dir; `slots = cores/2` semaphore;
non-zero exit fails the node. Certificate verification is in-process before any render. When the
template is stable, the Node API (`@remotion/renderer`: `bundle()` once, `renderMedia`/`renderStill` with
`concurrency`) in a tiny `render-server.ts` called once per run removes the per-asset Node startup too.

---

## 3. Is a DAG the right tool? Alternatives considered

| option | fit | verdict |
|---|---|---|
| **Hand-rolled asyncio DAG** (this proposal) | ~14 nodes, single machine, daily cron, artifacts are files already hashed (`sourceHash`, `lockHash`, `textHash`) — the fingerprint model is a natural extension of what the fidelity layer already does | **Recommended now.** Scheduler itself ≈ 230 LOC, stdlib only, no daemon, runs in the test-suite. |
| **Dagster (software-defined assets)** | Conceptually the best match: assets = your artifacts, partitions = verses, built-in lineage UI, re-materialise downstream. | Worth adopting **if** you go to multiple verses/day or want a UI for the golden-set runs. Heavy install; keep the node interface here SDK-shaped so the port is mechanical. |
| Prefect 3 | Flows/tasks, retries, UI | Adds a server for little gain at this size; task-level concurrency limits are coarser than one semaphore. |
| Airflow | Scheduler + metadata DB | Wrong shape for a single-process, file-artifact job. No. |
| Temporal | Durable execution, replay | Overkill; your "durability" need is met by the manifest. |
| Snakemake / Make-style rules | File targets, hash-based rebuild | Very close in spirit, but LLM fan-out inside a rule and the repair loops are awkward; Python-native DAG is simpler. |
| **Plain linear `async def main()`** (no DAG) | Honest alternative for 14 stages | Loses declarative skip/force/cancel and puts failure policy back into if/else. The DAG code that replaces those ladders is ~230 lines; worth it. |

The genuinely "better than DAG" idea is orthogonal to scheduling: **make the artifact graph
content-addressed** (which `flow` does) and **make stages pure functions of artifacts** (Phase 2 below).
Once both hold, the scheduler is almost incidental — Dagster, the reference `Flow`, or a 40-line
`asyncio.TaskGroup` all work.

---

## 4. Migration plan (no big bang; each phase is independently shippable)

**Phase 0 — fix the bugs (1 day, no architecture change)**
1. `render_all_versions.sh`: `exit $FAIL_COUNT`.
2. `generate_image_prompts.py`: prefix filenames with the angle slug; `generate_daily_images.py`: per-angle
   `images/`; update `imageSet` writer.
3. `visual_editor.py`: read `image-prompts-{angle}.json`.
4. `llm.call_claude`: pass the prompt via stdin.
5. Replace `hash(date)` with `int(date.strftime("%Y%m%d"))`.
6. Remove or restore the 7 missing scripts; make `step1_preprocess` not block on a missing file.

**Phase 1 — adopt `flow` as the orchestrator (this reference, 1–2 weeks)**
* `python -m flow run --chapter C --verse V` replaces `daily_pipeline.py`. Legacy modules untouched; the
  sync bridge routes their LLM calls. Keep `daily_pipeline.py` for one release as a fallback.
* Add `flow` tests: `plan` is deterministic; `STUB_JUDGE=veto` cancels downstream; re-run skips.

**Phase 2 — stages become functions (incremental, one module at a time)**
* Expose `main()` bodies as `def run(base, ...) -> artifact` (fetch, strategy×3, qa_content,
  image_prompts, captions). Delete `--chapter/--verse` resolution and legacy-layout branches from them.
* `check_entailment.run_entailment` → async: `gather(extract_claims(f) for f in fields)` then
  `gather(judge_scriptural, judge_applicative)` → screen depth 8 → 2.
* `review_variants.pairwise_rank` → split into `prompts()` / `tally()`; delete `flow._pairwise`.
* `lock_verse_meaning`: make `philology_gate` async; drop `get_event_loop()`; lock can then run on the
  main loop (no thread) and its 3 sync calls go through the semaphore.
* Replace `latest_gita_verse.json` reads with `ctx`; the pointer file becomes write-only for humans.
* `select` owns the angle directory set (creates/removes); `list_angles` becomes a read of
  `selection.json`, not a glob.

**Phase 3 — resources**
* `llm.py`: `AnthropicBackend` by default (`CLAUDE_CMD` stays for tests/stub). No process per call.
* `images.py`: port `generate_images_gemini_web.py` helpers to the async API (mechanical).
* `render.py`: `@remotion/renderer` server.

Expected after Phase 2 (real model, ~8 s/call): text chain ≈ 12 serial calls deep ≈ **1.5–2 min**, images
bounded by Gemini (≈ N_images × ~45 s / tabs), render bounded by cores. Whole run ≈ 8–12 min vs 18–28.

---

## 5. Reproducing the measurements

```bash
# offline, stub LLM, fixtures
export GITA_DATASET_DIR=$PWD/tests/fixtures/dataset CLAUDE_CMD="python3 $PWD/tests/stub_claude.py" \
       STUB_GOLDEN_FILE=$PWD/tests/golden/golden-set.json GITA_SKIP_QUALIFICATION=1 FIDELITY_MODE=enforce \
       GITA_OUTPUT_DIR=/tmp/g/output GITA_TRACKER_PATH=/tmp/g/tracker.json GITA_HISTORY_PATH=/tmp/g/h.json \
       GITA_PREFS_PATH=/tmp/g/p.json GITA_QUALIFICATION_PATH=/tmp/g/q.json STUB_DUMP_DIR=/tmp/g/prompts
mkdir -p /tmp/g/output /tmp/g/prompts && cp scripts/data/verse-tracker.json /tmp/g/tracker.json

# baseline: the current chain, count spawns
for s in "fetch_gita_verse.py --chapter 2 --verse 47" "lock_verse_meaning.py" "select_daily_strategy.py" \
         "classify_reel_structure.py --ab-test" "classify_hook_type.py" "generate_text_variants.py" \
         "screen_variants.py --repair" "review_variants.py" \
         "create_version_jsons.py --select psychology,short-form,relationships,career-professional" \
         "qa_content.py" "generate_image_prompts.py" "visual_editor.py --fix"; do
  /usr/bin/time -f "%es $s" python3 scripts/$s >/dev/null; done
ls /tmp/g/prompts | wc -l          # → 106 LLM process spawns

# proposed
cd scripts && rm -rf /tmp/g/output/* && python3 -m flow run --chapter 2 --verse 47 --skip-images --skip-render --until visual_editor
python3 -m flow run ... # again → all SKIP
STUB_JUDGE=veto python3 -m flow run ... --force review   # gate failure → downstream cancelled, exit 1
python3 -m flow graph                                    # mermaid
```

Measured on the audit sandbox (4 vCPU): baseline 22.8 s / 28.2 s (two runs); `flow` 10.0–10.4 s at
concurrency 4–8. At 16 the CPU-bound stub processes contend and it slows (15.6 s) — irrelevant for a
network-bound model, where the useful ceiling is the provider's rate limit.

## 6. Test-suite evidence

`python3 -m pytest tests` on the snapshot (with the two reconstructed data files): **82 passed, 4 failed,
11 min 43 s** — with a zero-latency stub. Every test shells through the same subprocess chain, so the suite
inherits the pipeline's execution cost; Phase 2 (stages as functions) makes most of it in-process.
The 4 failures are the missing-script findings, not flakiness:

* `test_caption_puts_credited_literal_before_paraphrase` → `ModuleNotFoundError: version_utils`
* `test_orchestrator_establishes_identity_from_fetch_and_certifies`,
  `test_orchestrator_resolves_expert_conflict_without_human`,
  `test_repair_loop_regenerates_judge_blocked_variants_with_feedback` → `daily_pipeline.py` exits 2 with
  *"Content calendar blocked today's run. Use --force to override."* because `content_calendar.py` does
  not exist and a missing script is treated as a blocking failure (§1.4).

## 7. Things I did not change and why

* No existing script was modified. `scripts/flow/` is additive; `scripts/data/chapter-metadata.json` and
  `verse-tracker.json` were reconstructed only so the suite can run (replace with the real files).
* The fidelity logic (gates, thresholds, hashes) is called, not re-implemented. Where I had to mirror
  logic to fan it out (`_pairwise`, `_feedback_from_reviews`) it is marked for deletion in Phase 2.
* Gemini-web image generation is retained as the primary free path; the API provider is opt-in.


---

## 8. Implementation log (what changed in this pass)

Phase 0 — bugs
* `render_all_versions.sh` exits 1 when any background render failed.
* `generate_image_prompts.py`: filenames are `{angle}-{slide}-{ch}-{vs}.png`; deterministic day seed
  (`int(YYYYMMDD)`) in both places `hash(date)` was used. `generate_instagram_caption.py`: deterministic seed.
* `generate_daily_images.py`: sequential is the default (`--workers` kept as unsupported/experimental);
  `.prompt-index.json` reuses an image when another angle's prompt is byte-identical (only the stanza slide in
  practice — 25 prompts → 22 unique for 4 angles, so expect ~3.5× the previous Gemini time; see
  PERFORMANCE-PLAN.md §3 for the options).
* `visual_editor.py` reads `image-prompts-{angle}.json` (was a silent no-op).
* `llm.py` sends the prompt on stdin (`GITA_LLM_PROMPT_VIA=argv` restores the old way); `tests/stub_claude.py`
  accepts both.
* New `scripts/version_utils.py` (was imported by 3 scripts and missing) and `scripts/qa_render.py`
  (deterministic asset checks; advisory node).

Phase 1 — orchestrator
* `scripts/flow/`: `dag.py` scheduler, `llm.py` bounded client + sync bridge, `pipeline.py` 16 nodes,
  `render.py` bundle-once renderer (untested here: no node in the sandbox — run one verse with
  `GITA_RENDER_LEGACY=1` first, then without), `images.py` sequential Gemini node.
* `daily_pipeline.py`: same flags; `--resume-from` accepted and ignored (fingerprints); `--force-node`;
  `--dry-run`; `--graph`; legacy `--stop-after` step names aliased. Stdout markers kept for the tests.
* `select` owns the angle-directory set (removes stale angles from an earlier selection).
* The three repair loops are one helper (`_regenerate` + `_screen_loop` + `_judge`).
* Tests: `tests/test_flow_dag.py` (scheduler unit tests, <1 s). `tests/test_pipeline_identity.py` passes
  against the new orchestrator unchanged.

Not restored (not in the snapshot; need your working copies): `generate_images_gemini_web.py`,
`reference_image_map.json`, `content_calendar.py`, `final_cut_review.py`, `qa_images.py`, `qa_image_match.py`,
`attach_gita_audio.py`, the Remotion `package.json`/`index.ts`/components. The DAG treats the calendar as
"skipped if absent" rather than blocking.

### Pass 2 (this change set)
* **Angle selection is an LLM decision**: `scripts/select_angles.py` (role `angle_fit`, blind, 0–4 verse-fit) ranks
  eligible variants; top 2 are produced (`reviewers.json selection.top`). `select` records the full ranking.
* Performance Tiers 0–2 from PERFORMANCE-PLAN.md implemented (status table there). Notably: batched claim
  extraction, per-field claim cache, lint-reject shortcut, judging during screening, lock tail in parallel,
  per-angle `assets` node (images → render pipelined), direct image providers with daily caps, library-first
  stanza slide, LLM backend/model routing hooks.
* Scheduler fix found by the integration run: cancellation now propagates through ADVISORY nodes (a failed gate
  upstream of `captions`/`visual_editor` previously let `assets` and `commit` run). Covered by
  `tests/test_flow_dag.py::test_cancellation_propagates_through_advisory_nodes`.
