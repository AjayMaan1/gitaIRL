#!/usr/bin/env python3
"""
SCREEN step (Review Chain v3): truth before taste.

For every pending variant in text-variants.json:
    1. deterministic lint (budgets, hyphens, filler, passive CTA, grounding, hook type, drift, glossary,
       commentator provenance, hook facts, speaker mode)            -> 0 LLM calls
    2. source entailment (claims vs the translations, anchor withheld) -> 2 LLM calls (extract + judge)

Outcome per variant: screen.status = pass | repair | reject
    repair  : <= N issues (reviewers.json repair.screenRepairableIssues); regenerated with the issues as feedback
    reject  : more than N issues; dropped from text-variants.json
Only `pass` variants are ever shown to the Fidelity Judge / Red Team / ranker.

    python3 scripts/screen_variants.py --chapter 2 --verse 47 [--repair] [--ids a,b]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_entailment import run_entailment, entailment_hash  # noqa: E402
from fidelity import compose_apply_today, text_fields_hash  # noqa: E402
from output_paths import text_variants_path  # noqa: E402
from reviewers import repair_config, is_qualified  # noqa: E402
from verse_context import load_base, resolve_verse, update_state  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent


def lint_variant(variant: Dict[str, Any], base: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """All deterministic checks, reused from qa_content (single implementation)."""
    import qa_content as qc
    v = variant.get("id", "variant")
    data = dict(variant)
    data["applyToday"] = compose_apply_today(data)
    issues, warnings = [], []
    for fn in (qc.check_field_limits, qc.check_hyphens, qc.check_content_quality, qc.check_within_version_repetition,
               qc.check_hook_type_match, qc.check_passive_cta, qc.check_daily_life_concreteness, qc.check_takeaway_quotability):
        i, w = fn(v, data)
        issues += i
        warnings += w
    for fn in (qc.check_lint, qc.check_speaker_mode):
        i, w = fn(v, data, base)
        issues += i
        warnings += w
    strip = lambda xs: [x.split(" ", 1)[1] if x.startswith(f"{v} ") else (x.split(": ", 1)[1] if x.startswith(f"{v}:") else x) for x in xs]  # noqa: E731
    return strip(issues), strip(warnings)


def screen_one(variant: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    lint_i, lint_w = lint_variant(variant, base)
    limit = int(repair_config().get("screenRepairableIssues", 2))
    prev = variant.get("screen") or {}
    if len(lint_i) > limit:
        # Deterministic lint alone already rejects: the variant is regenerated anyway, so the LLM entailment
        # calls would be wasted (PERFORMANCE-PLAN D4). Fail closed: entailment is recorded as not passed.
        issues = [f"lint: {x}" for x in lint_i]
        return {"status": "reject", "issues": issues, "warnings": lint_w,
                "entailment": {"pass": False, "claims": [], "skipped": "lint reject"}, "claimCache": {},
                "entailmentQualified": is_qualified("entailment", entailment_hash()), "textHash": text_fields_hash(variant)}
    ent = run_entailment(variant, base, claim_cache=prev.get("claimCache"))
    issues = [f"lint: {x}" for x in lint_i] + [f"entailment: {x}" for x in ent["issues"]]
    status = "pass" if not issues else ("repair" if len(issues) <= limit else "reject")
    return {"status": status, "issues": issues, "warnings": lint_w, "entailment": {"pass": ent["pass"], "claims": ent["claims"]},
            "claimCache": ent.get("claimCache", {}),
            "entailmentQualified": is_qualified("entailment", entailment_hash()), "textHash": text_fields_hash(variant)}


def regenerate(ch: int, vs: int, ids: List[str], feedback: Dict[str, List[str]], label: str) -> bool:
    vdir = text_variants_path(ch, vs).parent
    fb = vdir / f"repair-feedback-{label}.json"
    fb.write_text(json.dumps(feedback, indent=2, ensure_ascii=False))
    cmd = [sys.executable, str(SCRIPTS_DIR / "generate_text_variants.py"), "--chapter", str(ch), "--verse", str(vs),
           "--angles", ",".join(ids), "--feedback-file", str(fb), "--replace"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout[-800:], res.stderr[-800:])
    return res.returncode == 0


def run_screen(ch: int, vs: int, repair: bool, ids: List[str] | None) -> int:
    base = load_base(ch, vs)
    tv_path = text_variants_path(ch, vs)
    rounds = int(repair_config().get("screenRounds", 2)) if repair else 0
    for rnd in range(rounds + 1):
        tv = json.loads(tv_path.read_text())
        variants = tv.get("variants", [])
        pending = [v for v in variants if (ids is None or v["id"] in ids) and (v.get("screen") or {}).get("textHash") != text_fields_hash(v)]
        if not pending:
            print("  Nothing pending for screening.")
            break
        print(f"  Screening {len(pending)} variant(s){' (round ' + str(rnd) + ')' if rnd else ''}...")
        to_repair: Dict[str, List[str]] = {}
        for v in pending:
            res = screen_one(v, base)
            v["screen"] = res
            fid = v.setdefault("fidelity", {})
            fid["entailment"] = res["entailment"]
            fid["lint"] = {"pass": not any(x.startswith("lint:") for x in res["issues"]), "hits": [x for x in res["issues"] if x.startswith("lint:")] + res["warnings"]}
            fid["panelStage"] = "pending"
            tag = {"pass": "PASS", "repair": "REPAIR", "reject": "REJECT"}[res["status"]]
            print(f"    [{tag}] {v['id']}: {len(res['issues'])} issue(s)" + (f" — {res['issues'][0][:110]}" if res["issues"] else ""))
            if res["status"] == "repair" and int(v.get("repairRound", 0)) < rounds:
                to_repair[v["id"]] = res["issues"]
        rejected = [v["id"] for v in variants if (v.get("screen") or {}).get("status") == "reject"
                    or ((v.get("screen") or {}).get("status") == "repair" and int(v.get("repairRound", 0)) >= rounds)]
        tv["variants"] = [v for v in variants if v["id"] not in rejected]
        if rejected:
            print(f"  Dropped (rejected by screen): {', '.join(rejected)}")
        tv_path.write_text(json.dumps(tv, indent=2, ensure_ascii=False) + "\n")
        if not repair or not to_repair or rnd == rounds:
            break
        print(f"  Repairing {len(to_repair)} variant(s) with screen feedback: {', '.join(to_repair)}")
        if not regenerate(ch, vs, list(to_repair), to_repair, f"screen-r{rnd + 1}"):
            print("  Regeneration failed; keeping current variants")
            break
    tv = json.loads(tv_path.read_text())
    passed = [v["id"] for v in tv["variants"] if (v.get("screen") or {}).get("status") == "pass"]
    update_state(ch, vs, "screen", "ok", passed=passed, total=len(tv["variants"]))
    print(f"  Screen complete: {len(passed)}/{len(tv['variants'])} pass")
    return 0 if passed else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--repair", action="store_true", help="Regenerate repairable variants with the issues as feedback")
    ap.add_argument("--ids", type=str, default=None)
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    ids = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else None
    print(f"\n{'=' * 60}\n  SCREEN (lint + source entailment): BG {ch}.{vs}\n{'=' * 60}")
    return run_screen(ch, vs, args.repair, ids)


if __name__ == "__main__":
    sys.exit(main())
