#!/usr/bin/env python3
"""
Migrate existing output directories from date-based to verse-based layout.

FROM: output/YYYY-MM-DD/gita_verse_v{N}.json  (+ gita-irl-v{N}-final.mp4, etc.)
TO:   output/{chapter}/{verse}/{angle}/gita_verse.json  (+ gita-irl-final.mp4, etc.)

The migration:
  1. Reads text-variants.json to map version numbers -> angle names
  2. Creates output/{chapter}/{verse}/ with shared files (base JSON, captions, etc.)
  3. Creates output/{chapter}/{verse}/{angle}/ for each selected version
  4. Copies version-specific assets into the angle folder (dropping version suffix)
  5. Preserves the original date folder as output/_legacy/YYYY-MM-DD/

Usage:
    python3 scripts/migrate_output_structure.py                    # migrate today
    python3 scripts/migrate_output_structure.py --date 2026-04-13  # specific date
    python3 scripts/migrate_output_structure.py --all              # all date dirs
    python3 scripts/migrate_output_structure.py --dry-run          # show plan
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import (
    normalize_angle,
    verse_dir,
    ensure_verse_dir,
    ensure_angle_dir,
    is_legacy_dir,
    OUTPUT_DIR,
)


def discover_date_dirs() -> list[Path]:
    """Find all date-based output directories."""
    dirs = []
    if not OUTPUT_DIR.exists():
        return dirs
    for child in sorted(OUTPUT_DIR.iterdir()):
        if child.is_dir() and is_legacy_dir(child):
            dirs.append(child)
    return dirs


def get_version_to_angle_map(date_dir: Path) -> dict[int, str]:
    """
    Map version numbers to angle slugs from text-variants.json.

    Returns {1: "modern-life", 2: "relationships", ...} based on
    which variants were selected (matching version JSONs that exist).
    """
    variants_file = date_dir / "text-variants.json"
    if not variants_file.exists():
        return {}

    with open(variants_file) as f:
        data = json.load(f)

    variants = data.get("variants", [])
    variant_map = {v["id"]: v for v in variants}

    mapping = {}
    for i in range(1, 20):
        version_json = date_dir / f"gita_verse_v{i}.json"
        if not version_json.exists():
            continue

        # Try to find the original variant ID
        with open(version_json) as f:
            vdata = json.load(f)

        # The version JSON should have originalVariantId or angle
        orig_id = vdata.get("originalVariantId", "")
        angle = vdata.get("angle", "")

        if angle:
            mapping[i] = normalize_angle(angle)
        elif orig_id and orig_id in variant_map:
            mapping[i] = normalize_angle(variant_map[orig_id].get("angle", f"variant-{i}"))
        else:
            # Fallback: use version number as angle
            mapping[i] = f"variant-{i}"

    return mapping


def migrate_date_dir(date_dir: Path, dry_run: bool = False) -> bool:
    """
    Migrate a single date directory to the new layout.

    Returns True on success.
    """
    print(f"\nMigrating: {date_dir.name}")

    # Read base verse data for chapter/verse
    base_json = date_dir / "gita_verse.json"
    if not base_json.exists():
        # Try latest
        for f in date_dir.glob("gita_verse_v*.json"):
            base_json = f
            break

    if not base_json.exists():
        print(f"  SKIP: No gita_verse JSON found in {date_dir}")
        return False

    with open(base_json) as f:
        data = json.load(f)

    chapter = data.get("chapter")
    verse_num = data.get("verse")

    if not chapter or not verse_num:
        print(f"  SKIP: Missing chapter/verse in {base_json.name}")
        return False

    print(f"  Verse: BG {chapter}.{verse_num}")

    # Get version -> angle mapping
    mapping = get_version_to_angle_map(date_dir)
    if not mapping:
        # No versions, just copy base file
        print(f"  No version JSONs found, copying base data only")
        if not dry_run:
            vdir = ensure_verse_dir(chapter, verse_num)
            shutil.copy2(date_dir / "gita_verse.json", vdir / "gita_verse.json")
        return True

    print(f"  Versions: {mapping}")

    if dry_run:
        print(f"  Would create: output/{chapter}/{verse_num}/")
        for v, angle in mapping.items():
            print(f"    {angle}/  (from v{v})")
        return True

    # Create verse directory and copy shared files
    vdir = ensure_verse_dir(chapter, verse_num)

    shared_files = [
        "gita_verse.json",
        "text-variants.json",
        "image-prompts.json",
        "image-prompts.md",
        "instagram-captions.md",
        "variants-review.md",
        "reference-picks.json",
        "version-summary.md",
    ]

    for fname in shared_files:
        src = date_dir / fname
        if src.exists():
            shutil.copy2(src, vdir / fname)

    # Copy logs
    src_logs = date_dir / "logs"
    if src_logs.is_dir():
        dst_logs = vdir / "logs"
        if dst_logs.exists():
            shutil.rmtree(dst_logs)
        shutil.copytree(src_logs, dst_logs)

    # Migrate each version to its angle directory
    for v, angle in mapping.items():
        print(f"  v{v} -> {angle}/")
        adir = ensure_angle_dir(chapter, verse_num, angle)

        # Copy version JSON (renamed to gita_verse.json)
        src_json = date_dir / f"gita_verse_v{v}.json"
        if src_json.exists():
            shutil.copy2(src_json, adir / "gita_verse.json")

        # Copy version-specific prompts
        for suffix in [f"-v{v}", f"-{v}"]:
            for ext in [".json", ".md"]:
                src = date_dir / f"image-prompts{suffix}{ext}"
                if src.exists():
                    shutil.copy2(src, adir / f"image-prompts{ext}")

        # Copy rendered assets (drop version suffix)
        asset_map = {
            f"gita-irl-v{v}-final.mp4": "gita-irl-final.mp4",
            f"gita-story-v{v}.png": "gita-story.png",
            f"gita-story-teaser-v{v}.png": "gita-story-teaser.png",
            f"cover-v{v}.png": "cover.png",
        }

        for src_name, dst_name in asset_map.items():
            src = date_dir / src_name
            if src.exists():
                shutil.copy2(src, adir / dst_name)

        # Copy carousel slides
        for s in range(1, 6):
            src = date_dir / f"carousel-v{v}-slide-{s}.png"
            if src.exists():
                shutil.copy2(src, adir / f"carousel-slide-{s}.png")

    # Copy shared images directory
    src_images = date_dir / "images"
    if src_images.is_dir():
        # Copy to first angle's images dir (they're shared in legacy layout)
        for v, angle in mapping.items():
            dst_images = vdir / angle / "images"
            dst_images.mkdir(exist_ok=True)
            for img in src_images.iterdir():
                if img.is_file():
                    shutil.copy2(img, dst_images / img.name)

    # Move original to _legacy
    legacy_backup = OUTPUT_DIR / "_legacy" / date_dir.name
    legacy_backup.parent.mkdir(parents=True, exist_ok=True)
    if legacy_backup.exists():
        shutil.rmtree(legacy_backup)
    shutil.move(str(date_dir), str(legacy_backup))
    print(f"  Original preserved at: output/_legacy/{date_dir.name}/")

    return True


def main():
    parser = argparse.ArgumentParser(description="Migrate output directories to verse-based layout")
    parser.add_argument("--date", type=str, help="Specific date to migrate (YYYY-MM-DD)")
    parser.add_argument("--all", action="store_true", help="Migrate all date directories")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done")
    args = parser.parse_args()

    if args.all:
        dirs = discover_date_dirs()
        if not dirs:
            print("No date-based output directories found.")
            return
        print(f"Found {len(dirs)} date directories to migrate:")
        for d in dirs:
            print(f"  {d.name}")
    elif args.date:
        date_dir = OUTPUT_DIR / args.date
        if not date_dir.exists():
            print(f"Directory not found: {date_dir}")
            sys.exit(1)
        dirs = [date_dir]
    else:
        # Default: today
        from datetime import date
        today_dir = OUTPUT_DIR / date.today().isoformat()
        if not today_dir.exists():
            print(f"No output directory for today: {today_dir}")
            sys.exit(1)
        dirs = [today_dir]

    if args.dry_run:
        print("\n[DRY RUN] No files will be moved.\n")

    success = 0
    skipped = 0
    for d in dirs:
        if migrate_date_dir(d, dry_run=args.dry_run):
            success += 1
        else:
            skipped += 1

    print(f"\nDone: {success} migrated, {skipped} skipped")


if __name__ == "__main__":
    main()
