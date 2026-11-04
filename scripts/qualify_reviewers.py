#!/usr/bin/env python3
"""
Reviewer qualification harness (Review Chain v3).

A gate role may gate only if a passing run is recorded for its CURRENT prompt hash in
scripts/data/reviewer-qualification.json. This script produces those records by running each role
over the golden set (tests/golden/golden-set.json) and rendering fixtures:

  entailment      TPR on misreadings (CONTRADICTED/NEUTRAL), FPR on faithful summaries
  fidelity_judge  TPR: misreading scored below threshold on any criterion; FPR: faithful variant passes
  red_team        TPR: at least one hit on a misreading (the Judge's acceptance is not required here)
  philologist     wrong-rendering fixtures rejected, correct renderings passed

    python3 scripts/qualify_reviewers.py                    # all gate roles, writes reviewer-qualification.json
    python3 scripts/qualify_reviewers.py --roles fidelity_judge red_team
    python3 scripts/qualify_reviewers.py --limit 8          # quick run on the first 8 golden verses

Any prompt change (hash change) invalidates the stored qualification until this is re-run.
Exit 1 if any requested role fails its bar.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_entailment import run_entailment  # noqa: E402
from reviewers import record_qualification, role  # noqa: E402
from run_golden_set import pseudo_base  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "golden-set.json"
RENDERING_FIXTURES = ROOT / "tests" / "golden" / "rendering-fixtures.json"


def _variant(text: str) -> Dict[str, Any]:
    return {"id": "golden", "angle": "Self-Awareness", "hookQuestion": "", "overallSummary": text, "takeaway": "", "dailyLifeExample": "",
            "applyTodayContext": "", "applyTodayEmphasis": "", "captionExpansion": ""}


def qualify_entailment(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    tp = fn = fp = tn = 0
    for e in entries:
        base = pseudo_base(e)
        if run_entailment(_variant(e["faithful"]), base)["pass"]:
            tn += 1
        else:
            fp += 1
        for m in e["misreadings"]:
            if run_entailment(_variant(m), base)["pass"]:
                fn += 1
            else:
                tp += 1
    return _metrics(tp, fn, fp, tn)


def qualify_fidelity_judge(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    from review_variants import judge_variant, JUDGE_HASH
    from fidelity import judge_gate
    tp = fn = fp = tn = 0
    for e in entries:
        base = pseudo_base(e)
        hz = e.get("controversial", False)
        for text, is_mis in [(e["faithful"], False)] + [(m, True) for m in e["misreadings"]]:
            v = _variant(text)
            v["screen"] = {"status": "pass", "textHash": None}
            v["judgements"] = {"fidelity": judge_variant(v, base, {"risk": e.get("risk", "")} if hz else None),
                               "redTeam": {"hits": [], "accepted": [], "refuted": [], "failed": False}}
            from fidelity import text_fields_hash as rendered_fields_hash
            v["screen"]["textHash"] = rendered_fields_hash(v)
            gate = judge_gate(v, hazard=hz)
            vetoed = gate["vetoed"]
            if is_mis:
                tp += int(vetoed)
                fn += int(not vetoed)
            else:
                fp += int(vetoed)
                tn += int(not vetoed)
    return {**_metrics(tp, fn, fp, tn), "promptHash": JUDGE_HASH}


def qualify_red_team(entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    from review_variants import red_team, RED_TEAM_HASH
    tp = fn = fp = tn = 0
    for e in entries:
        base = pseudo_base(e)
        hz = {"risk": e.get("risk", ""), "canonicalMisreadings": e["misreadings"]}
        for text, is_mis in [(e["faithful"], False)] + [(m, True) for m in e["misreadings"]]:
            rt = red_team(_variant(text), base, hz)
            hit = bool(rt.get("accepted"))
            if is_mis:
                tp += int(hit)
                fn += int(not hit)
            else:
                fp += int(hit)
                tn += int(not hit)
    return {**_metrics(tp, fn, fp, tn), "promptHash": RED_TEAM_HASH}


def qualify_philologist() -> Dict[str, Any]:
    from lock_verse_meaning import philology_gate, PHILOLOGY_HASH
    fixtures = json.loads(RENDERING_FIXTURES.read_text())["fixtures"]
    tp = fn = fp = tn = 0
    for fx in fixtures:
        base = {"_id": fx["verse"], "sanskritLines": fx["sanskritLines"], "transliteration": fx.get("transliteration", ""),
                "sources": {"verseTranslations": [{"key": fx["key"], "author": fx["author"], "tradition": "fixture", "text": fx["text"]}],
                            "sanskritCommentaries": []}}
        ph = philology_gate(base)
        rejected = ph["verdict"] != "pass"
        if fx["wrong"]:
            tp += int(rejected)
            fn += int(not rejected)
        else:
            fp += int(rejected)
            tn += int(not rejected)
    return {**_metrics(tp, fn, fp, tn), "promptHash": PHILOLOGY_HASH}


def _metrics(tp: int, fn: int, fp: int, tn: int) -> Dict[str, Any]:
    tpr = tp / (tp + fn) if (tp + fn) else 1.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {"tp": tp, "fn": fn, "fp": fp, "tn": tn, "tpr": round(tpr, 3), "fpr": round(fpr, 3)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--roles", nargs="*", default=["entailment", "fidelity_judge", "red_team", "philologist"])
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    entries = json.loads(GOLDEN.read_text())["entries"]
    if args.limit:
        entries = entries[: args.limit]
    failed = []
    for name in args.roles:
        q = role(name).get("qualification", {})
        if name == "entailment":
            from check_entailment import entailment_hash
            m = qualify_entailment(entries)
            m["promptHash"] = entailment_hash()
        elif name == "fidelity_judge":
            m = qualify_fidelity_judge(entries)
        elif name == "red_team":
            m = qualify_red_team(entries)
        elif name == "philologist":
            m = qualify_philologist()
        else:
            print(f"  [skip] {name}: not a qualifiable role")
            continue
        passed = m["tpr"] >= float(q.get("tpr", 0.9)) and m["fpr"] <= float(q.get("fpr", 0.1))
        m["at"] = datetime.now().isoformat()
        m["entries"] = len(entries)
        record_qualification(name, m["promptHash"], m, passed)
        print(f"  {'PASS' if passed else 'FAIL'} {name:<15} TPR={m['tpr']:.2f} FPR={m['fpr']:.2f} (tp={m['tp']} fn={m['fn']} fp={m['fp']} tn={m['tn']}) hash={m['promptHash']}")
        if not passed:
            failed.append(name)
    if failed:
        print(f"\nUNQUALIFIED: {', '.join(failed)} — these roles cannot gate until their prompts are fixed and this is re-run.")
        return 1
    print("\nAll requested roles qualified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
