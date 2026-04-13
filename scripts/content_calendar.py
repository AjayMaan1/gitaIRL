#!/usr/bin/env python3
"""
Content Calendar Awareness for Gita Daily

Analyzes recent verse history to provide context for today's content generation:
- Theme streak detection (avoid 3+ same theme in a row)
- Chapter transition awareness (first/last verse opportunities)
- Yoga path variation tracking
- Recent performance context (when data exists)

Usage:
    python3 scripts/content_calendar.py             # show today's context
    python3 scripts/content_calendar.py --json       # output as JSON
    python3 scripts/content_calendar.py --enforce    # exit non-zero if blocked
    python3 scripts/content_calendar.py --enforce --force  # bypass blocking
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DATA = PROJECT_ROOT / "scripts" / "data"
VERSE_TRACKER = SCRIPTS_DATA / "verse-tracker.json"
CHAPTER_META = SCRIPTS_DATA / "chapter-metadata.json"
PERF_LOG = SCRIPTS_DATA / "performance-log.json"
OUTPUT_DIR = PROJECT_ROOT / "output"

# Infer theme from yoga path when no performance data exists
YOGA_PATH_THEMES = {
    "Arjuna's Dilemma": "crimson",
    "Arjuna Vishada Yoga": "crimson",
    "Sankhya Yoga": "purple",
    "Jnana Yoga": "purple",
    "Karma Yoga": "saffron",
    "Bhakti Yoga": "blue",
    "Dhyana Yoga": "teal",
    "Vibhuti Yoga": "gold",
    "Raja Vidya Yoga": "gold",
    "Vishvarupa Darshana Yoga": "gold",
    "Moksha Sannyasa Yoga": "purple",
    "Kshetra Kshetrajna Vibhaga Yoga": "purple",
    "Gunatraya Vibhaga Yoga": "purple",
    "Purushottama Yoga": "blue",
    "Daivi Asuri Sampad Vibhaga Yoga": "saffron",
    "Shraddhatraya Vibhaga Yoga": "saffron",
}


def scan_recent_output(days: int = 7) -> list[dict]:
    """Scan output folders for the last N days to get actual theme/structure used.

    Returns a list of dicts sorted oldest-first, each with:
        date, theme, reel_structure (any may be None if not found).
    """
    results = []
    today = datetime.now().date()
    for offset in range(days, 0, -1):
        day = today - timedelta(days=offset)
        date_str = day.strftime("%Y-%m-%d")
        day_dir = OUTPUT_DIR / date_str

        theme = None
        reel_structure = None

        # Try gita_verse.json first (canonical), then v1 as fallback
        for candidate in ["gita_verse.json", "gita_verse_v1.json"]:
            path = day_dir / candidate
            if path.exists():
                try:
                    with open(path) as f:
                        data = json.load(f)
                    theme = theme or data.get("theme")
                    reel_structure = reel_structure or data.get("reelStructure")
                except (json.JSONDecodeError, OSError):
                    continue

        if theme or reel_structure:
            results.append({
                "date": date_str,
                "theme": theme,
                "reel_structure": reel_structure,
            })

    return results


def check_blocking_conditions(recent_output: list[dict]) -> list[dict]:
    """Evaluate blocking conditions from recent output history.

    Returns a list of violation dicts, each with:
        level: "warning" or "block"
        field: "theme" or "reel_structure"
        value: the repeated value
        count: how many consecutive days
        dates: list of date strings involved
        recommendation: suggested alternatives
    """
    violations = []

    # --- Theme streak ---
    theme_entries = [e for e in recent_output if e.get("theme")]
    if len(theme_entries) >= 2:
        streak_theme = theme_entries[-1]["theme"]
        streak_dates = []
        for entry in reversed(theme_entries):
            if entry["theme"] == streak_theme:
                streak_dates.insert(0, entry["date"])
            else:
                break

        alt_themes = [t for t in ["saffron", "teal", "purple", "blue", "gold", "crimson"]
                      if t != streak_theme]

        if len(streak_dates) >= 3:
            violations.append({
                "level": "block",
                "field": "theme",
                "value": streak_theme,
                "count": len(streak_dates),
                "dates": streak_dates,
                "recommendation": f"Consider '{alt_themes[0]}' or '{alt_themes[1]}' for today's verse",
            })
        elif len(streak_dates) >= 2:
            violations.append({
                "level": "warning",
                "field": "theme",
                "value": streak_theme,
                "count": len(streak_dates),
                "dates": streak_dates,
                "recommendation": f"Consider '{alt_themes[0]}' or '{alt_themes[1]}' to avoid a 3-day streak",
            })

    # --- Reel structure streak ---
    structure_entries = [e for e in recent_output if e.get("reel_structure")]
    if len(structure_entries) >= 2:
        streak_struct = structure_entries[-1]["reel_structure"]
        streak_dates = []
        for entry in reversed(structure_entries):
            if entry["reel_structure"] == streak_struct:
                streak_dates.insert(0, entry["date"])
            else:
                break

        alt_structures = [s for s in ["Problem Solver", "Revelation", "Story", "Punchy"]
                          if s != streak_struct]

        if len(streak_dates) >= 3:
            violations.append({
                "level": "block",
                "field": "reel_structure",
                "value": streak_struct,
                "count": len(streak_dates),
                "dates": streak_dates,
                "recommendation": f"Consider '{alt_structures[0]}' or '{alt_structures[1]}' for today",
            })
        elif len(streak_dates) >= 2:
            violations.append({
                "level": "warning",
                "field": "reel_structure",
                "value": streak_struct,
                "count": len(streak_dates),
                "dates": streak_dates,
                "recommendation": f"Consider '{alt_structures[0]}' or '{alt_structures[1]}' to avoid a 3-day streak",
            })

    return violations


def format_date_short(date_str: str) -> str:
    """Convert '2026-04-09' to 'Apr 9'."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%b %-d")
    except (ValueError, TypeError):
        return date_str


