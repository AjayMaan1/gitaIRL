# GitaIRL: Audit and Plan for an Autonomous, Self-Improving Reel Engine

*Written from two seats: the engineer who has to run this every day, and the creator who has to answer for
every reel on a 1M-follower spiritual page.*

Scope: the snapshot in `gitaIRL-latest` (`files/gitaIRL-main`, ~19.7k lines of Python, ~2.2k lines of TS/MJS,
8 design docs). I read all the docs and every module that touches generation, selection, learning, publishing
and QA. I then ran the system offline (stub LLM, placeholder images, ffmpeg preview render). Every claim marked
**[verified]** was reproduced; the commands are in Appendix A.

---

## 0. TL;DR

**What you have:** a strong, fidelity-first *production line*. Each day it locks the meaning of one verse,
writes 7 angle variants, puts them through lint, source entailment, a blind Fidelity Judge and a Red Team,
ranks the survivors, picks the top 2, makes images, renders reels, stories and covers, QA's the pixels and
certifies the exact on-screen text. 107/107 tests pass and the offline end-to-end run is green **[verified]**.
The fidelity engineering (prompt-hash qualification, fail-closed gates, certificates) is better than most
production AI systems I've seen.

**What you don't have:** a *loop*. The engine makes reels but never learns from them. Every link after "Ready
to Post!" is missing, broken, or writes to a file nobody reads:

```
 PRODUCE ──► POST ─────────► MEASURE ─────────► LEARN ──────────────► APPLY
   ✅         ❌ manual;       ❌ log_performance.py   ❌ calibrator matches 0 posts    ❌ panel-weights.json is
              uploader can't    does not exist;        (legacy paths); the bandit's      never read; the bandit's
              find the reel     human is told to       input files are never written      "exploit" is greedy 80/20
              [verified]        "set a reminder"       [verified]                         [verified]
```

**The plan:** don't make the production line bigger. Close the loop around it with five new parts and one
rule:

1. **Publish + Post Manifest**: post automatically, and record *every* creative choice against the media ID.
2. **Observe**: collect reel insights at fixed horizons, plus comments, QA telemetry and peer ("similar") content.
3. **Learn**: four small learners (arm selection, ranker calibration, QA failure mining, exemplar memory).
4. **Insight**: a weekly analyst that turns numbers into *testable hypotheses*, each backed by a query.
5. **Evolve**: a versioned **Playbook** promoted champion/challenger through offline gates, shadow runs and canary posts, with automatic rollback.

