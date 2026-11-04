# HLD: GitaIRL Autonomous, Self-Improving Reel Engine

| | |
|---|---|
| Status | **Draft for review** (v0.1). No implementation has started. |
| Precedes | `AUTONOMOUS-REEL-ENGINE.md` (audit + proposal) |
| Diagrams | `hld-diagrams/*.png`; editable Mermaid sources in `hld-diagrams/src/*.mmd` |
| Review asks | Sign off on §2 principles, §4 component boundaries, §6 Playbook change classes, §10 rollout. Answer the decisions in §13. |

---

## 1. Purpose, scope, non-goals

**Purpose.** Turn the existing production line (verse → certified reels) into a closed loop that posts on its
own, measures what it posted, learns from reel statistics, from its own QA and from similar content in the
niche, and upgrades its own creative settings safely.

**In scope**
- A `publish` step inside the existing DAG, with a per-post manifest.
- Scheduled collectors for Instagram insights, comments, account metrics, run/QA telemetry and peer content.
- A single-file warehouse (DuckDB) with a versioned schema.
- Four learners (arm selection, ranker calibration, QA failure mining, exemplar memory).
- A weekly Insight job (facts → hypotheses → proposals) and an owner digest.
- A versioned **Playbook** with a champion/challenger promotion pipeline and automatic rollback.
- Guardrails: immutable gate set, budgets, circuit breakers, kill switch, audit log.

**Out of scope (explicit non-goals)**
- Changing any fidelity gate, threshold, lint rule, hazard/contested list or certificate logic. These stay exactly as they are and sit outside the learner's reach.
- Autonomous code changes. The agent may open PRs; a human merges (Class 3, §6.3).
- Scraping Instagram or any other platform. Only official APIs, inside their quotas.
- Multi-account or multi-tenant operation. One page, one host.
- Replacing Remotion, the image providers, or the LLM backends.

---

## 2. Design principles (invariants the review should hold me to)

1. **Gate, then rank, then learn.** The learner changes *ranking and generation* inputs only. A playbook that contains a gate key is rejected at load time (§6.2).
2. **Every creative choice is recorded before it is measured.** If a choice isn't in the post manifest, it can't be learned from, so it isn't made.
3. **Evidence is addressable.** Every metric has a horizon; every insight cites a stored query; every Playbook change carries the evidence id that justified it.
4. **Proposals are cheap, promotions are expensive.** Anything may be proposed; nothing is promoted without passing offline gates, a shadow run and a canary (Class 1), or a bounded step (Class 0).
5. **Fail closed on publishing.** A missing certificate, unqualified gate, non-enforce fidelity mode or tripped breaker means the slot is *held*, never filled with something unreviewed.
6. **Small data, honest statistics.** ~2 posts/day cannot support many arms or interactions. Arms are few and factored; paired same-verse posts cut variance; QA signals do the fast learning.
7. **Reuse what exists.** Fingerprint DAG, `FIDELITY_MODE=shadow`, prompt-hash qualification, certificates, `run-history.jsonl` and the review page are the building blocks; they are extended, not replaced.

---

## 3. System context

![Context](hld-diagrams/01-context.png)

| Actor / system | Interaction |
|---|---|
| Scheduler (systemd timers or cron) | Triggers `run`, `publish`, `collect-*`, `learn`, `evolve` jobs. No daemon. |
| Instagram Graph API | Publish reels; read media insights and comments; Business Discovery and Hashtag Search for peers. |
| YouTube Data API (optional) | Shorts upload; not needed for the loop. |
| LLM providers | Writer, judges, personas, analyst, comment classifier. Optional second model for judges (`JUDGE_CMD`). |
| Image providers | Unchanged. Provider choice per slide becomes a recorded feature. |
| Peer accounts & hashtags | Public metadata only, via the Graph API. |
| Owner | Receives the weekly digest; approves Class 2/3 proposals; holds the kill switch. Not in the daily path. |

---

## 4. Architecture

![Architecture](hld-diagrams/02-architecture.png)

Seven parts. Only PRODUCE exists today.

