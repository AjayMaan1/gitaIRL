#!/usr/bin/env bash
# Offline verification of the whole pipeline on any machine with python3 + ffmpeg (no Claude CLI, no Gemini,
# no Remotion needed). Uses the stub LLM, the local placeholder image provider and the ffmpeg preview renderer.
#
#   bash scripts/verify_local.sh            # e2e run (BG 2.47) + report + DAG/unit tests   (~3 min)
#   bash scripts/verify_local.sh --bench    # + depth benchmark: original snapshot vs DAG at 0.5 s/call latency
#   bash scripts/verify_local.sh --full     # + full pytest + run_verification.sh (golden set, smoke)  (~10 min)
#
# Real run afterwards: unset the GITA_IMAGE_PROVIDERS/GITA_RENDER_MODE overrides, set GEMINI_API_KEY / CF_*,
# `npm i -D @remotion/bundler @remotion/renderer`, re-run scripts/qualify_reviewers.py with the real model,
# then: python3 scripts/daily_pipeline.py --auto
set -u
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
WORK="${GITA_VERIFY_DIR:-/tmp/gita-verify}"
rm -rf "$WORK"; mkdir -p "$WORK/output"
cp scripts/data/verse-tracker.json "$WORK/tracker.json"

export GITA_OUTPUT_DIR="$WORK/output" GITA_TRACKER_PATH="$WORK/tracker.json" GITA_HISTORY_PATH="$WORK/hist.json" \
       GITA_PREFS_PATH="$WORK/prefs.json" GITA_QUALIFICATION_PATH="$WORK/qual.json" \
       GITA_DATASET_DIR="$ROOT/tests/fixtures/dataset" CLAUDE_CMD="python3 $ROOT/tests/stub_claude.py" \
       STUB_GOLDEN_FILE="$ROOT/tests/golden/golden-set.json" FIDELITY_MODE=enforce GITA_SKIP_QUALIFICATION=1 \
       GITA_IMAGE_PROVIDERS=local GITA_RENDER_MODE=ffmpeg GITA_SKIP_LIBRARY=1 \
       GITA_WAREHOUSE_PATH="$WORK/warehouse.duckdb" GITA_GUARD_DIR="$WORK/guard" GITA_PLAYBOOK_DIR="$WORK/playbook" \
       GITA_PLAYBOOK_PATH="$WORK/playbook/current.json" GITA_GRAPH_API_BACKEND=stub GITA_IG_CREDENTIALS_PATH="$WORK/no-creds.json"

status=0
echo "== 1. End-to-end run (stub LLM, local images, ffmpeg preview render, stub Graph API publish): BG 2.47, 2 angles"
python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto --publish --publish-now | tee "$WORK/e2e.log" | grep -E "^\S*(OK|FAIL|WARN) |Review page|TOTAL|PASS  publish" | sed 's/\x1b\[[0-9;]*m//g' || status=1

echo; echo "== 2. Artifacts"
for a in "$WORK"/output/2/47/*/; do
  [ -f "$a/qa-certificate.json" ] || continue
  echo "  $(basename "$a"):"
  for f in gita-irl-final.mp4 gita-story.png gita-story-teaser.png cover.png contact-sheet.jpg image-qa.json qa-certificate.json post-manifest.json; do
    [ -f "$a/$f" ] && printf "    %-24s %8s bytes\n" "$f" "$(stat -c %s "$a/$f")" || { echo "    MISSING $f"; status=1; }
  done
  command -v ffprobe >/dev/null && ffprobe -v error -show_entries stream=width,height,codec_name:format=duration -of csv=p=0 "$a/gita-irl-final.mp4" | sed 's/^/    reel: /'
done
echo "  review page: $WORK/output/2/47/review.html"
echo "  published:   $(python3 -c "import json,glob;print(', '.join(f\"{f.split('/')[-2]}={json.load(open(f))['mediaId']}\" for f in sorted(glob.glob('$WORK/output/2/47/*/post-manifest.json'))))")"
python3 scripts/collect/qa.py --chapter 2 --verse 47 | sed 's/^/  /'
echo "  warehouse:   $(python3 scripts/warehouse/db.py status | grep -E '^\s+(posts|post_manifests|qa_events|pairs) ' | tr -s ' ' | tr '\n' ';')"
echo "  render QA:   $(python3 -c "import json;d=json.load(open('$WORK/output/2/47/render-qa.json'));print(', '.join(f\"{r['angle']}={'pass' if r['pass'] else 'FAIL'}\" for r in d['angles']))")"

echo; echo "== 3. Resume check (second run must skip every finished node)"
python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep -E "^(OK|SKIP|FAIL) " | awk '{print $1}' | sort | uniq -c | sed 's/^/  /'

echo; echo "== 4. Per-run time breakdown"
python3 scripts/daily_pipeline.py --report 2

echo; echo "== 5. DAG + selection + provider unit tests"
python3 -m pytest tests/test_flow_dag.py tests/test_select_angles.py tests/test_image_providers.py tests/test_guard.py tests/test_learn.py -q -p no:cacheprovider --noconftest 2>&1 | tail -1

if [[ "${1:-}" == "--bench" || "${1:-}" == "--full" ]]; then
  echo; echo "== 6. Depth benchmark: original snapshot vs DAG (stub latency 0.5 s/call; wall ≈ serial LLM depth × 0.5 s)"
  if git rev-parse -q --verify aa0d779 >/dev/null 2>&1; then
    rm -rf "$WORK/orig"; mkdir -p "$WORK/orig"
    git archive aa0d779 | tar -x -C "$WORK/orig"
    ORIG="$WORK/orig"; [ -d "$ORIG/files/gitaIRL-main" ] && ORIG="$ORIG/files/gitaIRL-main"
    cp scripts/data/chapter-metadata.json scripts/data/verse-tracker.json "$ORIG/scripts/data/"
    for label in ORIG NEW; do
      rm -rf "$WORK/output" "$WORK/prompts"; mkdir -p "$WORK/output" "$WORK/prompts"; cp scripts/data/verse-tracker.json "$WORK/tracker.json"
      s=$(date +%s.%N)
      if [ $label = ORIG ]; then STUB_LATENCY=0.5 GITA_LLM_PROMPT_VIA=argv STUB_DUMP_DIR="$WORK/prompts" python3 "$ORIG/scripts/daily_pipeline.py" --chapter 2 --verse 47 --auto --force --stop-after prompts-panel >/dev/null 2>&1
      else STUB_LATENCY=0.5 STUB_DUMP_DIR="$WORK/prompts" python3 scripts/daily_pipeline.py --chapter 2 --verse 47 --auto --stop-after visual_editor >/dev/null 2>&1; fi
      e=$(date +%s.%N); printf "  %-5s text chain wall=%6.1fs  LLM calls=%s\n" $label "$(echo "$e-$s" | bc)" "$(ls "$WORK/prompts" | wc -l)"
    done
  else
    echo "  (baseline commit aa0d779 not in this clone; skipping)"
  fi
fi

if [[ "${1:-}" == "--full" ]]; then
  echo; echo "== 7. Full test suite + verification harness"
  unset GITA_OUTPUT_DIR GITA_TRACKER_PATH GITA_HISTORY_PATH GITA_PREFS_PATH GITA_QUALIFICATION_PATH GITA_IMAGE_PROVIDERS GITA_RENDER_MODE GITA_SKIP_LIBRARY GITA_SKIP_QUALIFICATION
  bash scripts/run_verification.sh | tail -4 || status=1
fi

echo; echo "verify_local: $([ $status = 0 ] && echo OK || echo FAILED)"; exit $status