def load_verse_tracker() -> dict:
    if VERSE_TRACKER.exists():
        with open(VERSE_TRACKER) as f:
            return json.load(f)
    return {"current_chapter": 1, "current_verse": 1, "history": []}


def load_chapter_metadata() -> dict:
    if CHAPTER_META.exists():
        with open(CHAPTER_META) as f:
            return json.load(f)
    return {}


def load_performance_log() -> list:
    if PERF_LOG.exists():
        with open(PERF_LOG) as f:
            return json.load(f)
    return []


def get_chapter_info(chapter_meta: dict, chapter_num: int) -> dict:
    """Get metadata for a specific chapter."""
    # chapter-metadata.json may use string keys or be a list
    if isinstance(chapter_meta, list):
        for ch in chapter_meta:
            if ch.get("chapter") == chapter_num:
                return ch
        return {}
    # Dict with string keys
    for key, ch in chapter_meta.items():
        if ch.get("chapter") == chapter_num or str(key) == str(chapter_num):
            return ch
    return {}


def infer_theme_from_chapter(chapter_info: dict) -> str:
    """Infer likely theme from chapter's yoga path."""
    yoga_path = chapter_info.get("yoga_path", "") or chapter_info.get("yogaPath", "")
    for path, theme in YOGA_PATH_THEMES.items():
        if path.lower() in yoga_path.lower():
            return theme
    return "saffron"


def detect_theme_streak(tracker: dict, chapter_meta: dict, perf_log: list) -> dict:
    """Check if recent posts have the same theme."""
    history = tracker.get("history", [])
    if not history:
        return {"active": False, "theme": None, "count": 0}

    recent_themes = []

    for entry in history[-7:]:
        date_str = entry.get("date", "")
        chapter = entry.get("chapter", 1)

        # Try to get actual theme from performance log first
        theme = None
        for perf in perf_log:
            if perf.get("date") == date_str:
                theme = perf.get("theme")
                break

        # Try to get theme from output JSON
        if not theme:
            version_json = OUTPUT_DIR / date_str / "gita_verse_v1.json"
            if version_json.exists():
                try:
                    with open(version_json) as f:
                        theme = json.load(f).get("theme")
                except (json.JSONDecodeError, OSError):
                    pass

        # Fall back to inference from chapter metadata
        if not theme:
            ch_info = get_chapter_info(chapter_meta, chapter)
            theme = infer_theme_from_chapter(ch_info)

        recent_themes.append(theme)

    if len(recent_themes) < 2:
        return {"active": False, "theme": None, "count": 0, "history": recent_themes}

    # Check for streak from the end
    last_theme = recent_themes[-1]
    streak_count = 0
    for t in reversed(recent_themes):
        if t == last_theme:
            streak_count += 1
        else:
            break

    return {
        "active": streak_count >= 2,
        "theme": last_theme if streak_count >= 2 else None,
        "count": streak_count,
        "history": recent_themes,
    }