| Part | Responsibility | Runs as | State it owns |
|---|---|---|---|
| PRODUCE | Existing DAG. Five nodes gain Playbook inputs (`strategy`, `generate`, `review`, `image_prompts`, `captions`). Gates unchanged. | `daily_pipeline.py --auto --publish` | `output/{ch}/{vs}/…` (unchanged) |
| PUBLISH | New GATE node: certificate check → upload → manifest → slot scheduling. | DAG node + `publish-slot` timer | `post-manifest.json` per angle; `publish-queue.json` |
| OBSERVE | Five idempotent collectors. | timers | append-only tables in the warehouse |
| WAREHOUSE | DuckDB file; schema versioned by migrations. | library | `data/warehouse.duckdb` |
| LEARN | L1–L4 learners (§4.5). | nightly / weekly jobs | learner tables; L4 embedding index |
| INSIGHT | Facts (SQL) → hypotheses (LLM) → proposals; digest. | weekly job | `reports/insights-*.md/.json`; `insights`, `proposals` tables |
| EVOLVE | Challenger builder, offline gates, shadow runner, canary, promote/rollback. | weekly job + hooks in `run`/`publish` | `playbook/current.json`, `playbook/versions/`, audit log |
| GUARD | Cross-cutting: immutable key set, budgets, breakers, kill switch, audit log. | library used by all | `guard/state.json` |

### 4.1 PUBLISH

**Node:** `publish` (GATE, deps `commit`). **Module:** `scripts/publish/instagram.py` (rewrite of
`upload_instagram_reel.py` as an importable function on the verse layout).

Behaviour:
1. For each angle in selection order: `fidelity.verify_certificate(angle_dir)`; require `FIDELITY_MODE=enforce`; require all gate roles qualified for their current prompt hash; check `guard.kill_switch()` and budgets. Any failure → write `publish-hold.json` with the reason, alert, return GATE failure. **Never downgrade to posting something else.**
2. Build the **Post Manifest** (schema §5.1) from `text-variants.json`, the angle JSON (`instagram` block, `imageSet`), `image-prompts-*.json` (style/tradition, new fields), `render-qa.json`, the Playbook version and the L1 arm assignment (with propensities).
3. Enqueue `{angle, slot}` into `publish-queue.json`. Pair plan default: angle A at slot 1, angle B at slot 2, order alternating by day (§13 decision 2).
4. `publish-slot` timer (every 5 min) drains due items: create container (REELS, caption, `cover_url` if supported by the pinned API version) → resumable upload → poll `status_code` → `media_publish` → write `mediaId`, `permalink`, `postedAt` into the manifest → insert `posts` + `post_manifests` rows → schedule collector horizons.
5. Retries: transient HTTP → exponential backoff, max 5; container `ERROR` → one re-upload; then hold + alert. Token expiry → alert (tokens are refreshed by a separate monthly job).

Scheduling is done by our timer, not by `scheduled_publish_time`.

### 4.2 OBSERVE (collectors)

All collectors: idempotent (`INSERT … ON CONFLICT DO NOTHING` on natural keys), append-only, rate-limit aware
(read `x-app-usage` / `x-business-use-case-usage`, back off at 80%), and they never update earlier snapshots.

| Collector | Trigger | Reads | Writes |
|---|---|---|---|
| `collect_insights` | per post at `postedAt + {1h, 24h, 72h, 7d, 28d}` (scheduled on publish; a sweeper catches missed ones) | `GET /{media_id}/insights?metric=views,reach,shares,saved,likes,comments,total_interactions,ig_reels_avg_watch_time,ig_reels_video_view_total_time` (names per pinned API version) | `metric_snapshots` |
| `collect_comments` | +24h, +72h | `GET /{media_id}/comments` (+ replies) | `comments` with `label` from a cheap LLM classifier role `comment_classifier` (labels: praise, question, wrong_meaning, disrespect, sectarian, spam, ai_slop). Classifier prompt is hash-qualified on a small labelled fixture set, same mechanism as gates. |
| `collect_account` | daily 02:00 | account insights (followers, reach, audience online hours where exposed) | `account_daily` |
| `collect_qa` | DAG node after `publish` (ADVISORY) | `text-variants.json`, `qa-report.json`, `repair-feedback-*.json`, `{angle}/image-qa.json`, `render-qa.json`, `run-history.jsonl`, `pipeline-health.json` | `runs`, `qa_events` |
| `collect_peers` | daily 04:00 | Business Discovery for the watchlist (`peer-accounts.json`); Hashtag Search `top_media` for ≤ 30 hashtags per rolling 7 days | `peer_accounts`, `peer_posts` (+ outlier flag, extracted patterns via a cheap LLM role) |

