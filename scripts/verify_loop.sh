#!/usr/bin/env bash
# Offline verification of the CLOSED LOOP (produce → publish → collect → learn → next run uses it), on any
# machine with python3 + ffmpeg + duckdb. Stub LLM, stub Graph API, local images, ffmpeg preview render.
#
#   bash scripts/verify_loop.sh              # 3 simulated days (~4-6 min), assertions, LOOP-REPORT.md
#   GITA_VERIFY_LOOP_DIR=/tmp/x bash scripts/verify_loop.sh
#
# What it proves (each line is asserted, the run fails loudly if any is false):
#   INNER LOOP  day 1's vetoed first drafts (forced via STUB_JUDGE=veto_unless_repaired) → qa_events →
#               weekly L3 mining → writerGuidance in the Playbook → present in EVERY day-2 writer prompt
#   OUTER LOOP  day 1/2 posts → stub insights at forced horizons → post_rewards → L1 posteriors move;
#               arm assignments (with propensities) recorded on every manifest; peer outliers → hypotheses
#   E2E         publish via queue + slot tick AND via --publish-now; pairs close; manifests valid;
#               Playbook versions archived; insight report written; guard holds on kill switch
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
WORK="${GITA_VERIFY_LOOP_DIR:-/tmp/gita-verify-loop}"
PY="${PYTHON:-python3}"
rm -rf "$WORK"; mkdir -p "$WORK/output" "$WORK/prompts1" "$WORK/prompts2" "$WORK/prompts3"
cp scripts/data/verse-tracker.json "$WORK/tracker.json"
cat > "$WORK/peers.json" <<'EOF'
{"accounts": [{"username": "peer_gita_daily", "niche": "gita"}, {"username": "peer_dharma_talks", "niche": "spirituality"}], "hashtags": ["bhagavadgita"]}
EOF

export GITA_OUTPUT_DIR="$WORK/output" GITA_TRACKER_PATH="$WORK/tracker.json" GITA_HISTORY_PATH="$WORK/hist.json" \
       GITA_PREFS_PATH="$WORK/prefs.json" GITA_QUALIFICATION_PATH="$WORK/qual.json" \
       GITA_DATASET_DIR="$ROOT/tests/fixtures/dataset" CLAUDE_CMD="$PY $ROOT/tests/stub_claude.py" \
       STUB_GOLDEN_FILE="$ROOT/tests/golden/golden-set.json" FIDELITY_MODE=enforce GITA_SKIP_QUALIFICATION=1 \
       GITA_IMAGE_PROVIDERS=local GITA_RENDER_MODE=ffmpeg GITA_SKIP_LIBRARY=1 \
       GITA_WAREHOUSE_PATH="$WORK/warehouse.duckdb" GITA_GUARD_DIR="$WORK/guard" \
       GITA_PLAYBOOK_DIR="$WORK/playbook" GITA_PLAYBOOK_PATH="$WORK/playbook/current.json" \
       GITA_REPORTS_DIR="$WORK/reports" GITA_PEER_WATCHLIST="$WORK/peers.json" \
       GITA_GRAPH_API_BACKEND=stub GITA_IG_CREDENTIALS_PATH="$WORK/no-creds.json" \
       STUB_IG_BIAS='{"substring": "hold less", "shares_mult": 2.5}'

FAILS=0
check () { if eval "$2"; then echo "  PASS  $1"; else echo "  FAIL  $1"; FAILS=$((FAILS+1)); fi; }
sql () { "$PY" - "$1" <<'EOF'
import sys, duckdb, os
con = duckdb.connect(os.environ["GITA_WAREHOUSE_PATH"], read_only=True)
r = con.execute(sys.argv[1]).fetchall()
print(r[0][0] if r and len(r[0]) == 1 else r)
EOF
}
run_day () {  # $1 label  $2 chapter  $3 verse  $4 prompts dir  $5.. extra flags
  local label=$1 ch=$2 vs=$3 pd=$4; shift 4
  echo; echo "== $label: BG $ch.$vs  ($*)"
  STUB_DUMP_DIR="$pd" "$PY" scripts/daily_pipeline.py --chapter "$ch" --verse "$vs" --auto "$@" \
    | tee "$WORK/$label.log" | grep -E "^\S*(OK|FAIL|WARN) (strategy|generate|review|select|publish)|PASS  publish|HELD|Repair round" | sed 's/\x1b\[[0-9;]*m//g'
  grep -E "Per-variant tones|Arms:" "$GITA_OUTPUT_DIR/$ch/$vs/logs/select_daily_strategy.log" | sed 's/^/    /'
}
collect_and_learn () {  # $1 chapter $2 verse $3 label
  "$PY" scripts/collect/qa.py --chapter "$1" --verse "$2"
  "$PY" scripts/ops/publish_slot_tick.py | sed 's/^/  /'
  "$PY" scripts/collect/insights.py --sweep --force
  "$PY" scripts/collect/comments.py --sweep --force
  "$PY" scripts/collect/account.py >/dev/null
  "$PY" scripts/collect/peers.py --sweep
  "$PY" scripts/learn/run.py --all --label "$3" | sed 's/^/  /'
}