def detect_chapter_transition(tracker: dict, chapter_meta: dict) -> dict:
    """Detect if today's verse is first/last in a chapter."""
    chapter = tracker.get("current_chapter", 1)
    verse = tracker.get("current_verse", 1)

    ch_info = get_chapter_info(chapter_meta, chapter)
    total_verses = ch_info.get("verses_count", ch_info.get("versesCount", 999))
    chapter_name = ch_info.get("name", ch_info.get("chapterNameEnglish", f"Chapter {chapter}"))
    yoga_path = ch_info.get("yoga_path", ch_info.get("yogaPath", ""))
    translation = ch_info.get("translation", ch_info.get("chapterMeaning", ""))

    return {
        "chapter": chapter,
        "name": chapter_name,
        "translation": translation,
        "verse_in_chapter": verse,
        "total_in_chapter": total_verses,
        "yoga_path": yoga_path,
        "is_first_verse": verse == 1,
        "is_last_verse": verse == total_verses,
        "is_early_chapter": verse <= 3,
    }


def get_recent_performance(perf_log: list) -> dict:
    """Summarize recent performance if data exists."""
    with_data = [e for e in perf_log if e.get("shares") is not None]
    if len(with_data) < 3:
        return None

    recent = with_data[-7:]
    avg_shares = sum(e.get("shares", 0) for e in recent) / len(recent)
    avg_views = sum(e.get("views", 0) for e in recent) / len(recent)

    # Trend: compare last 3 vs previous 3
    if len(with_data) >= 6:
        last3 = sum(e.get("shares", 0) for e in with_data[-3:]) / 3
        prev3 = sum(e.get("shares", 0) for e in with_data[-6:-3]) / 3
        if last3 > prev3 * 1.15:
            trend = "up"
        elif last3 < prev3 * 0.85:
            trend = "down"
        else:
            trend = "flat"
    else:
        trend = "insufficient_data"

    return {
        "sample_size": len(recent),
        "avg_shares": round(avg_shares, 1),
        "avg_views": round(avg_views, 1),
        "trend": trend,
    }


def compute_series_tag(chapter_ctx: dict, tracker: dict) -> str | None:
    """Generate a seriesTag if today's verse fits a natural series grouping.

    Series tags let downstream skills add "Part N of M" context to captions,
    and allow the content calendar to flag related-verse opportunities.
    """
    ch = chapter_ctx["chapter"]
    verse = chapter_ctx["verse_in_chapter"]
    total = chapter_ctx["total_in_chapter"]
    yoga_path = chapter_ctx.get("yoga_path", "")

    # First 3 verses of a chapter = "Chapter N Intro"
    if verse <= 3:
        return f"Chapter {ch} Intro"

    # Last 3 verses = "Chapter N Finale"
    if total and verse > total - 3:
        return f"Chapter {ch} Finale"

    # Yoga path series: group adjacent verses sharing a yoga path
    if yoga_path:
        history = tracker.get("history", [])
        streak = 0
        for entry in reversed(history):
            if entry.get("chapter") == ch:
                streak += 1
            else:
                break
        if streak >= 3:
            return f"{yoga_path} Deep Dive"

    return None