### 4.3 WAREHOUSE

DuckDB, single file, opened by one process at a time (jobs are serialised by the scheduler; a file lock guards
against overlap). Schema versioned by numbered SQL migrations in `scripts/warehouse/migrations/`. Views:

- `v_post_outcomes`: one row per post with 24h/72h/7d metrics, per-reach rates, `reward` (§4.4), guardrail flags.
- `v_pairs`: paired same-verse posts with winner and `reward_delta`.
- `v_arm_outcomes`: reward and admissibility by factor × arm × verse mode.
- `v_qa_rates`: first-pass screen rate, veto rate, repair rounds, image-QA rejections by feature.

### 4.4 Reward and normalisation

```
rate_m      = m / reach                                  m ∈ {shares, saved, likes, follows?}
watch_thru  = ig_reels_avg_watch_time / durationSec
z(x)        = (log1p(x) − median_28(x)) / MAD_28(x)      rolling over the last 28 non-canary posts, same slot class
reward_72h  = 0.40·z(rate_shares) + 0.25·z(rate_saved) + 0.25·z(watch_thru) + 0.10·z(rate_follows or 0)
admissible  = certified ∧ repairRounds ≤ 1 ∧ neg_comment_share < p90_history
```

Weights live in the Playbook as Class 0 **bounded** parameters (owner-set; the learner may not change them).
The 24h reward is used only by the circuit breaker (§7).

### 4.5 LEARN

| Learner | Input | Output | Cadence | Notes |
|---|---|---|---|---|
| **L1 Arm selection** | `v_arm_outcomes`, `v_qa_rates`, hazard/lock status of today's verse | per-variant assignment for factors `tone`, `hook_family`, `cta_intent`, `visual_style`, `audio`, `slot`, with propensities | on demand in `strategy`; posteriors refreshed nightly | Independent Thompson samplers per factor (Normal-Normal), priors = today's defaults. Sampled value × admissibility; arm suspended for a verse mode when veto/repair > 30% over last 20 uses. Hard bounds remain code: `reversal` never on hazard/conservative; `statistical_anchor` behind the facts whitelist. Guarantees ≥ 2 tones across the 7 variants when a tone experiment is active. |
| **L2 Ranker calibration** | `v_pairs`, pairwise persona records from `text-variants.json` | persona concordance; Class 0 weight move within `reviewers.json` bounds; Class 1 proposal of few-shot winner/loser pairs | weekly | Uses within-verse rank *percentile*, not `rankScore` (fixes cross-verse comparability). Below 0.55 concordance after 30 pairs → rank weight 0, fallback order (already designed). |
| **L3 QA failure mining** | `qa_events` | (a) cost/admissibility model for L1; (b) clustered recurring failure patterns → Class 1 `writerGuidance` proposal; (c) golden-set candidates (red-team accepted hits, judge vetoes with quotes) | weekly | Golden candidates are auto-admitted only if the second judge model independently flags the same misreading; otherwise they go to the owner digest. Admitted candidates change the golden set, which tightens gates without touching gate prompts. |
| **L4 Exemplar memory** | posted variants + `reward_72h`, embeddings (local model) | index queried at `generate`: 3 top-decile exemplars from *other* verses, same angle | nightly rebuild | Prompt says "match energy, never reuse wording or claims". Exemplar influence is still subject to screen/judge/red team on every output. Peer content enters only as pattern descriptions, never text. |

### 4.6 INSIGHT

Weekly job, three stages, strict contract:
1. **Facts** — `scripts/insight/queries/*.sql`, each with an id. Output `facts.json` (rows + CI where applicable).
2. **Hypotheses** — LLM role `analyst` receives only `facts.json`. Output schema:
   `{claim, evidence_query_id, effect, ci_low, ci_high, n, change_class, proposed_change (playbook patch | null), experiment_design, risk_to_fidelity}`. Post-processing drops any item whose `evidence_query_id` is unknown or whose numbers don't appear in the cited rows.
