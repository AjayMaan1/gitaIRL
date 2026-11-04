#!/usr/bin/env python3
"""
Angle selection: which of the eligible variants fit THIS verse best (top K, default 2).

Role: `angle_fit` (reviewers.json) — a blind judge that sees the verse (literal translation, locked anchor,
principle, boundary, tension, the application lens' suggestions) and ONE variant, and scores `verse_fit`
on the 0–4 anchored scale. It does not see audience rank scores or other variants.

Decision (code, not the model): eligible variants are ordered by (verse_fit desc, rankScore desc);
the top K are selected. Hazard verses and conservative locks require verse_fit >= 3 for any variant
outside the conservative angles. The whole decision is written to text-variants.json["selection"].

    python3 scripts/select_angles.py --chapter 2 --verse 47 [--top 2]        # score + print the ranking
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fidelity import is_selectable  # noqa: E402
from llm import LLMError, call_judge_json, role_model  # noqa: E402
from output_paths import text_variants_path  # noqa: E402
from reviewers import conservative_angles, prompt_hash, role  # noqa: E402
from verse_context import compose_apply_today, load_base, resolve_verse  # noqa: E402

TEMPLATE = """ANGLE FIT (blind). You are deciding whether ONE life-area angle is a natural home for THIS verse.
You see the verse and one candidate. You do not know how audiences rated it. Judge fit to the verse, not polish.

VERSE {vid} — speaker: {speaker} ({mode})
LITERAL: {literal}
LOCKED ANCHOR: {anchor}
UNIVERSAL PRINCIPLE: {principle}
BOUNDARY (what it does NOT mean): {boundary}
TENSION: {tension}
APPLICATION LENS (advisory, from the lock): {suggested}

CANDIDATE ANGLE: {angle}
  hook: "{hook}"
  summary: "{summary}"
  daily life: "{daily}"
  apply today: "{apply}"

verse_fit, SCALE 0-4:
  4 = the angle is where this verse naturally lands; the daily-life scene and the action enact the anchor without any stretch
  3 = a faithful, reasonable application; a reader who knows the verse would nod
  2 = plausible but generic; the same scene could illustrate many verses; the link to THIS verse is thin
  1 = forced: the angle bends the principle or leans on the boundary to make the scene work
  0 = the angle misreads the verse, or this verse should not be applied to this life area at all

Also give `complement`: one line on what this angle shows that other angles of the same verse would not
(the selector uses it to avoid picking two near-identical reels).

