#!/usr/bin/env bash
# One-shot verification of the fidelity chain (Review Chain v3). Offline: uses the dataset mirror and the LLM stub
# unless you export CLAUDE_CMD / JUDGE_CMD yourself (then the judgement layers are exercised with the real model).
#
#   bash scripts/run_verification.sh            # stub LLM (plumbing + gate logic), ~8 minutes
#   CLAUDE_CMD="claude -p" bash scripts/run_verification.sh --real   # real model judgement on the golden set
#
# Reports land in reports/ :
#   reviewer-qualification.json   gate roles: TPR/FPR on the golden set per prompt hash
#   golden-report.md / .json      screen layer (lint + entailment) over 25 verses
#   golden-report-gate.md / .json screen + Fidelity Judge + Red Team over the 19 controversial verses
#   dataset-normalisation.md      Sanskrit / speaker / translator health of the verse data
#   pytest-junit.xml, pytest.log  full test suite
#   verification-summary.md       roll-up
set -u
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
mkdir -p reports
REAL=0
[ "${1:-}" = "--real" ] && REAL=1

if [ "$REAL" = "0" ]; then
  export GITA_DATASET_DIR="$ROOT/tests/fixtures/dataset"
  export CLAUDE_CMD="python3 $ROOT/tests/stub_claude.py"
  export STUB_GOLDEN_FILE="$ROOT/tests/golden/golden-set.json"
  export GITA_QUALIFICATION_PATH="$ROOT/reports/reviewer-qualification.json"
  export GITA_DATASET_QUIET=1
fi

status=0
echo "== 1. Reviewer qualification (gate roles vs golden set)"
python3 scripts/qualify_reviewers.py | tee reports/qualify.log || status=1

echo "== 2. Golden set: screen layer (25 verses)"
python3 scripts/run_golden_set.py | tail -3 || status=1

echo "== 3. Golden set: gate layer, controversial verses only (judge + red team)"
python3 scripts/run_golden_set.py --gate --controversial-only | tail -3 || status=1

echo "== 4. Dataset normalisation dry run"
python3 scripts/normalize_dataset_check.py --available-only | tail -2 || status=1

echo "== 5. Test suite"
python3 -m pytest tests -q -p no:cacheprovider --junitxml=reports/pytest-junit.xml 2>&1 | tee reports/pytest.log | tail -3 || status=1

echo "== 6. Smoke test"
env -u GITA_OUTPUT_DIR -u CLAUDE_CMD python3 scripts/smoke_test.py 2>&1 | grep -E "passed|failed" | tee reports/smoke.log
rm -rf output

{
  echo "# Verification summary ($(date -Iseconds))"
  echo
  echo "Mode: $([ "$REAL" = "1" ] && echo 'REAL LLM' || echo 'stub LLM (plumbing + gate logic)')"
  echo
  echo '## Reviewer qualification'; echo; sed 's/^/    /' reports/qualify.log
  echo; echo '## Golden set (screen layer)'; echo; head -5 reports/golden-report.md | sed 's/^/    /'
  echo; echo '## Golden set (gate layer, controversial)'; echo; head -5 reports/golden-report-gate.md | sed 's/^/    /'
  echo; echo '## Dataset normalisation'; echo; head -5 reports/dataset-normalisation.md | sed 's/^/    /'
  echo; echo '## Tests'; echo; tail -1 reports/pytest.log | sed 's/^/    /'; echo; cat reports/smoke.log | sed 's/^/    /'
} > reports/verification-summary.md
echo; echo "Summary: reports/verification-summary.md"; exit $status