3. **Routing** — Class 0 patches → applied with bounded step; Class 1 → challenger builder; Class 2/3 → digest only.

Deliverables: `reports/insights-YYYY-WW.md` (human), `.json` (machine), rows in `insights`/`proposals`,
and a section in `review.html` showing today's Playbook diff and live arm posteriors.

---

## 5. Data model

![Data model](hld-diagrams/06-data-model.png)

### 5.1 Post Manifest (`output/{ch}/{vs}/{angle}/post-manifest.json`, schema `post-manifest/1`)

```jsonc
{
  "schema": "post-manifest/1",
  "mediaId": null, "permalink": null, "platform": "instagram", "postedAt": null,    // filled by the slot publisher
  "slot": "06:00", "pairId": "BG2.47@2026-11-02", "pairOrder": 1,
  "verse": "BG2.47", "chapter": 2, "famous": true, "hazard": true, "verseMode": "teaching", "lockStatus": "locked",
  "variantId": "self-awareness", "textHash": "…", "certificateHash": "…",
  "playbookVersion": "pb-2026-11-01.3", "playbookHash": "…",
  "experiments": [{"id": "exp-014", "factor": "audio", "arm": "ambient", "propensity": 0.5}],
  "choices": {
    "angle": "Self-Awareness", "tone": "mirror", "hookType": "open_question", "hookFamily": "question",
    "hookChars": 61, "hookWords": 10, "structure": "Teaching", "reelFlow": ["hook","english","applyToday"],
    "durationSec": 20.4, "visualStyle": "minimal", "krishnaTradition": "…",
    "imageProviders": {"hook": "gemini_api", "english_1": "cloudflare"}, "audio": "none",
    "cta": {"intent": "share", "text": "…"}, "hashtagSet": "karma", "pinnedCommentType": "verse_specific",
    "coverSource": "cover.png"
  },
  "qa": {"repairRounds": 0, "judgeScores": {"meaning_adherence": 4, "doctrinal_accuracy": 3, "context_fit": 3, "seeker_trust": 3},
         "redTeamRefuted": 0, "imageQaRejected": 0, "verseFit": 4, "rankPct": 0.57}
}
```

Validated by `scripts/schemas/post-manifest.schema.json` before upload. A manifest that fails validation blocks publishing (principle 2).

### 5.2 Warehouse tables (natural keys in bold)

| Table | Key | Purpose |
|---|---|---|
| `playbook_versions` | **version** | state machine (§6), diff, evidence ref |
| `runs` | **run_id** | one DAG run: node timings, LLM by role, playbook version |
| `posts` | **media_id** | identity + when/where posted |
| `post_manifests` | **media_id** | `choices`, `qa` as JSON columns + flattened hot fields |
| `metric_snapshots` | **media_id, horizon** | raw metrics at fixed horizons |
| `comments` | **comment_id** | text + label |
| `pairs` | **pair_id** | same-verse pairs, winner, delta |
| `experiments`, `experiment_assignments` | **exp_id**; **media_id, exp_id** | factor, arms, propensity |
| `qa_events` | **run_id, variant_id, stage, seq** | lint/entailment/judge/red team/angle fit/image QA/render QA outcomes with quotes and features |
| `account_daily` | **date** | followers, reach, online hours |
| `peer_accounts`, `peer_posts` | **username**; **peer_media_id** | watchlist and their posts, outlier flag, extracted patterns |
| `insights`, `proposals` | **insight_id**; **proposal_id** | analyst output and routing status |
| `audit_log` | **seq** | every autonomous change |

---

## 6. The Playbook and the promotion pipeline

### 6.1 Contents (`playbook/current.json`, hash-addressed)

```jsonc
{
  "version": "pb-2026-11-01.3", "parent": "pb-2026-10-25.1", "state": "champion",
  "reward": {"weights": {"shares": 0.40, "saved": 0.25, "watch": 0.25, "follows": 0.10}},          // owner-set, bounded
  "arms": {
    "tone":         {"mirror": {"mu": 0.12, "var": 0.05, "n": 41}, "reversal": {...}, "therapist": {...}},
    "hook_family":  {...}, "cta_intent": {...}, "visual_style": {...}, "audio": {...}, "slot": {...}
  },
  "pools": {"hashtagSets": {...}, "ctas": {...}, "slots": ["06:00", "19:00"]},
  "generation": {"writerGuidance": ["…"], "exemplars": {"k": 3, "minRewardPct": 0.9, "sameAngle": true}},
  "ranking":    {"personaWeights": {"cold_viewer": 0.5, "home_viewer": 0.5}, "fewShotPairs": ["pair-…"]},
  "experiments": [{"id": "exp-014", "factor": "audio", "arms": ["none", "ambient"], "status": "canary"}]
}
```

