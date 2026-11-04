#!/usr/bin/env python3
"""
Pre-posting sanity check for Gita Daily reels.

Validates that all assets and metadata are ready before posting a specific
version to Instagram. Checks file existence, caption quality, hashtags,
pinned comment, hook consistency, hyphen rules, and audio silence.

Usage:
    python scripts/pre_post_check.py --version 3                    # check v3 for today
    python scripts/pre_post_check.py --version 3 --date 2026-04-11  # specific date
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from output_paths import verse_dir, angle_dir, current_verse, list_angles, legacy_date_dir, normalize_angle

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

MIN_VIDEO_SIZE_KB = 500
MIN_IMAGE_SIZE_KB = 50
INSTAGRAM_CAPTION_LIMIT = 2200
HASHTAG_MIN = 3
HASHTAG_MAX = 30

# Hyphen / dash patterns (project rule: no dashes ever)
HYPHEN_PATTERNS = [
    (r"\u2014", "em dash"),
    (r"\u2013", "en dash"),
    (r" - ", "spaced hyphen"),
]


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def check_json_exists(json_path: Path) -> tuple[bool, str]:
    """Check 1: Version JSON exists and is valid JSON."""
    if not json_path.exists():
        return False, f"Version JSON not found: {json_path.name}"
    try:
        with open(json_path) as f:
            json.load(f)
        return True, "Version JSON exists and is valid"
    except json.JSONDecodeError as e:
        return False, f"Version JSON is invalid: {e}"


def check_reel_exists(reel_path: Path) -> tuple[bool, str]:
    """Check 2: Reel video exists and file size > 500KB."""
    if not reel_path.exists():
        return False, f"Reel not found: {reel_path.name}"
    size_kb = reel_path.stat().st_size // 1024
    if size_kb < MIN_VIDEO_SIZE_KB:
        return False, f"Reel too small: {size_kb} KB (min {MIN_VIDEO_SIZE_KB} KB)"
    return True, f"Reel OK ({size_kb} KB)"


def check_story_exists(story_path: Path) -> tuple[bool, str]:
    """Check 3: Story image exists and file size > 50KB."""
    if not story_path.exists():
        return False, f"Story not found: {story_path.name}"
    size_kb = story_path.stat().st_size // 1024
    if size_kb < MIN_IMAGE_SIZE_KB:
        return False, f"Story too small: {size_kb} KB (min {MIN_IMAGE_SIZE_KB} KB)"
    return True, f"Story OK ({size_kb} KB)"


def check_teaser_exists(teaser_path: Path) -> tuple[bool, str]:
    """Check 4: Teaser story image exists and file size > 50KB."""
    if not teaser_path.exists():
        return False, f"Teaser not found: {teaser_path.name}"
    size_kb = teaser_path.stat().st_size // 1024
    if size_kb < MIN_IMAGE_SIZE_KB:
        return False, f"Teaser too small: {size_kb} KB (min {MIN_IMAGE_SIZE_KB} KB)"
    return True, f"Teaser OK ({size_kb} KB)"


def check_cover_exists(cover_path: Path) -> tuple[bool, str]:
    """Check 5: Cover image exists and file size > 50KB."""
    if not cover_path.exists():
        return False, f"Cover not found: {cover_path.name}"
    size_kb = cover_path.stat().st_size // 1024
    if size_kb < MIN_IMAGE_SIZE_KB:
        return False, f"Cover too small: {size_kb} KB (min {MIN_IMAGE_SIZE_KB} KB)"
    return True, f"Cover OK ({size_kb} KB)"


def check_caption_present(ig_data: dict) -> tuple[bool, str]:
    """Check 6: instagram.caption field exists."""
    caption = ig_data.get("caption")
    if not caption or not caption.strip():
        return False, "instagram.caption is missing or empty"
    return True, "Caption present"


def check_caption_length(ig_data: dict) -> tuple[bool, str]:
    """Check 7: Caption under 2200 chars (Instagram limit)."""
    caption = ig_data.get("caption", "")
    length = len(caption)
    if length > INSTAGRAM_CAPTION_LIMIT:
        return False, f"Caption too long: {length} chars (max {INSTAGRAM_CAPTION_LIMIT})"
    return True, f"Caption length OK ({length}/{INSTAGRAM_CAPTION_LIMIT} chars)"


def check_hashtags_present(ig_data: dict) -> tuple[bool, str]:
    """Check 8: instagram.hashtags is a non-empty list."""
    hashtags = ig_data.get("hashtags")
    if not hashtags or not isinstance(hashtags, list) or len(hashtags) == 0:
        return False, "instagram.hashtags is missing or empty"
    return True, f"Hashtags present ({len(hashtags)} tags)"


def check_hashtag_count(ig_data: dict) -> tuple[bool, str]:
    """Check 9: Between 3-30 hashtags."""
    hashtags = ig_data.get("hashtags", [])
    if not isinstance(hashtags, list):
        return False, "instagram.hashtags is not a list"
    count = len(hashtags)
    if count < HASHTAG_MIN:
        return False, f"Too few hashtags: {count} (min {HASHTAG_MIN})"
    if count > HASHTAG_MAX:
        return False, f"Too many hashtags: {count} (max {HASHTAG_MAX})"
    return True, f"Hashtag count OK ({count})"


def check_pinned_comment(ig_data: dict) -> tuple[bool, str]:
    """Check 10: instagram.pinnedComment exists and is non-empty."""
    pinned = ig_data.get("pinnedComment")
    if not pinned or not pinned.strip():
        return False, "instagram.pinnedComment is missing or empty"
    return True, f"Pinned comment OK"


def check_hook_consistency(verse_data: dict, ig_data: dict) -> tuple[bool, str]:
    """Check 11: hookQuestion in JSON matches the first line of the caption."""
    hook = verse_data.get("hookQuestion", "").strip()
    caption = ig_data.get("caption", "")
    first_line = caption.split("\n")[0].strip() if caption else ""

    if not hook:
        return False, "hookQuestion is missing from verse JSON"
    if not first_line:
        return False, "Caption has no first line to compare"
    if hook != first_line:
        return False, (
            f"Hook mismatch:\n"
            f"      hookQuestion: {hook}\n"
            f"      caption line 1: {first_line}"
        )
    return True, "Hook matches caption first line"


def check_no_hyphens(ig_data: dict) -> tuple[bool, str]:
    """Check 12: No em-dashes, en-dashes, or spaced hyphens in caption."""
    caption = ig_data.get("caption", "")
    found = []
    for pattern, name in HYPHEN_PATTERNS:
        if re.search(pattern, caption):
            found.append(name)
    if found:
        return False, f"Caption contains forbidden dashes: {', '.join(found)}"
    return True, "No hyphens/dashes in caption"


def check_video_silent(reel_path: Path) -> tuple[bool, str]:
    """Check 13: Use ffprobe to verify the MP4 has no audio track."""
    if not reel_path.exists():
        return False, "Cannot check audio: reel file missing"
    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet",
                "-select_streams", "a",
                "-show_entries", "stream=codec_type",
                "-of", "csv=p=0",
                str(reel_path),
            ],
            capture_output=True, text=True, timeout=10,
        )
        output = result.stdout.strip()
        if output:
            return False, f"Reel has audio track(s): {output}. Expected silent video."
        return True, "Reel is silent (no audio track)"
    except FileNotFoundError:
        return False, "ffprobe not found. Install ffmpeg to run this check."
    except subprocess.TimeoutExpired:
        return False, "ffprobe timed out checking audio streams"


def check_poll_story(ig_data: dict) -> tuple[str, str]:
    """Check 14 (warning only): Check if instagram.pollStory exists."""
    poll = ig_data.get("pollStory")
    if poll:
        return "warn", "Poll story data present"
    return "warn", "No pollStory found (optional, post without if not needed)"


def post_posting_reminders(version: int, date_str: str) -> None:
    """Show post-posting checklist after upload."""
    print(f"\n[POST-POSTING CHECK] v{version} for {date_str}")
    print("=" * 60)
    print("  IMMEDIATE (within 5 min of posting):")
    print("  [ ] Audio added? Open reel in Instagram, verify trending audio is attached")
    print("  [ ] Pinned comment posted under the reel?")
    print("  [ ] Teaser story posted? (link to reel)")
    print()
    print("  WITHIN 1 HOUR:")
    print("  [ ] Engagement session started? (15-20 min commenting on target accounts)")
    print("  [ ] Daily-life story posted? (2-3 hours after reel)")
    print()
    print("  IN 48 HOURS:")
    print(f"  [ ] Log metrics: python3 scripts/log_performance.py --update --date {date_str}")
    print("      (Instagram Insights has a 24-48h data delay)")
    print()
    print("  Set a reminder now for 48h from now to log performance data.")
    print("=" * 60)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_all_checks_verse(adir: Path) -> tuple[list, list, list]:
    """
    Run all pre-post checks for a verse-based angle directory.
    Asset filenames have no version suffix in the new layout.
    Returns (passes, fails, warnings).
    """
    passes: list[str] = []
    fails: list[str] = []
    warnings: list[str] = []

    # Resolve paths (no version suffix in new layout)
    json_path = adir / "gita_verse.json"
    reel_path = adir / "gita-irl-final.mp4"
    story_path = adir / "gita-story.png"
    teaser_path = adir / "gita-story-teaser.png"
    cover_path = adir / "cover.png"

    # --- File existence checks (1-5) ---
    for check_fn, path in [
        (check_json_exists, json_path),
        (check_reel_exists, reel_path),
        (check_story_exists, story_path),
        (check_teaser_exists, teaser_path),
        (check_cover_exists, cover_path),
    ]:
        passed, msg = check_fn(path)
        (passes if passed else fails).append(msg)

    # Load JSON for remaining checks
    verse_data: dict = {}
    ig_data: dict = {}
    try:
        with open(json_path) as f:
            verse_data = json.load(f)
        ig_data = verse_data.get("instagram", {})
    except (FileNotFoundError, json.JSONDecodeError):
        fails.append("Cannot run metadata checks: angle JSON missing or invalid")
        return passes, fails, warnings

    # --- Caption & metadata checks (6-12) ---
    for check_fn in [
        check_caption_present,
        check_caption_length,
        check_hashtags_present,
        check_hashtag_count,
        check_pinned_comment,
        check_no_hyphens,
    ]:
        passed, msg = check_fn(ig_data)
        (passes if passed else fails).append(msg)

    passed, msg = check_hook_consistency(verse_data, ig_data)
    (passes if passed else fails).append(msg)

    # --- Fidelity certificate (must match the rendered text) ---
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from fidelity import verify_certificate
        cert_ok, cert_msg = verify_certificate(adir)
        (passes if cert_ok else fails).append(f"QA certificate: {cert_msg}")
    except Exception as e:  # noqa: BLE001
        fails.append(f"QA certificate: could not verify ({e})")

    # --- Video check (13) ---
    passed, msg = check_video_silent(reel_path)
    (passes if passed else fails).append(msg)

    # --- Warning-only check (14) ---
    _, msg = check_poll_story(ig_data)
    warnings.append(msg)

    return passes, fails, warnings


def run_all_checks(today_dir: Path, version: int) -> tuple[list, list, list]:
    """
    Run all pre-post checks for a specific version (legacy date layout).
    Returns (passes, fails, warnings).
    """
    passes = []
    fails = []
    warnings = []

    # Resolve paths
    json_path = today_dir / f"gita_verse_v{version}.json"
    reel_path = today_dir / f"gita-irl-v{version}-final.mp4"
    story_path = today_dir / f"gita-story-v{version}.png"
    teaser_path = today_dir / f"gita-story-teaser-v{version}.png"
    cover_path = today_dir / f"cover-v{version}.png"

    # --- File existence checks (1-5) ---
    for check_fn, path in [
        (check_json_exists, json_path),
        (check_reel_exists, reel_path),
        (check_story_exists, story_path),
        (check_teaser_exists, teaser_path),
        (check_cover_exists, cover_path),
    ]:
        passed, msg = check_fn(path)
        (passes if passed else fails).append(msg)

    # Load JSON for remaining checks (bail early if JSON is missing/invalid)
    verse_data = {}
    ig_data = {}
    try:
        with open(json_path) as f:
            verse_data = json.load(f)
        ig_data = verse_data.get("instagram", {})
    except (FileNotFoundError, json.JSONDecodeError):
        fails.append("Cannot run metadata checks: version JSON missing or invalid")
        return passes, fails, warnings

    # --- Caption & metadata checks (6-12) ---
    for check_fn in [
        check_caption_present,
        check_caption_length,
        check_hashtags_present,
        check_hashtag_count,
        check_pinned_comment,
        check_no_hyphens,
    ]:
        passed, msg = check_fn(ig_data)
        (passes if passed else fails).append(msg)

    # Hook consistency (needs both verse_data and ig_data)
    passed, msg = check_hook_consistency(verse_data, ig_data)
    (passes if passed else fails).append(msg)

    # --- Fidelity certificate (must match the rendered text) ---
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from fidelity import verify_certificate
        cert_ok, cert_msg = verify_certificate(adir)
        (passes if cert_ok else fails).append(f"QA certificate: {cert_msg}")
    except Exception as e:  # noqa: BLE001
        fails.append(f"QA certificate: could not verify ({e})")

    # --- Video check (13) ---
    passed, msg = check_video_silent(reel_path)
    (passes if passed else fails).append(msg)

    # --- Warning-only check (14) ---
    _, msg = check_poll_story(ig_data)
    warnings.append(msg)

    return passes, fails, warnings


def print_results(version: int, date_str: str, passes: list, fails: list, warnings: list):
    """Print formatted results."""
    total = len(passes) + len(fails)

    print(f"\n[PRE-POST CHECK] v{version} for {date_str}")
    print("=" * 60)

    if passes:
        for msg in passes:
            print(f"  [PASS] {msg}")

    if fails:
        for msg in fails:
            print(f"  [FAIL] {msg}")

    if warnings:
        print()
        for msg in warnings:
            print(f"  [WARN] {msg}")

    print()
    print("=" * 60)
    if fails:
        print(f"  RESULT: {len(fails)} FAILED, {len(passes)}/{total} passed, {len(warnings)} warnings")
        print(f"  Fix the failures above before posting v{version}.")
    elif warnings:
        print(f"  RESULT: ALL {len(passes)} CHECKS PASSED ({len(warnings)} warnings)")
        print(f"  v{version} is ready to post.")
    else:
        print(f"  RESULT: ALL {len(passes)} CHECKS PASSED")
        print(f"  v{version} is ready to post.")
    print("=" * 60)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def print_results_verse(angle_slug: str, chapter: int, verse: int,
                        passes: list, fails: list, warnings: list):
    """Print formatted results for a verse-based angle."""
    total = len(passes) + len(fails)
    label = f"BG {chapter}.{verse} / {angle_slug}"

    print(f"\n[PRE-POST CHECK] {label}")
    print("=" * 60)

    if passes:
        for msg in passes:
            print(f"  [PASS] {msg}")

    if fails:
        for msg in fails:
            print(f"  [FAIL] {msg}")

    if warnings:
        print()
        for msg in warnings:
            print(f"  [WARN] {msg}")

    print()
    print("=" * 60)
    if fails:
        print(f"  RESULT: {len(fails)} FAILED, {len(passes)}/{total} passed, {len(warnings)} warnings")
        print(f"  Fix the failures above before posting {label}.")
    elif warnings:
        print(f"  RESULT: ALL {len(passes)} CHECKS PASSED ({len(warnings)} warnings)")
        print(f"  {label} is ready to post.")
    else:
        print(f"  RESULT: ALL {len(passes)} CHECKS PASSED")
        print(f"  {label} is ready to post.")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description="Pre-posting sanity check for Gita Daily reels"
    )
    parser.add_argument(
        "--version", type=int, default=None,
        help="Version number to check (e.g. 3 for v3) [legacy date layout]",
    )
    parser.add_argument(
        "--date", type=str, default=None,
        help="Date folder (YYYY-MM-DD), default: today [legacy date layout]",
    )
    parser.add_argument(
        "--chapter", type=int, default=None,
        help="Gita chapter number (new verse-based layout)",
    )
    parser.add_argument(
        "--verse", type=int, default=None,
        help="Gita verse number (new verse-based layout)",
    )
    parser.add_argument(
        "--angle", type=str, default=None,
        help="Angle slug to check (new verse-based layout)",
    )
    parser.add_argument(
        "--post-check", action="store_true",
        help="Show post-posting checklist (audio, pinned comment, metrics reminders)",
    )
    args = parser.parse_args()

    # --- New verse-based layout ---
    ch, vs = args.chapter, args.verse
    use_verse_layout = ch is not None and vs is not None

    if not use_verse_layout and args.angle is not None:
        # --angle without --chapter/--verse: try current_verse()
        cv = current_verse()
        if cv:
            ch, vs = cv
            use_verse_layout = True

    if use_verse_layout:
        if args.angle is None:
            print("[ERROR] --angle is required for verse-based layout")
            sys.exit(1)

        adir = angle_dir(ch, vs, args.angle)
        if not adir.exists():
            print(f"[ERROR] Angle directory does not exist: {adir}")
            sys.exit(1)

        if args.post_check:
            label = f"BG {ch}.{vs} / {args.angle}"
            print(f"\n[POST-POSTING CHECK] {label}")
            print("=" * 60)
            print("  IMMEDIATE (within 5 min of posting):")
            print("  [ ] Audio added? Open reel in Instagram, verify trending audio is attached")
            print("  [ ] Pinned comment posted under the reel?")
            print("  [ ] Teaser story posted? (link to reel)")
            print()
            print("  WITHIN 1 HOUR:")
            print("  [ ] Engagement session started? (15-20 min commenting on target accounts)")
            print("  [ ] Daily-life story posted? (2-3 hours after reel)")
            print()
            print("  IN 48 HOURS:")
            print(f"  [ ] Log metrics: python3 scripts/log_performance.py --chapter {ch} --verse {vs} --angle {args.angle}")
            print("=" * 60)
            return

        passes, fails, warnings = run_all_checks_verse(adir)
        print_results_verse(args.angle, ch, vs, passes, fails, warnings)

        if not fails:
            print()
            print("  After posting, run:")
            print(f"    python3 scripts/pre_post_check.py --chapter {ch} --verse {vs} --angle {args.angle} --post-check")

        if fails:
            sys.exit(1)
        return

    # --- Legacy date-based layout ---
    if args.version is None:
        print("[ERROR] --version is required for legacy date-based layout")
        sys.exit(1)

    date_str = args.date or date.today().strftime("%Y-%m-%d")

    # Post-posting mode: show reminders without running pre-post checks
    if args.post_check:
        post_posting_reminders(args.version, date_str)
        return

    today_dir = OUTPUT_DIR / date_str

    if not today_dir.exists():
        print(f"[ERROR] Output directory does not exist: {today_dir}")
        sys.exit(1)

    passes, fails, warnings = run_all_checks(today_dir, args.version)
    print_results(args.version, date_str, passes, fails, warnings)

    # Show post-posting reminders after a clean pre-check
    if not fails:
        print()
        print("  After posting, run:")
        print(f"    python3 scripts/pre_post_check.py --version {args.version} --post-check")

    # Exit 1 on hard failures, 0 if only warnings or all clear
    if fails:
        sys.exit(1)


if __name__ == "__main__":
    main()
