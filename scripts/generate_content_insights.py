#!/usr/bin/env python3
"""
Generate Content Insights from Performance Data

Reads performance-log.json, analyzes which hook styles, themes, and structures
perform best, and outputs actionable insights for content generation.

Usage:
    python3 scripts/generate_content_insights.py            # generate insights
    python3 scripts/generate_content_insights.py --report    # print summary to stdout
"""

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DATA = PROJECT_ROOT / "scripts" / "data"
PERF_LOG = SCRIPTS_DATA / "performance-log.json"
INSIGHTS_FILE = SCRIPTS_DATA / "content-insights.json"

MIN_ENTRIES = 5  # Minimum entries with engagement data before generating insights


def load_performance_data() -> list:
    if PERF_LOG.exists():
        with open(PERF_LOG) as f:
            return json.load(f)
    return []


def classify_hook_style(hook_text: str) -> str:
    """Classify a hook into a psychological style using heuristics."""
    text = hook_text.lower().strip()

    if "that person" in text or "that friend" in text or "that coworker" in text:
        return "confrontation"
    if text.startswith(("you ", "your ", "you're ", "you've ")):
        return "second-person"
    if "?" in hook_text:
        return "question"
    if any(w in text for w in ["fear", "anxiety", "scared", "terrified", "panic", "dread"]):
        return "emotional"
    return "statement"


def compute_avg_by_field(entries: list, field: str, metric: str = "shares") -> dict:
    """Compute average metric grouped by a field."""
    groups = defaultdict(list)
    for e in entries:
        key = e.get(field, "unknown")
        val = e.get(metric)
        if val is not None:
            groups[key].append(val)

    result = {}
    for key, values in groups.items():
        if values:
            result[key] = {
                "avg": round(sum(values) / len(values), 1),
                "count": len(values),
                "total": sum(values),
            }
    return result


def compute_insights(entries: list) -> dict:
    """Analyze performance data and generate actionable insights."""
    # Filter to entries with engagement data
    with_data = [e for e in entries if e.get("shares") is not None]

    if len(with_data) < MIN_ENTRIES:
        return {
            "status": "insufficient_data",
            "generated_at": datetime.now().isoformat(),
            "sample_size": len(with_data),
            "min_required": MIN_ENTRIES,
            "message": f"Need {MIN_ENTRIES - len(with_data)} more posts with engagement data",
        }

    # Classify hooks
    for e in with_data:
        e["_hook_style"] = classify_hook_style(e.get("hook", ""))

    # Best hook style
    hook_styles = compute_avg_by_field(with_data, "_hook_style", "shares")
    best_hook = max(hook_styles.items(), key=lambda x: x[1]["avg"]) if hook_styles else (None, {})

    # Best theme
    themes = compute_avg_by_field(with_data, "theme", "shares")
    best_theme = max(themes.items(), key=lambda x: x[1]["avg"]) if themes else (None, {})

    # Best structure
    structures = compute_avg_by_field(with_data, "reel_structure", "shares")
    best_structure = max(structures.items(), key=lambda x: x[1]["avg"]) if structures else (None, {})

    # Top hooks by shares
    sorted_by_shares = sorted(with_data, key=lambda e: e.get("shares", 0), reverse=True)
    top_hooks = [
        {
            "text": e.get("hook", "")[:120],
            "shares": e.get("shares", 0),
            "views": e.get("views", 0),
            "style": e.get("_hook_style", "unknown"),
            "verse_id": e.get("verse_id", ""),
        }
        for e in sorted_by_shares[:5]
    ]

    # Generate recommendations
    recommendations = []
    overall_avg = sum(e.get("shares", 0) for e in with_data) / len(with_data)

    if best_hook[0] and best_hook[1].get("count", 0) >= 2:
        ratio = best_hook[1]["avg"] / max(overall_avg, 1)
        if ratio > 1.3:
            recommendations.append(
                f"'{best_hook[0]}' hooks average {ratio:.1f}x more shares "
                f"({best_hook[1]['avg']:.0f} vs {overall_avg:.0f} overall)"
            )

    if best_theme[0] and best_theme[1].get("count", 0) >= 2:
        recommendations.append(
            f"'{best_theme[0]}' theme averages {best_theme[1]['avg']:.0f} shares "
            f"(n={best_theme[1]['count']})"
        )

    if best_structure[0] and best_structure[1].get("count", 0) >= 2:
        recommendations.append(
            f"'{best_structure[0]}' structure averages {best_structure[1]['avg']:.0f} shares "
            f"(n={best_structure[1]['count']})"
        )

    # Worst performers (avoid)
    if hook_styles:
        worst_hook = min(hook_styles.items(), key=lambda x: x[1]["avg"])
        if worst_hook[1]["count"] >= 2 and worst_hook[1]["avg"] < overall_avg * 0.7:
            recommendations.append(
                f"Avoid '{worst_hook[0]}' hooks — {worst_hook[1]['avg']:.0f} avg shares "
                f"({worst_hook[1]['avg'] / max(overall_avg, 1):.1f}x below average)"
            )

    if not recommendations:
        recommendations.append("No strong patterns yet — continue testing diverse styles")

    return {
        "status": "ok",
        "generated_at": datetime.now().isoformat(),
        "sample_size": len(with_data),
        "best_hook_style": {"style": best_hook[0], **best_hook[1]} if best_hook[0] else None,
        "best_theme": {"theme": best_theme[0], **best_theme[1]} if best_theme[0] else None,
        "best_structure": {"structure": best_structure[0], **best_structure[1]} if best_structure[0] else None,
        "avg_shares_by_hook_style": {k: v["avg"] for k, v in hook_styles.items()},
        "avg_shares_by_theme": {k: v["avg"] for k, v in themes.items()},
        "avg_shares_by_structure": {k: v["avg"] for k, v in structures.items()},
        "top_hooks": top_hooks,
        "recommendations": recommendations,
    }


