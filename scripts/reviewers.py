#!/usr/bin/env python3
"""
Reviewer registry (Review Chain v3).

Single source of truth for every LLM role: scripts/data/reviewers.json.
`kind` decides what a number means:
    gate   -> thresholds on the 0-4 anchored scale (rubric-anchors.json)
    vote   -> tier weight in lock consensus
    rank   -> pairwise weight
    judge / advisory / writer / adversarial -> no number

Gate roles must hold a passing qualification for their current prompt hash
(scripts/data/reviewer-qualification.json) or `is_qualified()` is False and the
pipeline falls to conservative handling.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(__file__).resolve().parent / "data"
REGISTRY_PATH = DATA_DIR / "reviewers.json"
ANCHORS_PATH = DATA_DIR / "rubric-anchors.json"
CONTESTED_PATH = DATA_DIR / "contested-verses.json"
QUALIFICATION_PATH = Path(os.environ.get("GITA_QUALIFICATION_PATH", DATA_DIR / "reviewer-qualification.json"))

_CACHE: Dict[str, Any] = {}


def registry() -> Dict[str, Any]:
    if "reg" not in _CACHE:
        with open(REGISTRY_PATH) as f:
            _CACHE["reg"] = json.load(f)
    return _CACHE["reg"]


def role(name: str) -> Dict[str, Any]:
    r = registry()["roles"].get(name)
    if r is None:
        raise KeyError(f"unknown reviewer role: {name}")
    return r


def roles_by_stage(stage: str) -> Dict[str, Dict[str, Any]]:
    return {n: r for n, r in registry()["roles"].items() if r.get("stage") == stage}


def thresholds(name: str, hazard: bool = False) -> Dict[str, int]:
    r = role(name)
    base = dict(r.get("thresholds", {}))
    if hazard:
        base.update(r.get("hazardThresholds", {}))
    return base


def tier_weight(name: str) -> float:
    r = role(name)
    return float(registry()["lock"]["tiers"].get(r.get("tier", "translation"), 0.0))


def rank_weights() -> Dict[str, float]:
    return {n: float(r["weight"]) for n, r in roles_by_stage("rank").items() if r.get("kind") == "rank"}


def rank_bounds(name: str) -> List[float]:
    return list(role(name).get("bounds", [0.0, 1.0]))


def conservative_angles() -> List[str]:
    return list(registry().get("conservativeAngles", ["Teaching/Devotion", "Self-Awareness", "Short-Form"]))


def repair_config() -> Dict[str, int]:
    return dict(registry().get("repair", {}))


def anchors() -> Dict[str, Any]:
    if "anchors" not in _CACHE:
        with open(ANCHORS_PATH) as f:
            _CACHE["anchors"] = json.load(f)
    return _CACHE["anchors"]


def rubric_block(criteria: List[str]) -> str:
    """Prompt text: each criterion with its 0-4 anchors and golden examples."""
    a = anchors()
    out = ["SCALE 0-4: " + ", ".join(f"{k}={v}" for k, v in a["levels"].items())]
    for c in criteria:
        spec = a["criteria"].get(c)
        if not spec:
            continue
        out.append(f"\n{c}: {spec['question']}")
        for lvl in ("0", "1", "2", "3", "4"):
            d = spec.get(lvl, {})
            out.append(f"  {lvl} = {d.get('def', '')}  (e.g. {d.get('example', '')})")
    return "\n".join(out)


def is_contested(vid: str) -> Optional[Dict[str, Any]]:
    from verse_context import parse_verse_id, unit_for
    if not CONTESTED_PATH.exists():
        return None
    with open(CONTESTED_PATH) as f:
        data = json.load(f)
    members = unit_for(vid)["unit"]
    for rng in data.get("ranges", []):
        lo, hi = parse_verse_id(rng["from"]), parse_verse_id(rng["to"])
        if any(lo <= parse_verse_id(m) <= hi for m in members):
            return rng
    return None


# ── Prompt hashing + qualification ─────────────────────────────────────────

def prompt_hash(template: str) -> str:
    return hashlib.sha256(template.encode("utf-8")).hexdigest()[:16]


def load_qualification() -> Dict[str, Any]:
    if not QUALIFICATION_PATH.exists():
        return {"roles": {}}
    with open(QUALIFICATION_PATH) as f:
        return json.load(f)


def is_qualified(name: str, current_hash: str) -> bool:
    """A gate role is qualified when a passing run is recorded for its CURRENT prompt hash."""
    r = role(name)
    q = r.get("qualification", {})
    if not q.get("required"):
        return True
    if os.environ.get("GITA_SKIP_QUALIFICATION") == "1":   # shadow runs / local experiments only
        return True
    rec = load_qualification().get("roles", {}).get(name)
    return bool(rec and rec.get("promptHash") == current_hash and rec.get("passed"))


def record_qualification(name: str, current_hash: str, metrics: Dict[str, Any], passed: bool) -> None:
    data = load_qualification()
    data.setdefault("roles", {})[name] = {"promptHash": current_hash, "passed": passed, **metrics}
    QUALIFICATION_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(QUALIFICATION_PATH, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def judge_cmd_env() -> Dict[str, str]:
    """Environment for judge-model calls: JUDGE_CMD overrides CLAUDE_CMD when set."""
    env = dict(os.environ)
    if os.environ.get("JUDGE_CMD"):
        env["CLAUDE_CMD"] = os.environ["JUDGE_CMD"]
    return env
