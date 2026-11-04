#!/usr/bin/env python3
"""
collect_qa: flatten one run's QA artifacts into the warehouse (HLD §4.2, fixes B10 — "QA knowledge
evaporates"). Fully offline: reads only files the pipeline already wrote.

Run after daily_pipeline.py finishes (scripts/ops/run_daily.sh does this), or by hand:

    python3 scripts/collect/qa.py --chapter 2 --verse 47

Writes one `runs` row and N `qa_events` rows (one per lint hit, judge criterion, red-team hit,
image-QA rejection, render-QA failure), each tagged with features (angle, tone, hookType, verseMode,
hazard, provider/slide where relevant) so L3 (QA failure mining, Phase 1) can group by any of them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from output_paths import angle_dir, verse_dir  # noqa: E402
from lock_verse_meaning import hazard_entry  # noqa: E402


def _is_hazard(vid: Any) -> bool:
    """hazard_entry() raises on a malformed id; a collector must survive partial/legacy artifacts."""
    try:
        return bool(hazard_entry(str(vid or "")))
    except Exception:  # noqa: BLE001
        return False


def _load(path: Path, default=None) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return default


def _run_id(chapter: int, verse: int) -> str:
    vdir = verse_dir(chapter, verse)
    state = _load(vdir / "pipeline-state.json", default={})
    steps = state.get("steps") or {}
    # pipeline_start is written by the fetch node on every run (explicit-verse runs never commit the tracker),
    # so it is the stable per-run key; re-collecting the same run must not create a second run_id.
    ts = (steps.get("pipeline_start") or {}).get("at") or (steps.get("tracker_commit") or {}).get("at") or datetime.now().isoformat()
    return f"{chapter}.{verse}@{ts}"


def events_for_verse(chapter: int, verse: int) -> List[Dict[str, Any]]:
    vdir = verse_dir(chapter, verse)
    tv = _load(vdir / "text-variants.json", default={})
    events: List[Dict[str, Any]] = []

    for v in tv.get("variants", []):
        feats = {"angle": v.get("angle"), "tone": v.get("hookStrategy"), "hookType": v.get("hookType"),
                 "verseMode": v.get("verseMode"), "hazard": _is_hazard(v.get("verseId") or tv.get("verse"))}
        screen = v.get("screen") or {}
        for issue in screen.get("issues", []):
            kind = "lint" if issue.startswith("lint:") else "entailment"
            events.append({"variantId": v["id"], "stage": kind, "outcome": screen.get("status", "unknown"),
                           "criterion": None, "quote": issue[:300], "features": feats})

        judge = ((v.get("judgements") or {}).get("fidelity") or {})
        for crit, score in (judge.get("scores") or {}).items():
            events.append({"variantId": v["id"], "stage": "judge", "outcome": "score",
                           "criterion": crit, "quote": (judge.get("driving") or {}).get(crit, ""),
                           "features": {**feats, "score": score}})

        rt = (v.get("judgements") or {}).get("redTeam") or {}
        for hit in rt.get("accepted", []):
            events.append({"variantId": v["id"], "stage": "red_team", "outcome": "accepted_hit",
                           "criterion": hit.get("misreading"), "quote": hit.get("quote", ""), "features": feats})
        for hit in rt.get("refuted", []):
            events.append({"variantId": v["id"], "stage": "red_team", "outcome": "refuted_hit",
                           "criterion": hit.get("misreading"), "quote": hit.get("quote", ""), "features": feats})

        fit = v.get("angleFit") or {}
        if fit:
            events.append({"variantId": v["id"], "stage": "angle_fit", "outcome": "score",
                           "criterion": "verse_fit", "quote": fit.get("reason", ""),
                           "features": {**feats, "score": fit.get("verseFit")}})

        if v.get("repairRound"):
            events.append({"variantId": v["id"], "stage": "repair", "outcome": f"round_{v['repairRound']}",
                           "criterion": None, "quote": "", "features": feats})

    # Repair feedback files are the ONLY surviving trace of a vetoed first draft: the repaired variant
    # overwrites the vetoed one in text-variants.json (same id), taking its low judge scores with it.
    # Without this block the inner loop would only ever see drafts that passed — i.e. nothing to learn.
    tone_by_id = {v["id"]: v.get("hookStrategy") for v in tv.get("variants", [])}
    angle_by_id = {v["id"]: v.get("angle") for v in tv.get("variants", [])}
    hooktype_by_id = {v["id"]: v.get("hookType") for v in tv.get("variants", [])}
    vmode = (tv.get("verseMode") or "teaching")
    hz = _is_hazard(tv.get("verse"))
    for fb_path in sorted(vdir.glob("repair-feedback-*.json")):
        label = fb_path.stem.replace("repair-feedback-", "")
        fb = _load(fb_path, default={}) or {}
        for vid, notes in fb.items():
            feats = {"angle": angle_by_id.get(vid), "tone": tone_by_id.get(vid), "hookType": hooktype_by_id.get(vid),
                     "verseMode": vmode, "hazard": hz, "repairLabel": label}
            for note in notes or []:
                m = re.match(r"judge (\w+) scored (\d)/4 because of: \"(.*)\"$", note)
                if m:
                    events.append({"variantId": vid, "stage": "judge", "outcome": "veto", "criterion": m.group(1),
                                   "quote": m.group(3)[:300], "features": {**feats, "score": int(m.group(2))}})
                    continue
                m = re.match(r"red team \(accepted\): reads as '(.*)' at \"(.*)\"$", note)
                if m:
                    events.append({"variantId": vid, "stage": "red_team", "outcome": "accepted_hit", "criterion": m.group(1),
                                   "quote": m.group(2)[:300], "features": feats})
                    continue
                if note.startswith("lint:") or note.startswith("screen: lint:"):
                    events.append({"variantId": vid, "stage": "lint", "outcome": "repair", "criterion": None,
                                   "quote": note.split("lint:", 1)[1].strip()[:300], "features": feats})
                elif note.startswith("screen:") or note.startswith("qa:"):
                    events.append({"variantId": vid, "stage": "entailment" if "entail" in note.lower() or "CONTRADICTED" in note or "NEUTRAL" in note else "qa_content",
                                   "outcome": "repair", "criterion": None, "quote": note[:300], "features": feats})
            if notes:
                events.append({"variantId": vid, "stage": "repair", "outcome": f"round:{label}", "criterion": None,
                               "quote": "", "features": feats})

    qa_report = _load(vdir / "qa-report.json", default={"angles": {}})
    for angle, d in qa_report.get("angles", {}).items():
        for issue in d.get("issues", []):
            events.append({"variantId": angle, "stage": "qa_content", "outcome": "issue", "criterion": None,
                           "quote": issue[:300], "features": {"angle": angle}})
        for warn in d.get("warnings", []):
            events.append({"variantId": angle, "stage": "qa_content", "outcome": "warning", "criterion": None,
                           "quote": str(warn)[:300], "features": {"angle": angle}})

    render_qa = _load(vdir / "render-qa.json", default={"angles": []})
    for r in render_qa.get("angles", []):
        events.append({"variantId": r.get("angle"), "stage": "render_qa",
                       "outcome": "pass" if r.get("pass") else "fail", "criterion": None,
                       "quote": "; ".join(r.get("issues", []))[:300], "features": {"angle": r.get("angle")}})

    for adir in sorted(vdir.glob("*")):
        if not adir.is_dir():
            continue
        image_qa = _load(adir / "image-qa.json")
        if not image_qa:
            continue
        for im in image_qa.get("images", []):
            events.append({"variantId": adir.name, "stage": "image_qa",
                           "outcome": im.get("verdict", "unknown"), "criterion": im.get("slide"),
                           "quote": "; ".join(im.get("issues", []))[:300],
                           "features": {"angle": adir.name, "slide": im.get("slide"), "provider": im.get("provider")}})
    return events


def run(chapter: int, verse: int) -> Dict[str, Any]:
    run_id = _run_id(chapter, verse)
    events = events_for_verse(chapter, verse)
    vdir = verse_dir(chapter, verse)
    health = _load(vdir.parent.parent / "pipeline-health.json", default={})  # output/pipeline-health.json
    from warehouse.writers import record_qa_events, record_run
    record_run(run_id, f"BG{chapter}.{verse}", chapter, verse, health.get("steps", {}), health.get("llm", {}))
    record_qa_events(run_id, events)
    return {"runId": run_id, "events": len(events)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int, required=True)
    ap.add_argument("--verse", type=int, required=True)
    args = ap.parse_args()
    result = run(args.chapter, args.verse)
    print(f"[collect_qa] BG {args.chapter}.{args.verse}: run_id={result['runId']} events={result['events']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
