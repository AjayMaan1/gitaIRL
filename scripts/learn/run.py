#!/usr/bin/env python3
"""
learn: the nightly / weekly jobs that read the warehouse back into the Playbook (HLD §4.5, §9.3).

    python3 scripts/learn/run.py --nightly     rewards → L1 posteriors + admissibility → Playbook (Class 0)
    python3 scripts/learn/run.py --weekly      + L3 guidance (writer block + golden candidates),
                                               L4 exemplar bank, insight report + hypotheses
    python3 scripts/learn/run.py --all         both (used by the sandbox loop verification)

Every save goes through playbook.save() → guard.check_playbook() + kill switch + audit log. If the
kill switch is on, learning is frozen (the run exits 0 with a notice; production is unaffected).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import guard  # noqa: E402
import playbook as pbmod  # noqa: E402
from learn import arms, exemplars, qa_guidance, reward  # noqa: E402
from warehouse.db import connect  # noqa: E402
from warehouse.writers import record_arm_admissibility, record_post_reward  # noqa: E402

SEEN_PATH = pbmod.PLAYBOOK_DIR / "rewards-seen.json"


def _seen() -> set:
    if SEEN_PATH.exists():
        try:
            return set(json.loads(SEEN_PATH.read_text()))
        except (json.JSONDecodeError, OSError):
            return set()
    return set()


def _save_seen(s: set) -> None:
    pbmod.PLAYBOOK_DIR.mkdir(parents=True, exist_ok=True)
    SEEN_PATH.write_text(json.dumps(sorted(s)) + "\n")


def nightly(verbose: bool = True) -> Dict[str, Any]:
    pb = pbmod.load()
    before = json.loads(json.dumps(pb))
    with connect() as con:
        rewards = reward.compute_rewards(con, pb["reward"]["weights"])
        adm_rows = arms.update_admissibility(pb, con)
    for row in rewards:
        record_post_reward(row)
    for r in adm_rows:
        record_arm_admissibility(**r)
    seen = _seen()
    consumed = arms.update_posteriors(pb, rewards, already_seen=seen)
    changed = pbmod.diff(before, pb)
    if consumed or adm_rows:
        saved = pbmod.save(pb, reason=f"nightly: {len(consumed)} new reward(s), {len(adm_rows)} admissibility row(s)",
                           evidence=f"post_rewards×{len(rewards)};arm_admissibility×{len(adm_rows)}", change_class=0)
        _save_seen(seen | set(consumed))
        version = saved["version"]
    else:
        version = pb["version"]
    out = {"playbook": version, "rewardsComputed": len(rewards), "rewardsConsumed": len(consumed),
           "admissibilityRows": len(adm_rows), "diff": changed}
    if verbose:
        print(f"[learn nightly] playbook={version} rewards={len(rewards)} new={len(consumed)} adm_rows={len(adm_rows)}")
        for k, v in (changed.get("arms") or {}).items():
            print(f"    {k}: {v['from']} → {v['to']}")
    return out


def weekly(verbose: bool = True, label: str = None) -> Dict[str, Any]:
    pb = pbmod.load()
    before = json.loads(json.dumps(pb))
    with connect() as con:
        bullets, candidates, stats = qa_guidance.mine(con)
        bank = exemplars.rebuild_bank(con, float(pb["generation"]["exemplars"].get("minRewardPct", 0.9)))
    pb["generation"]["writerGuidance"] = bullets
    pb["generation"]["exemplarBank"] = bank
    gpath = qa_guidance.write_golden_candidates(candidates)
    with connect() as con:
        from learn.insight import hypotheses, run_facts
        facts = run_facts(con)
        pb["hypotheses"] = hypotheses(facts)
    changed = pbmod.diff(before, pb)
    saved = pbmod.save(pb, reason=f"weekly: guidance={len(bullets)} exemplars={len(bank)} hypotheses={len(pb['hypotheses'])}",
                       evidence=f"qa_events runs={stats.get('runs')} events={stats.get('events')}", change_class=1)
    with connect() as con:
        from learn.insight import write_report
        report = write_report(con, saved, stats, label=label)
    out = {"playbook": saved["version"], "guidance": bullets, "goldenCandidates": len(candidates),
           "goldenCandidatesFile": str(gpath), "exemplarBank": len(bank), "hypotheses": len(pb["hypotheses"]),
           "report": str(report), "diff": changed}
    if verbose:
        print(f"[learn weekly] playbook={saved['version']} guidance_bullets={len(bullets)} golden_candidates={len(candidates)} "
              f"exemplars={len(bank)} hypotheses={len(pb['hypotheses'])}")
        for b in bullets:
            print(f"    - {b}")
        print(f"    report: {report}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nightly", action="store_true")
    ap.add_argument("--weekly", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--label", help="report label (default ISO week)")
    args = ap.parse_args()
    if guard.kill_switch():
        print("[learn] kill switch is on — learning frozen, nothing written")
        return 0
    if args.nightly or args.all:
        nightly()
    if args.weekly or args.all:
        weekly(label=args.label)
    if not (args.nightly or args.weekly or args.all):
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
