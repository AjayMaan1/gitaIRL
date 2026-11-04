#!/usr/bin/env python3
"""
Creation history tracker for the Gita IRL pipeline.

Tracks which verse + angle combinations have been created to avoid
generating duplicate content. The pipeline checks this before generating
text variants and records new creations after content is finalized.

Usage:
    from creation_history import (
        get_created_angle_slugs,
        has_been_created,
        record_creation,
        remove_creation,
    )

CLI:
    python3 scripts/creation_history.py                    # show all history
    python3 scripts/creation_history.py --chapter 2 --verse 3  # show history for BG 2.3
    python3 scripts/creation_history.py --clear             # clear all history
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import os
# GITA_HISTORY_PATH lets tests / side-by-side runs keep history out of the repo data dir
HISTORY_PATH = Path(os.environ.get("GITA_HISTORY_PATH", Path(__file__).resolve().parent / "data" / "creation-history.json"))


def load_history() -> dict:
    """Load creation history from disk."""
    if not HISTORY_PATH.exists():
        return {"creations": [], "lastUpdated": None}
    with open(HISTORY_PATH) as f:
        return json.load(f)


def save_history(history: dict) -> None:
    """Save creation history to disk."""
    history["lastUpdated"] = datetime.now().isoformat()
    with open(HISTORY_PATH, "w") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)
        f.write("\n")


def get_created_angles(chapter: int, verse: int) -> list[dict]:
    """Get all creation records for a specific verse."""
    history = load_history()
    return [
        c for c in history["creations"]
        if c["chapter"] == chapter and c["verseNumber"] == verse
    ]


def get_created_angle_slugs(chapter: int, verse: int) -> set[str]:
    """Get set of angle slugs already created for a verse."""
    return {c["angleSlug"] for c in get_created_angles(chapter, verse)}


def has_been_created(chapter: int, verse: int, angle_slug: str) -> bool:
    """Check if a specific verse + angle has been created before."""
    return angle_slug in get_created_angle_slugs(chapter, verse)


def record_creation(
    chapter: int,
    verse: int,
    angle_slug: str,
    strategy: str = "",
    hook_type: str = "",
    hook_text: str = "",
) -> None:
    """Record a new creation in the history."""
    history = load_history()

    record = {
        "verse": f"BG{chapter}.{verse}",
        "chapter": chapter,
        "verseNumber": verse,
        "angleSlug": angle_slug,
        "strategy": strategy,
        "hookType": hook_type,
        "hookText": hook_text,
        "date": datetime.now().strftime("%Y-%m-%d"),
    }

    history["creations"].append(record)
    save_history(history)


def record_creations_batch(
    chapter: int,
    verse: int,
    angles: list[dict],
) -> None:
    """Record multiple creations at once (avoids repeated file I/O).

    Each dict in angles should have: angleSlug, and optionally
    strategy, hookType, hookText.
    """
    history = load_history()
    today = datetime.now().strftime("%Y-%m-%d")

    for angle in angles:
        record = {
            "verse": f"BG{chapter}.{verse}",
            "chapter": chapter,
            "verseNumber": verse,
            "angleSlug": angle["angleSlug"],
            "strategy": angle.get("strategy", ""),
            "hookType": angle.get("hookType", ""),
            "hookText": angle.get("hookText", ""),
            "date": today,
        }
        history["creations"].append(record)

    save_history(history)


def remove_creation(chapter: int, verse: int, angle_slug: str) -> bool:
    """Remove a creation record (for force recreate). Returns True if found."""
    history = load_history()
    before = len(history["creations"])
    history["creations"] = [
        c for c in history["creations"]
        if not (c["chapter"] == chapter and c["verseNumber"] == verse and c["angleSlug"] == angle_slug)
    ]
    if len(history["creations"]) < before:
        save_history(history)
        return True
    return False


def clear_history() -> None:
    """Clear all creation history."""
    save_history({"creations": [], "lastUpdated": None})


def main():
    import argparse

    parser = argparse.ArgumentParser(description="View or manage creation history")
    parser.add_argument("--chapter", type=int, help="Filter by chapter")
    parser.add_argument("--verse", type=int, help="Filter by verse")
    parser.add_argument("--clear", action="store_true", help="Clear all history")
    args = parser.parse_args()

    if args.clear:
        clear_history()
        print("Creation history cleared.")
        return

    history = load_history()
    creations = history["creations"]

    if args.chapter and args.verse:
        creations = [
            c for c in creations
            if c["chapter"] == args.chapter and c["verseNumber"] == args.verse
        ]
        label = f"BG {args.chapter}.{args.verse}"
    else:
        label = "all verses"

    if not creations:
        print(f"No creation history for {label}.")
        return

    print(f"Creation history for {label} ({len(creations)} entries):")
    print(f"{'='*60}")
    for c in creations:
        print(f"  {c['verse']} | {c['angleSlug']:<22} | {c.get('strategy', ''):>10} | {c['date']}")
        if c.get("hookText"):
            print(f"    hook: {c['hookText'][:70]}")
    print(f"{'='*60}")
    print(f"Last updated: {history.get('lastUpdated', 'never')}")


if __name__ == "__main__":
    main()
