# Phase 0 implementation: close the loop

Implements the "Phase 0 — Close the loop" row of `HLD-AUTONOMOUS-REEL-ENGINE.md` §15. This is
**plumbing only**: the engine can now publish itself and record everything needed to learn later.
Nothing in this change set learns anything yet — no Playbook, no bandits, no analyst. That is
Phase 1–2, deliberately not started here so this slice stays reviewable on its own.

## What's in this folder

| | |
|---|---|
| `phase0.patch` | `git diff` of every change, against the baseline snapshot you uploaded. Applies cleanly to a fresh extraction of `gitaIRL-latest` (verified — see §5). |
| `repo-changes/` | The same changes as plain files (new + modified), for reading without applying the patch. |

Apply it: `cd gitaIRL-main && git apply /path/to/phase0.patch` (or `patch -p1 <`).

## 1. What was built, mapped to the HLD

| HLD component | File(s) | Status |
|---|---|---|
| §4.1 `publish` node | `scripts/flow/pipeline.py` (new `publish` node, `RunContext.publish/publish_now/publish_slots`), `scripts/daily_pipeline.py` (`--publish`/`--publish-now`/`--publish-slots` flags) | Done. **Off by default** — every existing call site, test, and CLI invocation is unaffected unless `--publish` is passed. |
| §5.1 Post Manifest | `scripts/schemas/post-manifest.schema.json`, `scripts/publish/manifest.py` | Done. `build_manifest()` reads `text-variants.json`, the angle JSON, the certificate, render-qa and image-qa, and computes `rankPct` (within-verse percentile — fixes audit finding B6) instead of the uncomparable `rankScore`. |
| Instagram publish, fixed (A2/A3) | `scripts/publish/graph_api.py`, `scripts/publish/instagram.py`, `scripts/ig_credentials.py` | Done, against the **Stub** backend (default). `upload_instagram_reel.py` (the old, broken-on-current-layout script) is left untouched for manual/legacy use; nothing still calls it. |
| §7 Guardrails (the part buildable now) | `scripts/guard.py` | Done: kill switch, gate-qualification check (wraps `reviewers.is_qualified` across all 4 gate roles + `FIDELITY_MODE`), soft budget counters, Playbook immutable-key/phrase check (ahead of Phase 2, because it's 40 lines and the single most important guardrail in the whole design), audit log. |
| §5.2 Warehouse | `scripts/warehouse/` (`db.py`, `writers.py`, `migrations/0001_init.sql`) | Done: DuckDB, one migration, typed writer functions, 3 convenience views. |
| §4.2 Collectors | `scripts/collect/` (`qa.py`, `insights.py`, `comments.py`, `account.py`, `peers.py`) | Done. **`collect_qa.py` is fully offline today** (reads only files the pipeline already writes) and is the one collector you can run immediately on real data with zero new credentials. The other four need a `GEMINI`-style decision: they run against the **Stub** Graph API backend until you set `GITA_GRAPH_API_BACKEND=live` with real credentials. |
| §9.3 Scheduler | `scripts/ops/` (`run_daily.sh`, `publish_slot_tick.py`, `refresh_qualification.py`), `ops/systemd/*` | Done as systemd user-timer templates + a README with install steps. Not installed anywhere — that's an operational step on your host. |
| B7 fix | `scripts/flow/pipeline.py` (`select` node) | `track_user_preferences.py` is no longer called when `--auto` made the choice. |
| B8 fix | `scripts/generate_image_prompts.py` | Visual style and Krishna tradition are now written onto the angle JSON (`_visualStyle`, `_krishnaTradition`), not just printed to a log line. |
| CTA intent (found while wiring the manifest) | `scripts/generate_instagram_caption.py` | `ctaIntent` (save/comment/share — the actual learnable arm) is now returned and persisted alongside the rendered CTA text, instead of being computed and discarded inside `select_cta`. |

**Deliberately not touched**: every fidelity gate, threshold, lint rule, the certificate logic,
`reviewers.json`, the golden set. `guard.check_playbook()` enforces this at the code level even
though there is no Playbook yet to test it against (see `tests/test_guard.py`).

## 2. How to run it

Same offline harness the repo already uses (`tests/stub_claude.py`, local image provider, ffmpeg
preview render) plus three new env vars:

```bash
export GITA_WAREHOUSE_PATH=/tmp/gita/warehouse.duckdb GITA_GUARD_DIR=/tmp/gita/guard \
       GITA_GRAPH_API_BACKEND=stub GITA_IG_CREDENTIALS_PATH=/tmp/gita/no-creds.json
# ... the usual GITA_OUTPUT_DIR / GITA_DATASET_DIR / CLAUDE_CMD / FIDELITY_MODE overrides ...

python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto --publish --publish-now
#   -> builds a post manifest per angle, runs preflight (certificate + gate qualification + kill
#      switch), "publishes" to the stub backend, writes {angle}/post-manifest.json, records rows
#      in the warehouse.

python3 scripts/collect/qa.py --chapter 2 --verse 47
#   -> flattens this run's QA signals into the qa_events table (works on REAL production runs too,
#      not just the stub harness — it only reads files qa_content/review/qa_render already write).

python3 scripts/warehouse/db.py status     # row counts per table
python3 scripts/guard.py status            # kill switch / gate qualification / spend
```

Without `--publish-now`, `publish` enqueues into `output/publish-queue.json` instead of posting
immediately; `scripts/ops/publish_slot_tick.py` drains whatever is due (run it from cron/systemd,
or by hand to see what it would do: `--dry-run`).

**Going live** (HLD §10): set `GITA_IG_CREDENTIALS_PATH` to a `chmod 600` file outside the repo with
`{"access_token": "...", "instagram_account_id": "..."}`, set `GITA_GRAPH_API_BACKEND=live`, and
read the three `[VERIFY]` comments in `scripts/publish/graph_api.py` against the Graph API version
you pin before trusting it with a real upload — I could not test the live path without credentials
or network access in this environment (see §6).

## 3. Testing done so far (and what's deferred)

Per your instruction, I did not re-run the full existing suite repeatedly while implementing, and
I'm not running the 3-minute full suite as a gate on this change set — that's the "test later" step
you asked for. What I did do, so this isn't handed over untested:

1. **New modules**: 47 new tests (`tests/test_guard.py`, `test_warehouse.py`,
   `test_publish_manifest.py`, `test_publish_instagram.py`, `test_collect_qa.py`), all offline (no
   LLM, no network — the stub Graph API backend and the existing `tests/stub_claude.py`). All pass.
   Three of them caught real bugs before you ever saw this code (§4).
2. **Targeted regression** on every existing file I modified (`flow/pipeline.py`,
   `daily_pipeline.py`, `generate_image_prompts.py`, `generate_instagram_caption.py`): the existing
   tests that exercise them (`test_assets_node.py`, `test_hooks_and_narration.py`, `test_phase2.py`,
   `test_pipeline_identity.py`, `test_flow_dag.py`, `test_select_angles.py` — 41 tests) all pass.
3. **End-to-end manual runs** (§2) against BG 2.47 with the offline harness: immediate publish,
   queued + slot-tick publish, two angles getting distinct media ids and closing a pair row, kill
   switch holding a publish, missing-certificate holding a publish, `collect_qa` populating
   `qa_events` from a real run's artifacts.

**Still to do before this is "tested"**, in the order I'd do it:
- Full suite: `python3 -m pytest tests` (was 107 passing on the snapshot; should be 107 + 47 = 154 now).
- `bash scripts/verify_local.sh` end to end with `--publish` added to its pipeline invocation.
- A `tests/fake_graph_api.py` contract test recorded against real Graph API responses (HLD §12) —
  the Stub backend in `graph_api.py` is a hand-written approximation, not a verified contract.
- The live backend has never talked to a real endpoint. Do that against a test IG Business account
  before pointing it at the real page.

## 4. Bugs found and fixed *during* this implementation (not in the original audit)

Writing the integration tests surfaced three real defects — leaving them here because they're the
kind of thing that only shows up when you wire two pieces together, which is exactly why this phase
exists:

1. **Stub media ids collided across angles in the same run.** `StubBackend` was being constructed
   fresh on every `get_backend()` call, resetting its id counter each time — the first full run
   published two angles and both got `media_1002`. Fixed with a process-wide singleton
   (`graph_api._stub_singleton`); regression test: `test_two_sequential_publishes_get_distinct_media_ids`.
2. **`famous` and `hazard` in the manifest were silently always False.** I'd written
   `data.get("famous")` / `data.get("_hazard")` against fields that are never written anywhere in
   the pipeline — the real signal lives in `classify_hook_type.is_famous()` and
   `lock_verse_meaning.hazard_entry()`. Fixed to call those directly; regression test:
   `test_build_manifest_famous_and_hazard_are_computed_not_read`. (This is the same *species* of bug
   as the original audit's "rankScore can't be compared across verses" — a field that looks present
   but is computed from the wrong place — so I'd treat a manifest-field review as cheap insurance
   before Phase 1 starts reading these columns for real.)
3. **`cta.intent` duplicated `cta.text`.** `generate_instagram_caption.py` computed the intent
   (save/comment/share) only to pick a sentence pool, then discarded it. Fixed by returning and
   persisting `ctaIntent` alongside the rendered sentence.

## 5. Verification of this handoff

```
cd gitaIRL-main && git init && git add -A && git commit -m baseline
git apply phase0.patch    # verified clean against a fresh extraction of gitaIRL-latest
python3 -m py_compile scripts/guard.py scripts/publish/*.py scripts/warehouse/*.py \
    scripts/collect/*.py scripts/ops/*.py scripts/flow/pipeline.py scripts/daily_pipeline.py
```

## 6. What I could not verify here (sandboxed, no network, no real credentials)

- The `LiveBackend` HTTP calls in `graph_api.py` — three spots are marked `[VERIFY]` in the code
  comments (resumable-upload response shape, `x-business-use-case-usage` header shape, `cover_url`
  param name). Confirm against the Graph API version you pin, ideally with one real manual upload
  before the scheduler is allowed to post unattended.
- `collect/peers.py` end to end — `scripts/data/peer-accounts.json` ships empty (HLD decision 6 is
  still open); the module no-ops gracefully until you give it a watchlist.
- Real Instagram comment text through the `comment_classifier` LLM role — tested with the stub only.

## 7. Not in this change set (by design — Phase 1–3)

Playbook (and therefore `guard.check_playbook` has nothing to check yet in production), L1–L4
learners, the weekly analyst/insight report, shadow/canary promotion, exemplar memory, peer outlier
detection. `scripts/calibrate_panel.py`, `scripts/select_daily_strategy.py` (the bandit) and
`scripts/track_user_preferences.py` are untouched and still disconnected exactly as the audit
described — Phase 1 replaces them, it doesn't patch them.
