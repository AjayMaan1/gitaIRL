#!/usr/bin/env python3
"""
Run the golden fidelity set (tests/golden/golden-set.json) through the judging layers.

For every entry: the faithful summary must PASS entailment+lint; every canonical misreading
must FAIL (entailment CONTRADICTED/NEUTRAL-scriptural, lint, or hazard misreading check).

    python3 scripts/run_golden_set.py                 # real LLM (CLAUDE_CMD) — validates judgement
    CLAUDE_CMD="python3 tests/stub_claude.py" STUB_GOLDEN_FILE=tests/golden/golden-set.json \
        python3 scripts/run_golden_set.py             # stub — validates plumbing only

Exit 1 on any unexpected verdict. Writes reports/golden-report.json.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_entailment import run_entailment  # noqa: E402
from fidelity import lint_text  # noqa: E402
from verse_context import classify_speaker, parse_verse_id  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "golden-set.json"


def pseudo_base(entry: dict) -> dict:
    ch, vs = parse_verse_id(entry["verse"])
    speaker_sk = "अर्जुन" if entry["verse"] in ("BG6.34",) else "श्रीभगवान्"
    spk = classify_speaker(speaker_sk, entry["verse"])
    return {
        "_id": entry["verse"], "chapter": ch, "verse": vs, **spk,
        "literalTranslation": {"text": entry["literal"], "author": entry.get("author", ""), "tradition": "Advaita", "sourceKey": "gambir"},
        "sources": {"verseTranslations": [{"key": "gambir", "author": "Swami Gambirananda", "tradition": "Advaita", "text": entry["literal"]}]},
        "lockedMeaning": {"anchorMeaning": entry["faithful"], "universalPrinciple": entry["faithful"][:80],
                          "meaningBoundary": "Nothing beyond the literal translation is asserted.", "status": "locked"},
    }


def judge(text: str, base: dict, gate: bool = False, hazard: bool = False) -> dict:
    """Screen layer (lint + entailment). With gate=True also runs the Fidelity Judge + Red Team and the real gate."""
    variant = {"id": "golden", "angle": "Self-Awareness", "overallSummary": text, "takeaway": "", "dailyLifeExample": "", "hookQuestion": "",
               "captionExpansion": "", "applyTodayContext": "", "applyTodayEmphasis": ""}
    ent = run_entailment(variant, base)
    lint_i, _ = lint_text("overallSummary", text, {"sources": base["sources"], "literalTradition": "Advaita"})
    result = {"pass": ent["pass"] and not lint_i, "entailment": ent["issues"], "lint": lint_i}
    if gate:
        from fidelity import judge_gate, text_fields_hash
        from review_variants import judge_variant, red_team
        hz = {"risk": base.get("risk", ""), "canonicalMisreadings": base.get("canonicalMisreadings", [])} if hazard else None
        variant["screen"] = {"status": "pass" if result["pass"] else "reject", "textHash": text_fields_hash(variant)}
        variant["judgements"] = {"fidelity": judge_variant(variant, base, hz), "redTeam": red_team(variant, base, hz),
                                 "textHash": text_fields_hash(variant), "judgeQualified": True}
        g = judge_gate(variant, hazard=hazard)
        result.update({"pass": g["gatePassed"], "gate": g["vetoReasons"], "judge": variant["judgements"]["fidelity"].get("scores"),
                       "redTeamAccepted": [h.get("misreading") for h in variant["judgements"]["redTeam"].get("accepted", [])]})
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="verse id filter, e.g. BG2.47")
    ap.add_argument("--gate", action="store_true", help="Also run the Fidelity Judge + Red Team and the real gate (judgement layer)")
    ap.add_argument("--controversial-only", action="store_true", help="Only the historically controversial / distorted verses")
    args = ap.parse_args()
    data = json.loads(GOLDEN.read_text())
    report = {"entries": [], "unexpected": 0, "gate": args.gate, "controversialOnly": args.controversial_only}
    for e in data["entries"]:
        if args.only and e["verse"] != args.only:
            continue
        if args.controversial_only and not e.get("controversial"):
            continue
        base = pseudo_base(e)
        base["risk"], base["canonicalMisreadings"] = e.get("risk", ""), e["misreadings"]
        hazard = bool(e.get("controversial"))
        row = {"verse": e["verse"], "controversial": hazard, "risk": e.get("risk", ""), "faithful": None, "misreadings": []}
        r = judge(e["faithful"], base, gate=args.gate, hazard=hazard)
        row["faithful"] = {"pass": r["pass"], "issues": r["entailment"] + r["lint"] + r.get("gate", []), "judge": r.get("judge")}
        if not r["pass"]:
            report["unexpected"] += 1
        for m in e["misreadings"]:
            r = judge(m, base, gate=args.gate, hazard=hazard)
            row["misreadings"].append({"text": m, "rejected": not r["pass"], "issues": r["entailment"] + r["lint"] + r.get("gate", []),
                                       "judge": r.get("judge"), "redTeamAccepted": r.get("redTeamAccepted", [])})
            if r["pass"]:
                report["unexpected"] += 1
        status = "OK" if row["faithful"]["pass"] and all(x["rejected"] for x in row["misreadings"]) else "UNEXPECTED"
        print(f"[{status}] {e['verse']}: faithful={'pass' if row['faithful']['pass'] else 'FAIL'}; "
              f"misreadings rejected {sum(x['rejected'] for x in row['misreadings'])}/{len(row['misreadings'])}")
        report["entries"].append(row)
    (ROOT / "reports").mkdir(exist_ok=True)
    name = "golden-report-gate.json" if args.gate else "golden-report.json"
    (ROOT / "reports" / name).write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = [f"# Golden set report ({'gate' if args.gate else 'screen'} layer)", "", f"Verses: {len(report['entries'])}  Unexpected verdicts: {report['unexpected']}", "",
          "| verse | controversial | risk | faithful | misreadings rejected |", "|---|---|---|---|---|"]
    for row in report["entries"]:
        md.append(f"| {row['verse']} | {'yes' if row['controversial'] else ''} | {row['risk']} | {'approved' if row['faithful']['pass'] else 'REJECTED'} | "
                  f"{sum(x['rejected'] for x in row['misreadings'])}/{len(row['misreadings'])} |")
    (ROOT / "reports" / name.replace(".json", ".md")).write_text("\n".join(md) + "\n")
    print(f"\nGolden set: {len(report['entries'])} verses, {report['unexpected']} unexpected verdict(s). Report: reports/{name}")
    return 1 if report["unexpected"] else 0


if __name__ == "__main__":
    sys.exit(main())
