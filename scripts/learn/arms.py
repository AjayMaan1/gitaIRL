#!/usr/bin/env python3
"""
L1 — arm selection (HLD §4.5). Independent Thompson samplers, one per factor, Normal posteriors over
reward_72h, multiplied by admissibility (1 − veto/repair rate from our own QA) at decision time.

Three functions:
  update_posteriors(pb, rewards)        conjugate Normal update from post_rewards rows (known σ²=1
                                        after z-scoring). Bounded: |Δmu| ≤ playbook.MAX_STEP per call.
  update_admissibility(pb, con)         per factor/arm/verse_mode from qa_events: a variant "failed" if
                                        it was vetoed (judge < threshold or red-team accepted hit) or
                                        needed a repair round. > 30% over the last 20 uses → 0 (suspended).
  choose(pb, factor, verse_mode, rng, exclude)  → (arm, propensity). Propensity is estimated by Monte
                                        Carlo (how often this arm wins the draw), so effects can be
                                        estimated later with inverse-propensity weighting.

The model never sees any of this: `strategy` turns the chosen arm into the same prompt blocks that
exist today.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from playbook import FACTORS, MAX_STEP, PRIOR  # noqa: E402

OBS_VAR = 1.0            # reward is z-scored → unit observation variance is the right scale
SUSPEND_ABOVE = 0.30     # veto/repair rate over the last WINDOW uses that suspends an arm for a verse mode
WINDOW = 20
MIN_USES_TO_SUSPEND = 10 # below this, a bad rate is a soft penalty (admissibility = 1 - rate), not a hard suspension —
                         # one bad run (7 drafts) must not switch an arm off for a whole verse mode
MC_DRAWS = 400

# qa_events features → factor. hook_family isn't on qa_events (they carry hookType); map here.
_HOOK_FAMILY = {
    "open_question": "question", "cliffhanger": "question",
    "pattern_interrupt": "pattern", "counterintuitive": "pattern", "what_if_reframe": "pattern",
    "micro_scenario": "scenario", "emotional_timestamp": "scenario", "confession": "scenario",
    "nobody_talks": "authority", "statistical_anchor": "authority", "direct_address": "authority",
    "paradox": "paradox",
}


def update_posteriors(pb: Dict[str, Any], rewards: List[Dict[str, Any]], already_seen: Optional[set] = None) -> List[str]:
    """Fold each admissible reward row into the posterior of every arm the post used. Returns the
    media_ids consumed (the caller persists them as 'seen' so a row is never counted twice)."""
    seen = set(already_seen or ())
    consumed = []
    for row in rewards:
        if row["media_id"] in seen or not row.get("admissible", True):
            continue
        r = float(row["reward"])
        feats = row.get("features", {})
        for factor, arms in FACTORS.items():
            arm = feats.get(factor)
            if arm not in arms:
                continue
            post = pb["arms"][factor][arm]
            mu0, var0, n = float(post["mu"]), float(post["var"]), int(post["n"])
            # conjugate Normal-Normal update with known observation variance
            prec = 1.0 / var0 + 1.0 / OBS_VAR
            mu1 = (mu0 / var0 + r / OBS_VAR) / prec
            mu1 = max(mu0 - MAX_STEP, min(mu0 + MAX_STEP, mu1))      # bounded Class-0 step
            post.update({"mu": round(mu1, 5), "var": round(1.0 / prec, 5), "n": n + 1})
        consumed.append(row["media_id"])
    return consumed


def update_admissibility(pb: Dict[str, Any], con) -> List[Dict[str, Any]]:
    """Recompute admissibility per (factor, arm, verse_mode) from the last WINDOW uses in qa_events.
    A 'use' is one judged variant; a 'failure' is a veto-grade judge score, an accepted red-team hit,
    or a repair round. Returns the rows (caller persists to arm_admissibility)."""
    rows = con.execute("""
        SELECT run_id, variant_id, stage, outcome, criterion, features FROM qa_events
        WHERE stage IN ('judge', 'red_team', 'repair')
    """).fetchall()
    per_variant: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for run_id, vid, stage, outcome, criterion, feats in rows:
        f = json.loads(feats) if isinstance(feats, str) else (feats or {})
        key = (run_id, vid)
        rec = per_variant.setdefault(key, {"tone": f.get("tone"), "hook_family": _HOOK_FAMILY.get(f.get("hookType")),
                                           "verse_mode": f.get("verseMode") or "teaching", "failed": False, "run_id": run_id})
        if stage == "judge" and (outcome == "veto" or (outcome == "score" and f.get("score") is not None and int(f["score"]) < 3)):
            rec["failed"] = True
        if stage == "red_team" and outcome == "accepted_hit":
            rec["failed"] = True
        if stage == "repair":
            rec["failed"] = True
    # last WINDOW uses per (factor, arm, mode), ordered by run_id (which embeds the timestamp)
    buckets: Dict[Tuple[str, str, str], List[bool]] = {}
    for (run_id, _), rec in sorted(per_variant.items(), key=lambda kv: kv[0][0]):
        for factor in ("tone", "hook_family"):
            arm = rec.get(factor)
            if arm not in FACTORS.get(factor, []):
                continue
            buckets.setdefault((factor, arm, rec["verse_mode"]), []).append(rec["failed"])
    out = []
    for (factor, arm, mode), fails in buckets.items():
        recent = fails[-WINDOW:]
        uses, failures = len(recent), sum(1 for x in recent if x)
        rate = failures / uses if uses else 0.0
        if rate > SUSPEND_ABOVE and uses >= MIN_USES_TO_SUSPEND:
            adm = 0.0                                   # suspended for this verse mode
        else:
            adm = round(max(0.05, 1.0 - rate), 4)       # soft penalty; never exactly 0 without enough evidence
        pb["arms"][factor][arm].setdefault("admissibility", {})[mode] = adm
        out.append({"factor": factor, "arm": arm, "verse_mode": mode, "uses": uses, "failures": failures, "admissibility": adm})
    return out


def _value_draw(post: Dict[str, Any], verse_mode: str, rng: random.Random) -> float:
    theta = rng.gauss(float(post["mu"]), float(post["var"]) ** 0.5)
    adm = float((post.get("admissibility") or {}).get(verse_mode, 1.0))
    return theta * adm if adm > 0 else float("-inf")


def choose(pb: Dict[str, Any], factor: str, verse_mode: str = "teaching", rng: Optional[random.Random] = None,
           exclude: Tuple[str, ...] = ()) -> Tuple[str, float]:
    """Thompson draw over the factor's arms. Hard bounds are the CALLER's job (pass `exclude`);
    suspended arms (admissibility 0) are skipped. Returns (arm, propensity)."""
    rng = rng or random.Random()
    arms = {a: p for a, p in pb["arms"][factor].items() if a not in exclude}
    live = {a: p for a, p in arms.items() if float((p.get("admissibility") or {}).get(verse_mode, 1.0)) > 0}
    if not live:                          # everything suspended → fall back to the prior-best, unsuspended set
        live = arms or dict(pb["arms"][factor])
    names = list(live)
    wins = {a: 0 for a in names}
    chosen = None
    for i in range(MC_DRAWS):
        best = max(names, key=lambda a: _value_draw(live[a], verse_mode, rng))
        wins[best] += 1
        if i == 0:
            chosen = best
    propensity = wins[chosen] / MC_DRAWS
    return chosen, round(propensity, 3)


def assign_per_variant(pb: Dict[str, Any], factor: str, k: int, verse_mode: str, rng: random.Random,
                       exclude: Tuple[str, ...] = ()) -> List[Tuple[str, float]]:
    """k independent Thompson draws (one per variant slot) — gives within-verse contrast (audit B9)
    while still favouring the better arm. Guarantees ≥ 2 distinct arms when ≥ 2 are live and k ≥ 3."""
    draws = [choose(pb, factor, verse_mode, rng, exclude) for _ in range(k)]
    live = [a for a, p in pb["arms"][factor].items() if a not in exclude and float((p.get("admissibility") or {}).get(verse_mode, 1.0)) > 0]
    if k >= 3 and len(live) >= 2 and len({a for a, _ in draws}) == 1:
        alt = next(a for a in live if a != draws[0][0])
        draws[-1] = (alt, round(1.0 / len(live), 3))
    return draws


def summary(pb: Dict[str, Any]) -> Dict[str, Any]:
    return {f: {a: {"mu": round(v["mu"], 3), "sd": round(float(v["var"]) ** 0.5, 3), "n": v["n"],
                    "admissibility": v.get("admissibility", {})} for a, v in arms.items()} for f, arms in pb["arms"].items()}