The Playbook hash is part of the DAG fingerprint for the five nodes that read it, so a promotion re-runs exactly
those nodes (existing mechanism).

### 6.2 Immutable keys (schema-enforced)

`playbook.schema.json` uses `additionalProperties: false` and has **no** keys for: gate prompts or thresholds,
`reviewers.json` gate roles or qualification bars, lint/glossary/drift data, hazard/contested lists, certificate
logic, `FIDELITY_MODE`. The loader also refuses any playbook whose `generation.writerGuidance` contains the
strings of protected gate instructions (defence in depth against prompt-level smuggling).

### 6.3 Change classes

| Class | What | Proposer | Gate | Applied by |
|---|---|---|---|---|
| 0 | arm posteriors; persona weights within `reviewers.json` bounds; pool weights; slots | L1, L2, analyst | schema; bounded step (`|Δ| ≤ step_max`); auto-rollback on breaker | nightly job |
| 1 | `writerGuidance`; exemplar rules; persona few-shot pairs; visual-editor guidance; pool membership | L2, L3, analyst | offline (schema, golden set still passes, replay backtest ≥ champion) → shadow (S=5 days) → canary (≤ 1 in 4 posts, C=12 posts) → promote | evolve job |
| 2 | anything in §6.2 | analyst may *propose* | human-approved PR + `qualify_reviewers.py` | human |
| 3 | code | agent may open PR | CI: tests + `verify_local.sh --full` + golden set | human merge |

### 6.4 Lifecycle

![Playbook states](hld-diagrams/05-playbook-states.png)

**Shadow run** (Class 1): the DAG runs `generate` and `review` twice, once per Playbook, under a shared lock;
challenger variants are written to `shadow/{version}/text-variants.json`, go through screen/judge/red team, and
are **never selected or posted**. Compared metrics: first-pass screen pass rate, veto rate, angle-fit
distribution, LLM calls. Challenger must be ≥ champion on fidelity metrics and ≤ +10% on cost.

**Canary**: the challenger becomes the Playbook for at most 1 in 4 posts (chosen by the pair plan, never both
angles of the same verse). Promotion when mean `reward_72h` ≥ champion and no guardrail breach over C posts;
rollback on any breach (§7).

---

## 7. Guardrails

![Guardrails](hld-diagrams/08-guardrails.png)

| Guard | Condition | Action |
|---|---|---|
| Immutable gate set | Playbook contains a forbidden key / protected string | reject at load; log |
| Publishing breaker | certificate mismatch · gate unqualified for current hash · `FIDELITY_MODE ≠ enforce` · kill switch | hold slot; alert; never substitute content |
| Performance breaker | 2 consecutive posts with `reward_24h` < p10 of the 28-post baseline | freeze experiments; revert to last champion; alert |
| Trust breaker | `wrong_meaning + disrespect + sectarian` share of comments at 24h > p90 history, n ≥ 20 comments | same as above, plus the post is flagged in the digest |
| Arm suspension | veto/repair rate of an arm > 30% over its last 20 uses (per verse mode) | admissibility → 0 for that mode |
| Budget | daily LLM/image/analyst spend > cap | stop new calls; finish with cached artifacts or hold |
| Kill switch | `guard/KILL` file or `GITA_KILL=1` | stop publishing and all Class 0/1 changes; production may still run for review |
| Audit log | every autonomous change | `{from, to, class, evidence, promotedBy, at}` appended; shown in `review.html` and the digest |

---

## 8. DAG changes

![DAG changes](hld-diagrams/07-dag-changes.png)

