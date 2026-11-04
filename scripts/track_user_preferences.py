#!/usr/bin/env python3
"""
Track user variant selection preferences over time.

Logs which angles user consistently selects, compares AI ratings to user choices,
and builds a preference profile for adaptive variant generation.

Usage:
    python3 scripts/track_user_preferences.py --selected v1,v5,v9
    python3 scripts/track_user_preferences.py --date 2026-04-12 --selected v1,v3
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any


PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
import os
PREFS_PATH = Path(os.environ.get("GITA_PREFS_PATH", DATA_DIR / "user-preferences.json"))


def _score(variant) -> float:
    """Rank score (engagement reviewers, post-gate). aiRating no longer exists; legacy files fall back to it."""
    sc = variant.get("scores") or {}
    if sc.get("rankScore") is not None:
        return float(sc["rankScore"])
    return float((variant.get("aiRating") or {}).get("overall", 0) or 0)


def initialize_preferences() -> Dict[str, Any]:
    """Create initial preference structure."""
    return {
        "total_sessions": 0,
        "last_updated": None,
        "angle_preferences": {},
        "rating_calibration": {
            "ai_top_pick_selected": 0,
            "ai_top_pick_rejected": 0,
            "agreement_rate": 0.0
        },
        "selection_history": []
    }


def load_preferences() -> Dict[str, Any]:
    """Load existing preferences or initialize new."""
    if PREFS_PATH.exists():
        with open(PREFS_PATH) as f:
            return json.load(f)
    else:
        return initialize_preferences()


def load_text_variants(date_str: str) -> Dict[str, Any]:
    """Load text variants: verse layout (current verse) first, legacy date layout as fallback."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from output_paths import OUTPUT_DIR, current_verse, text_variants_path
    variants_file = None
    cv = current_verse()
    if cv:
        candidate = text_variants_path(*cv)
        if candidate.exists():
            variants_file = candidate
    if variants_file is None:
        variants_file = OUTPUT_DIR / date_str / "text-variants.json"

    if not variants_file.exists():
        print(f"[ERROR] Text variants not found: {variants_file}")
        sys.exit(1)

    with open(variants_file) as f:
        return json.load(f)


def update_angle_preferences(prefs: Dict, variants: List[Dict], selected_ids: List[str]):
    """Update angle preference statistics."""
    for variant in variants:
        angle = variant["angle"]

        # Initialize angle if not seen before
        if angle not in prefs["angle_preferences"]:
            prefs["angle_preferences"][angle] = {
                "selected": 0,
                "seen": 0,
                "selection_rate": 0.0,
                "avg_ai_rating_when_selected": 0.0,
                "avg_ai_rating_when_rejected": 0.0,
                "user_overrides": 0,
                "selected_count": 0,
                "rejected_count": 0
            }

        angle_prefs = prefs["angle_preferences"][angle]
        angle_prefs["seen"] += 1

        ai_rating = _score(variant)

        if variant["id"] in selected_ids:
            # User selected this variant
            angle_prefs["selected"] += 1
            angle_prefs["selected_count"] += 1

            # Update average AI rating when selected
            if angle_prefs["avg_ai_rating_when_selected"] == 0.0:
                angle_prefs["avg_ai_rating_when_selected"] = ai_rating
            else:
                # Running average
                n = angle_prefs["selected_count"]
                angle_prefs["avg_ai_rating_when_selected"] = (
                    (angle_prefs["avg_ai_rating_when_selected"] * (n - 1) + ai_rating) / n
                )

            # Check if user overrode AI (selected low-rated variant)
            if ai_rating < 6.0:
                angle_prefs["user_overrides"] += 1
        else:
            # User did NOT select this variant
            angle_prefs["rejected_count"] += 1

            # Update average AI rating when rejected
            if angle_prefs["avg_ai_rating_when_rejected"] == 0.0:
                angle_prefs["avg_ai_rating_when_rejected"] = ai_rating
            else:
                # Running average
                n = angle_prefs["rejected_count"]
                angle_prefs["avg_ai_rating_when_rejected"] = (
                    (angle_prefs["avg_ai_rating_when_rejected"] * (n - 1) + ai_rating) / n
                )

            # Check if user rejected AI top pick
            if ai_rating >= 8.5:
                angle_prefs["user_overrides"] += 1

        # Calculate selection rate
        angle_prefs["selection_rate"] = angle_prefs["selected"] / prefs["total_sessions"]


def update_rating_calibration(prefs: Dict, variants: List[Dict], selected_ids: List[str]):
    """Update AI rating calibration statistics."""
    # Find AI's top pick (highest overall rating)
    variants_sorted = sorted(variants, key=_score, reverse=True)
    ai_top_pick = variants_sorted[0]["id"]

    if ai_top_pick in selected_ids:
        prefs["rating_calibration"]["ai_top_pick_selected"] += 1
    else:
        prefs["rating_calibration"]["ai_top_pick_rejected"] += 1

    # Calculate agreement rate
    total = (prefs["rating_calibration"]["ai_top_pick_selected"] +
             prefs["rating_calibration"]["ai_top_pick_rejected"])

    if total > 0:
        prefs["rating_calibration"]["agreement_rate"] = (
            prefs["rating_calibration"]["ai_top_pick_selected"] / total
        )


