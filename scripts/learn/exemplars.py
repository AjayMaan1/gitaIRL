#!/usr/bin/env python3
"""
L4 — exemplar memory (HLD §4.5): learn from what WON, not only from what failed.

Bank = posted, certified variants with their reward, kept in the Playbook (`generation.exemplarBank`,
capped). Retrieval at generation time: top-k by reward, same angle, DIFFERENT verse. The writer sees
them as style references with an explicit "never reuse wording or claims" instruction; every output
still goes through lint → entailment → Judge → Red Team for the verse being written, so an exemplar
cannot carry a claim across verses.

Phase 0/1 retrieval is a filter (angle) + sort (reward). Embedding similarity can replace `retrieve`
later without changing the prompt contract.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BANK_CAP = 60


def rebuild_bank(con, min_reward_pct: float = 0.9) -> List[Dict[str, Any]]:
    rows = con.execute("""
        SELECT r.media_id, r.reward, r.features FROM post_rewards r WHERE r.admissible = TRUE ORDER BY r.reward DESC
    """).fetchall()
    items = []
    for media_id, reward, feats in rows:
        f = json.loads(feats) if isinstance(feats, str) else (feats or {})
        if not f.get("hook_text"):
            continue
        items.append({"mediaId": media_id, "reward": float(reward), "angle": f.get("angle"), "verse": f.get("verse"),
                      "hookText": f.get("hook_text"), "tone": f.get("tone"), "hookFamily": f.get("hook_family")})
    if not items:
        return []
    # top decile by reward, but never fewer than 3 per angle while the bank is young
    cut = max(1, int(len(items) * (1 - min_reward_pct)))
    top = items[:cut]
    by_angle: Dict[str, int] = {}
    for it in items:
        if it in top:
            continue
        if by_angle.get(it["angle"], 0) < 3:
            top.append(it)
        by_angle[it["angle"]] = by_angle.get(it["angle"], 0) + 1
    return top[:BANK_CAP]


def retrieve(pb: Dict[str, Any], angle: str, verse_id: str, k: int = None) -> List[Dict[str, Any]]:
    cfg = (pb.get("generation") or {}).get("exemplars") or {}
    if not cfg.get("enabled", True):
        return []
    k = k or int(cfg.get("k", 3))
    bank = (pb.get("generation") or {}).get("exemplarBank") or []
    same = [e for e in bank if e.get("verse") != verse_id and (not cfg.get("sameAngle", True) or e.get("angle") == angle)]
    same.sort(key=lambda e: -float(e.get("reward", 0)))
    return same[:k]


def exemplar_block(pb: Dict[str, Any], angle: str, verse_id: str) -> str:
    ex = retrieve(pb, angle, verse_id)
    if not ex:
        return ""
    lines = ["**STYLE REFERENCES (top-performing past reels on this account, other verses, same angle — match the",
             "energy and specificity; NEVER reuse wording, never reuse a claim; this verse has its own anchor):**"]
    for e in ex:
        lines.append(f'  - hook: "{e["hookText"]}"   ({e.get("angle")}, {e.get("verse")})')
    return "\n".join(lines) + "\n"
