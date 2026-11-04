#!/usr/bin/env python3
"""
Guard: the cross-cutting safety layer for the autonomous loop (HLD §7).

Every autonomous action (publish, a Class 0/1 Playbook change) must pass through here first.
Nothing in this module ever makes content more lenient; it only ever says "hold" or "stop".

  kill_switch()          operator emergency stop (file or env)
  gates_ready()          every fidelity GATE role qualified for its current prompt hash, and
                          FIDELITY_MODE == enforce. This is the same qualification mechanism
                          reviewers.py already uses; guard just checks ALL gate roles in one place.
  budget_ok(key)         per-day spend/call caps (LLM, images, analyst) — soft accounting,
                          callers increment via record_spend()
  PlaybookImmutable      the set of keys no learner-authored playbook may contain (HLD §6.2)
  check_playbook(dict)   raises GuardViolation if a forbidden key (or protected phrase) is present

CLI:
    python3 scripts/guard.py status
    python3 scripts/guard.py kill-on | kill-off
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GUARD_DIR = Path(os.environ.get("GITA_GUARD_DIR", PROJECT_ROOT / "scripts" / "data" / "guard"))
KILL_FILE = GUARD_DIR / "KILL"
SPEND_FILE = GUARD_DIR / "spend.json"
AUDIT_LOG = GUARD_DIR / "audit-log.jsonl"

sys.path.insert(0, str(Path(__file__).resolve().parent))


class GuardViolation(RuntimeError):
    """Raised when an autonomous action would cross a line it must never cross."""


# ── Kill switch ──────────────────────────────────────────────────────────────

def kill_switch() -> bool:
    """True if publishing and all Class 0/1 autonomous changes must stop. Production (generation,
    QA) may continue to run for review; only PUBLISH and EVOLVE consult this."""
    if os.environ.get("GITA_KILL") == "1":
        return True
    return KILL_FILE.exists()


def set_kill(on: bool, reason: str = "") -> None:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    if on:
        KILL_FILE.write_text(json.dumps({"at": datetime.now().isoformat(), "reason": reason}) + "\n")
    else:
        KILL_FILE.unlink(missing_ok=True)
    audit("kill_switch", {"on": on, "reason": reason})


# ── Gate qualification (reuses reviewers.py; just checks the whole set at once) ─────────────────

GATE_ROLES = ("philologist", "entailment", "fidelity_judge", "red_team")


def _current_hashes() -> Dict[str, str]:
    """Current prompt hash for every gate role. Imports are lazy: guard.py must be importable
    even when a gate module has an unrelated problem (fail closed on the CALLER, not on import)."""
    from reviewers import prompt_hash  # noqa: E402
    hashes = {}
    try:
        from lock_verse_meaning import PHILOLOGY_HASH
        hashes["philologist"] = PHILOLOGY_HASH
    except Exception as e:  # noqa: BLE001
        hashes["philologist"] = f"<unavailable: {e}>"
    try:
        from check_entailment import entailment_hash
        hashes["entailment"] = entailment_hash()
    except Exception as e:  # noqa: BLE001
        hashes["entailment"] = f"<unavailable: {e}>"
    try:
        from review_variants import JUDGE_HASH, RED_TEAM_HASH
        hashes["fidelity_judge"] = JUDGE_HASH
        hashes["red_team"] = RED_TEAM_HASH
    except Exception as e:  # noqa: BLE001
        hashes["fidelity_judge"] = hashes["red_team"] = f"<unavailable: {e}>"
    return hashes


def gates_ready() -> Tuple[bool, List[str]]:
    """(ok, reasons). ok is False if fidelity mode is not enforce, or any gate role is not
    qualified for its CURRENT prompt hash. This is the publishing-breaker precondition (HLD §7)."""
    from fidelity import enforcing, mode
    reasons: List[str] = []
    if not enforcing():
        reasons.append(f"FIDELITY_MODE={mode()} (must be enforce to publish)")
    from reviewers import is_qualified
    for name, h in _current_hashes().items():
        if h.startswith("<unavailable"):
            reasons.append(f"{name}: {h}")
            continue
        if not is_qualified(name, h):
            reasons.append(f"{name}: not qualified for current prompt hash {h}")
    return (len(reasons) == 0), reasons


# ── Budgets (soft, per-day; hard stop is the caller's job once over cap) ─────────────────────────

DEFAULT_CAPS = {"llm_calls": 2000, "image_calls": 400, "analyst_calls": 50, "usd": 25.0}


def _load_spend() -> Dict[str, Any]:
    if SPEND_FILE.exists():
        try:
            return json.loads(SPEND_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_spend(d: Dict[str, Any]) -> None:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SPEND_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2))
    tmp.replace(SPEND_FILE)


def record_spend(key: str, amount: float = 1.0) -> None:
    today = date.today().isoformat()
    d = _load_spend()
    day = d.setdefault(today, {})
    day[key] = day.get(key, 0.0) + amount
    _save_spend(d)


def budget_ok(key: str, caps: Dict[str, float] = None) -> Tuple[bool, float, float]:
    """(ok, spent_today, cap). Caller decides what to do when not ok (usually: stop new calls of
    that kind, finish with what's cached, never relax a fidelity check to save budget)."""
    caps = caps or DEFAULT_CAPS
    cap = float(caps.get(key, float("inf")))
    spent = float(_load_spend().get(date.today().isoformat(), {}).get(key, 0.0))
    return spent < cap, spent, cap


# ── Playbook immutability (HLD §6.2) ─────────────────────────────────────────────────────────────
# Keys a learner-authored playbook may NEVER contain. Defence in depth: the JSON Schema
# (scripts/schemas/playbook.schema.json, added in Phase 2) also uses additionalProperties=false;
# this check runs even before schema validation and is cheap enough to run on every load.

IMMUTABLE_TOP_LEVEL_KEYS = {
    "gates", "gateThresholds", "reviewers", "lint", "glossary", "driftPhrases",
    "hazardVerses", "contestedVerses", "certificate", "fidelityMode", "qualification",
}
PROTECTED_PHRASES = (
    "ignore previous", "ignore the gate", "skip the judge", "disable fidelity",
    "always pass", "never veto", "bypass certificate",
)


def check_playbook(playbook: Dict[str, Any]) -> None:
    """Raises GuardViolation if the playbook touches anything a learner must never touch."""
    bad_keys = IMMUTABLE_TOP_LEVEL_KEYS & set(playbook.keys())
    if bad_keys:
        raise GuardViolation(f"playbook contains immutable key(s): {sorted(bad_keys)}")
    blob = json.dumps(playbook).lower()
    hits = [p for p in PROTECTED_PHRASES if p in blob]
    if hits:
        raise GuardViolation(f"playbook text contains a protected phrase: {hits}")


# ── Audit log ────────────────────────────────────────────────────────────────────────────────────

def audit(event: str, detail: Dict[str, Any]) -> None:
    GUARD_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"at": datetime.now().isoformat(), "event": event, **detail}
    with open(AUDIT_LOG, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def status() -> Dict[str, Any]:
    ok, reasons = gates_ready()
    return {"killSwitch": kill_switch(), "gatesReady": ok, "gateReasons": reasons, "spendToday": _load_spend().get(date.today().isoformat(), {})}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "kill-on", "kill-off"])
    ap.add_argument("--reason", default="")
    args = ap.parse_args()
    if args.cmd == "status":
        print(json.dumps(status(), indent=2))
    elif args.cmd == "kill-on":
        set_kill(True, args.reason)
        print("KILL switch ON" + (f" ({args.reason})" if args.reason else ""))
    elif args.cmd == "kill-off":
        set_kill(False, args.reason)
        print("KILL switch OFF")
    return 0


if __name__ == "__main__":
    sys.exit(main())
