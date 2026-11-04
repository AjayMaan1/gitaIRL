#!/usr/bin/env python3
"""
Panel Calibration — Performance feedback loop for expert panel weights.

Correlates expert panel predictions with actual engagement metrics to discover
which experts best predict real-world performance. Adjusts weights, flags
underperforming hook types, and updates strategy effectiveness scores.

Reads from:
  - scripts/data/performance-log.json (engagement metrics per post)
  - output/YYYY-MM-DD/text-variants.json (panel review scores per variant)

Writes to:
  - scripts/data/panel-weights.json (calibrated expert weights)
  - scripts/data/calibration-log.json (historical calibration runs)
  - scripts/data/hook-type-effectiveness.json (which hook types actually work)
  - scripts/data/strategy-effectiveness.json (which tonal strategies work)

Usage:
    python3 scripts/calibrate_panel.py                  # run calibration
    python3 scripts/calibrate_panel.py --report         # show current calibration state
    python3 scripts/calibrate_panel.py --min-posts 10   # require 10+ posts before calibrating
    python3 scripts/calibrate_panel.py --reset           # reset to default weights
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DATA = PROJECT_ROOT / "scripts" / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"

PERF_LOG = SCRIPTS_DATA / "performance-log.json"
PANEL_WEIGHTS_FILE = SCRIPTS_DATA / "panel-weights.json"
CALIBRATION_LOG = SCRIPTS_DATA / "calibration-log.json"
HOOK_TYPE_FILE = SCRIPTS_DATA / "hook-type-effectiveness.json"
STRATEGY_FILE = SCRIPTS_DATA / "strategy-effectiveness.json"

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── Default weights (matches expert_panel_review.py) ─────────────────────────

# Single source of truth: scripts/data/reviewers.json. Only RANK roles carry weights; gate roles have
# thresholds and are never calibrated from engagement.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reviewers import rank_weights, rank_bounds, registry  # noqa: E402

PANEL_VERSION = f"reviewers-v{registry().get('version', 3)}"
DEFAULT_TEXT_PANEL_WEIGHTS = rank_weights()
FIXED_WEIGHT_EXPERTS = set()          # v3: every weighted role is a rank role; gates are not in this file
_CAL = registry().get("calibration", {})
DEFAULT_MIN_POSTS = int(_CAL.get("minPosts", 30))
DEFAULT_LEARNING_RATE = float(_CAL.get("learningRate", 0.15))
DROP_BELOW_CONCORDANCE = float(_CAL.get("dropBelowConcordance", 0.55))

DEFAULT_IMAGE_PANEL_WEIGHTS = {
    "Art Director": 0.40,
    "Iconography Expert": 0.30,
    "Visual Strategist": 0.30,
}

# Engagement composite: weights for computing a single "performance" score
ENGAGEMENT_WEIGHTS = {
    "saves": 3.0,       # saves indicate lasting value
    "shares": 4.0,      # shares = strongest signal
    "comments": 2.0,    # engagement depth
    "likes": 1.0,       # lowest signal but still counts
}

MIN_POSTS_DEFAULT = DEFAULT_MIN_POSTS   # v3: 30 posts (7 could not estimate anything)


def load_json(path: Path) -> Any:
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return None


def save_json(path: Path, data: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def compute_performance_score(entry: dict) -> Optional[float]:
    """Compute a weighted performance score from engagement metrics.

    Returns None if no engagement data is available.
    Normalizes by views to get a rate, then applies engagement weights.
    """
    views = entry.get("views")
    if not views or views == 0:
        return None

    score = 0.0
    for metric, weight in ENGAGEMENT_WEIGHTS.items():
        val = entry.get(metric)
        if val is not None:
            score += (val / views) * weight * 1000  # scale to readable range

    # Bonus for high retention
    retention_full = entry.get("retentionFull")
    if retention_full is not None:
        score += retention_full * 0.1  # 0-10 bonus for completion %

    return round(score, 2)


def load_panel_scores_for_date(date_str: str) -> Optional[Dict]:
    """Load text-variants.json with panel reviews for a given date."""
    variants_file = OUTPUT_DIR / date_str / "text-variants.json"
    if not variants_file.exists():
        return None
    try:
        with open(variants_file) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return None


def match_variant_to_post(post: dict, variants_data: dict) -> Optional[Dict]:
    """Find the variant that matches a posted version.

    Matches by hookQuestion text (most reliable identifier).
    """
    hook = post.get("hookQuestion", "")
    if not hook:
        return None

    for variant in variants_data.get("variants", []):
        if variant.get("hookQuestion", "") == hook:
            return variant

    return None


def extract_expert_ratings(variant: dict) -> Dict[str, float]:
    """Per-persona rank strengths (pairwise Bradley-Terry) from review_variants.py; legacy panelReviews as fallback."""
    ratings = {}
    strengths = (variant.get("scores") or {}).get("strengths") or {}
    for name, st in strengths.items():
        if st is not None:
            ratings[name] = float(st)
    if ratings:
        return ratings
    for review in variant.get("panelReviews", []):
        name = review.get("reviewer", "Unknown")
        rating = review.get("overall_rating")
        if rating is not None:
            ratings[name] = float(rating)
    return ratings


def compute_expert_correlations(
    matched_pairs: List[Dict],
) -> Dict[str, Dict]:
    """Compute correlation between each expert's ratings and actual performance.

    Uses a simplified rank correlation: for each expert, how often does
    a higher expert rating correspond to higher actual performance?
    """
    expert_data = defaultdict(list)  # expert_name -> [(rating, performance)]

    for pair in matched_pairs:
        expert_ratings = pair["expert_ratings"]
        performance = pair["performance"]

        for expert_name, rating in expert_ratings.items():
            expert_data[expert_name].append((rating, performance))

    correlations = {}

    for expert_name, pairs in expert_data.items():
        if len(pairs) < 3:
            correlations[expert_name] = {
                "sample_size": len(pairs),
                "concordance": None,
                "avg_rating": round(sum(r for r, _ in pairs) / len(pairs), 2) if pairs else 0,
                "status": "insufficient_data",
            }
            continue

        # Compute concordance: fraction of pairs where rating order matches performance order
        concordant = 0
        discordant = 0
        tied = 0

        for i in range(len(pairs)):
            for j in range(i + 1, len(pairs)):
                r_i, p_i = pairs[i]
                r_j, p_j = pairs[j]

                rating_diff = r_i - r_j
                perf_diff = p_i - p_j

                if rating_diff * perf_diff > 0:
                    concordant += 1
                elif rating_diff * perf_diff < 0:
                    discordant += 1
                else:
                    tied += 1

        total_pairs = concordant + discordant + tied
        concordance = round(concordant / total_pairs, 3) if total_pairs > 0 else 0.5

        correlations[expert_name] = {
            "sample_size": len(pairs),
            "concordance": concordance,
            "concordant_pairs": concordant,
            "discordant_pairs": discordant,
            "tied_pairs": tied,
            "avg_rating": round(sum(r for r, _ in pairs) / len(pairs), 2),
            "status": "calibrated",
        }

    return correlations


def adjust_weights(
    current_weights: Dict[str, float],
    correlations: Dict[str, Dict],
    learning_rate: float = DEFAULT_LEARNING_RATE,
) -> Dict[str, float]:
    """Adjust expert weights based on concordance with actual performance.

    Experts whose ratings better predict performance get higher weights.
    Learning rate controls how fast weights shift (0.3 = moderate adjustment).
    """
    new_weights = {}

    for expert_name, current_weight in current_weights.items():
        if expert_name in FIXED_WEIGHT_EXPERTS:
            # Fidelity reviewers keep their default weight regardless of engagement concordance
            new_weights[expert_name] = DEFAULT_TEXT_PANEL_WEIGHTS.get(expert_name, current_weight)
            continue
        corr = correlations.get(expert_name, {})
        concordance = corr.get("concordance")

        if concordance is None:
            # Not enough data, keep current weight
            new_weights[expert_name] = current_weight
            continue

        # concordance 0.5 = random, >0.5 = predictive, <0.5 = anti-predictive
        # Shift weight toward concordance-based ideal
        # Map concordance to a weight multiplier: 0.5->1.0, 0.7->1.4, 0.3->0.6
        multiplier = concordance * 2  # 0.0->0.0, 0.5->1.0, 1.0->2.0

        # Blend current weight with concordance-adjusted weight
        target = current_weight * multiplier
        adjusted = current_weight + learning_rate * (target - current_weight)

        # A persona that does not predict engagement over the window is dropped (weight 0);
        # otherwise clamp to the role's bounds from reviewers.json (default [0.3, 0.7]).
        if concordance < DROP_BELOW_CONCORDANCE and corr.get("sample_size", 0) >= DEFAULT_MIN_POSTS:
            new_weights[expert_name] = 0.0
            continue
        lo, hi = rank_bounds(expert_name) if expert_name in DEFAULT_TEXT_PANEL_WEIGHTS else (0.0, 1.0)
        new_weights[expert_name] = max(lo, min(hi, adjusted))

    # Normalize ONLY the calibratable (engagement) experts so fixed weights stay fixed
    fixed_total = sum(w for k, w in new_weights.items() if k in FIXED_WEIGHT_EXPERTS)
    free = {k: w for k, w in new_weights.items() if k not in FIXED_WEIGHT_EXPERTS}
    free_total = sum(free.values())
    target_free = max(0.0, 1.0 - fixed_total)
    if free_total > 0:
        for k in free:
            new_weights[k] = round(free[k] / free_total * target_free, 3)

    return new_weights


def compute_hook_type_effectiveness(matched_pairs: List[Dict]) -> Dict:
    """Analyze which hook types produce the best actual engagement."""
    type_data = defaultdict(list)

    for pair in matched_pairs:
        hook_type = pair.get("hookType") or pair.get("hookTypeLabel") or "unknown"
        performance = pair["performance"]
        type_data[hook_type].append(performance)

    result = {}
    for hook_type, scores in type_data.items():
        result[hook_type] = {
            "count": len(scores),
            "avg_performance": round(sum(scores) / len(scores), 2),
            "min": round(min(scores), 2),
            "max": round(max(scores), 2),
        }

    # Sort by avg performance descending
    result = dict(sorted(result.items(), key=lambda x: x[1]["avg_performance"], reverse=True))
    return result


def compute_strategy_effectiveness(matched_pairs: List[Dict]) -> Dict:
    """Analyze which tonal strategies produce the best engagement."""
    strategy_data = defaultdict(list)

    for pair in matched_pairs:
        strategy = pair.get("hookStrategy") or "unknown"
        performance = pair["performance"]
        strategy_data[strategy].append(performance)

    result = {}
    for strategy, scores in strategy_data.items():
        result[strategy] = {
            "count": len(scores),
            "avg_performance": round(sum(scores) / len(scores), 2),
            "min": round(min(scores), 2),
            "max": round(max(scores), 2),
        }

    return dict(sorted(result.items(), key=lambda x: x[1]["avg_performance"], reverse=True))


def compute_anchor_metrics() -> Dict:
    """Compute anchor consensus rate and area rejection rate by chapter.

    Scans output directories for gita_verse.json files with lockedMeaning
    to calculate how often the meaning lock succeeds and which chapters
    produce the most rejected life areas.
    """
    consensus_total = 0
    consensus_success = 0  # 3/4 or 4/4 without manual review
    area_rejections: Dict[int, int] = defaultdict(int)  # chapter -> rejection count
    area_totals: Dict[int, int] = defaultdict(int)  # chapter -> total area scores

    # Scan verse directories
    for chapter_dir in sorted(OUTPUT_DIR.iterdir()):
        if not chapter_dir.is_dir() or not chapter_dir.name.isdigit():
            continue
        chapter_num = int(chapter_dir.name)

        for verse_dir in sorted(chapter_dir.iterdir()):
            if not verse_dir.is_dir() or not verse_dir.name.isdigit():
                continue

            verse_file = verse_dir / "gita_verse.json"
            if not verse_file.exists():
                continue

            try:
                with open(verse_file) as f:
                    data = json.load(f)
            except (json.JSONDecodeError, IOError):
                continue

            locked = data.get("lockedMeaning", {})
            if not locked:
                continue

            consensus_total += 1
            consensus_str = locked.get("expertConsensus", "")
            if consensus_str in ("3/4", "4/4"):
                consensus_success += 1

            rejected = locked.get("rejected_areas", [])
            approved = locked.get("approved_areas", [])
            area_totals[chapter_num] += len(rejected) + len(approved)
            area_rejections[chapter_num] += len(rejected)

    # Compute rates
    anchor_consensus_rate = (
        round(consensus_success / consensus_total, 3)
        if consensus_total > 0
        else None
    )

    area_rejection_rate = {}
    for ch in sorted(area_rejections.keys()):
        total = area_totals[ch]
        if total > 0:
            area_rejection_rate[str(ch)] = {
                "rejections": area_rejections[ch],
                "total_scored": total,
                "rate": round(area_rejections[ch] / total, 3),
            }

    return {
        "anchor_consensus_rate": anchor_consensus_rate,
        "anchor_consensus_total": consensus_total,
        "anchor_consensus_success": consensus_success,
        "area_rejection_rate_by_chapter": area_rejection_rate,
    }


def run_calibration(min_posts: int):
    """Run the full calibration pipeline."""

    print(f"{BOLD}Loading performance data...{RESET}")
    perf_log = load_json(PERF_LOG) or []

    # Filter to posts with engagement data
    posts_with_data = [
        p for p in perf_log
        if p.get("views") is not None and p.get("views") > 0
    ]

    print(f"  Total posts: {len(perf_log)}")
    print(f"  With engagement data: {len(posts_with_data)}")

    if len(posts_with_data) < min_posts:
        print(f"\n  {YELLOW}[INSUFFICIENT DATA] Need {min_posts} posts with engagement data, have {len(posts_with_data)}.{RESET}")
        print(f"  Log more engagement metrics:")
        print(f"    python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N")
        sys.exit(0)

    # Match posts to their panel reviews
    print(f"\n{BOLD}Matching posts to panel reviews...{RESET}")
    matched_pairs = []

    for post in posts_with_data:
        post_date = post.get("date", "")
        performance = compute_performance_score(post)

        if performance is None:
            continue

        # Try to load panel review data for this date
        variants_data = load_panel_scores_for_date(post_date)
        if variants_data is None:
            continue

        # Match this post to its variant
        variant = match_variant_to_post(post, variants_data)
        if variant is None:
            continue

        # Extract per-expert ratings
        expert_ratings = extract_expert_ratings(variant)
        if not expert_ratings:
            continue

        matched_pairs.append({
            "date": post_date,
            "hookQuestion": post.get("hookQuestion", ""),
            "hookType": post.get("hookType") or post.get("hookTypeLabel") or variant.get("hookTypeLabel", ""),
            "hookStrategy": post.get("hookStrategy", ""),
            "angle": variant.get("angle", ""),
            "performance": performance,
            "expert_ratings": expert_ratings,
            "consensusRating": variant.get("consensusRating", 0),
            "views": post.get("views"),
            "saves": post.get("saves"),
            "shares": post.get("shares"),
        })

    print(f"  Matched pairs: {len(matched_pairs)}")

    if len(matched_pairs) < 3:
        print(f"\n  {YELLOW}[INSUFFICIENT MATCHES] Need at least 3 matched post/review pairs.{RESET}")
        print(f"  Make sure you run the expert panel before posting and log engagement after.")
        sys.exit(0)

    # Compute expert correlations
    print(f"\n{BOLD}Computing expert correlations...{RESET}")
    correlations = compute_expert_correlations(matched_pairs)

    print(f"\n  {'Expert':<35} {'Concordance':>12} {'Samples':>8} {'Status':>15}")
    print(f"  {'-'*70}")

    for expert_name, corr in sorted(correlations.items(), key=lambda x: x[1].get("concordance") or 0, reverse=True):
        concordance = corr.get("concordance")
        sample = corr["sample_size"]
        status = corr["status"]

        if concordance is None:
            conc_str = "N/A"
            color = DIM
        elif concordance >= 0.6:
            conc_str = f"{concordance:.3f}"
            color = GREEN
        elif concordance >= 0.45:
            conc_str = f"{concordance:.3f}"
            color = YELLOW
        else:
            conc_str = f"{concordance:.3f}"
            color = RED

        print(f"  {expert_name:<35} {color}{conc_str:>12}{RESET} {sample:>8} {status:>15}")

    # Adjust weights
    print(f"\n{BOLD}Adjusting text panel weights...{RESET}")
    current_text_weights = load_json(PANEL_WEIGHTS_FILE) or {}
    if current_text_weights.get("panelVersion") != PANEL_VERSION:
        current_text_weights = {}
    current_text_weights = current_text_weights.get("textPanel", DEFAULT_TEXT_PANEL_WEIGHTS)
    # Any expert missing from the stored file (e.g. renamed) starts from its default
    for name, w in DEFAULT_TEXT_PANEL_WEIGHTS.items():
        current_text_weights.setdefault(name, w)

    new_text_weights = adjust_weights(current_text_weights, correlations)

    print(f"\n  {'Expert':<35} {'Old':>8} {'New':>8} {'Change':>10}")
    print(f"  {'-'*65}")

    for expert_name in sorted(new_text_weights.keys()):
        old = current_text_weights.get(expert_name, 0)
        new = new_text_weights[expert_name]
        diff = new - old
        arrow = "+" if diff > 0 else ""

        if abs(diff) > 0.02:
            color = GREEN if diff > 0 else RED
        else:
            color = DIM

        print(f"  {expert_name:<35} {old:>7.3f} {new:>7.3f} {color}{arrow}{diff:>9.3f}{RESET}")

    # Save calibrated weights
    weights_data = {
        "panelVersion": PANEL_VERSION,
        "textPanel": new_text_weights,
        "imagePanel": DEFAULT_IMAGE_PANEL_WEIGHTS,  # image panel calibration needs separate data
        "calibratedAt": datetime.now().isoformat(),
        "sampleSize": len(matched_pairs),
        "correlations": correlations,
    }
    save_json(PANEL_WEIGHTS_FILE, weights_data)
    print(f"\n  Saved: {PANEL_WEIGHTS_FILE}")

    # Hook type effectiveness
    print(f"\n{BOLD}Hook type effectiveness:{RESET}")
    hook_effectiveness = compute_hook_type_effectiveness(matched_pairs)

    print(f"\n  {'Hook Type':<25} {'Avg Perf':>10} {'Count':>8}")
    print(f"  {'-'*45}")

    for hook_type, stats in hook_effectiveness.items():
        avg = stats["avg_performance"]
        count = stats["count"]
        color = GREEN if avg > 5 else (YELLOW if avg > 3 else RED)
        print(f"  {hook_type:<25} {color}{avg:>10.2f}{RESET} {count:>8}")

    save_json(HOOK_TYPE_FILE, {
        "calibratedAt": datetime.now().isoformat(),
        "sampleSize": len(matched_pairs),
        "hookTypes": hook_effectiveness,
    })

    # Strategy effectiveness
    print(f"\n{BOLD}Tonal strategy effectiveness:{RESET}")
    strategy_effectiveness = compute_strategy_effectiveness(matched_pairs)

    print(f"\n  {'Strategy':<25} {'Avg Perf':>10} {'Count':>8}")
    print(f"  {'-'*45}")

    for strategy, stats in strategy_effectiveness.items():
        avg = stats["avg_performance"]
        count = stats["count"]
        color = GREEN if avg > 5 else (YELLOW if avg > 3 else RED)
        print(f"  {strategy:<25} {color}{avg:>10.2f}{RESET} {count:>8}")

    save_json(STRATEGY_FILE, {
        "calibratedAt": datetime.now().isoformat(),
        "sampleSize": len(matched_pairs),
        "strategies": strategy_effectiveness,
    })

    # Anchor meaning and area scoring metrics
    print(f"\n{BOLD}Anchor meaning metrics:{RESET}")
    anchor_metrics = compute_anchor_metrics()

    acr = anchor_metrics["anchor_consensus_rate"]
    if acr is not None:
        total = anchor_metrics["anchor_consensus_total"]
        success = anchor_metrics["anchor_consensus_success"]
        color = GREEN if acr >= 0.8 else (YELLOW if acr >= 0.6 else RED)
        print(f"  Anchor consensus rate: {color}{acr:.1%}{RESET} ({success}/{total} verses)")
    else:
        print(f"  {DIM}No anchor data yet.{RESET}")

    area_rates = anchor_metrics.get("area_rejection_rate_by_chapter", {})
    if area_rates:
        print(f"\n  Area rejection rate by chapter:")
        print(f"  {'Ch':>4}  {'Rejected':>8}  {'Total':>6}  {'Rate':>8}")
        print(f"  {'-'*30}")
        for ch, stats in area_rates.items():
            rate = stats["rate"]
            color = RED if rate > 0.5 else (YELLOW if rate > 0.3 else GREEN)
            print(f"  {ch:>4}  {stats['rejections']:>8}  {stats['total_scored']:>6}  {color}{rate:>7.1%}{RESET}")

    # Append to calibration log
    cal_log = load_json(CALIBRATION_LOG) or []
    cal_log.append({
        "date": datetime.now().isoformat(),
        "postsAnalyzed": len(posts_with_data),
        "matchedPairs": len(matched_pairs),
        "newWeights": new_text_weights,
        "topHookType": list(hook_effectiveness.keys())[0] if hook_effectiveness else None,
        "topStrategy": list(strategy_effectiveness.keys())[0] if strategy_effectiveness else None,
        "anchorConsensusRate": anchor_metrics["anchor_consensus_rate"],
        "areaRejectionsByChapter": {
            ch: s["rejections"] for ch, s in area_rates.items()
        },
    })
    save_json(CALIBRATION_LOG, cal_log)

    # Summary
    print(f"\n{'=' * 60}")
    print(f"{BOLD}CALIBRATION COMPLETE{RESET}")
    print(f"{'=' * 60}")
    print(f"  Posts analyzed:     {len(posts_with_data)}")
    print(f"  Matched pairs:     {len(matched_pairs)}")
    print(f"  Weights updated:   {PANEL_WEIGHTS_FILE}")
    print(f"  Hook types:        {HOOK_TYPE_FILE}")
    print(f"  Strategy data:     {STRATEGY_FILE}")
    print(f"  Calibration log:   {CALIBRATION_LOG}")

    # Actionable recommendations
    print(f"\n  {BOLD}Recommendations:{RESET}")

    # Flag underperforming hook types
    for hook_type, stats in hook_effectiveness.items():
        if stats["count"] >= 3 and stats["avg_performance"] < 2:
            print(f"    {RED}[AVOID] Hook type '{hook_type}' consistently underperforms ({stats['avg_performance']:.1f} avg){RESET}")

    # Highlight top performers
    for hook_type, stats in list(hook_effectiveness.items())[:2]:
        if stats["count"] >= 2 and stats["avg_performance"] > 5:
            print(f"    {GREEN}[PREFER] Hook type '{hook_type}' is a top performer ({stats['avg_performance']:.1f} avg){RESET}")

    # Flag experts that are anti-predictive
    for expert_name, corr in correlations.items():
        concordance = corr.get("concordance")
        if concordance is not None and concordance < 0.35 and corr["sample_size"] >= 5:
            print(f"    {YELLOW}[NOTE] {expert_name}'s ratings negatively correlate with performance ({concordance:.3f}){RESET}")

    print(f"{'=' * 60}\n")


def show_report():
    """Show current calibration state without running new calibration."""
    weights = load_json(PANEL_WEIGHTS_FILE)
    hook_data = load_json(HOOK_TYPE_FILE)
    strategy_data = load_json(STRATEGY_FILE)
    cal_log = load_json(CALIBRATION_LOG)

    print(f"\n{BOLD}{CYAN}Panel Calibration Report{RESET}\n")

    if weights:
        print(f"{BOLD}Text Panel Weights:{RESET}")
        print(f"  Calibrated: {weights.get('calibratedAt', 'never')}")
        print(f"  Sample size: {weights.get('sampleSize', 0)}")
        for name, w in sorted(weights.get("textPanel", {}).items(), key=lambda x: x[1], reverse=True):
            bar = "#" * int(w * 50)
            print(f"    {name:<35} {w:.3f}  {DIM}{bar}{RESET}")
    else:
        print(f"  {DIM}No calibration data yet. Using default weights.{RESET}")

    if hook_data and hook_data.get("hookTypes"):
        print(f"\n{BOLD}Hook Type Effectiveness:{RESET}")
        for ht, stats in hook_data["hookTypes"].items():
            print(f"    {ht:<25} avg={stats['avg_performance']:.2f}  n={stats['count']}")
    else:
        print(f"\n  {DIM}No hook type data yet.{RESET}")

    if strategy_data and strategy_data.get("strategies"):
        print(f"\n{BOLD}Strategy Effectiveness:{RESET}")
        for s, stats in strategy_data["strategies"].items():
            print(f"    {s:<25} avg={stats['avg_performance']:.2f}  n={stats['count']}")

    if cal_log:
        print(f"\n{BOLD}Calibration History:{RESET}")
        for entry in cal_log[-5:]:
            acr = entry.get("anchorConsensusRate")
            acr_str = f", anchor consensus: {acr:.0%}" if acr is not None else ""
            print(f"    {entry['date'][:10]} — {entry['matchedPairs']} pairs, top hook: {entry.get('topHookType', '?')}{acr_str}")

    # Live anchor metrics (always available even without calibration)
    print(f"\n{BOLD}Anchor Meaning Metrics (live):{RESET}")
    anchor_metrics = compute_anchor_metrics()
    acr = anchor_metrics["anchor_consensus_rate"]
    if acr is not None:
        total = anchor_metrics["anchor_consensus_total"]
        print(f"    Consensus rate: {acr:.1%} ({total} verses)")
        area_rates = anchor_metrics.get("area_rejection_rate_by_chapter", {})
        high_rejection = {ch: s for ch, s in area_rates.items() if s["rate"] > 0.4}
        if high_rejection:
            chapters = ", ".join(f"Ch {ch} ({s['rate']:.0%})" for ch, s in high_rejection.items())
            print(f"    High area rejection: {chapters}")
    else:
        print(f"    {DIM}No anchor data yet.{RESET}")

    print()


def reset_weights():
    """Reset to default weights."""
    weights_data = {
        "panelVersion": PANEL_VERSION,
        "textPanel": DEFAULT_TEXT_PANEL_WEIGHTS,
        "imagePanel": DEFAULT_IMAGE_PANEL_WEIGHTS,
        "calibratedAt": None,
        "sampleSize": 0,
        "correlations": {},
        "note": "Reset to defaults",
    }
    save_json(PANEL_WEIGHTS_FILE, weights_data)
    print(f"{GREEN}Weights reset to defaults.{RESET}")
    print(f"Saved: {PANEL_WEIGHTS_FILE}")


def main():
    parser = argparse.ArgumentParser(description="Calibrate expert panel weights from performance data")
    parser.add_argument("--report", action="store_true", help="Show current calibration state")
    parser.add_argument("--reset", action="store_true", help="Reset to default weights")
    parser.add_argument("--min-posts", type=int, default=MIN_POSTS_DEFAULT,
                        help=f"Minimum posts with data before calibrating (default: {MIN_POSTS_DEFAULT})")
    args = parser.parse_args()

    if args.report:
        show_report()
    elif args.reset:
        reset_weights()
    else:
        run_calibration(args.min_posts)


if __name__ == "__main__":
    main()
