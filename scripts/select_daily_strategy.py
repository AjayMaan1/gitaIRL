#!/usr/bin/env python3
"""
Daily Hook Strategy Selector for A/B Testing

Strategy = TONAL filter (how the hook sounds):
- mirror:    Hyper-specific relatable moments ("You know that feeling when...")
- reversal:  Challenge conventional wisdom ("Everyone gets this wrong...")
- therapist: Clinical psychological insights ("Your brain does this because...")

Hook Type = STRUCTURAL format (how the hook grabs attention):
- Classified per-verse by classify_hook_type.py (paradox, micro_scenario, etc.)
- Injected into generation prompt by generate_text_variants.py

Strategy and hook type are ORTHOGONAL. A "paradox" hook can be written in
mirror tone, reversal tone, or therapist tone. This script selects the
tonal strategy; hook type is determined by verse characteristics + angle.

Usage:
  python3 scripts/select_daily_strategy.py

This script:
1. Determines today's strategy based on day of year + performance data
2. Selects the matching hook from hookVariations array (legacy)
3. Updates output/latest_gita_verse.json with the active strategy
4. Prints the selected strategy for verification
"""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime
from pathlib import Path

# Strategy rotation cycle
STRATEGIES = ["mirror", "reversal", "therapist"]

# Paths to performance data written by log_performance.py
RETENTION_INSIGHTS = Path(__file__).resolve().parent / "data" / "retention-insights.json"
CONTENT_INSIGHTS = Path(__file__).resolve().parent / "data" / "content-insights.json"

# What fraction of days to explore (try all strategies) vs exploit (use best)
EXPLORE_RATIO = 0.3

# Minimum samples per strategy before exploit mode kicks in.
# With only a few data points, 70% exploit prematurely converges on noise.
MIN_SAMPLES_PER_ARM = 10


def _load_strategy_scores() -> dict[str, float] | None:
    """Load per-strategy performance scores from insights files.

    Checks retention-insights.json (hookStrategy3s) first, then
    content-insights.json (strategyEngagement). Returns None if
    insufficient data or if any strategy has fewer than MIN_SAMPLES_PER_ARM samples.
    """
    # Try retention insights: hookStrategy3s maps strategy -> avg 3s retention
    if RETENTION_INSIGHTS.exists():
        try:
            data = json.loads(RETENTION_INSIGHTS.read_text())
            scores = data.get("hookStrategy3s", {})
            counts = data.get("hookStrategyCounts", {})
            if len(scores) >= 2:
                # Require minimum samples per arm before exploiting
                if counts and all(counts.get(s, 0) >= MIN_SAMPLES_PER_ARM for s in scores):
                    return scores
        except (json.JSONDecodeError, KeyError):
            pass

    # Try content insights: strategyEngagement maps strategy -> avg engagement rate
    if CONTENT_INSIGHTS.exists():
        try:
            data = json.loads(CONTENT_INSIGHTS.read_text())
            if data.get("status") == "insufficient_data":
                return None
            scores = data.get("strategyEngagement", {})
            counts = data.get("strategyCounts", {})
            if len(scores) >= 2:
                if counts and all(counts.get(s, 0) >= MIN_SAMPLES_PER_ARM for s in scores):
                    return scores
        except (json.JSONDecodeError, KeyError):
            pass

    return None


def get_todays_strategy():
    """
    Select today's strategy using performance data when available.

    With enough data: 70% of days pick the best-performing strategy,
    30% rotate through all strategies to keep gathering data.
    Without data: pure rotation based on day of year.
    """
    day_of_year = datetime.now().timetuple().tm_yday
    rng = random.Random(day_of_year)

    scores = _load_strategy_scores()
    if scores:
        if rng.random() > EXPLORE_RATIO:
            # Exploit: pick the best performing strategy
            best = max(scores, key=scores.get)
            if best in STRATEGIES:
                return best

    # Explore / fallback: rotate
    index = day_of_year % len(STRATEGIES)
    return STRATEGIES[index]

def _load_hook_type_scores() -> dict[str, float] | None:
    """Load per-hookType performance scores from retention insights.

    Returns dict of hookType -> avg 3s retention, or None if insufficient data.
    """
    if not RETENTION_INSIGHTS.exists():
        return None
    try:
        data = json.loads(RETENTION_INSIGHTS.read_text())
        scores = data.get("hookType3s", {})
        counts = data.get("hookTypeCounts", {})
        if len(scores) >= 2:
            if counts and all(counts.get(t, 0) >= MIN_SAMPLES_PER_ARM for t in scores):
                return scores
    except (json.JSONDecodeError, KeyError):
        pass
    return None