echo "################ DAY 1 — every first draft is vetoed by the Judge (forced), repaired, posted via queue + slot tick"
STUB_JUDGE=veto_unless_repaired run_day day1 2 47 "$WORK/prompts1" --publish --publish-slots 00:01,00:02
check "day1: run succeeded after repair"            "grep -q 'OK    publish' '$WORK/day1.log'"
check "day1: both angles queued (not posted yet)"   "[ \$(python3 -c \"import json;print(len(json.load(open('$WORK/output/publish-queue.json'))))\") = 2 ]"
check "day1: no guidance in writer prompts yet"     "! grep -rq 'RECENT FAILURE PATTERNS' '$WORK/prompts1'"
collect_and_learn 2 47 loop-day1
check "day1: slot tick posted both (queue drained)" "[ \$(python3 -c \"import json;print(len(json.load(open('$WORK/output/publish-queue.json'))))\") = 0 ]"
check "day1: 2 posts in warehouse"                  "[ \$(sql 'select count(*) from posts') = 2 ]"
check "day1: pair closed"                           "[ \$(sql 'select count(*) from pairs') = 1 ]"
check "day1: judge vetoes survived into qa_events"  "[ \$(sql \"select count(*) from qa_events where stage='judge' and outcome='veto'\") -ge 7 ]"
check "day1: metrics at all 5 horizons for 2 posts" "[ \$(sql 'select count(*) from metric_snapshots') = 10 ]"
check "day1: comments labelled"                     "[ \$(sql 'select count(*) from comments') -ge 2 ]"
check "day1: peer outliers detected"                "[ \$(sql 'select count(*) from peer_posts where outlier') -ge 1 ]"
check "day1: rewards computed"                      "[ \$(sql 'select count(*) from post_rewards') = 2 ]"
check "day1: L3 wrote writerGuidance"               "[ \$(python3 -c \"import json;print(len(json.load(open('$WORK/playbook/current.json'))['generation']['writerGuidance']))\") -ge 1 ]"
check "day1: golden candidates queued"              "[ \$(python3 -c \"import json;print(len(json.load(open('$WORK/playbook/golden-candidates.json'))['candidates']))\") -ge 1 ]"
check "day1: insight report written"                "[ -f '$WORK/reports/insights-loop-day1.md' ]"

