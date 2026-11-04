# Phase 1 implementation: the loop actually learns (review fixes + learners + verification)

Follows `PHASE0-IMPLEMENTATION.md`. This pass did three things, in order: (1) re-reviewed the Phase 0
code and fixed every gap found, (2) built the minimum real version of the learners so that "each new
generation learns from the previous reel" and "the outer loop learns from stats and similar content"
are things you can **run and check**, not read about, (3) ran everything — inner loop, outer loop,
end-to-end, full test suite — and saved the outputs under `../reports/`.

## 1. Gaps found in the review, and what was done

| # | Gap (how it was found) | Fix |
|---|---|---|
| G1 | `call_judge_json()` has no `tag=` argument; the comment classifier and peer pattern extractor always hit their exception path → every comment would have been labelled `unclassified` (code read) | removed the bad kwarg; peers got a deterministic rule-based pattern baseline so the path works even when the LLM returns nothing |
| G2 | **First-draft failures vanished.** A repaired variant overwrites the vetoed one in `text-variants.json` (same id) — so `collect_qa` only ever saw drafts that passed, and the inner loop had literally nothing to learn from (found on the first loop run: 54 events, 0 guidance) | `collect_qa` now parses `repair-feedback-*.json` (the only surviving trace) into `judge/veto`, `red_team/accepted_hit`, `lint/repair` events |
| G3 | **Race I introduced in Phase 0.** `image_prompts` now rewrites the angle JSON (B8 fix) concurrently with `captions` writing the `instagram` block into the same file → lost update → `ManifestError: no instagram.caption` at publish (found on day 2 of the loop run) | `captions` is sequenced after `image_prompts` (cost ~0.3 s); documented in the node |
| G4 | A `ManifestError` crashed the `publish` node instead of holding that angle, so the other angle was never attempted | `publish` node catches `ManifestError` as a hold |
| G5 | Stub Graph API: id counter reset per process (slot tick is a separate process), and metrics used Python's salted `hash()` → non-reproducible between processes | state persisted to `output/.stub-graph-state.json`; `hashlib` |
| G6 | `collect_qa` `run_id` fell back to `now()` on explicit-verse runs (no tracker commit) → duplicate runs on re-collect | uses the `pipeline_start` timestamp |
| G7 | `collect_qa` hazard feature was always False; `hazard_entry("")` raised on partial artifacts (full suite caught it) | real catalogue lookup, wrapped to never raise |
| G8 | `collect_peers`: Business Discovery called with `"me"` (wrong for live); outlier baseline used history only, so the first sweep could never flag anything; no watchlist override for sandboxes | ig id passed; baseline = history + rest of batch; `GITA_PEER_WATCHLIST` |
| G9 | Queue entries failing with a non-hold error (API down) would retry every 5 min forever | `attempts` counter, hold after 5 |
| G10 | **Reward z-score floor was absolute (0.05)** while per-reach rates live around 0.01 → every z ≈ 0, nothing would ever learn (caught by a unit test) | MAD floor relative to the median |
| G11 | One bad run (7 vetoes) would hard-suspend an arm for a verse mode | suspension needs ≥ 10 uses; below that, soft penalty |
| G12 | Arms were *chosen* but not *acted on*: `visual_style` ignored by image prompts, `cta_intent` ignored by captions, and per-variant tone used `variant_index` (always 0 per angle) so every variant got the first tone (found on loop day 1) | wired all three; `slot_index` added to `create_variant` |
| G13 | No sandbox way to collect horizons before they are due | `--force` on insights/comments (explicitly "never on a live account") |

## 2. What was built (Phase 1 minimum, all `[built]` now)

| HLD item | Module | Notes |
|---|---|---|
| Playbook (§6) | `scripts/playbook.py` | versioned, hash-addressed, archived per version, `guard.check_playbook()` on every load/save, kill switch freezes writes, hash in `strategy`/`generate` fingerprints |
| Reward (§4.4) | `scripts/learn/reward.py` → `post_rewards` | 72h, account-detrended, admissibility flag |
| L1 arms (§4.5) | `scripts/learn/arms.py` | Normal posteriors (bounded step), admissibility from `qa_events`, Thompson `choose()` with Monte-Carlo propensity, **per-variant** assignment with guaranteed contrast, hard bounds stay in `select_daily_strategy.py` |
| L3 QA mining (§4.5) | `scripts/learn/qa_guidance.py` | deterministic clustering of judge/red-team/lint failures across runs → ≤ 8 `writerGuidance` bullets; golden candidates → `playbook/golden-candidates.json` (**queued, never auto-admitted**) |
| L4 exemplars (§4.5) | `scripts/learn/exemplars.py` | bank of posted winners; same angle, other verse, top-k → `exemplar_block` |
| Insight facts (§4.6) | `scripts/learn/insight.py` | 10 stored queries → `reports/insights-*.md/.json`; templated hypotheses each with `evidence_query_id` |
| learn CLI | `scripts/learn/run.py --nightly/--weekly` + systemd timers | |
| Integration | `select_daily_strategy.py` (arms → `toneAssignments`, `armAssignments`, `preferredHookTypes`), `generate_text_variants.py` (`guidance_block`, `exemplar_block`, tone by slot), `generate_image_prompts.py` (style arm), `generate_instagram_caption.py` (CTA arm), `publish/manifest.py` (`experiments`, `hookText`) | all through existing seams; gates untouched |
| Learner maths proof | `scripts/learn/simulate.py` | synthetic 120-day run |
| Loop verification | `scripts/verify_loop.sh` | 3 simulated days, 36 assertions, writes `LOOP-REPORT.md` |

