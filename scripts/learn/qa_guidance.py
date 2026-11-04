#!/usr/bin/env python3
"""
L3 — learn from our own QA (HLD §4.5, fixes audit B10 "QA knowledge evaporates").

Inner loop, cross-run: the Fidelity Judge already quotes the sentence that drove a low score, the Red
Team already quotes the words it attacked, lint already names the rule. Per run those notes feed the
repair round and are then forgotten. This module aggregates them ACROSS runs into:

  writerGuidance   ≤ MAX_BULLETS short bullets, each a recurring failure pattern with a count and one
                   example quote, grouped by (stage, criterion/rule, tone, angle). Injected into the
                   writer prompt as `guidance_block` (generate_text_variants.create_variant) so the
                   next generation starts knowing what recently went wrong on THIS account.
  goldenCandidates every accepted red-team hit and every veto-grade judge quote, de-duplicated, written
                   to playbook/golden-candidates.json for review. NOT auto-admitted to the golden set
                   here: the HLD requires a second judge model to agree (dual-model admission) —
                   that admission step is Phase 2; the candidate file is the queue it reads.

Deterministic (no LLM): grouping is by exact criterion/rule and normalised quote prefix. An LLM
clusterer can replace `_pattern_key` later without changing anything downstream.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playbook import PLAYBOOK_DIR  # noqa: E402

MAX_BULLETS = 8
MIN_COUNT = 2            # a pattern must recur to become guidance (one-offs are noise)
LOOKBACK_RUNS = 30
GOLDEN_CANDIDATES = PLAYBOOK_DIR / "golden-candidates.json"

_CRITERION_HINT = {
    "meaning_adherence": "stay on the locked anchor; do not add what the verse does not say",
    "doctrinal_accuracy": "use allowed renderings; no tradition-specific vocabulary unless it is in the literal translation",
    "context_fit": "the reading must survive the neighbouring verses",
    "seeker_trust": "a sincere seeker must recognise the teaching; no costume, no provocation for its own sake",
}


def _pattern_key(stage: str, criterion: str, quote: str) -> str:
    q = re.sub(r"[^a-z0-9 ]", "", (quote or "").lower())
    q = " ".join(q.split()[:6])
    return f"{stage}|{criterion or ''}|{q}"


def _recent_runs(con, n: int) -> List[str]:
    rows = con.execute("SELECT DISTINCT run_id FROM qa_events ORDER BY run_id DESC LIMIT ?", [n]).fetchall()
    return [r[0] for r in rows]


def mine(con, lookback_runs: int = LOOKBACK_RUNS) -> Tuple[List[str], List[Dict[str, Any]], Dict[str, Any]]:
    """Returns (guidance bullets, golden candidates, stats)."""
    runs = _recent_runs(con, lookback_runs)
    if not runs:
        return [], [], {"runs": 0, "events": 0}
    placeholders = ",".join("?" * len(runs))
    rows = con.execute(f"""
        SELECT run_id, variant_id, stage, outcome, criterion, quote, features FROM qa_events
        WHERE run_id IN ({placeholders}) AND stage IN ('judge', 'red_team', 'lint', 'entailment', 'qa_content')
    """, runs).fetchall()

    groups: Dict[str, Dict[str, Any]] = {}
    golden: Dict[str, Dict[str, Any]] = {}
    n_events = 0
    for run_id, vid, stage, outcome, criterion, quote, feats in rows:
        f = json.loads(feats) if isinstance(feats, str) else (feats or {})
        n_events += 1
        failure = False
        if stage == "judge" and (outcome == "veto" or (outcome == "score" and f.get("score") is not None and int(f["score"]) < 3)):
            failure = True
            golden.setdefault(_pattern_key("judge", criterion, quote), {
                "source": "judge", "criterion": criterion, "quote": quote, "verse": None, "runs": []})["runs"].append(run_id)
        elif stage == "red_team" and outcome == "accepted_hit":
            failure = True
            golden.setdefault(_pattern_key("red_team", criterion, quote), {
                "source": "red_team", "misreading": criterion, "quote": quote, "runs": []})["runs"].append(run_id)
        elif stage in ("lint", "entailment") and outcome in ("repair", "reject"):
            failure = True
        elif stage == "qa_content" and outcome == "issue":
            failure = True
        if not failure:
            continue
        key = _pattern_key(stage, criterion, quote)
        g = groups.setdefault(key, {"stage": stage, "criterion": criterion, "count": 0, "runs": set(),
                                    "tones": Counter(), "angles": Counter(), "example": quote or ""})
        g["count"] += 1
        g["runs"].add(run_id)
        if f.get("tone"):
            g["tones"][f["tone"]] += 1
        if f.get("angle"):
            g["angles"][f["angle"]] += 1

    ranked = sorted(groups.values(), key=lambda g: (-g["count"], g["stage"]))
    bullets: List[str] = []
    for g in ranked:
        if g["count"] < MIN_COUNT:
            continue
        tone = g["tones"].most_common(1)[0][0] if g["tones"] else None
        angle = g["angles"].most_common(1)[0][0] if g["angles"] else None
        where = " / ".join(x for x in (f"{tone} tone" if tone else None, angle) if x)
        hint = _CRITERION_HINT.get(g["criterion"] or "", "")
        if g["stage"] == "judge":
            head = f"Judge scored {g['criterion']} below 3 on {g['count']} drafts in {len(g['runs'])} recent runs"
        elif g["stage"] == "red_team":
            head = f"Red Team hit accepted {g['count']}x: reads as '{g['criterion']}'"
        elif g["stage"] == "qa_content":
            head = f"Content QA issue {g['count']}x"
        else:
            head = f"{g['stage']} failed {g['count']}x"
        ex = (g["example"] or "").strip().replace("\n", " ")[:110]
        bullet = head + (f" ({where})" if where else "") + (f'. Example: "{ex}"' if ex else "") + (f". Fix: {hint}" if hint else "")
        bullets.append(bullet)
        if len(bullets) >= MAX_BULLETS:
            break

    candidates = [{**c, "runs": sorted(set(c["runs"]))} for c in golden.values()]
    stats = {"runs": len(runs), "events": n_events, "patterns": len(groups), "bullets": len(bullets), "goldenCandidates": len(candidates)}
    return bullets, candidates, stats


def write_golden_candidates(candidates: List[Dict[str, Any]]) -> Path:
    GOLDEN_CANDIDATES.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if GOLDEN_CANDIDATES.exists():
        try:
            existing = json.loads(GOLDEN_CANDIDATES.read_text()).get("candidates", [])
        except (json.JSONDecodeError, OSError):
            existing = []
    seen = {(c.get("source"), c.get("quote")) for c in existing}
    for c in candidates:
        if (c.get("source"), c.get("quote")) not in seen:
            existing.append({**c, "status": "pending_second_opinion"})
            seen.add((c.get("source"), c.get("quote")))
    GOLDEN_CANDIDATES.write_text(json.dumps({"_comment": "Queue for dual-model golden-set admission (Phase 2). "
                                             "Nothing here changes a gate until a second judge model agrees.",
                                             "candidates": existing}, indent=2, ensure_ascii=False) + "\n")
    return GOLDEN_CANDIDATES


def guidance_block(pb: Dict[str, Any]) -> str:
    bullets = (pb.get("generation") or {}).get("writerGuidance") or []
    if not bullets:
        return ""
    lines = ["**RECENT FAILURE PATTERNS ON THIS ACCOUNT (from past reviews — avoid repeating them):**"]
    lines += [f"  - {b}" for b in bullets[:MAX_BULLETS]]
    return "\n".join(lines) + "\n"
