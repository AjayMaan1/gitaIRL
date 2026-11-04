#!/usr/bin/env bash
# Daily run: produce → publish (enqueue) → collect_qa. (HLD §9.3, §15 Phase 0.)
#
# This is intentionally a thin wrapper, not new logic: daily_pipeline.py --publish enqueues into
# output/publish-queue.json rather than posting directly (the slot tick posts at the real slot
# times), and collect_qa.py flattens this run's QA artifacts into the warehouse regardless of
# whether publish held or queued. Exit code is the pipeline's; collect_qa failures are logged but
# never turn a successful production run into a failed one (QA telemetry is advisory).
#
# Install: ops/systemd/gitairl-run.{service,timer} calls this. Or cron:
#   0 3 * * * /path/to/scripts/ops/run_daily.sh >> /path/to/output/ops-run-daily.log 2>&1
set -uo pipefail
cd "$(dirname "$0")/../.."

python3 scripts/daily_pipeline.py --auto --publish
status=$?

chapter=$(python3 -c "import json,sys; d=json.load(open('output/latest_gita_verse.json')); print(d.get('chapter',''))" 2>/dev/null)
verse=$(python3 -c "import json,sys; d=json.load(open('output/latest_gita_verse.json')); print(d.get('verse',''))" 2>/dev/null)
if [[ -n "$chapter" && -n "$verse" ]]; then
  python3 scripts/collect/qa.py --chapter "$chapter" --verse "$verse" || echo "[run_daily] collect_qa failed (advisory, not fatal)"
fi

exit $status