| Node | Change | Fingerprint key addition |
|---|---|---|
| `strategy` | per-variant arm assignment from L1 (replaces day-level tone); writes `arms` + propensities to `gita_verse.json` and later the manifest | `playbookHash`, date |
| `generate` | Playbook `writerGuidance` block; L4 exemplars; per-variant tone | `playbookHash`, exemplar index version |
| `review` | persona weights and few-shot pairs from Playbook; records within-verse rank percentile | `playbookHash` |
| `select` | call `track_user_preferences.py` **only** when a human chose | — |
| `image_prompts` | style/tradition from the arm; written into prompt file and angle JSON | `playbookHash` |
| `captions` | CTA intent / hashtag set from the arm | `playbookHash` |
| `assets` | optional audio bed arm (only if decision 3 is "test it") | arm |
| **`publish`** (new, GATE) | §4.1 | `publish` flag, slots |
| **`collect_qa`** (new, ADVISORY) | flatten run artifacts to the warehouse | — |

Legacy `select_daily_strategy.py`, `calibrate_panel.py` and `track_user_preferences.py` (auto path) are retired
once the replacements land (Phase 1).

---

## 9. Key flows

### 9.1 Daily run and publish
![Daily](hld-diagrams/03-daily-sequence.png)

### 9.2 Weekly learn, insight and evolve
![Weekly](hld-diagrams/04-weekly-sequence.png)

### 9.3 Schedule (IST, single host)

| Time | Job | Notes |
|---|---|---|
| 02:00 | `collect_account`, `refresh_qualification` | re-runs `qualify_reviewers.py` if any gate prompt hash changed |
| 03:00 | `daily_pipeline --auto --publish` | ~10–40 min; holds slots on failure |
| 04:00 | `collect_peers` | within API caps |
| every 5 min | `publish-slot`, `collect_insights` sweeper | due items only |
| 06:00 / 19:00 | slots (default) | from Playbook `pools.slots` |
| nightly 23:30 | `learn --nightly` (L1 posteriors, L4 index) | Class 0 writes |
| Sunday 05:00 | `learn --weekly` → `insight` → `evolve` | L2/L3, report, challengers, promotions, digest |

---

## 10. Deployment, configuration, security

- **Host:** the existing single machine. Jobs are systemd timers (or cron) calling `python -m flow …` / new CLIs; one job at a time per resource (file locks on the warehouse and the Playbook).
- **Secrets:** move `scripts/data/instagram_credentials.json` to a secrets file outside the repo (`~/.config/gitairl/secrets.env`, mode 600) or the OS keychain; tokens refreshed by a monthly job; never logged. `.gitignore` already excludes `*.env`.
- **API usage:** respect Graph API quotas (publishing limit per 24h, hashtag-search 30/7d, rate-limit headers). Pin the API version in one constant; collectors map metric names per version.
- **Config:** all knobs in `playbook/current.json` (learnable) or `config/engine.yaml` (operational: horizons, caps, S/C values, slot class definitions). Env vars remain for backend selection as today.
- **Data retention:** warehouse and manifests kept indefinitely (they are the training data); comment text kept 90 days, labels kept indefinitely.

---

## 11. Observability

- `pipeline-health.json` and `run-history.jsonl` stay; `publish`/collectors append their own sections.
- `review.html` gains: today's manifests, arm assignments and propensities, Playbook version + diff, breaker state.
- Alerts (email/Telegram/webhook, pluggable): hold, breaker trip, token expiry, budget stop, collector failures > 3 in a row, weekly digest.
- Dashboards: a `status` CLI printing arm posteriors, pair win rates, concordance, QA rates, experiment status from the warehouse views.

---

## 12. Testing strategy

| Layer | Approach |
|---|---|
| Publish | Fake Graph API server (`tests/fake_graph_api.py`) covering container create/upload/poll/publish/insights/comments, including error and rate-limit paths. Contract tests against recorded real responses once available. |
| Collectors | Idempotency tests (run twice → same rows); horizon scheduling tests with a frozen clock. |
| Warehouse | Migration up/down tests; view correctness on fixture data. |
| Learners | Deterministic seeds; property tests (L1 never assigns `reversal` on hazard; admissibility 0 blocks an arm; L2 concordance on synthetic pairs = known value). |
| Playbook | Schema rejects every immutable key; loader rejects protected strings; fingerprint changes when the hash changes; promotion state machine transitions. |
| Shadow/canary | Replay tests on recorded runs: challenger with a worse screen rate is rejected; breaker trips roll back. |
| End to end | Extend `verify_local.sh` with `--publish` against the fake API: manifest written and valid, warehouse rows present, second run idempotent. |
| Existing | `pytest tests` (107) and the golden set stay green on every change; `qualify_reviewers.py` runs whenever a gate hash changes. |

