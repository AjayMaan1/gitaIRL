#!/usr/bin/env python3
"""
Shared utilities for version/angle detection across the pipeline.

Supports two directory layouts:
  NEW:    output/{chapter}/{verse}/{angle}/gita_verse.json
  LEGACY: output/YYYY-MM-DD/gita_verse_v{N}.json

All scripts should use get_active_angles() (new) or get_active_versions() (legacy compat).
"""

import json
import sys
from pathlib import Path
from typing import List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# Import from the canonical path module
from output_paths import (
    normalize_angle,
    list_angles as _list_angles_from_paths,
    current_verse,
    verse_dir,
)


# ---------------------------------------------------------------------------
# New: angle-based detection (output/{chapter}/{verse}/{angle}/)
# ---------------------------------------------------------------------------

def get_active_angles(chapter: int, verse: int) -> List[str]:
    """
    Get list of active angle slugs for a verse.

    Scans output/{chapter}/{verse}/ for subdirectories containing gita_verse.json.

    Args:
        chapter: Chapter number
        verse: Verse number

    Returns:
        Sorted list of angle slugs (e.g., ["career-professional", "relationships"])
    """
    return _list_angles_from_paths(chapter, verse)


def get_active_angles_from_dir(verse_directory: Path) -> List[str]:
    """
    Get active angle slugs from a verse directory path.

    Useful when you already have the directory path and don't want to
    extract chapter/verse numbers.
    """
    if not verse_directory.is_dir():
        return []

    angles = []
    for child in sorted(verse_directory.iterdir()):
        if child.is_dir() and (child / "gita_verse.json").exists():
            angles.append(child.name)
    return angles


def detect_angles_from_text_variants(verse_directory: Path) -> List[str]:
    """
    Detect angle slugs from text-variants.json.

    Source of truth after Step 3 (text variant generation).

    Args:
        verse_directory: Directory containing text-variants.json

    Returns:
        List of normalized angle slugs
    """
    variants_file = verse_directory / "text-variants.json"
    if not variants_file.exists():
        return []

    try:
        with open(variants_file) as f:
            data = json.load(f)
        variants = data.get("variants", [])

        angles = []
        for v in variants:
            angle = v.get("angle", "")
            if angle:
                angles.append(normalize_angle(angle))
        return sorted(set(angles))
    except (json.JSONDecodeError, IOError):
        return []


# ---------------------------------------------------------------------------
# Legacy: version-number detection (output/YYYY-MM-DD/gita_verse_v{N}.json)
# ---------------------------------------------------------------------------

def detect_versions_from_text_variants(date_dir: Path) -> List[int]:
    """
    Detect version numbers from text-variants.json (legacy format).

    Args:
        date_dir: Output directory for the date (e.g., output/2026-04-13)

    Returns:
        List of version numbers extracted from variant IDs (e.g., [1, 5, 9, 12])
    """
    variants_file = date_dir / "text-variants.json"
    if not variants_file.exists():
        return []

    try:
        with open(variants_file) as f:
            data = json.load(f)
        variants = data.get("variants", [])

        version_nums = []
        for v in variants:
            vid = v.get("id", "")
            if vid.startswith("v"):
                try:
                    version_nums.append(int(vid[1:]))
                except ValueError:
                    pass

        return sorted(version_nums)
    except (json.JSONDecodeError, IOError):
        return []


def detect_versions_from_jsons(date_dir: Path, max_check: int = 13) -> List[int]:
    """
    Detect version numbers by checking for gita_verse_vN.json files (legacy).

    Args:
        date_dir: Output directory for the date
        max_check: Maximum version number to check (default 13)

    Returns:
        List of version numbers that exist (e.g., [1, 2, 3, 4])
    """
    versions = []
    for i in range(1, max_check + 1):
        json_path = date_dir / f"gita_verse_v{i}.json"
        if json_path.exists():
            versions.append(i)
        else:
            break
    return versions


def get_active_versions(date_dir: Path, fallback_max: int = 6) -> List[int]:
    """
    Get list of active version numbers for a given date directory (legacy compat).

    For new code, prefer get_active_angles(chapter, verse) instead.

    Priority:
    1. Check text-variants.json
    2. Fall back to detecting gita_verse_vN.json files
    3. If nothing found, return empty list

    Args:
        date_dir: Output directory (date-based or verse-based)
        fallback_max: Maximum version to check in fallback mode (default 6)

    Returns:
        List of version numbers (e.g., [1, 2] or [1, 5, 9])
    """
    versions = detect_versions_from_text_variants(date_dir)
    if versions:
        return versions

    versions = detect_versions_from_jsons(date_dir, max_check=fallback_max)
    if versions:
        return versions

    return []


def version_range_iterator(date_dir: Path, fallback_max: int = 6):
    """
    Iterator for version numbers that actually exist (legacy compat).

    For new code, prefer get_active_angles(chapter, verse) instead.
    """
    versions = get_active_versions(date_dir, fallback_max=fallback_max)
    return iter(versions)


if __name__ == "__main__":
    from datetime import date

    # Try new layout first
    cv = current_verse()
    if cv:
        ch, vs = cv
        angles = get_active_angles(ch, vs)
        if angles:
            print(f"Active angles for BG {ch}.{vs}: {angles}")
            for a in angles:
                vd = verse_dir(ch, vs)
                json_path = vd / a / "gita_verse.json"
                print(f"  {a}: {'exists' if json_path.exists() else 'missing'}")
            sys.exit(0)

    # Fall back to legacy date-based layout
    today = date.today().isoformat()
    today_dir = OUTPUT_DIR / today

    if today_dir.exists():
        versions = get_active_versions(today_dir)
        print(f"Active versions for {today} (legacy): {versions}")
        for v in versions:
            json_path = today_dir / f"gita_verse_v{v}.json"
            print(f"  v{v}: {json_path.name} ({'exists' if json_path.exists() else 'missing'})")
    else:
        print(f"No output directory found for today.")
