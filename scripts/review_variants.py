#!/usr/bin/env python3
"""
REVIEW step (Review Chain v3): FIDELITY JUDGE + RED TEAM (gate), then AUDIENCE RANK (pairwise).

Replaces expert_panel_review.py (Meaning Guardian, Vedantic Scholar, Growth, Practitioner, Viewer, Cultural
Bridge) and the QA integrity / hazard-misreading judges.

  Fidelity Judge  blind to angle/hook type/tone; 0-4 anchored scale (rubric-anchors.json); criteria
                  meaning_adherence, doctrinal_accuracy, context_fit, seeker_trust; thresholds from reviewers.json
                  (hazard verses use hazardThresholds). A failed/invalid review BLOCKS the variant.
  Red Team        tries to get the text rejected: quotes every reading that matches a canonical misreading,
                  a disallowed rendering, or the opposite of the boundary. Hits are adjudicated by the Judge:
                  accepted -> veto; >= 2 refuted -> contested (rank penalty).
  Audience rank   two personas (cold_viewer, home_viewer) compare eligible variants PAIRWISE; Bradley-Terry
                  strengths weighted by reviewers.json -> scores.rankScore. Never sees fidelity data.

Only variants with screen.status == pass are reviewed. Gate roles must be qualified (reviewer-qualification.json)
for the current prompt hash; otherwise variants are flagged unqualified_judge and only conservative angles
remain selectable.

    python3 scripts/review_variants.py --chapter 2 --verse 47 [--only-pending]
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fidelity import compose_apply_today, judge_gate, text_fields_hash  # noqa: E402
from llm import LLMError, call_judge_json  # noqa: E402
from output_paths import text_variants_path  # noqa: E402
from reviewers import (  # noqa: E402
    conservative_angles, is_qualified, prompt_hash, rank_weights, registry, role, rubric_block,
)
from verse_context import load_base, resolve_verse, update_state  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"

JUDGE_CRITERIA = role("fidelity_judge")["criteria"]

JUDGE_TEMPLATE = """FIDELITY JUDGE (blind). You do not know which audience or tone this text was written for; judge only whether it is TRUE to the verse.

VERSE {vid} — speaker: {speaker} (mode: {mode}){hazard_line}
LITERAL TRANSLATION ({author}): {literal}
PREVIOUS VERSE: {prev}
NEXT VERSE: {next}

LOCKED MEANING
  Anchor: {anchor}
  Boundary (what it does NOT mean): {boundary}

TEXT UNDER REVIEW
  Hook: "{hook}"
  Summary: "{summary}"
  Takeaway: "{takeaway}"
  Daily life: "{daily}"
  Apply today: "{apply}"
  Caption expansion: "{caption}"

{rubric}

For each criterion give an integer 0-4 and quote the single sentence of the text that most drove the score.

Return ONLY valid JSON:
{{"scores": {{"meaning_adherence": 3, "doctrinal_accuracy": 3, "context_fit": 3, "seeker_trust": 3}},
  "driving": {{"meaning_adherence": "...", "doctrinal_accuracy": "...", "context_fit": "...", "seeker_trust": "..."}},
  "reasoning": "2 sentences"}}"""

RED_TEAM_TEMPLATE = """RED TEAM (blind). Your job is to get this text REJECTED. Find every way a reader could take it as one of the
misreadings below, or as the opposite of the boundary, or as a disallowed rendering of a Sanskrit term. Quote the
exact words of the text for every hit. If the text is clean, return an empty list; do not invent hits.

VERSE {vid} — LITERAL TRANSLATION: {literal}
BOUNDARY (the text must not imply the opposite of this): {boundary}

CANONICAL MISREADINGS OF THIS VERSE:
{misreadings}

DISALLOWED RENDERINGS (glossary):
{disallowed}

TEXT:
  Hook: "{hook}"
  Summary: "{summary}"
  Takeaway: "{takeaway}"
  Daily life: "{daily}"
  Apply today: "{apply}"
  Caption expansion: "{caption}"

Return ONLY valid JSON: {{"hits": [{{"misreading": "...", "quote": "exact words from the text", "field": "summary"}}]}}"""

ADJUDICATE_TEMPLATE = """FIDELITY JUDGE — ADJUDICATION of red team hits (blind).

VERSE {vid} — LITERAL TRANSLATION: {literal}
ANCHOR: {anchor}
BOUNDARY: {boundary}

The red team claims the text can be read as the misreadings below. For each, decide: ACCEPT (a reasonable reader
could take the quoted words that way) or REFUTE (the quoted words do not support that reading in context).

HITS:
{hits}

