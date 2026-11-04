#!/usr/bin/env python3
"""
Central path resolver for the Gita IRL pipeline.

All scripts should import from here instead of building paths manually.
This module defines the canonical output structure:

    output/{chapter}/{verse}/              ← verse-level shared files
    output/{chapter}/{verse}/{angle}/      ← angle-specific content + renders
    output/{chapter}/{verse}/{angle}/images/  ← generated images per angle

Angle names are slugified: "Career/Professional" -> "career-professional"
"""

import json
import os
import re
from pathlib import Path
from typing import List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# GITA_OUTPUT_DIR lets tests and side-by-side runs redirect all artifacts.
OUTPUT_DIR = Path(os.environ.get("GITA_OUTPUT_DIR", PROJECT_ROOT / "output")).resolve()
LATEST_VERSE_FILE = OUTPUT_DIR / "latest_gita_verse.json"


def normalize_angle(name: str) -> str:
    """
    Convert a display angle name to a filesystem-safe slug.

    "Career/Professional" -> "career-professional"
    "Self-Awareness"      -> "self-awareness"
    "Short-Form"          -> "short-form"
    "Modern Life"         -> "modern-life"
    """
    s = name.strip().lower()
    s = s.replace("/", "-")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s


def display_angle(slug: str) -> str:
    """
    Convert a slug back to a display name (title case, best effort).

    "career-professional" -> "Career Professional"
    "self-awareness"      -> "Self Awareness"
    """
    return slug.replace("-", " ").title()


def verse_dir(chapter: int, verse: int) -> Path:
    """Root directory for a verse: output/{chapter}/{verse}/"""
    return OUTPUT_DIR / str(chapter) / str(verse)


def angle_dir(chapter: int, verse: int, angle: str) -> Path:
    """Directory for a specific angle: output/{chapter}/{verse}/{angle}/"""
    return verse_dir(chapter, verse) / normalize_angle(angle)


def base_json(chapter: int, verse: int) -> Path:
    """Shared base verse JSON: output/{chapter}/{verse}/gita_verse.json"""
    return verse_dir(chapter, verse) / "gita_verse.json"


def angle_json(chapter: int, verse: int, angle: str) -> Path:
    """Angle-specific merged JSON: output/{chapter}/{verse}/{angle}/gita_verse.json"""
    return angle_dir(chapter, verse, angle) / "gita_verse.json"


def angle_asset(chapter: int, verse: int, angle: str, name: str) -> Path:
    """
    Named asset inside an angle directory.

    angle_asset(2, 13, "career", "gita-irl-final.mp4")
    -> output/2/13/career-professional/gita-irl-final.mp4
    """
    return angle_dir(chapter, verse, angle) / name


def images_dir(chapter: int, verse: int, angle: str) -> Path:
    """Image directory for an angle: output/{chapter}/{verse}/{angle}/images/"""
    return angle_dir(chapter, verse, angle) / "images"


def logs_dir(chapter: int, verse: int) -> Path:
    """Logs directory at verse level: output/{chapter}/{verse}/logs/"""
    return verse_dir(chapter, verse) / "logs"


def text_variants_path(chapter: int, verse: int) -> Path:
    """Text variants JSON: output/{chapter}/{verse}/text-variants.json"""
    return verse_dir(chapter, verse) / "text-variants.json"


def image_prompts_path(chapter: int, verse: int) -> Path:
    """Image prompts JSON: output/{chapter}/{verse}/image-prompts.json"""
    return verse_dir(chapter, verse) / "image-prompts.json"


def captions_path(chapter: int, verse: int) -> Path:
    """Instagram captions: output/{chapter}/{verse}/instagram-captions.md"""
    return verse_dir(chapter, verse) / "instagram-captions.md"


def variants_review_path(chapter: int, verse: int) -> Path:
    """Panel review markdown: output/{chapter}/{verse}/variants-review.md"""
    return verse_dir(chapter, verse) / "variants-review.md"


# ---------------------------------------------------------------------------
# Discovery helpers
# ---------------------------------------------------------------------------

def list_angles(chapter: int, verse: int) -> List[str]:
    """
    Discover angle subdirectories that contain a gita_verse.json.

    Returns normalized angle slugs sorted alphabetically.
    """
    vdir = verse_dir(chapter, verse)
    if not vdir.is_dir():
        return []

    angles = []
    for child in sorted(vdir.iterdir()):
        if child.is_dir() and (child / "gita_verse.json").exists():
            angles.append(child.name)
    return angles


def current_verse() -> Optional[Tuple[int, int]]:
    """
    Read chapter and verse from output/latest_gita_verse.json.

    Returns (chapter, verse) or None if the file doesn't exist.
    """
    if not LATEST_VERSE_FILE.exists():
        return None
    try:
        with open(LATEST_VERSE_FILE) as f:
            data = json.load(f)
        ch = data.get("chapter")
        vs = data.get("verse")
        if ch is not None and vs is not None:
            return (int(ch), int(vs))
    except (json.JSONDecodeError, IOError, ValueError):
        pass
    return None


def current_verse_dir() -> Optional[Path]:
    """Convenience: verse_dir for the current verse, or None."""
    cv = current_verse()
    if cv is None:
        return None
    return verse_dir(*cv)


# ---------------------------------------------------------------------------
# Legacy compatibility
# ---------------------------------------------------------------------------

def legacy_date_dir(date_str: str) -> Path:
    """Old-style date directory: output/YYYY-MM-DD/"""
    return OUTPUT_DIR / date_str


def is_legacy_dir(path: Path) -> bool:
    """Check if a path looks like a legacy date-based output directory."""
    return bool(re.match(r"\d{4}-\d{2}-\d{2}$", path.name))


# ---------------------------------------------------------------------------
# Ensure directories exist
# ---------------------------------------------------------------------------

def ensure_verse_dir(chapter: int, verse: int) -> Path:
    """Create and return the verse directory."""
    d = verse_dir(chapter, verse)
    d.mkdir(parents=True, exist_ok=True)
    return d


def ensure_angle_dir(chapter: int, verse: int, angle: str) -> Path:
    """Create and return the angle directory (and images subdir)."""
    d = angle_dir(chapter, verse, angle)
    d.mkdir(parents=True, exist_ok=True)
    (d / "images").mkdir(exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# CLI test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    cv = current_verse()
    if cv:
        ch, vs = cv
        print(f"Current verse: BG {ch}.{vs}")
        print(f"  verse_dir:    {verse_dir(ch, vs)}")
        print(f"  base_json:    {base_json(ch, vs)}")

        angles = list_angles(ch, vs)
        if angles:
            print(f"  angles:       {angles}")
            for a in angles:
                print(f"    {a}/")
                print(f"      json:   {angle_json(ch, vs, a)}")
                print(f"      images: {images_dir(ch, vs, a)}")
        else:
            print("  (no angle folders yet)")
    else:
        print("No current verse found in latest_gita_verse.json")

    # Show normalization examples
    print("\nAngle normalization:")
    for name in ["Career/Professional", "Self-Awareness", "Short-Form",
                 "Modern Life", "Relationships", "Psychology"]:
        print(f"  {name:25s} -> {normalize_angle(name)}")
