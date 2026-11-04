#!/usr/bin/env python3
"""
Playbook: the ONE artifact the learners are allowed to change (HLD §6).

    scripts/data/playbook/current.json        (GITA_PLAYBOOK_PATH)
    scripts/data/playbook/versions/<ver>.json  every saved version, immutable
    guard audit log                            every save, with reason + evidence ref

Contents (all learnable, all bounded):
  arms        per factor per arm: Normal posterior {mu, var, n} over reward_72h, plus
              admissibility per verse mode (1 - veto/repair rate, from qa_events)
  generation  writerGuidance[] (L3, cross-run failure patterns), exemplarBank[] (L4 winners)
  ranking     personaWeights within reviewers.json bounds (L2 — calibration itself is Phase 2)
  hypotheses  analyst/peer-derived, informational only (never auto-applied)
  reward      weights — OWNER-set; the learner reads them and never writes them

What is NOT here, by construction: any gate prompt, threshold, lint rule, hazard/contested list,
certificate logic. guard.check_playbook() rejects a playbook containing those keys or protected
phrases, on every load and every save (defence in depth over the schema).

The playbook hash joins the DAG fingerprint of `strategy` and `generate`, so a new version re-runs
exactly those nodes on the next run (existing fingerprint mechanism, nothing new).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import guard  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PLAYBOOK_DIR = Path(os.environ.get("GITA_PLAYBOOK_DIR", PROJECT_ROOT / "scripts" / "data" / "playbook"))
PLAYBOOK_PATH = Path(os.environ.get("GITA_PLAYBOOK_PATH", PLAYBOOK_DIR / "current.json"))

FACTORS: Dict[str, List[str]] = {
    "tone": ["mirror", "reversal", "therapist"],
    "hook_family": ["question", "pattern", "scenario", "authority", "paradox"],
    "cta_intent": ["save", "comment", "share"],
    "visual_style": ["classical", "minimal", "photorealistic"],
    "slot": ["06:00", "19:00"],
}

PRIOR = {"mu": 0.0, "var": 1.0, "n": 0}

# Bounded Class-0 step: a single nightly update may move a posterior mean by at most this much.
MAX_STEP = 0.5


def default_playbook() -> Dict[str, Any]:
    return {
        "version": "pb-0", "parent": None, "state": "champion", "hash": None,
        "updatedAt": None, "evidence": None,
        "reward": {"weights": {"shares": 0.40, "saved": 0.25, "watch": 0.25, "follows": 0.10}},
        "arms": {f: {a: {**PRIOR, "admissibility": {}} for a in arms} for f, arms in FACTORS.items()},
        "generation": {
            "writerGuidance": [],
            "exemplars": {"enabled": True, "k": 3, "minRewardPct": 0.9, "sameAngle": True},
            "exemplarBank": [],
        },
        "ranking": {"personaWeights": {"cold_viewer": 0.5, "home_viewer": 0.5}},
        "hypotheses": [],
    }


def _hash(pb: Dict[str, Any]) -> str:
    body = {k: v for k, v in pb.items() if k not in ("hash", "updatedAt")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load() -> Dict[str, Any]:
    if not PLAYBOOK_PATH.exists():
        return default_playbook()
    pb = json.loads(PLAYBOOK_PATH.read_text())
    guard.check_playbook(pb)
    # forward-compat: new factors/arms added to FACTORS get priors without a migration
    for f, arms in FACTORS.items():
        pb.setdefault("arms", {}).setdefault(f, {})
        for a in arms:
            pb["arms"][f].setdefault(a, {**PRIOR, "admissibility": {}})
    pb.setdefault("generation", {}).setdefault("writerGuidance", [])
    pb["generation"].setdefault("exemplarBank", [])
    pb["generation"].setdefault("exemplars", default_playbook()["generation"]["exemplars"])
    pb.setdefault("hypotheses", [])
    return pb


def current_hash() -> Optional[str]:
    """Cheap read for DAG fingerprints; None when no playbook has ever been saved."""
    if not PLAYBOOK_PATH.exists():
        return None
    try:
        return json.loads(PLAYBOOK_PATH.read_text()).get("hash")
    except (json.JSONDecodeError, OSError):
        return None


def _next_version(prev: Optional[str]) -> str:
    today = date.today().strftime("%Y%m%d")
    if prev and prev.startswith(f"pb-{today}."):
        try:
            return f"pb-{today}.{int(prev.rsplit('.', 1)[1]) + 1}"
        except ValueError:
            pass
    return f"pb-{today}.1"


def save(pb: Dict[str, Any], reason: str, evidence: Optional[str] = None, change_class: int = 0) -> Dict[str, Any]:
    """Validate (guard), version, write atomically, archive the version, audit. Returns the saved dict."""
    guard.check_playbook(pb)
    if guard.kill_switch():
        raise guard.GuardViolation("kill switch is on: Playbook writes are frozen")
    prev = load() if PLAYBOOK_PATH.exists() else None
    new = copy.deepcopy(pb)
    new["parent"] = prev["version"] if prev else None
    new["version"] = _next_version(prev["version"] if prev else None)
    new["state"] = "champion"
    new["updatedAt"] = datetime.now().isoformat()
    new["evidence"] = evidence
    new["hash"] = _hash(new)
    PLAYBOOK_DIR.mkdir(parents=True, exist_ok=True)
    (PLAYBOOK_DIR / "versions").mkdir(exist_ok=True)
    tmp = PLAYBOOK_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(PLAYBOOK_PATH)
    (PLAYBOOK_DIR / "versions" / f"{new['version']}.json").write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
    guard.audit("playbook_save", {"version": new["version"], "parent": new["parent"], "hash": new["hash"],
                                  "class": change_class, "reason": reason, "evidence": evidence})
    try:
        from warehouse.writers import record_playbook_version
        record_playbook_version(new["version"], new["hash"], "champion", new["parent"], {"reason": reason}, evidence)
    except Exception:  # noqa: BLE001 — telemetry only
        pass
    return new


def diff(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Shallow-ish diff for the audit log / review page: changed arm means, guidance, weights."""
    out: Dict[str, Any] = {}
    for f in FACTORS:
        for arm in FACTORS[f]:
            ma = ((a.get("arms") or {}).get(f) or {}).get(arm, {}).get("mu", 0.0)
            mb = ((b.get("arms") or {}).get(f) or {}).get(arm, {}).get("mu", 0.0)
            if round(ma, 4) != round(mb, 4):
                out.setdefault("arms", {})[f"{f}:{arm}"] = {"from": round(ma, 4), "to": round(mb, 4)}
    ga = (a.get("generation") or {}).get("writerGuidance", [])
    gb = (b.get("generation") or {}).get("writerGuidance", [])
    if ga != gb:
        out["writerGuidance"] = {"from": ga, "to": gb}
    return out


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "reset"])
    args = ap.parse_args()
    if args.cmd == "show":
        pb = load()
        print(json.dumps({"version": pb["version"], "hash": pb.get("hash"), "updatedAt": pb.get("updatedAt"),
                          "arms": {f: {a: {"mu": round(v["mu"], 3), "n": v["n"]} for a, v in arms.items()} for f, arms in pb["arms"].items()},
                          "writerGuidance": pb["generation"]["writerGuidance"],
                          "exemplarBank": len(pb["generation"]["exemplarBank"]),
                          "hypotheses": len(pb.get("hypotheses", []))}, indent=2, ensure_ascii=False))
    elif args.cmd == "reset":
        save(default_playbook(), reason="manual reset")
        print(f"reset → {PLAYBOOK_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