def show_report(insights: dict) -> None:
    """Print human-readable report."""
    print(f"\n{'='*60}")
    print(f"  CONTENT INSIGHTS")
    print(f"{'='*60}")

    if insights["status"] == "insufficient_data":
        print(f"\n  {insights['message']}")
        print(f"  Have {insights['sample_size']}/{insights['min_required']} posts with engagement data")
        print(f"\n{'='*60}")
        return

    print(f"\n  Sample: {insights['sample_size']} posts with engagement data")

    if insights.get("best_hook_style"):
        hs = insights["best_hook_style"]
        print(f"\n  BEST HOOK STYLE: {hs['style']}")
        print(f"    Avg shares: {hs['avg']}, n={hs['count']}")

    if insights.get("best_theme"):
        t = insights["best_theme"]
        print(f"\n  BEST THEME: {t['theme']}")
        print(f"    Avg shares: {t['avg']}, n={t['count']}")

    if insights.get("best_structure"):
        s = insights["best_structure"]
        print(f"\n  BEST STRUCTURE: {s['structure']}")
        print(f"    Avg shares: {s['avg']}, n={s['count']}")

    if insights.get("top_hooks"):
        print(f"\n  TOP HOOKS:")
        for i, h in enumerate(insights["top_hooks"][:5]):
            print(f"    {i+1}. [{h['style']}] {h['shares']} shares — \"{h['text'][:60]}...\"")

    print(f"\n  RECOMMENDATIONS:")
    for rec in insights.get("recommendations", []):
        print(f"    → {rec}")

    print(f"\n{'='*60}")


def main():
    parser = argparse.ArgumentParser(description="Generate content insights from performance data")
    parser.add_argument("--report", action="store_true", help="Print summary to stdout")
    args = parser.parse_args()

    entries = load_performance_data()
    insights = compute_insights(entries)

    # Always write to file
    INSIGHTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(INSIGHTS_FILE, "w") as f:
        json.dump(insights, f, indent=2, ensure_ascii=False)
        f.write("\n")

    if args.report or insights["status"] == "insufficient_data":
        show_report(insights)
    else:
        print(f"[INSIGHTS] Written to {INSIGHTS_FILE}")
        print(f"[INSIGHTS] Status: {insights['status']}, sample: {insights['sample_size']} posts")
        if insights.get("recommendations"):
            print(f"[INSIGHTS] Top recommendation: {insights['recommendations'][0]}")


if __name__ == "__main__":
    main()