**The rule:** *the learner may change how we **rank and generate**; it may never change how we **gate**.*
Fidelity gates, thresholds and gate prompts stay outside the self-upgrade path. A Gita page that learns to be
provocative gains reach for a month and loses its trust for good. Your own audit (H5, "the system is built
to drift toward virality") already found this once.

---

## 1. What the system does today

### 1.1 Function map (as built)

```
fetch ─► lock ─► strategy ─► generate(7) ─► screen(+judge) ─► review ─► select(top-2) ─► qa_content
 │       (Philologist gate,   (tone/day,     (lint +           (Fidelity   (Angle Fit   (certificate =
 │        3-4 sourced lenses,  hook type,     entailment,       Judge +     judge +      hash of on-screen
 │        blind agreement)     structure)     repair=regen)     Red Team,   rank)        text)
 │                                                               pairwise
preflight (advisory)                                             rank)
                                        ┌───────────────────────────────────────────────┴──────┐
                                  image_prompts ─► visual_editor ─► assets ◄─────────────── captions
                                                   (per angle: images → vision QA → render → render QA)
                                                                        │
                                                                    qa_render (review.html) ─► commit (tracker)
```

`scripts/flow/` is a one-process async DAG with fingerprint-based resume (the second run skipped 15 of 16 nodes
**[verified]**), one bounded LLM client, and GATE vs ADVISORY failure policy.

| Layer | Modules | Assessment |
|---|---|---|
| Scripture & meaning | `fetch_gita_verse`, `lock_verse_meaning`, `verse_context` | Excellent. Sourced lenses, speaker/unit awareness, conservative fallback. |
| Generation | `generate_text_variants`, `classify_hook_type`, `select_daily_strategy` | Solid prompts and constraints. **No performance context reaches the writer.** |
| Fidelity QA | `screen_variants`, `check_entailment`, `review_variants`, `fidelity`, `qa_content` | Best-in-class. Fail-closed, blind, certificate-bound. |
| Reviewer governance | `reviewers.json`, `qualify_reviewers`, `run_golden_set` | The most valuable asset for self-upgrade: **any prompt change must re-qualify by hash.** |
| Ranking/selection | pairwise Bradley–Terry personas, `select_angles` | Reasonable. Scores never meet reality. |
| Visuals & render | `generate_image_prompts`, `image_providers`, `qa_image_vision`, `flow/render`, Remotion | Good pipeline; visual choices are random-by-day and not recorded. |
| Publish | `upload_instagram_reel`, `upload_youtube_short` | **Not in the DAG; broken against the current layout.** |
| Learning | `calibrate_panel`, `select_daily_strategy` (bandit), `track_user_preferences`, `weekly_consistency_check` | **Disconnected** (see §2). |

### 1.2 What a run produces (useful raw material for learning)

Per verse: `text-variants.json` (7 variants with screen results, judge scores and driving sentences, red-team
hits, pairwise records, angle fit), `qa-report.json`, `repair-feedback-*.json`, per angle `image-qa.json`,
`render-qa.json`, `qa-certificate.json`, `instagram` block in the angle JSON (caption, CTA, hashtag set, pinned
comment), plus `run-history.jsonl` and `pipeline-health.json` with LLM telemetry by role. **All of this is
written once and never aggregated across days.** It's a free QA dataset (~7 judged variants/day) that no part
of the system reads.

---

## 2. Audit: why the system can't run itself or learn today

Ordered by how much each one blocks autonomy.

### A. Autonomy blockers

| # | Finding | Evidence | Impact |
|---|---|---|---|
| A1 | **No publish step.** The DAG ends at `commit` → "Ready to Post!". Posting is manual. | `flow/pipeline.py` `commit` node | Human in the loop every day. |
| A2 | **Uploader can't find the reel.** `upload_instagram_reel.py` and `upload_youtube_short.py` look in `output/YYYY-MM-DD/gita-english-ai-v{n}.mp4` and `…/instagram-captions.md`. The pipeline writes `output/{ch}/{vs}/{angle}/gita-irl-final.mp4`. | **[verified]** `No video found in output/2026-10-31`. With `--video`, it then fails on the caption path. | Can't publish even by hand with the script. |
| A3 | **Graph API usage is likely wrong in three places** (verify against the API version you pin): (1) the resumable-upload init returns the upload URI in the JSON body (`uri`), but the code reads an `x-ig-resumable-upload-url` header; (2) the caption is "updated" on the container after upload, but caption belongs in the create call; (3) `scheduled_publish_time` is a Facebook Page feature; to my knowledge IG containers don't support it. | `upload_instagram_reel.py` `upload_video_to_hosting`, caption update block | Silent failures or unscheduled posts. Schedule from your own scheduler instead. |
| A4 | **No scheduler.** No cron, systemd timer or CI workflow. Default selection is interactive (`input()`). | grep; `select` node | Someone has to start the run and press Enter. |
| A5 | **Gate roles aren't qualified for the real model.** No `reviewer-qualification.json` ships. In production, every gate is "unqualified" until `qualify_reviewers.py` runs with the real model. Then only conservative angles are selectable. | `reviewers.is_qualified`; offline runs use `GITA_SKIP_QUALIFICATION=1` | An autonomous system must re-qualify **on every prompt-hash change**. This becomes critical once prompts evolve. |
| A6 | **Manual creator steps remain.** `pre_post_check.py` asks a human to "verify trending audio is attached" in the app. That conflicts with the "silent video" principle, and as far as I know the Graph API can't attach Instagram-library audio. | `pre_post_check.py:214,512` | A decision is needed (§3.3). |
| A7 | **Snapshot is incomplete for production render/images:** Remotion `package.json`/`index.ts`/12 components, `generate_images_gemini_web.py`, `content_calendar.py`, `library/`. Your own ARCHITECTURE-AUDIT §1.6 flags this too. | file tree | Production path can't be verified from this snapshot. |

### B. Learning loop: every link is open

| # | Finding | Evidence | Impact |
|---|---|---|---|
| B1 | **Nothing collects stats.** `log_performance.py` is referenced in 3 places and doesn't exist. The post-publish checklist tells a human to "set a reminder for 48h" and type numbers in. | grep; `pre_post_check.py:223-226` | No data ever enters the system. |
| B2 | **The tone bandit reads files nobody writes.** `retention-insights.json` / `content-insights.json` have no producer. The bandit is permanently in `day_of_year % 3` rotation. | grep **[verified]** (`no data -> rotation`) | The "A/B testing" is a calendar. |
| B3 | **When data does exist, the bandit is greedy and fidelity-blind.** I simulated a year with `reversal` ahead on retention (55 vs 41/38, n=12 per arm): it ran `reversal` on **292/365 days**. There's no uncertainty model, no veto-rate cost, and no per-mode suspension (v3 design promised "reward = engagement × certified" and "suspend a tone vetoed >30%"; only the static hazard bound shipped). | **[verified]** simulation | It would lock onto the tone your own audit says invites fabrication. |
| B4 | **Calibrator can't match posts.** It looks for `output/{date}/text-variants.json` (legacy layout) and matches posts by exact hook text. | **[verified]** 35 synthetic posts with full metrics → **0 matched pairs** | Rank weights never calibrate. |
| B5 | **Calibrator output is never read.** It writes `panel-weights.json`; the ranker reads static weights from `reviewers.json` (`rank_weights()`). | grep | Even a working calibration would change nothing. |
| B6 | **Rank scores can't be compared across days.** `rankScore` is rescaled so each verse's best = 10; BT strengths sum to 1 *within* a verse. The calibrator correlates them across posts anyway. | `review_variants.pairwise_rank` | Concordance would be noise. |
| B7 | **The system learns from itself as if it were you.** In `--auto`, the `select` node still calls `track_user_preferences.py`, recording the machine's own pick as a "user selection" (and flags every variant as an "override" because `rankScore` is now 0–10 relative). | **[verified]** `prefs.json` after an auto run: `total_sessions: 1`, overrides on every angle | Self-reinforcing bias once anything reads it. |
| B8 | **Creative choices aren't recorded, so they can't be attributed.** Visual style (`classical/minimal/photorealistic`) and Krishna iconographic tradition are seeded by date and appear only in a log line. Post time isn't recorded. Structure A/B candidates (`structure-candidates.json`) are read only by the smoke test; per-variant structure is fixed by angle. | **[verified]** `image-prompts-*.json` keys: `prompt, role, slide, position, filename`; grep | Even perfect stats couldn't say *what* worked. |
| B9 | **No within-verse tone contrast.** Tone is chosen per day, so all 7 variants share it (**[verified]**: 7/7 `mirror`). | `select_daily_strategy` → `activeStrategy` | Tone can't be compared on the same verse. Every tone comparison is confounded by verse. |
| B10 | **QA knowledge evaporates.** Screen rejects, lint hits, judge driving sentences, red-team accepted hits, image-QA rejections and repair rounds are per-run files. No aggregation, no trend, no feedback to the writer. The golden set is a static 25 entries. | file tree, grep | The cheapest learning signal you have is thrown away daily. |
| B11 | **No "similar content" input at all.** No peer/competitor, hashtag or trend ingestion. "Trending" appears only as fixed TikTok tags. | grep | Blind to what the niche is rewarding this month. |

### C. Things that are right and must be preserved

- **Gate, then rank.** Fidelity is never averaged with engagement. Keep this as a hard architectural invariant for the learner.
- **Prompt-hash qualification.** It already *is* a safe self-upgrade mechanism for gates. Extend the same idea to every evolvable artifact.
- **Certificate on rendered text.** Upload refuses uncertified reels. Keep it in the new publish node.
- **Fingerprint DAG + shadow mode (`FIDELITY_MODE=shadow`).** These are exactly the primitives needed for shadow-testing challengers.

---

## 3. What actually moves a Reels account like this one

This is the creator's view. It decides what the learner optimises.

### 3.1 Signals worth optimising (in priority order)

Instagram's leadership has publicly named **watch time, sends per reach (DM shares) and likes per reach** as the
top Reels ranking signals. For a wisdom page I'd rank them:

| Signal | Why | Source (verify names against your pinned Graph API version; Meta renamed several in 2025, e.g. `plays`/`impressions` → `views`) |
|---|---|---|
| **Sends per reach** | The reach multiplier to non-followers. "Send this to your overthinker friend" content lives or dies here. | `shares` / `reach` |
| **Saves per reach** | Evergreen value; correlates with long-tail reach and follower conversion. | `saved` / `reach` |
| **Watch-through** | `avg_watch_time / duration`. Short, dense reels win; a 14s English slide costs you here. | `ig_reels_avg_watch_time`, duration from render |
| **Follows per reach** | The real growth metric; noisy per post. | per-media if exposed; otherwise account-level daily delta attributed to the day |
| Likes per reach | Tie-breaker only. | `likes` / `reach` |
| Comments | **Weight by sentiment/kind, never raw.** Raw comments reward rage-bait. | comments endpoint + classifier |

Not available via API (as far as I know): per-second retention curve, skip rate, "not interested"/hides. Treat
them as unobservable. Don't pretend a model predicts them.

### 3.2 Guardrail signals (things the learner must never trade away)

- Fidelity: screen reject rate, judge veto rate, red-team accepted hits, repair rounds per variant.
- Audience trust: share of comments classified `wrong_meaning`, `disrespect`, `sectarian_dispute` or `ai_slop`.
  On this niche the "home viewer" backlash arrives in comments within hours.
- Account health: daily unfollows (account-level), reach of non-experiment posts (regression check).

### 3.3 Creator decisions the learner should test, not assume

- **Audio.** Silent text reels can work, but audio is usually one of the largest distribution levers. Since the
  API can't attach trending library audio, the autonomous options are a licensed/royalty-free ambient bed baked
  into the render, or silence. Make it an *arm* and let data decide. Drop the manual "attach trending audio" step.
- **Two reels per verse.** You render 2 angles/day. Post both, at two slots, in alternating order. That's a
  natural **paired experiment** on the same verse, which removes the biggest variance source (the verse itself).
  If your API version supports *trial reels* (shown to non-followers first; Meta added API support in 2025,
  verify), the second angle is a perfect trial candidate.
- **Evergreen re-posts.** `creation_history` dedups angles forever. Top-decile reels re-cut with a fresh hook
  after 6+ months are a standard, cheap win. Make it an explicit policy, not an accident of the dedup.

---

## 4. Target architecture: the closed loop

```
                ┌──────────────────────────── PLAYBOOK vN (champion) ◄──────── promote / rollback ─────┐
                │   arms & priors · writer guidance · exemplars · visual/CTA/hashtag pools · post slots │
                ▼                                                                                       │
  ┌─────────── PRODUCE (existing DAG, unchanged gates) ───────────┐                                    │
  │ fetch→lock→strategy*→generate*→screen→review→select*→qa→assets │  * reads Playbook + arm assignment │
  └───────────────────────────────┬────────────────────────────────┘                                    │
                                  ▼                                                                     │
                    PUBLISH (new node) ── Post Manifest (media_id ↔ variant ↔ every choice)             │
                                  ▼                                                                     │
   OBSERVE (scheduled) ── insights @1h/24h/72h/7d · comments · account daily · QA telemetry · peers     │
                                  ▼                                                                     │
                      WAREHOUSE (DuckDB/SQLite, single file, versioned schema)                         │
                                  ▼                                                                     │
   LEARN ── L1 arm posteriors · L2 ranker calibration · L3 QA failure mining · L4 exemplar memory      │
                                  ▼                                                                     │
   INSIGHT ── weekly report: facts (SQL) → hypotheses (LLM analyst) → experiment proposals             │
                                  ▼                                                                     │
   EVOLVE ── challenger Playbook → offline gates → shadow run → canary posts → promote ───────────────┘
                                  ▲
   GUARD ── immutable gates · budgets · circuit breakers · audit log · weekly owner digest
```

### 4.1 Publish node and Post Manifest (the missing join key)

New DAG node `publish` (GATE, after `commit`). It verifies the certificate (reuse `fidelity.verify_certificate`),
uploads using the current layout, records a manifest, and schedules itself via your own scheduler (cron/systemd
at slot times), not `scheduled_publish_time`.

`output/{ch}/{vs}/{angle}/post-manifest.json`. This one record makes everything else possible:

```jsonc
{
  "schema": "post-manifest/1",
  "mediaId": "1790...", "permalink": "...", "platform": "instagram", "postedAt": "2026-11-02T06:00:05+05:30",
  "slot": "06:00", "pairId": "BG2.47@2026-11-02", "pairOrder": 1,          // paired-experiment bookkeeping
  "verse": "BG2.47", "chapter": 2, "famous": true, "hazard": true, "verseMode": "teaching", "lockStatus": "locked",
  "variantId": "self-awareness", "textHash": "…", "certificateHash": "…",
  "playbookVersion": "pb-2026-11-01.3", "experiments": [{"id": "exp-014", "arm": "audio:ambient", "propensity": 0.5}],
  "choices": {                                                           // EVERY creative decision, structured
    "angle": "Self-Awareness", "tone": "mirror", "hookType": "open_question", "hookChars": 61, "hookWords": 10,
    "structure": "Teaching", "reelFlow": ["hook","english","applyToday"], "durationSec": 20.4,
    "visualStyle": "minimal", "krishnaTradition": "…", "imageProviders": {"hook": "gemini_api"},
    "audio": "none", "cta": {"intent": "share", "text": "Send this to your overthinker best friend."},
    "hashtagSet": "karma", "pinnedCommentType": "verse_specific", "coverSource": "cover.png"
  },
  "qa": {"repairRounds": 0, "judgeScores": {"meaning_adherence": 4, "…": 3}, "redTeamRefuted": 0,
         "imageQaRejected": 0, "verseFit": 4, "rankScore": 0.4, "rankPct": 0.57}  // rankPct = percentile within verse (fixes B6)
}
```

Code changes this implies:
- `generate_image_prompts.py`: write `visualStyle` and `krishnaTradition` into the prompt file and the angle JSON (fixes B8).
- `select_daily_strategy.py` → **per-variant tone assignment** (fixes B9), so the 7 variants cover ≥2 tones when an experiment needs it.
- `select` node: call `track_user_preferences.py` **only** when a human actually chose (fixes B7).
- Rewrite `upload_instagram_reel.py` as an importable `publish(angle_dir) -> manifest` on the verse layout (fixes A2/A3).

### 4.2 Observe: collectors (all scheduled, idempotent, append-only)

| Collector | Cadence | Writes |
|---|---|---|
| `collect_insights.py` | each post at +1h, +24h, +72h, +7d, +28d | `metric_snapshots(media_id, horizon, views, reach, shares, saved, likes, comments, avg_watch_time, total_watch_time)` |
| `collect_comments.py` | +24h, +72h | `comments(media_id, text, ts)` + classifier labels (`praise, question, wrong_meaning, disrespect, sectarian, spam, ai_slop`) via a cheap LLM role |
| `collect_account.py` | daily | follower count/delta, reach, audience online hours (if exposed) |
| `collect_qa.py` | after every run | flattens `text-variants.json`, `qa-report.json`, `repair-feedback-*`, `image-qa.json`, `render-qa.json`, `run-history.jsonl` into `qa_events` |
| `collect_peers.py` | daily | `peer_posts` via **Business Discovery** for a watchlist of ~30–50 Gita/spirituality/self-help Creator/Business accounts (caption, type, timestamp, likes, comments; no views/shares for other accounts) and **Hashtag Search** top media for ≤30 hashtags/week (API cap). No scraping: it breaks ToS and puts the account at risk. |

Decisions use the **72h horizon**. 24h is for the circuit breaker. Comparing a 6-hour-old reel to a 6-day-old
one, which is what a manual "log it in 48h" process does, is the most common analytics bug creators make.

### 4.3 Reward: one number, baseline-normalised, with constraints

```
z(m)      = (log1p(m_per_reach) − rolling_median_28posts) / rolling_MAD_28posts      # de-trends account growth & seasonality
reward    = 0.40·z(sends) + 0.25·z(saves) + 0.25·z(watch_through) + 0.10·z(follows)   # start here; owner-tunable
constraint: post is "admissible" only if certified, repairRounds ≤ 1, and negative-comment share < p90 of history
```

The existing `ENGAGEMENT_WEIGHTS` (shares 4 / saves 3 / comments 2 / likes 1) is a fine instinct, but it uses
raw per-view rates that aren't de-trended, and unweighted comments. Replace it.

### 4.4 Learn: four small learners (no deep learning needed)

**L1. Arm selection (replaces the greedy bandit).** Thompson sampling over a *small* factored arm set with
Gaussian posteriors on `reward`:
`tone × hookType-family × CTA intent × visualStyle × audio × slot`. Each is a separate bandit, not a combinatorial
one, because the data can't support interactions (§5). Properties the current one lacks:
- uncertainty-aware exploration (no fixed 30%); priors from the current defaults;
- **fidelity-cost-aware:** an arm's sampled value is multiplied by its posterior *admissibility* (1 − veto/repair rate from `qa_events`), and an arm with veto rate > 30% over its last 20 uses is suspended per verse mode (this implements what DESIGN-REVIEW-CHAIN-V3 promised);
- **hard bounds stay code:** `reversal` never on hazard verses or conservative locks; `statistical_anchor` stays behind the facts whitelist;
- it logs propensities into the manifest, so effects can be estimated without bias later.

**L2. Ranker calibration (makes the personas earn their weight).** Every posted *pair* (two angles of one verse,
alternating order) gives a real label: which one won on `reward`. Measure each persona's pairwise concordance on
those labels. This is what `calibrate_panel.py` intended, done on comparable units. Then:
- move `cold_viewer`/`home_viewer` weights within `reviewers.json` bounds [0.3, 0.7] → writes a **Playbook** value, not a side file (fixes B5);
- **ground the personas:** add 3–5 real historical winner/loser pairs (retrieved by similar verse/angle) to the pairwise prompt as few-shot context. Promote only if replayed concordance on held-out pairs improves (§4.6);
- if concordance stays < 0.55 after 30 pairs, rank falls back to lint/fit order (already designed).

**L3. QA failure mining (learn from QA).** Aggregate `qa_events` weekly:
- **cost model:** repair/veto rate and LLM calls per `tone × angle × hookType × verseMode` feed L1 as admissibility;
- **recurring failure → writer guidance:** cluster judge driving sentences, red-team accepted hits and lint hits. The top recurring patterns (e.g., "therapist tone drifts into 'your brain is wired'", "Career angle on Ch. 12 stretches into productivity") become a `writerGuidance` block in the Playbook. It's a *challenger*, promoted only if first-pass screen pass rate rises in shadow (§4.6);
- **golden set grows from production:** every red-team hit the Judge *accepted*, and every judge veto with a quoted driving sentence, is a candidate misreading fixture. Auto-admit only when a second model (`JUDGE_CMD`) independently agrees; otherwise queue it for the weekly digest. A growing golden set is how the gates get *stricter* over time without anyone editing them;
- **image QA:** rejection rate by `provider × slide × visualStyle` feeds provider routing and the visual-style arm.

**L4. Exemplar memory (learn from winners).** Keep an embedding index (local, e.g. sqlite-vec or FAISS) of
posted variants with their `reward`. At generation time, retrieve 3 top-decile hooks/daily-life examples from
*other* verses with the same angle, and give them to the writer as style references ("match the energy, never
reuse wording or claims"). The existing screen, Judge and Red Team still run on every output, so exemplar
influence can't carry a misreading through. Peer outliers (§4.5) can enter the bank only as *pattern
descriptions*, never text.

### 4.5 Similar-content intelligence

1. **Outlier detection:** for each peer account, flag posts > 3× that account's rolling median engagement-per-follower.
2. **Pattern extraction (LLM, cheap model):** for each outlier, extract structured features (hook form, hook length,
   topic, verse cited, CTA, caption length, format: text-reel/talking-head/carousel). Text only; no copying.
3. **Trend deltas:** which features are over-represented among this month's outliers vs last quarter's.
4. **Output:** *hypotheses*, never direct changes. Example: "6 of 9 outliers used question hooks ≤ 8 words; our
   hooks average 11 words." That becomes a hook-length experiment in L1.
5. **Calendar:** `special-dates.json` + peer spikes around festivals (Gita Jayanti, Janmashtami) → slot/theme
   suggestions. Verse order stays sequential (brand promise); only packaging adapts.

### 4.6 Insight → Evolution: the Playbook and the promotion pipeline

**Playbook** = one versioned, hash-addressed JSON that holds *everything the learner may change*:
arm priors/posteriors, tone/hook/CTA/hashtag/visual pools and weights, post slots, writer guidance block,
exemplar selection rules, persona weights (within bounds) and persona few-shot pairs. Nodes read
`playbook.current` through the `RunContext`; its hash joins the DAG fingerprint, so a promotion re-runs exactly
the affected nodes (you already built this mechanism).

**Change classes decide the gate:**

| Class | Examples | Who can change it | Promotion path |
|---|---|---|---|
| **0: parameters** | arm posteriors, slot times, hashtag/CTA pool weights, persona weights inside bounds | learner, automatically | nightly; bounded step size; auto-rollback on guardrail breach |
| **1: generation prompts & exemplars** | writer guidance block, exemplar rules, visual-editor guidance, persona few-shots | learner proposes | offline (lint on prompt, golden set still passes, replay backtest) → **shadow** (N days generating both champion and challenger variants; compare first-pass screen rate, veto rate, angle fit, LLM cost; post champion only) → **canary** (≤ 1 post in 4) → promote if reward ≥ champion and guardrails hold |
| **2: gates** | fidelity thresholds, gate prompts, `reviewers.json` gate roles, lint rules, hazard/contested lists, certificate | **never the learner** | human-approved PR, then `qualify_reviewers.py` by prompt hash (existing) |
| **3: code** | new nodes, schema | agent may open a PR | tests + `verify_local.sh --full` + golden set in CI; **human merges**. Fully autonomous code changes on a 1M-follower religious page is a risk I wouldn't take; Classes 0–1 deliver most of the upside. |

**Insight report (weekly, `reports/insights-YYYY-WW.md` + JSON):**

```
FACTS (SQL, deterministic)           Sends/reach z by tone (n, 80% CI) · QA veto rate by angle×mode · top/bottom 5 posts
                                     with their manifests · peer outlier features vs ours · experiment status
HYPOTHESES (LLM analyst, judged)     each = {claim, evidence_query_id, effect_estimate, confidence, proposed_change,
                                     change_class, experiment_design, risk_to_fidelity}
DECISIONS (code)                     class-0 applied · class-1 challengers opened · class-2/3 sent to owner digest
```

The analyst may only cite numbers returned by the stored queries. A claim without an `evidence_query_id` is
dropped. This is the same "quote your source" discipline as your lock lenses.

### 4.7 Guardrails and kill switches

- **Immutable set:** gate prompts, thresholds, lint, hazard/contested lists and certificate logic. The Playbook schema doesn't contain these keys; the loader rejects any that appear.
- **Budgets:** existing `GITA_LLM_BUDGET` + a daily $ cap for LLM, image APIs and analyst calls.
- **Circuit breaker:** two consecutive posts below p10 of the 24h baseline, or a negative-comment spike, → freeze experiments, revert to last champion, notify.
- **Publishing breaker:** any certificate mismatch, fidelity-mode ≠ enforce, or unqualified gate → no post (hold the slot; don't fill it with something unreviewed).
- **Audit log:** every autonomous change = `{from, to, class, evidence, promotedBy, at}`; `review.html` shows the Playbook diff of the day.
- **Owner digest (weekly, 5 minutes):** what changed, what's being tested, golden-set candidates awaiting a second opinion, class-2/3 proposals.

---

## 5. Statistics reality check (sizes the ambition)

At 2 posts/day you get ~700 posts/year. Reels outcomes are heavy-tailed. **Assume** a coefficient of variation
of ~0.6 on a per-reach rate after log/baseline normalisation. Detecting a 20% lift between two arms at 95%/80%
power needs roughly `2·(1.96+0.84)²·0.6²/0.2² ≈ 140 posts per arm`, which is about **5 months for one clean
two-arm comparison.** So:

- keep arms few and factored; estimate main effects, not interactions;
- prefer bandits (minimise regret) over fixed A/B tests, and paired same-verse posts (cut variance);
- let QA signals (daily, ~7 variants) and shadow runs do the fast learning; let engagement do the slow, decisive learning;
- measure your real CV from the first 60 posts and recompute these numbers before trusting any "insight".

---

## 6. Roadmap

| Phase | Goal | Work (files) | Exit criteria |
|---|---|---|---|
| **0: Close the loop** (~1–1.5 wk) | Post and measure without a human | `publish` node + `post-manifest.json`; rewrite uploader on verse layout and fix Graph API flow (A2/A3); scheduler (systemd timer/cron: `run` at T-3h, `publish` at slots, collectors hourly); scheduled `qualify_reviewers.py` on prompt-hash change (A5); record visual style/tradition/slot (B8); stop auto-mode preference logging (B7); `collect_insights.py`, `collect_account.py`, `collect_qa.py`; DuckDB warehouse | 14 consecutive days posted and measured with zero manual steps; every post has a complete manifest and 72h metrics |
| **1: Learn** (~2–3 wk) | Decisions driven by evidence | Baseline-normalised reward; Thompson L1 with admissibility + suspension; per-variant tone; paired posting; L2 concordance on pairs; L3 cost model and failure clustering; comment classifier; weekly facts report | Weekly report generated; bandit posteriors visible in `review.html`; old `select_daily_strategy`/`calibrate_panel` paths removed or rewired |
| **2: Evolve** (~3–4 wk) | Safe self-improvement | Playbook + loader + hash in fingerprint; change classes; shadow mode for challengers (reuse DAG + `FIDELITY_MODE=shadow`); canary; auto-rollback; L4 exemplar memory; golden-set growth with dual-model agreement; analyst role with evidence-query contract | ≥1 class-1 challenger promoted on evidence, ≥1 rejected and rolled back automatically, golden set grown, gate FPR/TPR unchanged or better |
| **3: Look outward** (~2 wk) | Learn from the niche | `collect_peers.py` (Business Discovery + Hashtag Search within caps), outlier detection, pattern extraction, trend deltas → hypotheses; trial reels if supported; evergreen re-post policy | Peer-derived hypotheses enter the experiment queue; none bypass gates |

**First-week quick wins** (each ≤ 1 day, independent): fix A2, B7 and B8; move tone to per-variant; add the
`publish` node behind a `--publish` flag; make `collect_qa.py` aggregate what you already write.

---

## 7. Decisions I need from you

1. **Reward weights:** sends-led (my recommendation) vs saves-led. This sets the page's personality.
2. **Posting both angles daily** as a paired experiment, or one post plus trial reel?
3. **Audio:** allow a royalty-free ambient bed as a tested arm, or keep "silent" as a brand rule?
4. **Golden-set growth:** dual-model auto-admit only, or also a 5-minute weekly owner review? (Your "no human in the loop" rule vs. the one place a human is cheapest and most valuable.)
5. **Class-3 (code) changes:** agent-opened PRs with human merge (recommended), or not at all?
6. **Peer watchlist:** which 30–50 accounts count as "similar content"?

---

## Appendix A: How the findings were verified

Environment: Python 3.12 venv (`pytest jsonschema Pillow numpy requests`), ffmpeg, no network/LLM/Gemini/Remotion.

```bash
cd files/gitaIRL-main
python -m pytest tests -q                      # 107 passed in 187s
bash scripts/verify_local.sh                   # e2e BG 2.47: 2 angles rendered, render QA pass, resume: 15 SKIP / 1 OK

# A2: uploader vs current layout
python scripts/upload_instagram_reel.py --version 1
#   [ERROR] No video found in output/2026-10-31
python scripts/upload_instagram_reel.py --video output/2/47/self-awareness/gita-irl-final.mp4 --dry-run
#   [ERROR] output/2026-10-31/instagram-captions.md not found.

# B4: calibrator with 35 synthetic posts that carry the real hooks + full metrics
python scripts/calibrate_panel.py              # Matched pairs: 0 → INSUFFICIENT MATCHES

# B2/B3: bandit without / with data (simulated 365 days, reversal ahead by 14 points, n=12/arm)
#   no data -> rotation (None) ; with data -> {'reversal': 292, 'mirror': 37, 'therapist': 36}

# B7: prefs.json after one --auto run → total_sessions 1, user_overrides=1 on every angle
# B8: image-prompts-*.json keys = {prompt, role, slide, position, filename}; style only in logs ("Visual style: minimal")
# B9: text-variants.json → hookStrategy = mirror for 7/7 variants
# B1/B2/B5: grep -rn "log_performance|retention-insights|content-insights|panel-weights" → readers only, no writers
```

Items marked "verify" (Graph API field names, scheduling support, trial-reel API, metric availability) depend on
the API version you pin. Check them against Meta's current docs before implementation. Everything else above
is taken from the code as shipped.