# Verses requiring extra editorial care for modern audiences
SENSITIVE_VERSES = {
    # Battlefield violence — may need framing for peace-oriented viewers
    "1.1": "war", "1.2": "war", "1.44": "war", "1.45": "war", "1.46": "war",
    "11.26": "violence", "11.27": "violence", "11.28": "violence", "11.32": "violence", "11.33": "violence", "11.34": "violence",
    # Varna/caste — needs careful modern contextualizing
    "4.13": "caste", "18.41": "caste", "18.42": "caste", "18.43": "caste", "18.44": "caste",
    # Gender-related — often misquoted out of context
    "1.40": "gender", "1.41": "gender", "9.32": "gender",
    # "Demonic qualities" — language can feel judgmental to modern readers
    "16.4": "judgmental", "16.7": "judgmental", "16.8": "judgmental", "16.9": "judgmental",
    "16.19": "judgmental", "16.20": "judgmental", "16.21": "judgmental",
}

SENSITIVITY_GUIDANCE = {
    "war": "Battlefield context. Frame as inner struggle (dharma yuddha), not glorification of violence.",
    "violence": "Cosmic destruction imagery. Focus on transformation metaphor, not literal destruction.",
    "caste": "Varna reference. Frame as temperament/aptitude (guna-based), not birth-based hierarchy. Acknowledge the debate.",
    "gender": "Gender reference. Provide scholarly context. Note that interpretations vary widely across traditions.",
    "judgmental": "Chapter 16 'demonic qualities' language. Frame as tendencies we all have, not categories of people.",
}


def compute_recommendations(theme_streak: dict, chapter_ctx: dict, performance: dict) -> list[str]:
    """Generate actionable recommendations."""
    recs = []

    # Sensitive verse check
    chapter = chapter_ctx.get("chapter", 0)
    verse = chapter_ctx.get("verse_in_chapter", 0)
    verse_key = f"{chapter}.{verse}"
    if verse_key in SENSITIVE_VERSES:
        sensitivity_type = SENSITIVE_VERSES[verse_key]
        guidance = SENSITIVITY_GUIDANCE.get(sensitivity_type, "Review for sensitivity before posting.")
        recs.append(f"SENSITIVITY ({sensitivity_type}): {guidance}")

    # Theme streak warning
    if theme_streak["active"] and theme_streak["count"] >= 2:
        theme = theme_streak["theme"]
        count = theme_streak["count"]
        alt_themes = [t for t in ["saffron", "teal", "purple", "blue", "gold"] if t != theme]
        recs.append(
            f"{count} consecutive {theme} themes — consider {alt_themes[0]} or {alt_themes[1]} if verse allows"
        )

    # Chapter transitions
    if chapter_ctx["is_first_verse"]:
        recs.append(
            f"First verse of Chapter {chapter_ctx['chapter']}: {chapter_ctx['translation']} — "
            f"opportunity for 'new chapter' hook"
        )
    elif chapter_ctx["is_last_verse"]:
        recs.append(
            f"Final verse of Chapter {chapter_ctx['chapter']} — "
            f"opportunity for chapter wrap-up or cliffhanger to next chapter"
        )
    elif chapter_ctx["is_early_chapter"]:
        recs.append(
            f"Early in Chapter {chapter_ctx['chapter']} ({chapter_ctx['translation']}) — "
            f"set the tone for {chapter_ctx['yoga_path']}"
        )

    # Performance insights
    if performance and performance["trend"] == "down":
        recs.append("Engagement trending down — consider a more confrontational or surprising hook style")
    elif performance and performance["trend"] == "up":
        recs.append(f"Engagement trending up (avg {performance['avg_shares']} shares) — maintain current approach")

    if not recs:
        recs.append("No specific recommendations — proceed with standard content generation")

    return recs


