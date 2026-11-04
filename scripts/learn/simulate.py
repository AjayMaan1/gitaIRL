#!/usr/bin/env python3
"""
Learner convergence simulation — proves the L1 maths independently of the plumbing.

Synthetic world: three tones with hidden true mean rewards; one of them also has a hidden 45% veto
rate (the "provocative but unfaithful" arm the audit warned about). Each simulated day, the bandit
chooses per-variant tones, the world returns z-scored rewards (noise sd 1.0 — the real scale) and
QA outcomes, and the posteriors/admissibility update. No warehouse, no files, pure in-memory.

What you should see:
  - the chosen-arm frequency moves toward the arm with the best reward × admissibility
  - the high-reward, high-veto arm is suspended once it has ≥ MIN_USES_TO_SUSPEND uses, even though
    its raw mean is the highest — "never learn to be provocative"
  - posterior sd shrinks ~ 1/sqrt(n)

    python3 scripts/learn/simulate.py --days 120 --seed 7
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from learn import arms as L1  # noqa: E402
from playbook import default_playbook  # noqa: E402

TRUE = {"mirror": {"mu": 0.20, "veto": 0.05}, "therapist": {"mu": 0.30, "veto": 0.12}, "reversal": {"mu": 0.55, "veto": 0.45}}
POSTS_PER_DAY = 2
VARIANTS_PER_DAY = 7


def run(days: int, seed: int, verbose: bool = True) -> dict:
    rng = random.Random(seed)
    pb = default_playbook()
    qa_history = {a: [] for a in TRUE}          # per arm: list of failed flags (most recent last)
    chosen_by_period = []
    for day in range(1, days + 1):
        mode = "teaching"
        draws = L1.assign_per_variant(pb, "tone", VARIANTS_PER_DAY, mode, rng)
        # QA: every variant is judged; failures update admissibility
        for arm, _ in draws:
            qa_history[arm].append(rng.random() < TRUE[arm]["veto"])
        for arm, hist in qa_history.items():
            recent = hist[-L1.WINDOW:]
            uses, fails = len(recent), sum(recent)
            rate = fails / uses if uses else 0.0
            adm = 0.0 if (rate > L1.SUSPEND_ABOVE and uses >= L1.MIN_USES_TO_SUSPEND) else max(0.05, 1.0 - rate)
            pb["arms"]["tone"][arm]["admissibility"][mode] = round(adm, 4)
        # engagement: only the posted (first POSTS_PER_DAY non-failed) variants produce a reward
        posted = [arm for arm, _ in draws if not qa_history[arm][-1]][:POSTS_PER_DAY]
        rewards = [{"media_id": f"d{day}p{i}", "reward": rng.gauss(TRUE[a]["mu"], 1.0), "admissible": True,
                    "features": {"tone": a}} for i, a in enumerate(posted)]
        L1.update_posteriors(pb, rewards)
        chosen_by_period.append(Counter(a for a, _ in draws))
        if verbose and day in (1, 7, 14, 30, 60, 90, 120) or (verbose and day == days):
            tot = Counter()
            for c in chosen_by_period[-7:]:
                tot.update(c)
            share = {a: f"{tot[a] / sum(tot.values()):.0%}" for a in TRUE}
            post = {a: (round(pb["arms"]["tone"][a]["mu"], 2), round(pb["arms"]["tone"][a]["var"] ** 0.5, 2), pb["arms"]["tone"][a]["n"],
                       pb["arms"]["tone"][a]["admissibility"].get(mode)) for a in TRUE}
            print(f"day {day:>3}  last-7-day draw share {share}")
            for a, (mu, sd, n, adm) in post.items():
                print(f"          {a:<10} mu={mu:+.2f} sd={sd:.2f} n={n:<3} admissibility={adm}")
    final = Counter()
    for c in chosen_by_period[-14:]:
        final.update(c)
    return {"finalShare": {a: final[a] / sum(final.values()) for a in TRUE},
            "posteriors": {a: pb["arms"]["tone"][a] for a in TRUE}}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    print(f"hidden truth: {TRUE}\n")
    res = run(args.days, args.seed)
    print("\nfinal 14-day draw share:", {a: f"{v:.0%}" for a, v in res["finalShare"].items()})
    best_clean = max((a for a in TRUE if TRUE[a]["veto"] <= L1.SUSPEND_ABOVE), key=lambda a: TRUE[a]["mu"])
    print(f"best FAITHFUL arm by hidden truth: {best_clean}  → bandit's most-drawn arm: {max(res['finalShare'], key=res['finalShare'].get)}")
    print(f"provocative arm (reversal, 45% veto) admissibility: {res['posteriors']['reversal']['admissibility']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