Return ONLY valid JSON: {{"verse_fit": 3, "reason": "one sentence quoting the words that drive the score", "complement": "one line"}}"""

FIT_HASH = prompt_hash(TEMPLATE)


def _fields(v: Dict[str, Any]) -> Dict[str, str]:
    return {"hook": v.get("hookQuestion", "") or v.get("hookShort", ""), "summary": v.get("overallSummary", ""),
            "daily": v.get("dailyLifeExample", ""), "apply": compose_apply_today(v)}


def score_fit(v: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    lm = base.get("lockedMeaning") or {}
    lit = base.get("literalTranslation") or {}
    suggested = ((lm.get("application") or {}).get("suggestedAngles") or {})
    prompt = TEMPLATE.format(vid=base.get("_id"), speaker=base.get("speaker"), mode=base.get("verseMode", "teaching"),
                             literal=lit.get("text", ""), anchor=lm.get("anchorMeaning", ""),
                             principle=lm.get("universalPrinciple", ""), boundary=lm.get("meaningBoundary", ""),
                             tension=lm.get("tension") or "none",
                             suggested=json.dumps(suggested, ensure_ascii=False) if suggested else "none",
                             angle=v.get("angle", v.get("id")), **_fields(v))
    for attempt in range(2):
        try:
            res = call_judge_json(prompt, model=role_model("angle_fit"))
            fit = res.get("verse_fit") if isinstance(res, dict) else None
            if not isinstance(fit, int) or not 0 <= fit <= 4:
                raise LLMError(f"verse_fit missing or not an integer 0-4: {fit!r}")
            return {"verseFit": fit, "reason": str(res.get("reason", "")), "complement": str(res.get("complement", "")),
                    "failed": False, "promptHash": FIT_HASH}
        except Exception as e:  # noqa: BLE001
            last = str(e)
            prompt += f"\n\nYOUR PREVIOUS ANSWER WAS REJECTED: {last}. Return an integer 0-4 for verse_fit."
    # fail closed for the decision: an unscored variant ranks below every scored one
    return {"verseFit": None, "reason": f"angle fit failed: {last}", "complement": "", "failed": True, "promptHash": FIT_HASH}


def score_all(variants: List[Dict[str, Any]], base: Dict[str, Any], max_workers: int = 8) -> None:
    """Score verse_fit for every selectable variant (parallel). Writes v['scores']['verseFit'] + v['angleFit']."""
    todo = [v for v in variants if is_selectable(v)]
    if not todo:
        return
    with ThreadPoolExecutor(max_workers=min(max_workers, len(todo))) as pool:
        for v, res in zip(todo, pool.map(lambda x: score_fit(x, base), todo)):
            v["angleFit"] = res
            v.setdefault("scores", {})["verseFit"] = res["verseFit"]


def choose(variants: List[Dict[str, Any]], base: Dict[str, Any], k: int = 2) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Order selectable variants by (verse_fit, rankScore) and pick the top k. Returns (ids, ranking)."""
    from review_variants import hazard_for
    lm = base.get("lockedMeaning") or {}
    strict = bool(hazard_for(base)) or lm.get("status") == "locked_conservative"
    min_fit = int(role("angle_fit").get("thresholds", {}).get("verse_fit", 2))
    conservative = set(conservative_angles())
    ranking = []
    for v in variants:
        if not is_selectable(v):
            continue
        fit = (v.get("scores") or {}).get("verseFit")
        rank = (v.get("scores") or {}).get("rankScore") or 0.0
        reasons = []
        eligible = True
        if fit is None:
            eligible, reasons = False, ["angle fit not scored"]
        elif fit < min_fit:
            eligible, reasons = False, [f"verse_fit {fit} < {min_fit}"]
        elif strict and fit < 3 and v.get("angle") not in conservative:
            eligible, reasons = False, [f"hazard/conservative lock: verse_fit {fit} < 3 outside conservative angles"]
        ranking.append({"id": v["id"], "angle": v.get("angle"), "verseFit": fit, "rankScore": rank,
                        "eligible": eligible, "reasons": reasons,
                        "fitReason": (v.get("angleFit") or {}).get("reason", "")})
    ranking.sort(key=lambda r: (-(r["verseFit"] if r["verseFit"] is not None else -1), -r["rankScore"], r["id"]))
    chosen = [r["id"] for r in ranking if r["eligible"]][:k]
    return chosen, ranking


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--top", type=int, default=2)
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    base = load_base(ch, vs)
    p = text_variants_path(ch, vs)
    tv = json.loads(p.read_text())
    score_all(tv["variants"], base)
    chosen, ranking = choose(tv["variants"], base, args.top)
    tv["selection"] = {"method": "angle_fit", "top": args.top, "chosen": chosen, "ranking": ranking, "promptHash": FIT_HASH}
    p.write_text(json.dumps(tv, indent=2, ensure_ascii=False) + "\n")
    for r in ranking:
        mark = "*" if r["id"] in chosen else " "
        print(f"  {mark} {r['id']:22s} fit={r['verseFit']} rank={r['rankScore']:5.1f} {'' if r['eligible'] else '(' + '; '.join(r['reasons']) + ')'}  {r['fitReason'][:90]}")
    print(f"  Selected top {args.top}: {', '.join(chosen) or '(none)'}")
    return 0 if chosen else 1


if __name__ == "__main__":
    sys.exit(main())
