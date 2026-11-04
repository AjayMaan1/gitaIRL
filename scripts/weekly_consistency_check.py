#!/usr/bin/env python3
"""
Weekly Consistency Check — Cross-day variety and repetition detection.

Runs at the start of the pipeline (Step 1) to catch patterns the daily
pipeline can't see: repeated hook types, visual monotony, angle skew,
and theme color repetition across the last 7 days.

Checks:
  1. Hook type streak (same type 3+ days in a row)
  2. Theme color monotony (same theme 3+ days)
  3. Angle distribution skew (same angle 4 of last 5 days)
  4. Hook strategy repetition (same tonal strategy 3+ days)
  5. Reel structure repetition (same structure 4+ days)

Usage:
    python3 scripts/weekly_consistency_check.py
    python3 scripts/weekly_consistency_check.py --days 14    # look back 14 days
    python3 scripts/weekly_consistency_check.py --strict      # treat warnings as errors
"""

import argparse
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import OUTPUT_DIR  # noqa: E402
SCRIPTS_DATA = PROJECT_ROOT / "scripts" / "data"
PERF_LOG = SCRIPTS_DATA / "performance-log.json"

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── Thresholds ───────────────────────────────────────────────────────────────

HOOK_TYPE_STREAK_LIMIT = 3       # same hook type N days in a row
THEME_STREAK_LIMIT = 3           # same theme N days in a row
ANGLE_DOMINANCE_LIMIT = 4        # same angle N of last 5 days
STRATEGY_STREAK_LIMIT = 3        # same strategy N days in a row
STRUCTURE_STREAK_LIMIT = 4       # same reel structure N days in a row


def load_recent_posts(days: int) -> List[Dict]:
    """Load posted version data for the last N days.

    Tries performance log first (has the actual posted version info),
    then falls back to reading version JSONs from output directories.
    """
    today = date.today()
    entries = []

    # Try performance log (most reliable, has the actual posted version)
    if PERF_LOG.exists():
        try:
            with open(PERF_LOG) as f:
                all_entries = json.load(f)
            for entry in all_entries:
                entry_date = entry.get("date", "")
                try:
                    d = date.fromisoformat(entry_date)
                    if (today - d).days <= days:
                        entries.append(entry)
                except ValueError:
                    pass
        except (json.JSONDecodeError, IOError):
            pass

    if entries:
        return sorted(entries, key=lambda e: e.get("date", ""))

    # Fallback: scan output directories for angle JSONs (new layout), then legacy
    from output_paths import current_verse

    # New layout: scan output/{ch}/{vs}/{angle}/gita_verse.json
    # Walk chapter/verse directories
    if not OUTPUT_DIR.exists():
        return []
    for ch_dir in sorted(OUTPUT_DIR.iterdir()):
        if not ch_dir.is_dir() or not ch_dir.name.isdigit():
            continue
        for vs_dir in sorted(ch_dir.iterdir()):
            if not vs_dir.is_dir() or not vs_dir.name.isdigit():
                continue
            for angle_dir in sorted(vs_dir.iterdir()):
                gv = angle_dir / "gita_verse.json"
                if not gv.exists():
                    continue
                try:
                    data = json.loads(gv.read_text())
                    entry_date = data.get("date", "")
                    if entry_date:
                        d = date.fromisoformat(entry_date)
                        if (today - d).days <= days:
                            entries.append({
                                "date": entry_date,
                                "hookQuestion": data.get("hookQuestion", ""),
                                "hookType": data.get("hookType", ""),
                                "hookTypeLabel": data.get("hookTypeLabel", ""),
                                "hookStrategy": data.get("activeStrategy", data.get("hookStrategy", "")),
                                "theme": data.get("theme", ""),
                                "reelStructure": data.get("reelStructure", ""),
                                "angle": data.get("angle", ""),
                                "yogaPath": data.get("yogaPath", ""),
                            })
                except (json.JSONDecodeError, IOError, ValueError):
                    pass

    if entries:
        return sorted(entries, key=lambda e: e.get("date", ""))

    # Legacy fallback: date-based directories
    for i in range(days, -1, -1):
        d = today - timedelta(days=i)
        date_str = d.isoformat()
        day_dir = OUTPUT_DIR / date_str

        if not day_dir.is_dir():
            continue

        v1_path = day_dir / "gita_verse_v1.json"
        if not v1_path.exists():
            continue

        try:
            with open(v1_path) as f:
                data = json.load(f)
            entries.append({
                "date": date_str,
                "hookQuestion": data.get("hookQuestion", ""),
                "hookType": data.get("hookType", ""),
                "hookTypeLabel": data.get("hookTypeLabel", ""),
                "hookStrategy": data.get("activeStrategy", data.get("hookStrategy", "")),
                "theme": data.get("theme", ""),
                "reelStructure": data.get("reelStructure", ""),
                "angle": data.get("angle", ""),
                "yogaPath": data.get("yogaPath", ""),
            })
        except (json.JSONDecodeError, IOError):
            pass

    return entries