---

## 13. Decisions required before implementation

| # | Decision | Default assumed in this HLD | Impact if changed |
|---|---|---|---|
| 1 | Reward weights | sends-led (0.40 / 0.25 / 0.25 / 0.10) | §4.4 constants only |
| 2 | Post both angles daily as a pair? | yes, slots 06:00 & 19:00, alternating order | L2 needs pairs; without them concordance learning slows ~3× |
| 3 | Audio arm | included behind a flag, off until approved | `assets` change and a render template change |
| 4 | Golden-set growth | dual-model auto-admit, rest to digest | owner time vs speed of gate tightening |
| 5 | Class 3 code changes | agent PRs, human merge | none to this design |
| 6 | Peer watchlist | none yet; needs 30–50 handles | `collect_peers` cannot start without it |
| 7 | Alert channel | Telegram bot | pluggable |
| 8 | Shadow/canary sizes | S = 5 days, C = 12 posts | speed vs safety of promotions |

---

## 14. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Graph API field/behaviour drift (metric renames, upload flow, trial reels) | pin version; per-version metric map; contract tests from recorded responses; collectors tolerate missing metrics |
| Learner drifts toward provocation | fidelity gates immutable; admissibility and arm suspension; trust breaker on comments; home-viewer persona kept |
| Too little data → false insights | CIs on every fact; minimum n per claim; bandits over A/B; paired posts; QA signals for fast learning |
| Self-reinforcing selection bias | propensities recorded; effects estimated with inverse-propensity weighting in facts queries |
| Token expiry / account action | monthly refresh job; alerts; kill switch; no scraping |
| Cost creep (shadow doubles generation) | shadow limited to S days per challenger; daily budget cap; cheap models for classifier/peer extraction |
| Single host failure | warehouse + playbook backed up nightly (copy to object storage); jobs are idempotent and resume by fingerprint |

---

## 15. Rollout (maps to the roadmap in the proposal)

| Phase | Delivers | Exit criteria |
|---|---|---|
| 0 Close the loop | `publish` node, manifest, fake Graph API tests, collectors (insights/account/qa), warehouse, scheduler, qualification refresh, B7/B8 fixes | 14 days posted and measured with zero manual steps; every post has a valid manifest and 72h metrics |
| 1 Learn | reward view, L1 with admissibility, per-variant tone, pairs, L2 concordance, L3 cost model + clustering, comment classifier, weekly facts report | report generated weekly; legacy learning scripts retired |
| 2 Evolve | Playbook + schema + loader, fingerprint integration, change classes, shadow, canary, promote/rollback, L4, golden-set growth, analyst contract | one Class 1 promotion and one automatic rejection/rollback observed; gate TPR/FPR unchanged |
| 3 Look outward | `collect_peers`, outlier detection, pattern extraction, trend deltas, trial reels (if supported), evergreen re-post policy | peer-derived hypotheses enter the experiment queue; none bypass gates |

---

## Appendix: diagram index

| File | Shows |
|---|---|
| `hld-diagrams/01-context.png` | System context (actors, external systems) |
| `hld-diagrams/02-architecture.png` | Seven-part architecture and the closed loop |
| `hld-diagrams/03-daily-sequence.png` | Daily run → publish → collectors |
| `hld-diagrams/04-weekly-sequence.png` | Learn → insight → challenger → shadow → canary → promote/rollback |
| `hld-diagrams/05-playbook-states.png` | Playbook lifecycle state machine |
| `hld-diagrams/06-data-model.png` | Warehouse ER diagram |
| `hld-diagrams/07-dag-changes.png` | Existing DAG with modified and new nodes |
| `hld-diagrams/08-guardrails.png` | Immutable set, breakers, kill switch, audit log |

Sources: `hld-diagrams/src/*.mmd`. Re-render with `mmdc -i src/X.mmd -o X.png -b white -s 2`.
