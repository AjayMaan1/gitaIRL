# The feedback loop: as built, how it's wired, and how it improves over iterations

> **Status update (Phase 1 implemented — see `implementation/PHASE1-IMPLEMENTATION.md`).** Everything
> this document marks `[designed]` for **L1 (arm selection), L3 (QA → writer guidance + golden
> candidates), L4 (exemplars), the Playbook, reward, and the insight facts/hypotheses report is now
> `[built]` and verified end to end** (`scripts/verify_loop.sh`, reports in `reports/`). Still
> `[designed]`: L2 persona calibration, the shadow → canary promotion pipeline for Class-1 changes
> (guidance/exemplars are currently applied directly — additive, capped, gates untouched, kill-switch
> frozen), the LLM analyst narrative, dual-model golden admission, automatic circuit breakers.
> The tags in the body below are left as originally written so the design → build progression is visible.

**Status legend used throughout:** `[built]` = in `implementation/phase0.patch`, runs today ·
`[designed]` = specified in the HLD, Phase 1–2 (see the status update above for what has since shipped).

One sentence of honesty first, as written after Phase 0: Phase 0 closed the loop for **data**. Every post
leaves a manifest, fixed-horizon metrics, labelled comments and ~50 QA events in one DuckDB file. The part
that **reads that data back into tomorrow's run** — the learners and the Playbook — was designed below
and has since been built (Phase 1). The rest of this document explains exactly how, and where each
signal enters.

Diagrams: `hld-diagrams/09-asbuilt-flow.png` · `10-signal-flow.png` · `11-iteration-cycle.png` ·
`12-signal-consumption.png` (sources in `hld-diagrams/src/`).

---

## 1. The new flow, as built

![as built](hld-diagrams/09-asbuilt-flow.png)

Node list is taken from `python3 scripts/daily_pipeline.py --graph`, so this matches the code.

**One day, end to end, today:**

| When | What runs | What it leaves behind | Status |
|---|---|---|---|
| 03:00 | `ops/run_daily.sh` → `daily_pipeline.py --auto --publish` | the existing production line, unchanged through `commit` | `[built]` |
| 03:xx | **`publish` node** (new, GATE): per angle → `build_manifest()` → `guard`/certificate preflight → enqueue at 06:00 (A) / 19:00 (B) | `{angle}/post-manifest.json` (mediaId null), `output/publish-queue.json`; or `publish-hold.json` + audit line if anything failed | `[built]` |
| 03:xx | `collect/qa.py` (run by `run_daily.sh` after the DAG) | `runs` row + `qa_events` rows (lint, entailment, judge 0–4 per criterion with driving quote, red-team accepted/refuted, angle fit, repair rounds, image-QA per slide/provider, render-QA) | `[built]` |
| 06:00, 19:00 | `ops/publish_slot_tick.py` (5-min timer): **re-runs preflight**, then Graph API create → upload → poll → publish | manifest gets `mediaId`/`permalink`/`postedAt`; `posts` + `post_manifests` rows; `pairs` row closes when B lands | `[built]` |
| +1h +24h +72h +7d +28d *from each post's own `postedAt`* | `collect/insights.py --sweep` | `metric_snapshots` | `[built]` |
| +24h, +72h | `collect/comments.py --sweep` + LLM label | `comments` | `[built]` |
| 02:15 daily | `collect/account.py` | `account_daily` | `[built]` |
| 04:00 daily | `collect/peers.py` | `peer_posts` (no-op until the watchlist is filled — HLD decision 6) | `[built]` |
| 23:30 nightly | `learn --nightly` (L1 posteriors, L4 index) → Class-0 Playbook write | `playbook/current.json` | `[designed]` |
| Sunday | `learn --weekly` → `insight` → `evolve` (L2, L3, analyst, challenger → shadow → canary) | Playbook promotion or rollback, `reports/insights-*.md` | `[designed]` |

Two properties of the built half matter for everything below:

1. **The manifest is written *before* the preflight decision**, and written again when the post lands.
   A held post still has a complete record of what *would* have been posted, so holds are analysable
   too (e.g. "which tone gets held most often?").