def add_selection_to_history(prefs: Dict, date_str: str, selected_ids: List[str], variants: List[Dict]):
    """Add this session to selection history."""
    selected_angles = [v["angle"] for v in variants if v["id"] in selected_ids]
    selected_ratings = [_score(v) for v in variants if v["id"] in selected_ids]

    history_entry = {
        "date": date_str,
        "selected_ids": selected_ids,
        "selected_angles": selected_angles,
        "selected_ratings": selected_ratings,
        "avg_rating": sum(selected_ratings) / len(selected_ratings) if selected_ratings else 0.0,
        "total_variants": len(variants)
    }

    prefs["selection_history"].append(history_entry)

    # Keep only last 60 sessions in history
    if len(prefs["selection_history"]) > 60:
        prefs["selection_history"] = prefs["selection_history"][-60:]


def print_preference_summary(prefs: Dict):
    """Print preference summary."""
    print(f"\n{'='*60}")
    print("USER PREFERENCE PROFILE")
    print(f"{'='*60}")
    print(f"Total sessions: {prefs['total_sessions']}")
    print(f"Last updated: {prefs['last_updated']}")

    print(f"\nANGLE PREFERENCES (sorted by selection rate):")
    print(f"{'Angle':<25} {'Selected':<10} {'Rate':<10} {'Avg AI Rating':<15}")
    print("-" * 60)

    # Sort by selection rate
    angle_items = sorted(
        prefs["angle_preferences"].items(),
        key=lambda x: x[1]["selection_rate"],
        reverse=True
    )

    for angle, data in angle_items:
        rate_pct = f"{data['selection_rate']*100:.1f}%"
        avg_rating = f"{data['avg_ai_rating_when_selected']:.1f}/10" if data['selected'] > 0 else "N/A"
        print(f"{angle:<25} {data['selected']:<10} {rate_pct:<10} {avg_rating:<15}")

    print(f"\nAI RATING CALIBRATION:")
    print(f"  AI top pick selected:  {prefs['rating_calibration']['ai_top_pick_selected']} times")
    print(f"  AI top pick rejected:  {prefs['rating_calibration']['ai_top_pick_rejected']} times")
    print(f"  Agreement rate:        {prefs['rating_calibration']['agreement_rate']*100:.1f}%")

    # Insights
    print(f"\n{'='*60}")
    print("INSIGHTS")
    print(f"{'='*60}")

    if prefs["total_sessions"] >= 10:
        top_angles = [angle for angle, data in angle_items[:3]]
        print(f"Your top 3 preferred angles:")
        for i, angle in enumerate(top_angles, 1):
            rate = prefs["angle_preferences"][angle]["selection_rate"] * 100
            print(f"  {i}. {angle} ({rate:.1f}% selection rate)")

        if prefs["rating_calibration"]["agreement_rate"] < 0.5:
            print(f"\n⚠️  You often disagree with AI's top picks ({prefs['rating_calibration']['agreement_rate']*100:.0f}% agreement)")
            print(f"    AI ratings will be recalibrated to match your taste.")
        elif prefs["rating_calibration"]["agreement_rate"] > 0.8:
            print(f"\n✓ You frequently agree with AI's top picks ({prefs['rating_calibration']['agreement_rate']*100:.0f}% agreement)")
    else:
        print(f"Need {10 - prefs['total_sessions']} more sessions to generate insights.")

    if prefs["total_sessions"] >= 30:
        print(f"\n🎯 Ready for adaptive variant generation!")
        print(f"   Run: python3 scripts/adaptive_variant_generator.py")
        print(f"   This will generate more variants in your preferred angles.")

    print(f"{'='*60}\n")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Track user variant selection preferences")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--selected", type=str, required=True,
                        help="Comma-separated list of selected version IDs (e.g., v1,v5,v9)")
    args = parser.parse_args()

    # Determine date
    if args.date:
        date_str = args.date
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")

    # Parse selected versions
    selected_ids = [v.strip() for v in args.selected.split(",")]

    print(f"Tracking preferences for {date_str}")
    print(f"Selected versions: {', '.join(selected_ids)}")

    # Load data
    prefs = load_preferences()
    variants_data = load_text_variants(date_str)
    variants = variants_data["variants"]

    # Validate selected IDs
    valid_ids = [v["id"] for v in variants]
    for vid in selected_ids:
        if vid not in valid_ids:
            print(f"[ERROR] Invalid version ID: {vid}")
            print(f"  Valid IDs: {', '.join(valid_ids)}")
            sys.exit(1)

    # Update preferences
    prefs["total_sessions"] += 1
    prefs["last_updated"] = datetime.now().isoformat()

    update_angle_preferences(prefs, variants, selected_ids)
    update_rating_calibration(prefs, variants, selected_ids)
    add_selection_to_history(prefs, date_str, selected_ids, variants)

    # Save preferences
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(PREFS_PATH, "w") as f:
        json.dump(prefs, f, indent=2)

    print(f"\n✓ Preferences updated: {PREFS_PATH}")

    # Print summary
    print_preference_summary(prefs)


if __name__ == "__main__":
    main()