echo; echo "################ DAY 2 — new verse; the writer must start from day 1's lessons; posted immediately"
run_day day2 2 48 "$WORK/prompts2" --publish --publish-now
N_WRITER=$(grep -l "Generate a Gita reel text variant" "$WORK"/prompts2/* | wc -l)
N_GUIDED=$(grep -l "RECENT FAILURE PATTERNS ON THIS ACCOUNT" "$WORK"/prompts2/* | wc -l)
check "day2: EVERY writer prompt carries day-1 guidance ($N_GUIDED/$N_WRITER)" "[ $N_WRITER -ge 1 ] && [ $N_GUIDED = $N_WRITER ]"
check "day2: exemplars (day-1 winners) reach the writer" "grep -rq 'STYLE REFERENCES' '$WORK/prompts2'"
check "day2: manifests carry arm assignments + propensities" "python3 -c \"import json,glob;ms=[json.load(open(f)) for f in glob.glob('$WORK/output/2/48/*/post-manifest.json')];assert ms and all(m['experiments'] and all('propensity' in e for e in m['experiments']) for m in ms)\""
check "day2: manifests record playbook version"     "python3 -c \"import json,glob;assert all(json.load(open(f))['playbookVersion'] for f in glob.glob('$WORK/output/2/48/*/post-manifest.json'))\""
check "day2: per-variant tones recorded"            "python3 -c \"import json;d=json.load(open('$WORK/output/2/48/gita_verse.json'));assert len(d['toneAssignments'])==7\""
check "day2: visual_style + cta arms were ACTED ON (manifest == arm)" "python3 -c \"import json,glob;[ (lambda m: (m['choices']['visualStyle']==next(e['arm'] for e in m['experiments'] if e['factor']=='visual_style') or (_ for _ in ()).throw(AssertionError('style')), m['choices']['cta']['intent']==next(e['arm'] for e in m['experiments'] if e['factor']=='cta_intent') or (_ for _ in ()).throw(AssertionError('cta'))))(json.load(open(f))) for f in glob.glob('$WORK/output/2/48/*/post-manifest.json')]\""
collect_and_learn 2 48 loop-day2
check "day2: 4 posts, 2 pairs"                      "[ \$(sql 'select count(*) from posts') = 4 ] && [ \$(sql 'select count(*) from pairs') = 2 ]"
check "day2: L1 posteriors have data (n>0)"         "[ \$(python3 -c \"import json;pb=json.load(open('$WORK/playbook/current.json'));print(sum(a['n'] for a in pb['arms']['tone'].values()))\") -ge 3 ]"
check "day2: playbook versions archived"            "[ \$(ls '$WORK/playbook/versions' | wc -l) -ge 3 ]"

echo; echo "################ DAY 3 — third verse; kill switch test; playbook hash in fingerprint"
run_day day3 2 62 "$WORK/prompts3" --publish --publish-now
collect_and_learn 2 62 loop-day3
"$PY" scripts/guard.py kill-on --reason "verify_loop" >/dev/null
"$PY" scripts/daily_pipeline.py --chapter 2 --verse 62 --auto --publish --publish-now --force-node publish > "$WORK/day3-killed.log" 2>&1 || true
check "kill switch: publish HELD, nothing substituted" "grep -q HELD '$WORK/day3-killed.log' && ls '$WORK'/output/2/62/*/publish-hold.json >/dev/null 2>&1"
"$PY" scripts/learn/run.py --nightly > "$WORK/learn-killed.log"; check "kill switch: learning frozen" "grep -q 'frozen' '$WORK/learn-killed.log'"
"$PY" scripts/guard.py kill-off >/dev/null
check "guard audit log has holds and playbook saves" "grep -q publish_hold '$WORK/guard/audit-log.jsonl' && grep -q playbook_save '$WORK/guard/audit-log.jsonl'"
check "fingerprint: a new playbook version re-ran strategy on day 3" "grep -Eq 'OK    strategy .*playbook=pb-[0-9]+\.[0-9]+' '$WORK/day3.log'"

echo; echo "################ LEARNER MATHS (synthetic, 120 days)"
"$PY" scripts/learn/simulate.py --days 120 --seed 7 | tail -4 | tee "$WORK/simulate.log"
check "bandit converges on the best FAITHFUL arm"   "grep -q 'best FAITHFUL arm by hidden truth: therapist  → bandit.s most-drawn arm: therapist' '$WORK/simulate.log'"
check "provocative arm stays suspended"             "grep -q \"admissibility: {'teaching': 0.0}\" '$WORK/simulate.log'"

# ── report ────────────────────────────────────────────────────────────────────────────────────────────
{
  echo "# Closed-loop verification report"; echo
  echo "Generated $(date -Is) by scripts/verify_loop.sh · work dir: $WORK · result: $([ $FAILS = 0 ] && echo PASS || echo "FAIL ($FAILS)")"; echo
  echo "## Warehouse after 3 days"; echo; echo '```'
  "$PY" scripts/warehouse/db.py status; echo '```'; echo
  echo "## Playbook (what the next run will read)"; echo; echo '```'
  "$PY" scripts/playbook.py show; echo '```'; echo
  echo "## Writer guidance injected on day 2 (from day 1 vetoes)"; echo; echo '```'
  f=$(grep -l "RECENT FAILURE PATTERNS" "$WORK"/prompts2/* | head -1); grep -A4 "RECENT FAILURE PATTERNS" "$f" | cut -c1-200; echo '```'; echo
  echo "## Arm assignments recorded on a day-2 manifest"; echo; echo '```'
  python3 -c "import json,glob;m=json.load(open(sorted(glob.glob('$WORK/output/2/48/*/post-manifest.json'))[0]));print(json.dumps({'variant':m['variantId'],'playbook':m['playbookVersion'],'tone':m['choices']['tone'],'visualStyle':m['choices']['visualStyle'],'cta':m['choices']['cta'],'experiments':m['experiments']},indent=1))"; echo '```'; echo
  echo "## Insight report (day 3)"; echo; sed -n '1,40p' "$WORK/reports/insights-loop-day3.md"; echo
  echo "## Learner convergence (synthetic)"; echo; echo '```'; cat "$WORK/simulate.log"; echo '```'
} > "$WORK/LOOP-REPORT.md"

echo; echo "verify_loop: $([ $FAILS = 0 ] && echo OK || echo "FAILED ($FAILS check(s))")   report: $WORK/LOOP-REPORT.md"
exit $FAILS