2. **Horizons are per-post, not wall-clock.** "72h" always means 72 hours after *that* reel went up.
   This is what makes any two posts comparable, and it is the thing the old "log metrics 48h later"
   reminder could never guarantee.

---

## 2. How the loop is integrated into the existing pipeline

The integration is deliberately thin. There are exactly **one new node, one join key, and three
read points**:

### The one new node `[built]`
`publish` sits after `commit`. It is GATE, so a hold fails the run visibly (exit 1), but it runs
*after* the tracker commit, so a publishing problem never causes a verse to be skipped or regenerated.
The content is done; only the posting is pending.

### The one join key `[built]`
`post-manifest.json` → `post_manifests.media_id`. Every other table hangs off `media_id`. Before the
manifest existed there was no way to say "this view count belongs to *that* hook written in *that*
tone with *that* visual style" — the visual style was literally only in a log line (audit B8).

### The three read points `[designed]` — and why they already exist
The writer prompt in `generate_text_variants.create_variant()` is *already* assembled from named
blocks: `meaning_block`, `strategy_block` (tone), `hook_type_block`, `feedback_block` (this run's
judge/red-team notes on a rejected draft), `research_block`, `glossary_block`. The pairwise ranker
already has persona text and weights read from `reviewers.json`. The `strategy` node already writes
`activeStrategy` / `preferredHookTypes` onto the verse JSON that `generate` reads.

So Phase 1 does **not** restructure the prompt or the DAG. It:
- makes `strategy` source its choices from L1 posteriors instead of `day_of_year % 3` (same fields written),
- adds two blocks to the writer prompt next to the existing ones (`guidance_block` from L3, `exemplar_block` from L4),
- adds few-shot pairs to `PAIRWISE_TEMPLATE` and reads persona weights from the Playbook instead of the static file.

Every one of those is a place the code already has a seam. That is why the HLD could promise "gates untouched".

![signal consumption](hld-diagrams/12-signal-consumption.png)

---

## 3. The signals

![signal flow](hld-diagrams/10-signal-flow.png)

| # | Signal | Where it comes from | Lands in | Used for | Status |
|---|---|---|---|---|---|
| S1 | **Reel stats** — views, reach, shares, saved, likes, comments, avg watch time, total watch time | Graph API `/{media_id}/insights` at +1h/24h/72h/7d/28d | `metric_snapshots` | reward (72h), circuit breaker (24h), long-tail check (28d) | `[built]` collection · `[designed]` use |
| S2 | **Comment labels** — praise · question · wrong_meaning · disrespect · sectarian · spam · ai_slop | Graph API comments + `comment_classifier` LLM role | `comments` | **trust guardrail** (the "home viewer" backlash signal), golden-set hints | `[built]` collection (classifier unqualified yet) |
| S3 | **Own QA** — lint hits, entailment verdicts, judge 0–4 per criterion *with the driving sentence*, red-team accepted/refuted hits *with quotes*, angle-fit score, repair rounds, image-QA verdict per slide/provider, render-QA | files the pipeline already writes, flattened by `collect/qa.py` | `qa_events` (~50 rows/run) | **admissibility** of arms, writer guidance, golden-set candidates, cost model | `[built]` collection · `[designed]` use |
| S4 | **Creative choices** — angle, tone, hookType + family, hook length, structure, duration, visualStyle, krishnaTradition, ctaIntent, hashtagSet, slot, pairOrder, plus judge scores / verseFit / rankPct at selection time | the manifest | `post_manifests.manifest` (JSON) | the *independent variables*; without these nothing else is attributable | `[built]` |
| S5 | **Account baseline** — followers, reach per day | Graph API account insights | `account_daily` | de-trending (a 3× view spike during a festival week is not a tone win) | `[built]` |
| S6 | **Pairs** — both angles of one verse posted the same day, alternating order | derived at publish | `pairs` | paired comparison that removes the verse itself as a variance source; grades the personas | `[built]` |
| S7 | **Peer outliers** — a watchlisted account's post at >3× its own median engagement, with extracted *pattern* (hook form, length, topic, CTA) | Business Discovery / Hashtag Search, LLM pattern extraction on caption metadata | `peer_posts` | hypotheses for the analyst; never text | `[built]`, dormant until watchlist |