def check_streak(values: List[str], limit: int) -> Optional[Tuple[str, int]]:
    """Check if the last N values are all the same.

    Returns (repeated_value, streak_length) if streak >= limit, else None.
    """
    if len(values) < limit:
        return None

    # Check from the end
    recent = values[-limit:]
    if len(set(recent)) == 1 and recent[0]:
        # Count full streak length
        streak = 1
        for i in range(len(values) - 2, -1, -1):
            if values[i] == values[-1]:
                streak += 1
            else:
                break
        return (recent[0], streak)

    return None


def check_dominance(values: List[str], limit: int, window: int = 5) -> Optional[Tuple[str, int, int]]:
    """Check if one value appears >= limit times in the last window entries.

    Returns (dominant_value, count, window_size) if found, else None.
    """
    if len(values) < 3:
        return None

    recent = values[-window:]
    counts = Counter(v for v in recent if v)

    for val, count in counts.most_common(1):
        if count >= limit:
            return (val, count, len(recent))

    return None


def main():
    parser = argparse.ArgumentParser(description="Cross-day content variety check")
    parser.add_argument("--days", type=int, default=7, help="Look-back window in days (default: 7)")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (exit 1)")
    args = parser.parse_args()

    print(f"\n{BOLD}{CYAN}Weekly Consistency Check{RESET}")
    print(f"{DIM}Looking back {args.days} days{RESET}")
    print(f"{'=' * 60}\n")

    entries = load_recent_posts(args.days)

    if len(entries) < 2:
        print(f"  {DIM}Only {len(entries)} post(s) found in the last {args.days} days. Skipping consistency check.{RESET}")
        print(f"  (Need at least 2 days of data to detect patterns)\n")
        sys.exit(0)

    print(f"  Found {len(entries)} posts in the last {args.days} days\n")

    warnings = []
    infos = []

    # Extract time series
    hook_types = [e.get("hookTypeLabel") or e.get("hookType") or "" for e in entries]
    themes = [e.get("theme", "") for e in entries]
    angles = [e.get("angle", "") for e in entries]
    strategies = [e.get("hookStrategy", "") for e in entries]
    structures = [e.get("reelStructure", "") for e in entries]
    dates = [e.get("date", "") for e in entries]

    # ── Check 1: Hook type streak ────────────────────────────────────────────

    print(f"{BOLD}1. Hook Type Variety{RESET}")
    streak = check_streak(hook_types, HOOK_TYPE_STREAK_LIMIT)
    if streak:
        val, length = streak
        msg = f"Hook type '{val}' used {length} days in a row. Consider switching."
        warnings.append(msg)
        print(f"  {YELLOW}[WARN] {msg}{RESET}")
    else:
        print(f"  {GREEN}[OK] No hook type streaks detected{RESET}")

    # Show recent distribution
    recent_types = Counter(t for t in hook_types[-7:] if t)
    if recent_types:
        print(f"  {DIM}Last 7 days: {dict(recent_types)}{RESET}")

    # ── Check 2: Theme color monotony ────────────────────────────────────────

    print(f"\n{BOLD}2. Theme Color Variety{RESET}")
    streak = check_streak(themes, THEME_STREAK_LIMIT)
    if streak:
        val, length = streak
        msg = f"Theme '{val}' used {length} days in a row. Visual monotony risk."
        warnings.append(msg)
        print(f"  {YELLOW}[WARN] {msg}{RESET}")
    else:
        print(f"  {GREEN}[OK] No theme streaks detected{RESET}")

    recent_themes = Counter(t for t in themes[-7:] if t)
    if recent_themes:
        print(f"  {DIM}Last 7 days: {dict(recent_themes)}{RESET}")

    # ── Check 3: Angle distribution ──────────────────────────────────────────

    print(f"\n{BOLD}3. Content Angle Distribution{RESET}")
    dominance = check_dominance(angles, ANGLE_DOMINANCE_LIMIT)
    if dominance:
        val, count, window = dominance
        msg = f"Angle '{val}' used {count}/{window} of last posts. Audience fatigue risk."
        warnings.append(msg)
        print(f"  {YELLOW}[WARN] {msg}{RESET}")
    else:
        print(f"  {GREEN}[OK] Angles well distributed{RESET}")

    recent_angles = Counter(a for a in angles[-7:] if a)
    if recent_angles:
        print(f"  {DIM}Last 7 days: {dict(recent_angles)}{RESET}")

    # ── Check 4: Strategy repetition ─────────────────────────────────────────

    print(f"\n{BOLD}4. Tonal Strategy Variety{RESET}")
    streak = check_streak(strategies, STRATEGY_STREAK_LIMIT)
    if streak:
        val, length = streak
        msg = f"Strategy '{val}' used {length} days in a row. Voice becomes predictable."
        warnings.append(msg)
        print(f"  {YELLOW}[WARN] {msg}{RESET}")
    else:
        print(f"  {GREEN}[OK] Strategy variety maintained{RESET}")

    recent_strategies = Counter(s for s in strategies[-7:] if s)
    if recent_strategies:
        print(f"  {DIM}Last 7 days: {dict(recent_strategies)}{RESET}")

    # ── Check 5: Reel structure repetition ───────────────────────────────────

    print(f"\n{BOLD}5. Reel Structure Variety{RESET}")
    dominance = check_dominance(structures, STRUCTURE_STREAK_LIMIT)
    if dominance:
        val, count, window = dominance
        msg = f"Structure '{val}' used {count}/{window} of last posts. Pacing becomes predictable."
        warnings.append(msg)
        print(f"  {YELLOW}[WARN] {msg}{RESET}")
    else:
        print(f"  {GREEN}[OK] Structure variety maintained{RESET}")

    recent_structures = Counter(s for s in structures[-7:] if s)
    if recent_structures:
        print(f"  {DIM}Last 7 days: {dict(recent_structures)}{RESET}")

    # ── Recommendations ──────────────────────────────────────────────────────

    print(f"\n{'=' * 60}")

    if not warnings:
        print(f"  {GREEN}{BOLD}ALL CHECKS PASSED{RESET} — Good variety across the last {args.days} days")
    else:
        print(f"  {YELLOW}{BOLD}{len(warnings)} WARNING(S){RESET}")
        print()
        for i, w in enumerate(warnings, 1):
            print(f"  {i}. {w}")

        # Generate specific recommendations
        print(f"\n  {BOLD}Suggestions for today:{RESET}")

        # Suggest alternative hook types
        if any("Hook type" in w for w in warnings):
            used_types = set(hook_types[-3:])
            all_types = ["Paradox", "Pattern Interrupt", "Confession", "Micro-Scenario",
                         "Open Question", "Direct Address", "Counterintuitive",
                         "Nobody Talks", "Emotional Timestamp", "What-If Reframe"]
            available = [t for t in all_types if t not in used_types]
            if available:
                print(f"    Try hook types: {', '.join(available[:3])}")

        # Suggest alternative themes
        if any("Theme" in w for w in warnings):
            used_themes = set(themes[-3:])
            all_themes = ["saffron", "gold", "blue", "teal", "purple", "crimson"]
            available = [t for t in all_themes if t not in used_themes]
            if available:
                print(f"    Try themes: {', '.join(available[:3])}")

        # Suggest alternative angles
        if any("Angle" in w for w in warnings):
            used_angles = set(angles[-3:])
            all_angles = ["Career/Professional", "Relationships", "Self-Awareness",
                          "Modern Life", "Psychology", "Short-Form"]
            available = [a for a in all_angles if a not in used_angles]
            if available:
                print(f"    Try angles: {', '.join(available[:3])}")

    # Save report
    report = {
        "date": date.today().isoformat(),
        "lookback_days": args.days,
        "posts_analyzed": len(entries),
        "warnings": warnings,
        "recent_hook_types": dict(Counter(t for t in hook_types[-7:] if t)),
        "recent_themes": dict(Counter(t for t in themes[-7:] if t)),
        "recent_angles": dict(Counter(a for a in angles[-7:] if a)),
        "recent_strategies": dict(Counter(s for s in strategies[-7:] if s)),
        "recent_structures": dict(Counter(s for s in structures[-7:] if s)),
    }

    from output_paths import current_verse, verse_dir
    cv = current_verse()
    if cv:
        report_dir = verse_dir(*cv)
    else:
        report_dir = OUTPUT_DIR / date.today().isoformat()
    report_path = report_dir / "consistency-check.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\n  Report: {report_path}")
    print(f"{'=' * 60}\n")

    if args.strict and warnings:
        sys.exit(1)


if __name__ == "__main__":
    main()