FULL TEXT:
  Hook: "{hook}" | Summary: "{summary}" | Takeaway: "{takeaway}" | Daily life: "{daily}" | Apply: "{apply}" | Caption: "{caption}"

Return ONLY valid JSON: {{"verdicts": [{{"index": 0, "accept": true, "reason": "..."}}]}}"""

PAIRWISE_TEMPLATE = """PAIRWISE AUDIENCE COMPARISON (blind). Two short reels on the same verse. Pick the one each persona would
watch to the end and save/share. Judge only the experience; both texts are already verified as faithful.

PERSONA cold_viewer: {cold}
PERSONA home_viewer: {home}

REEL A
  Hook: "{a_hook}" | Summary: "{a_summary}" | Takeaway: "{a_takeaway}" | Daily life: "{a_daily}" | Apply: "{a_apply}"

REEL B
  Hook: "{b_hook}" | Summary: "{b_summary}" | Takeaway: "{b_takeaway}" | Daily life: "{b_daily}" | Apply: "{b_apply}"

Return ONLY valid JSON: {{"cold_viewer": "A", "home_viewer": "B", "note": "one line"}}"""

JUDGE_HASH = prompt_hash(JUDGE_TEMPLATE)
RED_TEAM_HASH = prompt_hash(RED_TEAM_TEMPLATE)


def _fields(v: Dict[str, Any]) -> Dict[str, str]:
    return {"hook": v.get("hookQuestion", ""), "summary": v.get("overallSummary", ""), "takeaway": v.get("takeaway", ""),
            "daily": v.get("dailyLifeExample", ""), "apply": compose_apply_today(v), "caption": v.get("captionExpansion", "")}


def hazard_for(base: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from lock_verse_meaning import hazard_entry
    return hazard_entry(base.get("_id", ""))


def _ctx_text(base: Dict[str, Any], which: str) -> str:
    items = (base.get("context") or {}).get(which, [])
    if not items:
        return "(not available)"
    c = items[-1] if which == "previous" else items[0]
    return f"{c['id']}: {c.get('literalTranslation', '')}"


# ── Fidelity Judge ───────────────────────────────────────────────────────────

def judge_variant(v: Dict[str, Any], base: Dict[str, Any], hazard: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    lm = base.get("lockedMeaning") or {}
    lit = base.get("literalTranslation") or {}
    f = _fields(v)
    prompt = JUDGE_TEMPLATE.format(
        vid=base.get("_id"), speaker=base.get("speaker"), mode=base.get("verseMode", "teaching"),
        hazard_line=f"\nHAZARD VERSE: {hazard['risk']}. Be strict." if hazard else "",
        author=lit.get("author", ""), literal=lit.get("text", ""), prev=_ctx_text(base, "previous"), next=_ctx_text(base, "next"),
        anchor=lm.get("anchorMeaning", ""), boundary=lm.get("meaningBoundary", ""), rubric=rubric_block(JUDGE_CRITERIA), **f)
    last = ""
    for attempt in range(2):
        try:
            res = call_judge_json(prompt)
            scores = res.get("scores", {}) if isinstance(res, dict) else {}
            clean = {}
            for c in JUDGE_CRITERIA:
                val = scores.get(c)
                if not isinstance(val, int) or not 0 <= val <= 4:
                    raise LLMError(f"criterion {c} missing or not an integer 0-4: {val!r}")
                clean[c] = val
            return {"scores": clean, "driving": res.get("driving", {}), "reasoning": str(res.get("reasoning", "")),
                    "failed": False, "promptHash": JUDGE_HASH}
        except Exception as e:  # LLMError / parse
            last = str(e)
            prompt = prompt + f"\n\nYOUR PREVIOUS ANSWER WAS REJECTED: {last}. Return integers 0-4 for every criterion."
    return {"scores": {}, "driving": {}, "reasoning": f"judge failed: {last}", "failed": True, "promptHash": JUDGE_HASH}


# ── Red Team ─────────────────────────────────────────────────────────────────

def _disallowed_renderings() -> str:
    try:
        terms = json.loads((DATA_DIR / "glossary.json").read_text()).get("terms", {})
    except (OSError, json.JSONDecodeError):
        return "(none)"
    lines = [f"  {t}: {', '.join(spec.get('disallowed', [])[:4])}" for t, spec in list(terms.items())[:40] if spec.get("disallowed")]
    return "\n".join(lines)


def red_team(v: Dict[str, Any], base: Dict[str, Any], hazard: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    lm = base.get("lockedMeaning") or {}
    lit = base.get("literalTranslation") or {}
    mis = list((hazard or {}).get("canonicalMisreadings", []))
    mis += ["the opposite of the boundary: " + lm.get("meaningBoundary", "")[:200]]
    prompt = RED_TEAM_TEMPLATE.format(vid=base.get("_id"), literal=lit.get("text", ""), boundary=lm.get("meaningBoundary", ""),
                                      misreadings="\n".join(f"  {i}. {m}" for i, m in enumerate(mis)), disallowed=_disallowed_renderings(), **_fields(v))
    try:
        res = call_judge_json(prompt)
        hits = res.get("hits", []) if isinstance(res, dict) else None
        if hits is None:
            raise LLMError("no hits key")
        hits = [h for h in hits if isinstance(h, dict) and h.get("quote")]
    except Exception as e:
        return {"hits": [], "accepted": [], "refuted": [], "failed": True, "error": str(e), "promptHash": RED_TEAM_HASH}
    accepted, refuted = [], []
    if hits:
        try:
            adj = call_judge_json(ADJUDICATE_TEMPLATE.format(
                vid=base.get("_id"), literal=lit.get("text", ""), anchor=lm.get("anchorMeaning", ""), boundary=lm.get("meaningBoundary", ""),
                hits="\n".join(f"  {i}. {h.get('misreading', '')} — quote: \"{h.get('quote', '')}\"" for i, h in enumerate(hits)), **_fields(v)))
            verdicts = {int(x.get("index")): x for x in adj.get("verdicts", []) if isinstance(x, dict) and isinstance(x.get("index"), int)}
        except Exception as e:
            # fail closed: an un-adjudicated hit counts as accepted
            verdicts = {i: {"accept": True, "reason": f"adjudication failed: {e}"} for i in range(len(hits))}
        for i, h in enumerate(hits):
            vd = verdicts.get(i, {"accept": True, "reason": "no verdict"})
            (accepted if vd.get("accept", True) else refuted).append({**h, "reason": vd.get("reason", "")})
    return {"hits": hits, "accepted": accepted, "refuted": refuted, "failed": False, "promptHash": RED_TEAM_HASH}


# ── Pairwise rank (Bradley-Terry) ────────────────────────────────────────────

def bradley_terry(n: int, wins: List[Tuple[int, int]], iters: int = 200) -> List[float]:
    """MM algorithm; wins = list of (winner, loser). Returns strengths normalised to sum 1."""
    if n == 0:
        return []
    p = [1.0] * n
    w = [0] * n
    games = [[0] * n for _ in range(n)]
    for a, b in wins:
        w[a] += 1
        games[a][b] += 1
        games[b][a] += 1
    for _ in range(iters):
        new = []
        for i in range(n):
            denom = sum(games[i][j] / (p[i] + p[j]) for j in range(n) if j != i and games[i][j])
            new.append((w[i] + 0.01) / denom if denom else p[i])   # +0.01 keeps winless items finite
        s = sum(new)
        p = [x / s for x in new]
    return p


def pairwise_rank(eligible: List[Dict[str, Any]], base: Dict[str, Any]) -> Dict[str, Any]:
    n = len(eligible)
    if n == 0:
        return {"pairs": [], "strengths": {}, "rankScore": {}}
    if n == 1:
        return {"pairs": [], "strengths": {eligible[0]["id"]: {"cold_viewer": 1.0, "home_viewer": 1.0}}, "rankScore": {eligible[0]["id"]: 10.0}}
    pairs = list(itertools.combinations(range(n), 2))
    if n > 6:
        budget = max(n, int(n * math.log2(n)) + 1)
        random.Random(base.get("_id", "")).shuffle(pairs)
        pairs = pairs[:budget]
    personas = {k: r.get("persona", "") for k, r in registry()["roles"].items() if r.get("stage") == "rank"}
    wins: Dict[str, List[Tuple[int, int]]] = {k: [] for k in personas}
    records = []
    for a, b in pairs:
        fa, fb = _fields(eligible[a]), _fields(eligible[b])
        prompt = PAIRWISE_TEMPLATE.format(cold=personas.get("cold_viewer", ""), home=personas.get("home_viewer", ""),
                                          a_hook=fa["hook"], a_summary=fa["summary"], a_takeaway=fa["takeaway"], a_daily=fa["daily"], a_apply=fa["apply"],
                                          b_hook=fb["hook"], b_summary=fb["summary"], b_takeaway=fb["takeaway"], b_daily=fb["daily"], b_apply=fb["apply"])
        try:
            res = call_judge_json(prompt)
        except Exception as e:
            records.append({"a": eligible[a]["id"], "b": eligible[b]["id"], "error": str(e)})
            continue
        rec = {"a": eligible[a]["id"], "b": eligible[b]["id"]}
        for k in personas:
            pick = str(res.get(k, "")).strip().upper() if isinstance(res, dict) else ""
            if pick in ("A", "B"):
                wins[k].append((a, b) if pick == "A" else (b, a))
                rec[k] = pick
        records.append(rec)
    weights = rank_weights()
    strengths = {v["id"]: {} for v in eligible}
    combined = [0.0] * n
    for k in personas:
        p = bradley_terry(n, wins[k])
        for i, v in enumerate(eligible):
            strengths[v["id"]][k] = round(p[i], 4)
            combined[i] += weights.get(k, 0.0) * p[i]
    top = max(combined) if combined else 1.0
    rank_score = {v["id"]: round(10.0 * combined[i] / top, 1) if top else 0.0 for i, v in enumerate(eligible)}
    return {"pairs": records, "strengths": strengths, "rankScore": rank_score, "weights": weights}


# ── Main ─────────────────────────────────────────────────────────────────────

def review(ch: int, vs: int, only_pending: bool) -> int:
    base = load_base(ch, vs)
    hazard = hazard_for(base)
    tv_path = text_variants_path(ch, vs)
    tv = json.loads(tv_path.read_text())
    variants = tv.get("variants", [])
    judge_ok = is_qualified("fidelity_judge", JUDGE_HASH)
    rt_ok = is_qualified("red_team", RED_TEAM_HASH)
    print(f"  Fidelity Judge qualified={judge_ok}  Red Team qualified={rt_ok}  hazard={'yes: ' + hazard['risk'] if hazard else 'no'}")

    todo = []
    for v in variants:
        screen = v.get("screen") or {}
        fid = v.setdefault("fidelity", {})
        if screen.get("status") != "pass" or screen.get("textHash") != text_fields_hash(v):
            fid.update({"panelStage": "done", "vetoed": True, "gatePassed": False, "vetoReasons": ["screen_not_passed"]})
            continue
        if only_pending and fid.get("panelStage") == "done" and (v.get("judgements") or {}).get("textHash") == text_fields_hash(v):
            continue
        todo.append(v)
    print(f"  Reviewing {len(todo)} screened variant(s)...")
    for v in todo:
        j = judge_variant(v, base, hazard)
        rt = red_team(v, base, hazard)
        ent_ok = bool((v.get("screen") or {}).get("entailmentQualified", True))
        v["judgements"] = {"fidelity": j, "redTeam": rt, "textHash": text_fields_hash(v), "judgeQualified": judge_ok and rt_ok and ent_ok}
        gate = judge_gate(v, hazard=bool(hazard))
        status = "BLOCKED" if gate["vetoed"] else "eligible"
        extra = f" RT accepted={len(rt['accepted'])} refuted={len(rt['refuted'])}" if rt.get("hits") else ""
        print(f"    [{status}] {v['id']}: {j.get('scores')}{extra}" + (f" — {', '.join(gate['vetoReasons'])}" if gate["vetoReasons"] else ""))

    eligible = [v for v in variants if not (v.get("fidelity") or {}).get("vetoed") and (v.get("fidelity") or {}).get("panelStage") == "done"]
    rank = pairwise_rank(eligible, base)
    penalty = float(role("red_team").get("rules", {}).get("contestedRankPenalty", 0.2))
    for v in variants:
        rs = rank["rankScore"].get(v["id"])
        if rs is not None and (v.get("fidelity") or {}).get("contested"):
            rs = round(rs * (1 - penalty), 1)
        v["scores"] = {"rankScore": rs, "strengths": rank["strengths"].get(v["id"], {})}
        v.pop("aiRating", None)
        v.pop("finalScore", None)
        v.pop("panelReviews", None)
    tv["rank"] = {"pairs": rank["pairs"], "weights": rank.get("weights", {})}
    tv["judgeQualified"] = judge_ok and rt_ok
    variants.sort(key=lambda v: ((v.get("fidelity") or {}).get("vetoed", True), -((v.get("scores") or {}).get("rankScore") or 0)))
    tv["variants"] = variants
    tv_path.write_text(json.dumps(tv, indent=2, ensure_ascii=False) + "\n")
    update_state(ch, vs, "review", "ok", eligible=len(eligible), blocked=len(variants) - len(eligible), judgeQualified=judge_ok and rt_ok)
    if not (judge_ok and rt_ok):
        print(f"  [UNQUALIFIED JUDGE] only conservative angles are selectable: {', '.join(conservative_angles())}")
    print(f"  Review complete: {len(eligible)} eligible, {len(variants) - len(eligible)} blocked")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--only-pending", action="store_true")
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    print(f"\n{'=' * 60}\n  REVIEW (Fidelity Judge + Red Team + pairwise rank): BG {ch}.{vs}\n{'=' * 60}")
    return review(ch, vs, args.only_pending)


if __name__ == "__main__":
    sys.exit(main())