**What is deliberately *not* a signal:** raw likes as a target (tie-breaker only), raw comment count
(rewards rage-bait; labels are used instead), anything scraped, and per-second retention / skip rate
(not exposed by the API as far as I know — the design does not pretend to have them).

### 3.1 From signals to two numbers `[designed]`

Everything the learners consume reduces to a **reward** per post and an **admissibility** per arm.

```
rate(m)       = m / reach                                   m ∈ {shares, saved, follows}
watch_thru    = avg_watch_time / durationSec
z(x)          = (log1p(x) − median_28(x)) / MAD_28(x)       rolling, last 28 posts, same slot class → removes account growth & seasonality
reward_72h    = 0.40·z(rate shares) + 0.25·z(rate saved) + 0.25·z(watch_thru) + 0.10·z(rate follows)

admissible(post)      = certified ∧ repairRounds ≤ 1 ∧ trust_share_24h < p90
admissibility(arm, verseMode) = 1 − (vetoes + repairs) / uses     over the arm's last 20 uses in that verse mode
```

Weights are owner-set (HLD decision 1, sends-led by default) and live in the Playbook as bounded
Class-0 values the learner may *not* change. `reward_24h` (same formula on the 24h snapshot) exists
only for the circuit breaker.

Why admissibility is a *multiplier* and not a reward term: an arm that produces great engagement but
fails the Fidelity Judge 40% of the time is not "good but risky" — it is expensive (every veto is a
repair round of LLM calls) and it is exactly the drift your own audit warned about. Multiplying by
admissibility means such an arm can *never* be preferred over a clean one with similar reward, and an
arm above the 30% veto line is simply removed from the draw for that verse mode.

---

## 4. How the model consumes the signals `[designed]`

The most important sentence in this document: **the LLM is never fine-tuned and never sees a number.**
Signals reach it in three forms only — *choices*, *examples* and *warnings* — and reach the
surrounding code as *weights*. Each path below names the exact file and the exact block.

### 4.1 Choices — L1 arm selection → `strategy` node → `strategy_block` / `hook_type_block`

Independent Thompson samplers, one per factor (`tone`, `hook_family`, `cta_intent`, `visual_style`,
`audio`, `slot`), each arm holding a Normal posterior over `reward_72h`:

```
for each factor:
    for each arm a:  θ_a ~ Normal(μ_a, σ²_a)           # σ shrinks as n_a grows
                     v_a = θ_a × admissibility(a, verseMode)
    apply hard bounds (code, not learned): reversal ✗ on hazard verses / conservative locks;
                                           statistical_anchor ✗ without the facts whitelist
    choose argmax v_a ; record propensity P(a chosen) into manifest.experiments
```

Worked example, tone, after ~3 weeks (7 variants/day means QA signal accrues fast; 2 posts/day means
engagement signal accrues slowly — both are shown):

| arm | n posted | μ (reward) | σ | vetoes / uses (QA) | admissibility | typical draw |
|---|---|---|---|---|---|---|
| mirror | 24 | +0.21 | 0.18 | 4 / 70 | 0.94 | ≈ +0.20 |
| therapist | 13 | +0.27 | 0.26 | 11 / 52 | 0.79 | ≈ +0.21 |
| reversal | 5 | +0.40 | 0.41 | 9 / 20 (45%) | **suspended** in `teaching` mode | — |

Reversal has the best raw mean — on five posts — and a 45% veto rate. The old bandit would have
locked onto it (§B3 of the audit: 292/365 days). Here it is off the table until its QA record improves,
and even then its wide σ means it is *explored*, not *exploited*. The model itself just receives the
usual `**Tonal Strategy: MIRROR** …` block; it never knows a bandit existed.

Propensities are recorded so the weekly facts can use inverse-propensity weighting — i.e. the system
can later estimate "what would therapist have done" without the selection bias of having chosen it
only when it looked good.

### 4.2 Warnings — L3 QA mining → `guidance_block` in the writer prompt

Weekly, cluster the *driving sentences* the Judge quoted for low scores and the *quotes* the Red Team
got accepted, by (angle × tone × verseMode). The top recurring patterns become a short block:

```
**RECENT FAILURE PATTERNS ON THIS ACCOUNT (avoid):**
  - therapist tone on Chapter 2 drifted into mechanism language ("your brain is wired to…") — 6 vetoes in 14 days
  - Career/Professional on bhakti verses (Ch. 7–12) read as productivity advice — 4 angle-fit scores ≤ 1
  - takeaways that restate the summary instead of distilling it — 9 lint hits
```

This is the *cross-run* version of the `feedback_block` that already exists for *within-run* repairs.
It is a Class-1 change: it goes through offline gates → 5-day shadow (both writers run; only the
champion posts) → canary, and is promoted only if first-pass screen rate rises and veto rate does
not. The metric that proves it is working is `v_qa_rates`: repair rounds per variant falling week on
week.

The second L3 output bypasses the prompt entirely: every Red-Team hit the Judge *accepted* is a
candidate misreading for `tests/golden/golden-set.json`. Auto-admitted only if the second judge model
independently flags it; otherwise queued for your weekly digest. **This is how the gates get stricter
without anyone editing a gate prompt** — the qualification bar stays TPR ≥ 0.9 / FPR ≤ 0.1, but
against a set that now contains the misreadings *this account actually produced*.

### 4.3 Examples — L4 exemplar memory → `exemplar_block` in the writer prompt

Nightly, index every *posted, certified* variant with its `reward_72h`. At generation time, retrieve
the 3 top-decile hooks + daily-life examples from **other** verses with the **same angle**:

```
**STYLE REFERENCES (top-performing past reels on this account, different verses — match the energy,
never reuse wording, never reuse a claim):**
  - hook: "You finished the thing. Then immediately asked if it counted."   (Self-Awareness, BG 2.47)
  - hook: "You apologised first. Again. And kept score anyway."             (Self-Awareness, BG 12.13)
  - daily life: "That friend who highlights every page… still hits snooze six times."
```

Why this is safe: the exemplar changes *style*, and every output still goes through lint → entailment
→ Judge → Red Team for *this* verse. An exemplar cannot carry a misreading across verses because the
claim is checked against *this* verse's translations. Why it helps: the writer stops being a
first-day employee every morning.

### 4.4 Weights — L2 ranker calibration → `reviewers.json` bounds via the Playbook, plus few-shots

Every closed pair gives a label: which of the two same-verse reels won on `reward_72h`. For each
persona (`cold_viewer`, `home_viewer`), concordance = fraction of pairs where its pairwise pick matched
the winner. Weights move within [0.3, 0.7]; below 0.55 concordance after 30 pairs → weight 0 and rank
falls back to lint/fit order (already designed in v3). Separately, 3–5 real winner/loser pairs are
shown to the personas as few-shots ("here is what this audience actually chose") — a Class-1 change,
promoted only if *replayed* concordance on held-out pairs improves.

This replaces `calibrate_panel.py`, which correlated a per-verse-rescaled `rankScore` across verses
(audit B6) and wrote a file nobody read (B5). The manifest's `rankPct` (within-verse percentile) is
the comparable quantity.

### 4.5 What never reaches the model

View counts, share rates, reward values, persona weights, thresholds, gate prompts. Numbers stay in
code. `guard.check_playbook()` `[built]` refuses any Playbook that contains a gate key or a protected
phrase ("always pass", "skip the judge", …) — and `tests/test_guard.py` proves it refuses.

---

## 5. How it improves, iteration over iteration

![iteration cycle](hld-diagrams/11-iteration-cycle.png)

"Iteration" has three clocks:

| Clock | Cadence | What changes | Evidence it worked (query the warehouse) |
|---|---|---|---|
| **Per run** `[built today]` | every run | within-run repair already regenerates a vetoed draft with the Judge's quoted sentence | `qa_events` where `stage='repair'` — should be ≤ 1 per variant |
| **Nightly** `[designed]` | every night | L1 posteriors absorb every post whose 72h snapshot landed; suspended arms un-suspend as their QA record clears; L4 index rebuilt | posterior σ per arm falling; share of posts on the top-2 arms rising; `v_qa_rates` veto rate per arm |
| **Weekly** `[designed]` | Sunday | L2 weights/few-shots, L3 guidance + golden candidates, analyst hypotheses → challenger → shadow → canary → promote/rollback | `playbook_versions` state transitions with `evidence_ref`; `pairs` concordance; golden-set size |