def main():
    parser = argparse.ArgumentParser(description="Content calendar context for Gita Daily")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--enforce", action="store_true",
                        help="Exit non-zero if blocking conditions are met")
    parser.add_argument("--force", action="store_true",
                        help="Bypass blocking (use with --enforce when the verse requires the repeated theme)")
    args = parser.parse_args()

    tracker = load_verse_tracker()
    chapter_meta = load_chapter_metadata()
    perf_log = load_performance_log()

    theme_streak = detect_theme_streak(tracker, chapter_meta, perf_log)
    chapter_ctx = detect_chapter_transition(tracker, chapter_meta)
    performance = get_recent_performance(perf_log)
    recommendations = compute_recommendations(theme_streak, chapter_ctx, performance)

    series_tag = compute_series_tag(chapter_ctx, tracker)

    # Scan actual output folders for enforcement checks
    recent_output = scan_recent_output(days=7)
    violations = check_blocking_conditions(recent_output)

    today = datetime.now().strftime("%Y-%m-%d")
    verse_id = f"BG{tracker.get('current_chapter', '?')}.{tracker.get('current_verse', '?')}"

    result = {
        "date": today,
        "verse": verse_id,
        "seriesTag": series_tag,
        "chapter_context": chapter_ctx,
        "theme_history": theme_streak.get("history", []),
        "theme_streak": {
            "active": theme_streak["active"],
            "theme": theme_streak["theme"],
            "count": theme_streak["count"],
        },
        "recent_performance": performance,
        "recommendations": recommendations,
        "violations": [v for v in violations] if violations else [],
    }

    if args.json:
        # Write to file for programmatic use
        output_path = SCRIPTS_DATA / "content-calendar.json"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"[CALENDAR] Written to {output_path}")
    else:
        # Human-readable output
        print(f"\n{'='*60}")
        print(f"  CONTENT CALENDAR — {today}")
        print(f"  Verse: {verse_id}")
        print(f"{'='*60}")

        print(f"\n  CHAPTER CONTEXT:")
        print(f"    Chapter {chapter_ctx['chapter']}: {chapter_ctx['name']}")
        if chapter_ctx["translation"]:
            print(f"    Translation: {chapter_ctx['translation']}")
        print(f"    Verse {chapter_ctx['verse_in_chapter']} of {chapter_ctx['total_in_chapter']}")
        print(f"    Yoga Path: {chapter_ctx['yoga_path']}")
        if series_tag:
            print(f"    Series: {series_tag}")

        if theme_streak.get("history"):
            print(f"\n  THEME HISTORY (last {len(theme_streak['history'])} days):")
            print(f"    {' → '.join(theme_streak['history'])}")
            if theme_streak["active"]:
                print(f"    ⚠ Streak: {theme_streak['count']}x {theme_streak['theme']}")

        if performance:
            print(f"\n  RECENT PERFORMANCE:")
            print(f"    Avg shares: {performance['avg_shares']} ({performance['sample_size']} posts)")
            print(f"    Avg views: {performance['avg_views']}")
            print(f"    Trend: {performance['trend']}")

        print(f"\n  RECOMMENDATIONS:")
        for rec in recommendations:
            print(f"    -> {rec}")

        # Show violations inline in normal mode too
        if violations:
            print(f"\n  ENFORCEMENT CHECKS:")
            for v in violations:
                dates_fmt = ", ".join(format_date_short(d) for d in v["dates"])
                label = v["field"].replace("_", " ").title()
                level_tag = "BLOCKED" if v["level"] == "block" else "WARNING"
                print(f"    [{level_tag}] {label} '{v['value']}' used {v['count']} days in a row ({dates_fmt})")
                print(f"      {v['recommendation']}")

        print(f"\n{'='*60}")

    # --- Enforcement mode ---
    if args.enforce:
        blocks = [v for v in violations if v["level"] == "block"]
        warnings = [v for v in violations if v["level"] == "warning"]

        if warnings:
            for v in warnings:
                dates_fmt = ", ".join(format_date_short(d) for d in v["dates"])
                label = v["field"].replace("_", " ").title()
                print(f"\nWARNING: {label} '{v['value']}' used {v['count']} days in a row ({dates_fmt})")
                print(f"  {v['recommendation']}")

        if blocks:
            for v in blocks:
                dates_fmt = ", ".join(format_date_short(d) for d in v["dates"])
                label = v["field"].replace("_", " ").title()
                print(f"\nBLOCKED: {label} '{v['value']}' used {v['count']} days in a row ({dates_fmt})")
                print(f"  Recommendation: {v['recommendation']}")
                print(f"  Override: run with --force to bypass")

            if args.force:
                print(f"\n--force applied: bypassing {len(blocks)} block(s)")
            else:
                sys.exit(1)


if __name__ == "__main__":
    main()