def get_preferred_hook_types() -> list[str]:
    """
    Select preferred hook types using performance data when available.

    With enough data: return types sorted by 3s retention (best first),
    with a 30% chance of returning empty list (explore = let classifier decide).
    Without data: return empty list (let classifier decide based on verse).

    The preferred types are stored in the verse JSON and used by
    generate_text_variants.py to bias (not override) hook type selection.
    """
    day_of_year = datetime.now().timetuple().tm_yday
    rng = random.Random(day_of_year + 1000)  # Different seed from strategy

    scores = _load_hook_type_scores()
    if not scores:
        return []

    # 30% explore: let classifier decide freely
    if rng.random() < EXPLORE_RATIO:
        return []

    # 70% exploit: sort by performance, return top 3
    ranked = sorted(scores.keys(), key=lambda t: scores[t], reverse=True)
    return ranked[:3]


def select_hook_for_strategy(verse_data, strategy):
    """
    Pick the hook variation matching today's strategy.

    Args:
        verse_data: Dict containing verse JSON data
        strategy: One of "mirror", "reversal", "therapist"

    Returns:
        Tuple of (hook_text, visual_note) or (default_hook, None) if not found
    """
    for variation in verse_data.get("hookVariations", []):
        if variation.get("strategy") == strategy:
            return variation.get("text"), variation.get("visualNote")

    # Fallback to default hookQuestion if strategy not found
    return verse_data.get("hookQuestion", ""), None

def main():
    # Paths
    project_root = Path(__file__).parent.parent
    verse_file = project_root / "output" / "latest_gita_verse.json"

    if not verse_file.exists():
        print(f"❌ Error: {verse_file} not found")
        print("   Run `/daily-verse` first to generate verse content")
        sys.exit(1)

    # Load verse data
    with open(verse_file, "r", encoding="utf-8") as f:
        verse = json.load(f)

    # Determine today's strategy
    strategy = get_todays_strategy()
    hook_text, visual_note = select_hook_for_strategy(verse, strategy)

    # Determine preferred hook types from performance data
    preferred_types = get_preferred_hook_types()

    # Update JSON with selected strategy and preferred types
    if hook_text:
        verse["hookQuestion"] = hook_text
    verse["activeStrategy"] = strategy
    verse["preferredHookTypes"] = preferred_types
    if visual_note:
        verse["activeVisualNote"] = visual_note

    # Write back
    with open(verse_file, "w", encoding="utf-8") as f:
        json.dump(verse, f, indent=2, ensure_ascii=False)

    # Report
    verse_id = verse.get("_id", "Unknown")
    scores = _load_strategy_scores()
    mode = "performance-driven" if scores else "rotation"
    print(f"✅ Strategy Selected for {verse_id}")
    print(f"   Today's strategy: {strategy.upper()} ({mode})")
    print(f"   NOTE: Strategy = tonal filter. Hook type (structural format)")
    print(f"         is determined per-variant by classify_hook_type.py")
    if verse.get("hookVariations"):
        print(f"   Hook: \"{hook_text}\"")
    else:
        print(f"   Hook: using default hookQuestion (no hookVariations in JSON)")
    if visual_note:
        print(f"   Visual: {visual_note}")
    if scores:
        print(f"\n📊 Strategy performance data (tone):")
        for s in STRATEGIES:
            score = scores.get(s)
            marker = " <-- today" if s == strategy else ""
            if score is not None:
                print(f"   - {s}: {score:.1f}% avg{marker}")
            else:
                print(f"   - {s}: (no data){marker}")
    else:
        print(f"\n📊 Testing cycle (day {datetime.now().timetuple().tm_yday % 3 + 1} of 3)")
        print(f"   - Mirror: Hyper-specific relatable moments")
        print(f"   - Reversal: Challenge conventional wisdom")
        print(f"   - Therapist: Clinical psychological insights")

    # Show preferred hook types
    if preferred_types:
        labels = [t.replace("_", " ").title() for t in preferred_types]
        print(f"\n📊 Preferred hook types (performance-driven, exploit mode):")
        for label in labels:
            print(f"   - {label}")
        print(f"   These types will be prioritized during variant generation.")
    else:
        type_scores = _load_hook_type_scores()
        if type_scores:
            print(f"\n📊 Hook type: EXPLORE mode (letting classifier decide freely)")
        else:
            print(f"\n📊 Hook type: no performance data yet (classifier decides based on verse)")

    # Show hook type performance if available
    if RETENTION_INSIGHTS.exists():
        try:
            data = json.loads(RETENTION_INSIGHTS.read_text())
            hook_type_3s = data.get("hookType3s", {})
            if hook_type_3s:
                print(f"\n📊 Hook type performance data (structure):")
                for ht, score in sorted(hook_type_3s.items(), key=lambda x: x[1], reverse=True):
                    label = ht.replace("_", " ").title()
                    count = data.get("hookTypeCounts", {}).get(ht, 0)
                    print(f"   - {label}: {score:.1f}% avg (n={count})")
        except (json.JSONDecodeError, KeyError):
            pass

if __name__ == "__main__":
    main()