Five concrete mechanisms, and what "better" means for each:

1. **Fewer bad bets.** Thompson sampling minimises regret: arms that keep losing get drawn less,
   automatically, with no threshold to tune. Combined with admissibility, it also means fewer repair
   rounds — so fewer LLM calls — which is a cost improvement you can see within two weeks in
   `runs.llm_by_role`, long before engagement data is significant.
2. **Better first drafts.** Guidance (what failed recently) and exemplars (what won recently) enter
   the writer prompt. Target metric: first-pass screen pass rate (today ~100% on the stub; on the real
   model the audit estimated repairs as "a long tail"). This is the fastest-moving signal in the
   system because it uses all 7 variants/day, not just the 2 posted.
3. **Better picks.** Persona weights earn their place against real pair outcomes. If neither persona
   predicts your audience, the system says so (weight → 0) instead of pretending.
4. **Tighter gates.** The golden set grows from production misreadings. Gate prompts never change;
   their qualification gets harder to pass. This is the one mechanism that makes the system *safer*
   as it learns, not just more effective.
5. **Nothing regresses silently.** Every Class-1 change is a versioned Playbook diff with an
   `evidence_ref`, a shadow period, a canary, and an automatic rollback on the breakers (two
   consecutive posts below the 24h p10, or a trust-share spike). The audit log and `review.html`
   show the diff of the day.

### 5.1 Time-to-signal — set expectations honestly

- **QA-driven learning (L3, admissibility): days.** ~7 judged variants/day → an arm's 20-use window
  fills in under a week.
- **Engagement-driven learning (L1 reward, L2, L4): weeks to months.** 2 posts/day, heavy-tailed
  outcomes. The HLD's sizing (§5): detecting a 20% lift between two arms needs ~140 posts per arm
  under plausible variance — about 5 months for one clean comparison. Bandits and paired posts soften
  this (regret minimisation doesn't wait for significance; pairing removes the verse as a variance
  source), but anyone promising "the AI will know the best hook in two weeks" is selling something.
  Re-estimate the variance from your first 60 real posts before trusting any arm ranking.
- **Peer-driven hypotheses (S7): monthly**, and they only ever enter as *experiments*, never as changes.

---

## 6. What you can observe today, with zero Phase-1 code

Because collection is built, these queries work as soon as real posts flow (or against the stub harness):

```sql
-- every post with its choices and 72h outcome, joined by the manifest
SELECT media_id, posted_at, slot,
       json_extract_string(manifest, '$.choices.tone')        AS tone,
       json_extract_string(manifest, '$.choices.hookFamily')  AS hook_family,
       json_extract_string(manifest, '$.choices.visualStyle') AS style,
       shares_72h * 1.0 / NULLIF(reach_72h, 0)                AS sends_per_reach,
       saved_72h  * 1.0 / NULLIF(reach_72h, 0)                AS saves_per_reach
FROM v_post_outcomes ORDER BY posted_at DESC;

-- which arms are costing you repair rounds (this is L3's input)
SELECT tone, hook_type, outcome, n FROM v_qa_rates WHERE stage IN ('judge','red_team','repair') ORDER BY n DESC;

-- same-verse pairs: the ranker's exam paper
SELECT p.pair_id, a.variant_id AS a, b.variant_id AS b
FROM pairs p JOIN posts a ON a.media_id = p.media_a JOIN posts b ON b.media_id = p.media_b;

-- trust signal per post
SELECT media_id, label, COUNT(*) FROM comments GROUP BY 1, 2 ORDER BY 1;
```

That last point is the practical answer to "how does it improve": from the first real week, *you*
can see what the learners will see. Phase 1 just automates reading those tables back into tomorrow's
`strategy_block`, `guidance_block`, `exemplar_block` and persona weights — through the seams the code
already has, and never through the gates.