**Deliberate deviation from the HLD, flagged:** Class-1 changes (guidance, exemplars) are applied
directly on the weekly run, not through shadow → canary → promote. Mitigations in place: additive
blocks only (the prompt without learning is byte-identical to before), capped size, gates unchanged,
every version archived with evidence, kill switch freezes learning, `GITA_DISABLE_LEARNING_BLOCKS=1`
turns the blocks off instantly. The promotion pipeline, L2 persona calibration, the LLM analyst
narrative, dual-model golden admission and automatic circuit breakers remain Phase 2.

## 3. Verification — what was run, what it proved

Full outputs are in `../reports/`. Summary:

| Check | Command | Result |
|---|---|---|
| **Inner loop** (learns from previous reel's mistakes) | `scripts/verify_loop.sh` day 1 → day 2 | Day 1: all 7 first drafts vetoed (forced) → 14 `judge/veto` + repair events in `qa_events` → weekly L3 → 3 guidance bullets. Day 2: **3/3 writer prompts** carry the `RECENT FAILURE PATTERNS` block quoting day 1's driving sentence; exemplars from day 1's winners present. |
| **Outer loop** (stats + similar content) | same script, days 1–3 | 6 posts → 30 metric snapshots → 6 rewards → L1 posteriors moved (`tone:mirror 0 → −0.5`, `therapist → +0.04`, n=2/4); manifests carry arm assignments + propensities; arms acted on (`manifest.choices.visualStyle == arm`, `cta.intent == arm`); peers: 12 posts, outliers flagged → hypothesis in the insight report. |
| **Learner maths** | `scripts/learn/simulate.py --days 120 --seed 7` | converges on the best *faithful* arm (therapist 76% of draws); the higher-reward 45%-veto arm is suspended (admissibility 0). |
| **E2E** | `scripts/verify_local.sh` (now with `--publish --publish-now`) | full DAG → 2 reels → stub publish → manifests → `collect_qa` → warehouse; second run skips all finished nodes |
| **Guardrails** | loop day 3 | kill switch: publish HELD (no substitution), learning frozen; audit log has holds + playbook saves; new playbook version re-ran `strategy` via fingerprint |
| **Full test suite + regression** | `python3 -m pytest tests` | see `../reports/pytest-full.txt` — **164 passed, 0 failed** (107 original + 57 new) |

## 4. How to verify locally

```bash
# one-time
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt   # duckdb, jsonschema, Pillow, numpy, pytest
# ffmpeg must be on PATH (preview renderer)

# 1. Closed loop, 3 simulated days, 36 assertions (~5 min)
bash scripts/verify_loop.sh                       # → /tmp/gita-verify-loop/LOOP-REPORT.md

# 2. Learner maths only (seconds)
python3 scripts/learn/simulate.py --days 120 --seed 7

# 3. End to end incl. publish (~3 min)
bash scripts/verify_local.sh

# 4. Full suite (~5 min)
python3 -m pytest tests -q

# Inspect what the loop left behind (after 1.)
export GITA_WAREHOUSE_PATH=/tmp/gita-verify-loop/warehouse.duckdb GITA_PLAYBOOK_PATH=/tmp/gita-verify-loop/playbook/current.json
python3 scripts/warehouse/db.py status
python3 scripts/playbook.py show
cat /tmp/gita-verify-loop/reports/insights-loop-day3.md
grep -A4 "RECENT FAILURE PATTERNS" /tmp/gita-verify-loop/prompts2/* | head -20      # day-1 lessons in day-2 prompts
python3 - <<'EOF'
import duckdb, os; con = duckdb.connect(os.environ["GITA_WAREHOUSE_PATH"], read_only=True)
print(con.execute("select media_id, reward, json_extract_string(features,'$.tone') tone from post_rewards").fetchall())
print(con.execute("select stage, outcome, count(*) from qa_events group by 1,2 order by 3 desc").fetchall())
EOF
```

Everything above is offline (stub LLM `tests/stub_claude.py`, stub Graph API, local images, ffmpeg
preview render). Nothing here has talked to Instagram or to the real model — see the `[VERIFY]`
notes in `scripts/publish/graph_api.py` before going live.
