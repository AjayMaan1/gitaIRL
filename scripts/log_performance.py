#!/usr/bin/env python3
"""
Log and track reel performance for analytics.

Records which version was posted, its content characteristics, and later
engagement metrics. Over time this builds an optimization dataset.

Usage:
    python3 scripts/log_performance.py --version 3                    # log that v3 was posted
    python3 scripts/log_performance.py --version 3 --platform ig      # specify platform
    python3 scripts/log_performance.py --quick --version 3             # auto-fill from version JSON, confirm
    python3 scripts/log_performance.py --update --views 1200 --likes 85 --saves 23 --shares 12 --comments 5
    python3 scripts/log_performance.py --update --date 2026-04-10 --views 900 --likes 40
    python3 scripts/log_performance.py --update --retention-3s 78 --retention-half 52 --retention-full 31 --drop-off-slide commentary
    python3 scripts/log_performance.py --summary                       # show performance dashboard
    python3 scripts/log_performance.py --compare                       # A/B compare versions of same verse
    python3 scripts/log_performance.py --compare --date 2026-04-12     # compare for specific date
    python3 scripts/log_performance.py --report                        # legacy: show performance summary
    python3 scripts/log_performance.py --report --top 10               # top 10 by shares
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

from output_paths import verse_dir, angle_dir, angle_json, current_verse, list_angles, legacy_date_dir, normalize_angle

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"
PERF_LOG = PROJECT_ROOT / "scripts" / "data" / "performance-log.json"
RETENTION_INSIGHTS = PROJECT_ROOT / "scripts" / "data" / "retention-insights.json"


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def load_log() -> list:
    """Load existing performance log."""
    if PERF_LOG.exists():
        with open(PERF_LOG) as f:
            return json.load(f)
    return []


def save_log(entries: list) -> None:
    """Save performance log."""
    PERF_LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(PERF_LOG, "w") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _calc_engagement_rate(entry: dict) -> float | None:
    """Calculate engagement rate from metrics. Returns None if views missing."""
    views = entry.get("views")
    if not views:
        return None
    likes = entry.get("likes") or 0
    saves = entry.get("saves") or 0
    shares = entry.get("shares") or 0
    comments = entry.get("comments") or 0
    return round((likes + saves + shares + comments) / views * 100, 2)


def _load_version_data(version: int, verse: dict | None = None) -> dict:
    """Load a version-specific JSON from the output directory (legacy layout).

    Checks the verse's own date first (from latest_gita_verse.json), then
    today's date, to handle runs just after midnight.
    """
    candidates = []
    if verse and verse.get("date"):
        candidates.append(verse["date"])
    today_str = date.today().strftime("%Y-%m-%d")
    if today_str not in candidates:
        candidates.append(today_str)

    for day_str in candidates:
        version_json = OUTPUT_DIR / day_str / f"gita_verse_v{version}.json"
        if version_json.exists():
            with open(version_json) as f:
                return json.load(f)
    return {}


def _load_angle_data(chapter: int, verse: int, angle: str) -> dict:
    """Load the angle-specific JSON from the verse-based layout."""
    json_path = angle_json(chapter, verse, angle)
    if json_path.exists():
        with open(json_path) as f:
            return json.load(f)
    return {}


def _load_verse_data() -> dict:
    """Load latest_gita_verse.json."""
    if LATEST_JSON.exists():
        with open(LATEST_JSON) as f:
            return json.load(f)
    return {}


def _build_entry(version: int, verse: dict, version_data: dict,
                 platform: str = "instagram") -> dict:
    """Build a complete log entry from verse and version data (legacy layout)."""
    today_str = verse.get("date", date.today().strftime("%Y-%m-%d"))
    ig = version_data.get("instagram", {})

    return {
        "date": today_str,
        "verseId": verse.get("_id", ""),
        "chapter": verse.get("chapter"),
        "verse": verse.get("verse"),
        "version": version,
        "platform": platform,
        "hookQuestion": version_data.get("hookQuestion", verse.get("hookQuestion", "")),
        "reelStructure": version_data.get("reelStructure", verse.get("reelStructure", "")),
        "theme": version_data.get("theme", verse.get("theme", "")),
        "hashtagSet": ig.get("hashtagSet", ""),
        "hookStrategy": verse.get("activeStrategy", ""),
        "hookType": version_data.get("hookType", ""),
        "hookTypeLabel": version_data.get("hookTypeLabel", ""),
        "yogaPath": verse.get("yogaPath", ""),
        "postedAt": datetime.now().isoformat(),
        # Engagement metrics -- filled in later via --update
        "views": None,
        "likes": None,
        "saves": None,
        "shares": None,
        "comments": None,
        "completionRate": None,
        "engagementRate": None,
        # Retention curve data -- filled in later via --update
        "retention3s": None,
        "retentionHalf": None,
        "retentionFull": None,
        "dropOffSlide": None,
    }


def _build_entry_verse(chapter: int, verse_num: int, angle_slug: str,
                       verse: dict, angle_data: dict,
                       platform: str = "instagram") -> dict:
    """Build a log entry keyed by angle slug (new verse-based layout)."""
    today_str = verse.get("date", date.today().strftime("%Y-%m-%d"))
    ig = angle_data.get("instagram", {})

    return {
        "date": today_str,
        "verseId": verse.get("_id", ""),
        "chapter": chapter,
        "verse": verse_num,
        "angle": angle_slug,
        "platform": platform,
        "hookQuestion": angle_data.get("hookQuestion", verse.get("hookQuestion", "")),
        "reelStructure": angle_data.get("reelStructure", verse.get("reelStructure", "")),
        "theme": angle_data.get("theme", verse.get("theme", "")),
        "hashtagSet": ig.get("hashtagSet", ""),
        "hookStrategy": verse.get("activeStrategy", ""),
        "hookType": angle_data.get("hookType", ""),
        "hookTypeLabel": angle_data.get("hookTypeLabel", ""),
        "yogaPath": verse.get("yogaPath", ""),
        "postedAt": datetime.now().isoformat(),
        # Engagement metrics -- filled in later via --update
        "views": None,
        "likes": None,
        "saves": None,
        "shares": None,
        "comments": None,
        "completionRate": None,
        "engagementRate": None,
        # Retention curve data -- filled in later via --update
        "retention3s": None,
        "retentionHalf": None,
        "retentionFull": None,
        "dropOffSlide": None,
    }


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def log_post(version: int = None, platform: str = "instagram",
             chapter: int = None, verse_num: int = None, angle: str = None) -> None:
    """Log that a specific version/angle was posted."""
    verse = _load_verse_data()

    if chapter is not None and verse_num is not None and angle is not None:
        angle_slug = normalize_angle(angle)
        angle_data = _load_angle_data(chapter, verse_num, angle_slug)
        entry = _build_entry_verse(chapter, verse_num, angle_slug,
                                   verse, angle_data, platform)
        entries = load_log()
        entries.append(entry)
        save_log(entries)
        print(f"[LOG] Recorded: {entry['verseId']} {angle_slug} on {platform}")
    else:
        version_data = _load_version_data(version, verse)
        entry = _build_entry(version, verse, version_data, platform)
        entries = load_log()
        entries.append(entry)
        save_log(entries)
        print(f"[LOG] Recorded: {entry['verseId']} v{version} on {platform}")

    print(f"  Hook: {entry['hookQuestion'][:80]}...")
    print(f"  Structure: {entry['reelStructure']}, Theme: {entry['theme']}")
    print(f"  Hashtag set: {entry['hashtagSet']}")
    print(f"\n  Update engagement later:")
    print(f"    python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N --comments N")


def quick_log(version: int = None, platform: str = "instagram",
              chapter: int = None, verse_num: int = None, angle: str = None) -> None:
    """Quick mode: auto-fill from version/angle JSON, show summary, confirm."""
    verse = _load_verse_data()

    if chapter is not None and verse_num is not None and angle is not None:
        angle_slug = normalize_angle(angle)
        angle_data = _load_angle_data(chapter, verse_num, angle_slug)
        if not angle_data:
            print(f"[ERROR] No angle JSON found for {angle_slug}.")
            print(f"  Expected: {angle_json(chapter, verse_num, angle_slug)}")
            sys.exit(1)
        entry = _build_entry_verse(chapter, verse_num, angle_slug,
                                   verse, angle_data, platform)
        ig = angle_data.get("instagram", {})
        id_label = f"  Angle:      {angle_slug}"
    else:
        version_data = _load_version_data(version, verse)
        if not version_data:
            verse_date = verse.get("date", date.today().strftime("%Y-%m-%d"))
            print(f"[ERROR] No version JSON found for v{version}.")
            print(f"  Expected: output/{verse_date}/gita_verse_v{version}.json")
            sys.exit(1)
        entry = _build_entry(version, verse, version_data, platform)
        ig = version_data.get("instagram", {})
        id_label = f"  Version:    v{version}"

    print(f"\n  Quick Log Preview")
    print(f"  {'='*50}")
    print(f"  Verse:      {entry['verseId']}")
    print(id_label)
    print(f"  Hook:       {entry['hookQuestion'][:70]}")
    print(f"  Structure:  {entry['reelStructure']}")
    print(f"  Theme:      {entry['theme']}")
    print(f"  Hashtags:   {entry['hashtagSet']}")
    print(f"  Strategy:   {entry['hookStrategy'] or '(not set)'}")
    print(f"  Hook Type:  {entry.get('hookTypeLabel') or entry.get('hookType') or '(not set)'}")
    if ig.get("cta"):
        print(f"  CTA:        {ig['cta'][:60]}")
    print(f"  {'='*50}")

    try:
        confirm = input("\n  Post this? [Y/n] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        confirm = "y"

    if confirm in ("", "y", "yes"):
        entries = load_log()
        entries.append(entry)
        save_log(entries)
        label = angle_slug if (chapter is not None) else f"v{version}"
        print(f"\n  [LOG] Recorded {entry['verseId']} {label}")
        print(f"  Update engagement in 48h:")
        print(f"    python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N --comments N")
    else:
        print("  Cancelled.")


def update_metrics(target_date: str | None = None, **kwargs) -> None:
    """Update engagement metrics for the most recent entry (or a specific date)."""
    entries = load_log()
    if not entries:
        print("[ERROR] No entries in performance log yet.")
        sys.exit(1)

    found = False
    for entry in reversed(entries):
        if target_date and entry["date"] != target_date:
            continue

        # Update provided metrics (set even if key didn't exist in older entries)
        for key, value in kwargs.items():
            if value is not None:
                entry[key] = value

        # Auto-calculate engagement rate
        entry["engagementRate"] = _calc_engagement_rate(entry)

        # Regenerate retention recommendations when retention data changes
        retention_keys = {"retention3s", "retentionHalf", "retentionFull", "dropOffSlide"}
        if retention_keys & set(kwargs.keys()):
            recs = get_retention_recommendations()
            if recs:
                print(f"  Retention recommendations updated ({len(recs)} insights)")

        found = True
        save_log(entries)

        print(f"[LOG] Updated {entry['verseId']} ({entry['date']}) v{entry['version']}")
        updated = {k: v for k, v in kwargs.items() if v is not None}
        print(f"  Metrics: {updated}")
        if entry["engagementRate"] is not None:
            print(f"  Engagement rate: {entry['engagementRate']}%")
        break

    if not found:
        if target_date:
            print(f"[ERROR] No entry found for date {target_date}")
        else:
            print("[ERROR] No entries found to update.")
        sys.exit(1)


def show_summary() -> None:
    """Show a concise performance dashboard."""
    entries = load_log()

    if not entries:
        print("\n  No entries yet. Log a post first:")
        print("    python3 scripts/log_performance.py --quick --version 3")
        return

    with_data = [e for e in entries if e.get("views") is not None]

    print(f"\n{'='*60}")
    print(f"  PERFORMANCE DASHBOARD")
    print(f"{'='*60}")
    print(f"\n  Total posts logged:    {len(entries)}")
    print(f"  With engagement data:  {len(with_data)}")
    print(f"  Awaiting metrics:      {len(entries) - len(with_data)}")

    if not with_data:
        print(f"\n  No engagement data yet. Update your most recent post:")
        print(f"    python3 scripts/log_performance.py --update --views N --likes N --saves N --shares N --comments N")
        print(f"\n{'='*60}")
        return

    # --- Average engagement rate ---
    rates = [e["engagementRate"] for e in with_data if e.get("engagementRate") is not None]
    if rates:
        avg_rate = sum(rates) / len(rates)
        print(f"  Avg engagement rate:   {avg_rate:.2f}%")

    # --- Best performing: reel structure ---
    _print_best("reelStructure", "Reel structure", with_data)
    _print_best("hookStrategy", "Hook strategy", with_data)
    _print_best("hookType", "Hook type", with_data)
    _print_best("theme", "Theme", with_data)
    _print_best("hashtagSet", "Hashtag set", with_data)

    # --- Trend over last 7 posts ---
    if len(with_data) >= 3:
        recent = with_data[-7:] if len(with_data) >= 7 else with_data
        recent_rates = [e["engagementRate"] for e in recent if e.get("engagementRate") is not None]
        if len(recent_rates) >= 3:
            mid = len(recent_rates) // 2
            first_half = sum(recent_rates[:mid]) / mid
            second_half = sum(recent_rates[mid:]) / (len(recent_rates) - mid)
            if second_half > first_half * 1.05:
                trend = "UP"
                arrow = "^"
            elif second_half < first_half * 0.95:
                trend = "DOWN"
                arrow = "v"
            else:
                trend = "STABLE"
                arrow = "="
            print(f"\n  Trend (last {len(recent_rates)} posts): {arrow} {trend}")
            print(f"    Early avg: {first_half:.2f}%  ->  Recent avg: {second_half:.2f}%")

    # --- Retention insights ---
    with_retention = [e for e in entries if e.get("retentionFull") is not None]
    if with_retention:
        print(f"\n  {'─'*56}")
        print(f"  RETENTION INSIGHTS ({len(with_retention)} entries with data):")

        r3_vals = [e["retention3s"] for e in with_retention if e.get("retention3s") is not None]
        rh_vals = [e["retentionHalf"] for e in with_retention if e.get("retentionHalf") is not None]
        rf_vals = [e["retentionFull"] for e in with_retention]

        if r3_vals:
            print(f"    Avg retention at 3s:     {sum(r3_vals)/len(r3_vals):.1f}%")
        if rh_vals:
            print(f"    Avg retention at half:   {sum(rh_vals)/len(rh_vals):.1f}%")
        print(f"    Avg retention at full:   {sum(rf_vals)/len(rf_vals):.1f}%")

        # Drop-off slide frequency
        drop_counts: dict[str, int] = {}
        for e in with_retention:
            d = e.get("dropOffSlide", "") or ""
            if d:
                drop_counts[d] = drop_counts.get(d, 0) + 1
        if drop_counts:
            print(f"    Drop-off slides:")
            for slide, cnt in sorted(drop_counts.items(), key=lambda x: x[1], reverse=True):
                print(f"      {slide:20s}  {cnt} entries")

        # Retention by reel structure
        struct_ret: dict[str, list[float]] = {}
        for e in with_retention:
            s = e.get("reelStructure", "") or ""
            if s:
                struct_ret.setdefault(s, []).append(e["retentionFull"])
        if struct_ret:
            print(f"    Retention by structure (full):")
            for s, vals in sorted(struct_ret.items(), key=lambda x: sum(x[1])/len(x[1]), reverse=True):
                print(f"      {s:20s}  {sum(vals)/len(vals):.1f}% avg  (n={len(vals)})")

        avg_full = sum(rf_vals) / len(rf_vals)
        if avg_full < 40:
            print(f"    ** Warning: avg full retention is {avg_full:.1f}% (below 40%)")
            print(f"       Consider shorter reels or tighter English")

    # --- Recent posts ---
    print(f"\n  {'─'*56}")
    print(f"  RECENT POSTS:")
    for e in entries[-7:]:
        rate_str = f"{e['engagementRate']}%" if e.get("engagementRate") is not None else "..."
        views_str = f"{e.get('views', '?'):>6}" if e.get("views") is not None else "   ..."
        print(f"    {e['date']}  {e.get('verseId',''):8s}  v{e['version']}  "
              f"{views_str} views  {rate_str:>7} eng")

    # --- Pending updates ---
    pending = [e for e in entries if e.get("views") is None]
    if pending:
        print(f"\n  {len(pending)} posts need engagement data:")
        for e in pending[-3:]:
            print(f"    {e['date']} {e.get('verseId','')} v{e['version']}  ->  "
                  f"python3 scripts/log_performance.py --update --date {e['date']} --views N --likes N --saves N --shares N --comments N")

    # --- Posting time recommendations ---
    time_recs = get_posting_time_recommendations(entries)
    if time_recs:
        print(f"\n  {'─'*56}")
        print(f"  POSTING TIME INSIGHTS:")
        for r in time_recs:
            print(f"    * {r}")

    # --- Retention recommendations (also writes retention-insights.json) ---
    if with_retention:
        recs = get_retention_recommendations()
        if recs:
            print(f"\n  {'─'*56}")
            print(f"  RETENTION RECOMMENDATIONS:")
            for r in recs:
                print(f"    * {r}")
            print(f"\n  (saved to scripts/data/retention-insights.json)")

    print(f"\n{'='*60}")


def _print_best(field: str, label: str, entries: list) -> None:
    """Print the best performing value for a given field."""
    buckets: dict[str, list[float]] = {}
    for e in entries:
        val = e.get(field, "") or ""
        if not val:
            continue
        rate = e.get("engagementRate")
        if rate is not None:
            buckets.setdefault(val, []).append(rate)

    if not buckets:
        return

    best_key = max(buckets, key=lambda k: sum(buckets[k]) / len(buckets[k]))
    best_avg = sum(buckets[best_key]) / len(buckets[best_key])
    best_n = len(buckets[best_key])
    print(f"  Best {label:14s}: {best_key} ({best_avg:.2f}%, n={best_n})")


def get_retention_recommendations() -> list[str]:
    """Analyze all entries with retention data and return actionable recommendations.

    Also writes results to scripts/data/retention-insights.json for other scripts.
    """
    entries = load_log()
    with_retention = [e for e in entries if e.get("retentionFull") is not None]

    if not with_retention:
        return ["No retention data available yet. Update entries with --retention-3s, --retention-half, --retention-full."]

    recommendations: list[str] = []

    # --- Structure comparison (completion rate = retentionFull) ---
    structure_retention: dict[str, list[float]] = {}
    for e in with_retention:
        s = e.get("reelStructure", "") or ""
        if s:
            structure_retention.setdefault(s, []).append(e["retentionFull"])

    if len(structure_retention) >= 2:
        averages = {k: sum(v) / len(v) for k, v in structure_retention.items()}
        best = max(averages, key=averages.get)
        worst = min(averages, key=averages.get)
        if best != worst:
            diff = averages[best] - averages[worst]
            recommendations.append(
                f"{best} structure has {diff:.0f}% better completion than {worst}"
            )

    # --- Hook strategy vs 3s retention ---
    hook_3s: dict[str, list[float]] = {}
    for e in with_retention:
        h = e.get("hookStrategy", "") or ""
        r3 = e.get("retention3s")
        if h and r3 is not None:
            hook_3s.setdefault(h, []).append(r3)

    if hook_3s:
        averages_3s = {k: sum(v) / len(v) for k, v in hook_3s.items()}
        best_hook = max(averages_3s, key=averages_3s.get)
        recommendations.append(
            f"Hook strategy '{best_hook}' has the best 3s retention ({averages_3s[best_hook]:.1f}% avg)"
        )

    # --- Hook TYPE vs 3s retention ---
    hook_type_3s: dict[str, list[float]] = {}
    for e in with_retention:
        ht = e.get("hookType", "") or ""
        r3 = e.get("retention3s")
        if ht and r3 is not None:
            hook_type_3s.setdefault(ht, []).append(r3)

    if hook_type_3s and len(hook_type_3s) >= 2:
        averages_type_3s = {k: sum(v) / len(v) for k, v in hook_type_3s.items()}
        best_type = max(averages_type_3s, key=averages_type_3s.get)
        label = best_type.replace("_", " ").title()
        recommendations.append(
            f"Hook type '{label}' has the best 3s retention ({averages_type_3s[best_type]:.1f}% avg)"
        )

    # --- Low completion warning ---
    full_rates = [e["retentionFull"] for e in with_retention]
    avg_full = sum(full_rates) / len(full_rates)
    if avg_full < 40:
        recommendations.append(
            "Consider shorter reels or tighter English: average full retention is "
            f"{avg_full:.1f}%, consistently below 40%"
        )

    # --- Drop-off slide analysis ---
    drop_counts: dict[str, int] = {}
    for e in with_retention:
        d = e.get("dropOffSlide", "") or ""
        if d:
            drop_counts[d] = drop_counts.get(d, 0) + 1
    if drop_counts:
        worst_slide = max(drop_counts, key=drop_counts.get)
        recommendations.append(
            f"Most common drop-off slide: '{worst_slide}' ({drop_counts[worst_slide]} entries)"
        )

    # --- Write insights JSON ---
    insights = {
        "generatedAt": datetime.now().isoformat(),
        "entriesAnalyzed": len(with_retention),
        "avgRetention3s": round(
            sum(e["retention3s"] for e in with_retention if e.get("retention3s") is not None)
            / max(len([e for e in with_retention if e.get("retention3s") is not None]), 1), 2
        ),
        "avgRetentionHalf": round(
            sum(e["retentionHalf"] for e in with_retention if e.get("retentionHalf") is not None)
            / max(len([e for e in with_retention if e.get("retentionHalf") is not None]), 1), 2
        ),
        "avgRetentionFull": round(avg_full, 2),
        "structureRetention": {k: round(sum(v) / len(v), 2) for k, v in structure_retention.items()},
        "hookStrategy3s": {k: round(sum(v) / len(v), 2) for k, v in hook_3s.items()},
        "hookStrategyCounts": {k: len(v) for k, v in hook_3s.items()},
        "hookType3s": {k: round(sum(v) / len(v), 2) for k, v in hook_type_3s.items()},
        "hookTypeCounts": {k: len(v) for k, v in hook_type_3s.items()},
        "dropOffSlides": drop_counts,
        "recommendations": recommendations,
    }
    RETENTION_INSIGHTS.parent.mkdir(parents=True, exist_ok=True)
    with open(RETENTION_INSIGHTS, "w") as f:
        json.dump(insights, f, ensure_ascii=False, indent=2)
        f.write("\n")

    return recommendations


def get_posting_time_recommendations(entries: list) -> list[str]:
    """Analyze posting times vs engagement to recommend optimal windows.

    Groups by hour-of-day and day-of-week, computes average engagement rate
    per bucket, and returns actionable recommendations.
    """
    with_data = [
        e for e in entries
        if e.get("engagementRate") is not None and e.get("postedAt")
    ]
    if len(with_data) < 3:
        return []

    recommendations: list[str] = []

    # Parse posting times
    hour_buckets: dict[int, list[float]] = {}
    dow_buckets: dict[str, list[float]] = {}
    DOW_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    for e in with_data:
        try:
            posted = datetime.fromisoformat(e["postedAt"])
        except (ValueError, TypeError):
            continue
        rate = e["engagementRate"]
        hour_buckets.setdefault(posted.hour, []).append(rate)
        dow_buckets.setdefault(DOW_NAMES[posted.weekday()], []).append(rate)

    # Best posting hour (group into 2-hour windows for stability)
    window_rates: dict[str, list[float]] = {}
    for hour, rates in hour_buckets.items():
        window_start = (hour // 2) * 2
        label = f"{window_start:02d}:00-{window_start+2:02d}:00"
        window_rates.setdefault(label, []).extend(rates)

    if window_rates:
        best_window = max(window_rates, key=lambda k: sum(window_rates[k]) / len(window_rates[k]))
        best_avg = sum(window_rates[best_window]) / len(window_rates[best_window])
        n = len(window_rates[best_window])
        if n >= 2:
            recommendations.append(
                f"Best posting window: {best_window} ({best_avg:.1f}% avg engagement, n={n})"
            )

        # Worst window (if enough data)
        if len(window_rates) >= 3:
            worst_window = min(window_rates, key=lambda k: sum(window_rates[k]) / len(window_rates[k]))
            worst_avg = sum(window_rates[worst_window]) / len(window_rates[worst_window])
            if worst_avg < best_avg * 0.7:
                recommendations.append(
                    f"Avoid posting at {worst_window} ({worst_avg:.1f}% avg, {best_avg - worst_avg:.1f}% below best)"
                )

    # Best day of week
    if len(dow_buckets) >= 3:
        dow_avgs = {d: sum(r) / len(r) for d, r in dow_buckets.items() if len(r) >= 2}
        if dow_avgs:
            best_dow = max(dow_avgs, key=dow_avgs.get)
            recommendations.append(
                f"Best day: {best_dow} ({dow_avgs[best_dow]:.1f}% avg engagement)"
            )

    return recommendations


def compare_versions(target_date: str | None = None) -> None:
    """Compare performance of different versions posted for the same verse.

    Groups entries by verseId (same verse, different versions or platforms),
    then shows side-by-side metrics so you can see which version won.
    """
    entries = load_log()
    with_data = [e for e in entries if e.get("views") is not None]

    if not with_data:
        print("[COMPARE] No entries with engagement data yet.")
        return

    # Group by verseId
    by_verse: dict[str, list[dict]] = {}
    for e in with_data:
        vid = e.get("verseId", "")
        if target_date and e.get("date") != target_date:
            continue
        if vid:
            by_verse.setdefault(vid, []).append(e)

    # Only show verses with multiple versions posted
    comparisons = {k: v for k, v in by_verse.items() if len(v) >= 2}

    if not comparisons:
        scope = f" for {target_date}" if target_date else ""
        print(f"[COMPARE] No multi-version comparisons found{scope}.")
        print("  Post the same verse on multiple platforms or versions to compare.")
        return

    print(f"\n{'='*65}")
    print(f"  A/B VERSION COMPARISON")
    print(f"{'='*65}")

    for verse_id, group in sorted(comparisons.items(), key=lambda x: x[0]):
        print(f"\n  {verse_id} ({group[0].get('date', '?')})")
        print(f"  {'─'*60}")
        print(f"  {'Version':>8s}  {'Platform':>10s}  {'Views':>7s}  {'Eng%':>6s}  {'Shares':>7s}  {'Ret%':>5s}  {'Strategy'}")
        print(f"  {'─'*60}")

        # Sort by engagement rate descending
        sorted_group = sorted(group, key=lambda e: e.get("engagementRate") or 0, reverse=True)
        best_rate = sorted_group[0].get("engagementRate") or 0

        for e in sorted_group:
            v = f"v{e.get('version', '?')}"
            plat = e.get("platform", "?")[:10]
            views = f"{e.get('views', 0):,}"
            rate = f"{e['engagementRate']:.1f}%" if e.get("engagementRate") is not None else "..."
            shares = f"{e.get('shares', 0):,}" if e.get("shares") is not None else "..."
            ret = f"{e['retentionFull']:.0f}%" if e.get("retentionFull") is not None else "..."
            strat = e.get("hookStrategy", "") or ""
            marker = " *" if e.get("engagementRate") == best_rate and len(sorted_group) > 1 else ""
            print(f"  {v:>8s}  {plat:>10s}  {views:>7s}  {rate:>6s}  {shares:>7s}  {ret:>5s}  {strat}{marker}")

        if len(sorted_group) >= 2:
            top = sorted_group[0]
            runner = sorted_group[1]
            if top.get("engagementRate") and runner.get("engagementRate"):
                diff = top["engagementRate"] - runner["engagementRate"]
                print(f"  Winner: v{top['version']} (+{diff:.1f}% engagement)")

    print(f"\n{'='*65}")
    print(f"  * = best performing version")
    print(f"{'='*65}")


def show_report(top_n: int = 20) -> None:
    """Show performance summary and insights (legacy)."""
    entries = load_log()

    if not entries:
        print("[LOG] No entries yet. Post a reel and log it first.")
        return

    print(f"\n{'='*70}")
    print(f"  PERFORMANCE LOG -- {len(entries)} posts tracked")
    print(f"{'='*70}")

    # Posts with engagement data
    with_data = [e for e in entries if e.get("shares") is not None]

    if with_data:
        # Sort by shares (best engagement signal)
        by_shares = sorted(with_data, key=lambda e: e.get("shares", 0), reverse=True)

        hook_key = "hookQuestion" if "hookQuestion" in by_shares[0] else "hook"
        structure_key = "reelStructure" if "reelStructure" in by_shares[0] else "reel_structure"
        verse_key = "verseId" if "verseId" in by_shares[0] else "verse_id"

        print(f"\n  TOP {min(top_n, len(by_shares))} BY SHARES:")
        for i, e in enumerate(by_shares[:top_n]):
            print(f"    {i+1}. {e.get(verse_key, '')} v{e['version']} -- "
                  f"{e.get('shares',0)} shares, {e.get('views',0)} views, "
                  f"{e.get('likes',0)} likes")
            hook = e.get(hook_key, "")
            if hook:
                print(f"       Hook: {hook[:60]}...")
            # Retention data if available
            ret_parts = []
            if e.get("retention3s") is not None:
                ret_parts.append(f"3s:{e['retention3s']:.0f}%")
            if e.get("retentionHalf") is not None:
                ret_parts.append(f"half:{e['retentionHalf']:.0f}%")
            if e.get("retentionFull") is not None:
                ret_parts.append(f"full:{e['retentionFull']:.0f}%")
            if ret_parts:
                drop = f"  drop:{e['dropOffSlide']}" if e.get("dropOffSlide") else ""
                print(f"       Retention: {', '.join(ret_parts)}{drop}")

        # Structure performance
        structures: dict[str, dict] = {}
        for e in with_data:
            s = e.get(structure_key, "unknown")
            if s not in structures:
                structures[s] = {"count": 0, "total_shares": 0, "total_views": 0}
            structures[s]["count"] += 1
            structures[s]["total_shares"] += e.get("shares", 0)
            structures[s]["total_views"] += e.get("views", 0)

        print(f"\n  BY REEL STRUCTURE:")
        for s, data in sorted(structures.items(), key=lambda x: x[1]["total_shares"] / max(x[1]["count"], 1), reverse=True):
            avg_shares = data["total_shares"] / data["count"]
            avg_views = data["total_views"] / data["count"]
            print(f"    {s:20s} -- {data['count']} posts, avg {avg_shares:.0f} shares, avg {avg_views:.0f} views")

        # Theme performance
        themes: dict[str, dict] = {}
        for e in with_data:
            t = e.get("theme", "unknown")
            if t not in themes:
                themes[t] = {"count": 0, "total_shares": 0}
            themes[t]["count"] += 1
            themes[t]["total_shares"] += e.get("shares", 0)

        print(f"\n  BY THEME:")
        for t, data in sorted(themes.items(), key=lambda x: x[1]["total_shares"] / max(x[1]["count"], 1), reverse=True):
            avg = data["total_shares"] / data["count"]
            print(f"    {t:12s} -- {data['count']} posts, avg {avg:.0f} shares")

    # Recent posts (always show)
    verse_key_r = "verseId" if entries[0].get("verseId") else "verse_id"
    print(f"\n  RECENT POSTS:")
    for e in entries[-10:]:
        metrics = ""
        if e.get("shares") is not None:
            metrics = f" | {e.get('views',0)} views, {e.get('shares',0)} shares"
        else:
            metrics = " | (no engagement data yet)"
        ret_str = ""
        if e.get("retentionFull") is not None:
            ret_str = f" | ret:{e['retentionFull']:.0f}%"
            if e.get("dropOffSlide"):
                ret_str += f" drop:{e['dropOffSlide']}"
        print(f"    {e['date']} {e.get(verse_key_r,''):8s} v{e['version']} [{e.get('platform','ig')}]{metrics}{ret_str}")

    print(f"\n{'='*70}")

    # Pending updates
    pending = [e for e in entries if e.get("shares") is None]
    if pending:
        print(f"\n  {len(pending)} posts awaiting engagement data. Update with:")
        for e in pending[-5:]:
            print(f"    python3 scripts/log_performance.py --update --date {e['date']} --views N --likes N --saves N --shares N --comments N")


def main():
    parser = argparse.ArgumentParser(
        description="Track reel performance",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Log a post:
    python3 scripts/log_performance.py --version 3

  Quick log (auto-fills from version JSON):
    python3 scripts/log_performance.py --quick --version 3

  Add engagement metrics (most recent post):
    python3 scripts/log_performance.py --update --views 1200 --likes 45 --saves 23 --shares 8 --comments 12

  Add metrics to a specific date:
    python3 scripts/log_performance.py --update --date 2026-04-10 --views 900 --likes 40

  Add retention curve data:
    python3 scripts/log_performance.py --update --retention-3s 78 --retention-half 52 --retention-full 31 --drop-off-slide commentary

  Dashboard:
    python3 scripts/log_performance.py --summary
""",
    )
    parser.add_argument("--version", type=int, help="Log that version N was posted [legacy date layout]")
    parser.add_argument("--chapter", type=int, help="Gita chapter number (new verse-based layout)")
    parser.add_argument("--verse", type=int, help="Gita verse number (new verse-based layout)")
    parser.add_argument("--angle", type=str, help="Angle slug to log (new verse-based layout)")
    parser.add_argument("--platform", default="instagram", help="Platform (instagram, youtube)")
    parser.add_argument("--quick", action="store_true", help="Quick mode: auto-fill from version/angle JSON, confirm")

    parser.add_argument("--update", action="store_true", help="Update metrics for most recent entry (or --date)")
    parser.add_argument("--date", help="Target date for --update (YYYY-MM-DD)")
    parser.add_argument("--views", type=int, help="View count")
    parser.add_argument("--likes", type=int, help="Like count")
    parser.add_argument("--comments", type=int, help="Comment count")
    parser.add_argument("--shares", type=int, help="Share count")
    parser.add_argument("--saves", type=int, help="Save count")
    parser.add_argument("--completion-rate", type=float, dest="completionRate", help="Completion rate (0-100)")
    parser.add_argument("--retention-3s", type=float, dest="retention3s", help="Retention at 3 seconds (0-100)")
    parser.add_argument("--retention-half", type=float, dest="retentionHalf", help="Retention at halfway point (0-100)")
    parser.add_argument("--retention-full", type=float, dest="retentionFull", help="Retention at end of reel (0-100)")
    parser.add_argument("--drop-off-slide", dest="dropOffSlide", help="Slide type where most viewers dropped off (e.g., english, commentary)")

    parser.add_argument("--summary", action="store_true", help="Show performance dashboard")
    parser.add_argument("--compare", action="store_true", help="Compare versions of the same verse side-by-side")
    parser.add_argument("--report", action="store_true", help="Show detailed performance report")
    parser.add_argument("--top", type=int, default=20, help="Number of top posts to show in --report")

    args = parser.parse_args()

    if args.summary:
        show_summary()
    elif args.compare:
        compare_versions(args.date)
    elif args.report:
        show_report(args.top)
    elif args.update:
        metrics = {}
        if args.views is not None:
            metrics["views"] = args.views
        if args.likes is not None:
            metrics["likes"] = args.likes
        if args.comments is not None:
            metrics["comments"] = args.comments
        if args.shares is not None:
            metrics["shares"] = args.shares
        if args.saves is not None:
            metrics["saves"] = args.saves
        if args.completionRate is not None:
            metrics["completionRate"] = args.completionRate
        if args.retention3s is not None:
            metrics["retention3s"] = args.retention3s
        if args.retentionHalf is not None:
            metrics["retentionHalf"] = args.retentionHalf
        if args.retentionFull is not None:
            metrics["retentionFull"] = args.retentionFull
        if args.dropOffSlide is not None:
            metrics["dropOffSlide"] = args.dropOffSlide
        if not metrics:
            print("[ERROR] --update requires at least one metric (--views, --likes, --retention-3s, etc.)")
            sys.exit(1)
        update_metrics(args.date, **metrics)
    elif (args.chapter is not None and args.verse is not None and args.angle) and args.quick:
        quick_log(chapter=args.chapter, verse_num=args.verse,
                  angle=args.angle, platform=args.platform)
    elif args.chapter is not None and args.verse is not None and args.angle:
        log_post(chapter=args.chapter, verse_num=args.verse,
                 angle=args.angle, platform=args.platform)
    elif args.version and args.quick:
        quick_log(version=args.version, platform=args.platform)
    elif args.version:
        log_post(version=args.version, platform=args.platform)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
