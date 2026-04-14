#!/usr/bin/env python3
"""
QA check for rendered Gita reels — with auto-fix and thumbnail verification.

Checks all rendered assets and optionally re-renders broken ones.
Supports both verse-based (output/{chapter}/{verse}/{angle}/) and
legacy date-based (output/YYYY-MM-DD/) layouts.

Usage:
    python scripts/qa_render.py                          # auto-detect: verse layout or today's date
    python scripts/qa_render.py --chapter 2 --verse 47   # explicit verse
    python scripts/qa_render.py --date 2026-04-11        # legacy date layout
    python scripts/qa_render.py --fix                    # auto-rerender missing/broken assets (legacy)
    python scripts/qa_render.py --fix --fix-max 2        # up to 2 re-render attempts
    python scripts/qa_render.py --thumbnails             # extract grid thumbnails for visual review
    python scripts/qa_render.py --frames                 # extract key frames for visual review
"""

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from itertools import combinations
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from version_utils import get_active_versions
from output_paths import verse_dir, current_verse, list_angles, legacy_date_dir, display_angle
REMOTION_DIR = PROJECT_ROOT / "remotion-template"

TARGET_DURATION_MIN = 15  # seconds — shorter than this likely means missing slides
TARGET_DURATION_MAX = 45  # seconds — soft warning, not a hard limit
SHORT_DURATION_MIN = 10   # short reel (Short-Form variant): minimum
SHORT_DURATION_MAX = 25   # short reel (Short-Form variant): maximum — hook+english+apply is ~16-22s
MIN_VIDEO_SIZE_KB = 500   # minimum reasonable video size
MIN_IMAGE_SIZE_KB = 50    # minimum reasonable image size

# 5 assets per version (reel, story, teaser, cover, json)
ASSETS_PER_VERSION = 5
# 5 assets per angle in the new layout (reel, story, teaser, cover, json)
ASSETS_PER_ANGLE = 5


def get_video_duration(path: str):
    """Get video duration in seconds using ffprobe."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return float(result.stdout.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError, ValueError):
        pass
    return None


def extract_frame(video_path: str, time_sec: float, output_path: str) -> bool:
    """Extract a single frame from video at given timestamp."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-ss", str(time_sec), "-i", video_path,
             "-frames:v", "1", "-q:v", "2", output_path],
            capture_output=True, text=True, timeout=15
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def extract_thumbnail(video_path: str, output_path: str, width: int = 161, height: int = 286) -> bool:
    """Extract frame 0 at Instagram grid thumbnail size."""
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-ss", "0", "-i", video_path,
             "-frames:v", "1", "-vf", f"scale={width}:{height}",
             "-q:v", "2", output_path],
            capture_output=True, text=True, timeout=15
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def check_resolution(path: str) -> tuple:
    """Check video resolution using ffprobe. Returns (width, height) or None."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-select_streams", "v:0",
             "-show_entries", "stream=width,height",
             "-of", "csv=p=0:s=x", path],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            parts = result.stdout.strip().split("x")
            if len(parts) == 2:
                return (int(parts[0]), int(parts[1]))
    except (subprocess.TimeoutExpired, FileNotFoundError, ValueError):
        pass
    return None


def check_audio_stream(path: str) -> bool:
    """Check if video has an audio stream. Returns True if audio is present."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-select_streams", "a",
             "-show_entries", "stream=codec_type",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    return False


def compute_average_hash(image_path: str) -> int:
    """Compute average hash of an image: resize to 8x8 grayscale, threshold at mean.

    Uses ffmpeg to resize and extract raw grayscale pixels, then computes
    a 64-bit perceptual hash without requiring PIL/numpy.
    Returns a 64-bit integer hash, or -1 on failure.
    """
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", image_path,
             "-vf", "scale=8:8,format=gray",
             "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"],
            capture_output=True, timeout=10
        )
        if result.returncode != 0 or len(result.stdout) != 64:
            return -1
        pixels = list(result.stdout)
        mean_val = sum(pixels) / len(pixels)
        hash_val = 0
        for i, px in enumerate(pixels):
            if px >= mean_val:
                hash_val |= (1 << i)
        return hash_val
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return -1


def hamming_distance(hash1: int, hash2: int) -> int:
    """Compute hamming distance between two integer hashes."""
    return bin(hash1 ^ hash2).count("1")


def check_visual_diversity(reel_results: list, today_dir: Path) -> list:
    """Compare frame 0 across reel versions using average hash.

    Returns a list of warning strings for visually similar pairs.
    """
    warnings = []
    hashes = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        for r in reel_results:
            if not r["exists"]:
                continue
            v = r["version"]
            frame_path = str(Path(tmpdir) / f"diversity_v{v}.png")
            if extract_frame(r["path"], 0, frame_path):
                h = compute_average_hash(frame_path)
                if h != -1:
                    hashes[v] = h

    # Compare all pairs
    for (v1, h1), (v2, h2) in combinations(hashes.items(), 2):
        dist = hamming_distance(h1, h2)
        if dist < 5:
            if dist == 0:
                warnings.append(
                    f"Reel v{v1} and v{v2}: IDENTICAL first frames (hamming distance 0)"
                )
            else:
                warnings.append(
                    f"Reel v{v1} and v{v2}: very similar first frames (hamming distance {dist})"
                )

    return warnings


def check_hook_readability(version: int, today_dir: Path) -> list:
    """Check if hook text is readable at Instagram grid thumbnail scale (161x286).

    Mirrors the font-size logic in HookSlide.tsx and scales to thumbnail width.
    Returns a list of warning strings.
    """
    import json as _json
    warnings = []

    json_path = today_dir / f"gita_verse_v{version}.json"
    if not json_path.exists():
        return warnings

    try:
        with open(json_path) as f:
            data = _json.load(f)
    except (_json.JSONDecodeError, IOError):
        return warnings

    hook_text = data.get("hookQuestion") or data.get("overallSummary") or ""
    if not hook_text:
        return warnings

    char_count = len(hook_text)

    # Read thresholds from config.ts so QA stays in sync with HookSlide
    config_path = PROJECT_ROOT / "remotion-template" / "src" / "config.ts"
    hook_sizes = {"small": 52, "medium": 60, "large": 68, "xlarge": 76}
    thresholds = {"small": 120, "medium": 90, "large": 60}
    if config_path.exists():
        import re
        config_text = config_path.read_text()
        for key in ("small", "medium", "large", "xlarge"):
            m = re.search(rf"{key}:\s*(\d+)", config_text)
            if m:
                val = int(m.group(1))
                # Distinguish size values (40-100) from threshold values (50-200)
                if key in thresholds and val > 40:
                    # First match in HOOK_SIZE_THRESHOLDS, second in FONT_SIZES.hook
                    pass  # handled below
        # More targeted extraction
        thresh_m = re.search(r"HOOK_SIZE_THRESHOLDS.*?\{(.*?)\}", config_text, re.DOTALL)
        if thresh_m:
            for key in ("small", "medium", "large"):
                m = re.search(rf"{key}:\s*(\d+)", thresh_m.group(1))
                if m:
                    thresholds[key] = int(m.group(1))
        sizes_m = re.search(r"hook:\s*\{(.*?)\}", config_text, re.DOTALL)
        if sizes_m:
            for key in ("small", "medium", "large", "xlarge"):
                m = re.search(rf"{key}:\s*(\d+)", sizes_m.group(1))
                if m:
                    hook_sizes[key] = int(m.group(1))

    if char_count > thresholds["small"]:
        font_size = hook_sizes["small"]
    elif char_count > thresholds["medium"]:
        font_size = hook_sizes["medium"]
    elif char_count > thresholds["large"]:
        font_size = hook_sizes["large"]
    else:
        font_size = hook_sizes["xlarge"]

    # Thumbnail is 161px wide, reel is 1080px wide
    scale_factor = 161 / 1080
    scaled_font = font_size * scale_factor

    if scaled_font < 8:
        warnings.append(
            f"v{version}: Hook text likely unreadable at grid size — "
            f"{char_count} chars, {font_size}px font → {scaled_font:.1f}px at thumbnail. "
            f"Shorten hook to under 120 chars."
        )
    elif scaled_font < 9:
        warnings.append(
            f"v{version}: Hook text is small at grid size — "
            f"{char_count} chars, {font_size}px font → {scaled_font:.1f}px at thumbnail."
        )

    return warnings


def check_file(path: Path, min_size_kb: int, label: str) -> dict:
    """Check if a file exists and meets minimum size."""
    result = {"label": label, "path": str(path), "exists": False, "issues": []}

    if not path.exists():
        result["issues"].append("MISSING")
        return result

    result["exists"] = True
    size_kb = path.stat().st_size // 1024
    result["size_kb"] = size_kb

    if size_kb < min_size_kb:
        result["issues"].append(f"TOO SMALL ({size_kb} KB < {min_size_kb} KB)")

    return result


# --- Re-render functions ---

def rerender_reel(version: int, output_dir: Path) -> bool:
    """Re-render a single reel version."""
    props = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita_verse_v{version}.json"
    output = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita-irl-v{version}-final.mp4"
    print(f"    [FIX] Re-rendering reel v{version}...")
    try:
        result = subprocess.run(
            ["npx", "remotion", "render", "src/index.ts", "GitaVerseDaily",
             f"--props={props}", "--codec=h264", "--muted", f"--output={output}"],
            capture_output=True, text=True, timeout=300, cwd=str(REMOTION_DIR)
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def rerender_story(version: int, output_dir: Path) -> bool:
    """Re-render a single story image."""
    props = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita_verse_v{version}.json"
    output = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita-story-v{version}.png"
    print(f"    [FIX] Re-rendering story v{version}...")
    try:
        result = subprocess.run(
            ["npx", "remotion", "still", "src/index.ts", "InstagramStory",
             f"--props={props}", f"--output={output}"],
            capture_output=True, text=True, timeout=120, cwd=str(REMOTION_DIR)
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def rerender_teaser(version: int, output_dir: Path) -> bool:
    """Re-render a single teaser story image."""
    props = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita_verse_v{version}.json"
    output = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita-story-teaser-v{version}.png"
    print(f"    [FIX] Re-rendering teaser v{version}...")
    try:
        result = subprocess.run(
            ["npx", "remotion", "still", "src/index.ts", "InstagramStoryTeaser",
             f"--props={props}", f"--output={output}"],
            capture_output=True, text=True, timeout=120, cwd=str(REMOTION_DIR)
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


def rerender_cover(version: int, output_dir: Path) -> bool:
    """Re-render a single cover image."""
    props = f"../{output_dir.relative_to(PROJECT_ROOT)}/gita_verse_v{version}.json"
    output = f"../{output_dir.relative_to(PROJECT_ROOT)}/cover-v{version}.png"
    print(f"    [FIX] Re-rendering cover v{version}...")
    try:
        result = subprocess.run(
            ["npx", "remotion", "still", "src/index.ts", "GitaVerseCover",
             f"--props={props}", f"--output={output}"],
            capture_output=True, text=True, timeout=120, cwd=str(REMOTION_DIR)
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False


# --- QA check engine ---

def run_qa_checks(today_dir: Path, extract_frames: bool = False, extract_thumbs: bool = False) -> dict:
    """Run all QA checks and return structured results."""
    results = {"reels": [], "stories": [], "teasers": [], "covers": [], "jsons": []}
    qa_dir = today_dir / "qa-frames"

    # Get active versions dynamically (no hardcoded range)
    active_versions = get_active_versions(today_dir, fallback_max=13)

    if not active_versions:
        print("  [WARN] No versions found. Skipping QA.")
        return results

    # --- Reels ---
    for i in active_versions:
        video_path = today_dir / f"gita-irl-v{i}-final.mp4"
        r = check_file(video_path, MIN_VIDEO_SIZE_KB, f"Reel v{i}")
        r["version"] = i

        if r["exists"]:
            duration = get_video_duration(str(video_path))
            if duration:
                r["duration"] = round(duration, 1)
                if duration < TARGET_DURATION_MIN:
                    r["issues"].append(f"TOO SHORT ({duration:.1f}s)")
                    r["fix_hint"] = f"Likely missing slides. Review reelFlow in gita_verse_v{i}.json"
                elif duration > TARGET_DURATION_MAX:
                    r["warning"] = f"LONG ({duration:.1f}s) — verify English is concise"

            # Resolution check
            resolution = check_resolution(str(video_path))
            if resolution:
                r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                if resolution != (1080, 1920):
                    r["issues"].append(
                        f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1920)"
                    )
            else:
                r["issues"].append("RESOLUTION UNKNOWN (ffprobe failed)")

            # Audio silence check
            if check_audio_stream(str(video_path)):
                r.setdefault("warnings", []).append(
                    "HAS AUDIO TRACK (reels should be silent; audio added in Instagram)"
                )

            # Extract frames if requested
            if extract_frames and duration:
                qa_dir.mkdir(exist_ok=True)
                timestamps = [0, duration * 0.25, duration * 0.5, duration * 0.75, duration - 0.5]
                for t in timestamps:
                    frame_path = qa_dir / f"v{i}-frame-{int(t*30)}.png"
                    extract_frame(str(video_path), t, str(frame_path))

            # Extract thumbnail if requested
            if extract_thumbs:
                qa_dir.mkdir(exist_ok=True)
                thumb_path = qa_dir / f"v{i}-thumbnail.png"
                extract_thumbnail(str(video_path), str(thumb_path))

        results["reels"].append(r)

    # --- Stories ---
    for i in active_versions:
        story_path = today_dir / f"gita-story-v{i}.png"
        r = check_file(story_path, MIN_IMAGE_SIZE_KB, f"Story v{i}")
        r["version"] = i
        results["stories"].append(r)

    # --- Teaser stories ---
    for i in active_versions:
        teaser_path = today_dir / f"gita-story-teaser-v{i}.png"
        r = check_file(teaser_path, MIN_IMAGE_SIZE_KB, f"Teaser v{i}")
        r["version"] = i
        results["teasers"].append(r)

    # --- Covers ---
    for i in active_versions:
        cover_path = today_dir / f"cover-v{i}.png"
        r = check_file(cover_path, MIN_IMAGE_SIZE_KB, f"Cover v{i}")
        r["version"] = i
        results["covers"].append(r)

    # --- Version JSONs ---
    for i in active_versions:
        json_path = today_dir / f"gita_verse_v{i}.json"
        r = {"label": f"JSON v{i}", "version": i, "exists": json_path.exists(), "issues": []}
        if not r["exists"]:
            r["issues"].append("MISSING")
        results["jsons"].append(r)

    # --- Short-form reel detection (dynamic, checks angle/structure in version JSON) ---
    for i in active_versions:
        version_json = today_dir / f"gita_verse_v{i}.json"
        if not version_json.exists():
            continue
        try:
            vdata = json.loads(version_json.read_text())
            is_short = vdata.get("angle") == "Short-Form"
        except (json.JSONDecodeError, KeyError):
            is_short = False

        if is_short:
            results["has_short_form"] = True
            # Flag the matching reel entry with short-form duration limits
            for reel_result in results["reels"]:
                if reel_result.get("version") == i and reel_result.get("exists"):
                    reel_result["is_short"] = True
                    dur = reel_result.get("duration")
                    if dur:
                        if dur < SHORT_DURATION_MIN:
                            reel_result["issues"].append(f"TOO SHORT for short reel ({dur:.1f}s)")
                        elif dur > SHORT_DURATION_MAX:
                            reel_result["issues"].append(f"TOO LONG for short reel ({dur:.1f}s > {SHORT_DURATION_MAX}s)")
            break  # only one short-form variant expected

    # --- Carousels (optional, only if any carousel files exist) ---
    carousel_results = []
    for i in active_versions:
        for s in range(1, 6):
            slide_path = today_dir / f"carousel-v{i}-slide-{s}.png"
            if slide_path.exists():
                r = check_file(slide_path, MIN_IMAGE_SIZE_KB, f"Carousel v{i} slide {s}")
                r["version"] = i
                r["slide"] = s
                dims = check_resolution(str(slide_path))
                if dims:
                    r["dimensions"] = f"{dims[0]}x{dims[1]}"
                    if dims != (1080, 1350):
                        r["issues"].append(
                            f"WRONG DIMENSIONS ({dims[0]}x{dims[1]}, expected 1080x1350)"
                        )
                carousel_results.append(r)
    if carousel_results:
        results["carousels"] = carousel_results

    # --- Hook readability at thumbnail scale ---
    hook_warnings = []
    for i in active_versions:
        hook_warnings.extend(check_hook_readability(i, today_dir))
    if hook_warnings:
        results["hook_readability_warnings"] = hook_warnings

    # --- Cross-version visual diversity check ---
    diversity_warnings = check_visual_diversity(results["reels"], today_dir)
    if diversity_warnings:
        results["diversity_warnings"] = diversity_warnings

    return results


def run_selective_qa_checks(today_dir: Path, fixed_assets: list,
                            extract_frames: bool = False, extract_thumbs: bool = False) -> dict:
    """
    Re-run QA checks only on specific fixed assets (selective re-check).

    Args:
        today_dir: Output directory for the date
        fixed_assets: List of dicts with {"type": "reel", "version": 1}
        extract_frames: Extract key frames for visual review
        extract_thumbs: Extract thumbnail grids

    Returns:
        dict with same structure as run_qa_checks() but only for fixed assets
    """
    results = {"reels": [], "stories": [], "teasers": [], "covers": [], "jsons": []}
    qa_dir = today_dir / "qa-frames"

    print(f"[SELECTIVE QA] Re-checking {len(fixed_assets)} fixed assets only...")

    for asset in fixed_assets:
        asset_type = asset["type"]
        version = asset["version"]

        if asset_type == "reel":
            video_path = today_dir / f"gita-irl-v{version}-final.mp4"
            r = check_file(video_path, MIN_VIDEO_SIZE_KB, f"Reel v{version}")
            r["version"] = version

            if r["exists"]:
                duration = get_video_duration(str(video_path))
                if duration:
                    r["duration"] = round(duration, 1)
                    if duration < TARGET_DURATION_MIN:
                        r["issues"].append(f"TOO SHORT ({duration:.1f}s)")
                        r["fix_hint"] = f"Likely missing slides. Review reelFlow in gita_verse_v{version}.json"
                    elif duration > TARGET_DURATION_MAX:
                        r["warning"] = f"LONG ({duration:.1f}s) — verify English is concise"

                # Resolution check
                resolution = check_resolution(str(video_path))
                if resolution:
                    r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                    if resolution != (1080, 1920):
                        r["issues"].append(
                            f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1920)"
                        )
                else:
                    r["issues"].append("RESOLUTION UNKNOWN (ffprobe failed)")

                # Audio silence check
                if check_audio_stream(str(video_path)):
                    r.setdefault("warnings", []).append(
                        "HAS AUDIO TRACK (reels should be silent; audio added in Instagram)"
                    )

                # Extract frames if requested
                if extract_frames and duration:
                    qa_dir.mkdir(exist_ok=True)
                    timestamps = [0, duration * 0.25, duration * 0.5, duration * 0.75, duration - 0.5]
                    for t in timestamps:
                        frame_path = qa_dir / f"v{version}-frame-{int(t*30)}.png"
                        extract_frame(str(video_path), t, str(frame_path))

                # Extract thumbnail if requested
                if extract_thumbs:
                    qa_dir.mkdir(exist_ok=True)
                    thumb_path = qa_dir / f"v{version}-thumbnail.png"
                    extract_thumbnail(str(video_path), str(thumb_path))

            results["reels"].append(r)

        elif asset_type == "story":
            story_path = today_dir / f"gita-story-v{version}.png"
            r = check_file(story_path, MIN_IMAGE_SIZE_KB, f"Story v{version}")
            r["version"] = version

            if r["exists"]:
                resolution = check_resolution(str(story_path))
                if resolution:
                    r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                    if resolution != (1080, 1920):
                        r["issues"].append(
                            f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1920)"
                        )

            results["stories"].append(r)

        elif asset_type == "teaser":
            teaser_path = today_dir / f"gita-story-teaser-v{version}.png"
            r = check_file(teaser_path, MIN_IMAGE_SIZE_KB, f"Teaser v{version}")
            r["version"] = version

            if r["exists"]:
                resolution = check_resolution(str(teaser_path))
                if resolution:
                    r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                    if resolution != (1080, 1920):
                        r["issues"].append(
                            f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1920)"
                        )

            results["teasers"].append(r)

        elif asset_type == "cover":
            cover_path = today_dir / f"cover-v{version}.png"
            r = check_file(cover_path, MIN_IMAGE_SIZE_KB, f"Cover v{version}")
            r["version"] = version

            if r["exists"]:
                resolution = check_resolution(str(cover_path))
                if resolution:
                    r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                    if resolution != (1080, 1080):
                        r["issues"].append(
                            f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1080)"
                        )

            results["covers"].append(r)

    return results


def attempt_fixes(results: dict, today_dir: Path, fix_max: int) -> list:
    """
    Attempt to fix broken assets by re-rendering.

    Returns list of fixed assets with structure:
        [{"type": "reel", "version": 1}, {"type": "story", "version": 2}, ...]
    """
    fixed_assets = []

    # Fix missing/broken reels
    for r in results["reels"]:
        if not r["exists"] or (r["issues"] and "TOO SHORT" not in str(r["issues"])):
            for attempt in range(fix_max):
                if rerender_reel(r["version"], today_dir):
                    # Verify fix
                    new_check = check_file(Path(r["path"]), MIN_VIDEO_SIZE_KB, r["label"])
                    if new_check["exists"] and not new_check["issues"]:
                        print(f"    [FIX] Reel v{r['version']} fixed!")
                        fixed_assets.append({"type": "reel", "version": r["version"]})
                        break
                print(f"    [FIX] Reel v{r['version']} re-render attempt {attempt+1} failed")
        elif r.get("fix_hint"):
            print(f"    [FIX] Reel v{r['version']}: {r['fix_hint']}")

    # Fix missing stories
    for r in results["stories"]:
        if not r["exists"] or r["issues"]:
            for attempt in range(fix_max):
                if rerender_story(r["version"], today_dir):
                    fixed_assets.append({"type": "story", "version": r["version"]})
                    print(f"    [FIX] Story v{r['version']} fixed!")
                    break
                print(f"    [FIX] Story v{r['version']} re-render attempt {attempt+1} failed")

    # Fix missing teasers
    for r in results["teasers"]:
        if not r["exists"] or r["issues"]:
            for attempt in range(fix_max):
                if rerender_teaser(r["version"], today_dir):
                    fixed_assets.append({"type": "teaser", "version": r["version"]})
                    print(f"    [FIX] Teaser v{r['version']} fixed!")
                    break
                print(f"    [FIX] Teaser v{r['version']} re-render attempt {attempt+1} failed")

    # Fix missing covers
    for r in results["covers"]:
        if not r["exists"] or r["issues"]:
            for attempt in range(fix_max):
                if rerender_cover(r["version"], today_dir):
                    fixed_assets.append({"type": "cover", "version": r["version"]})
                    print(f"    [FIX] Cover v{r['version']} fixed!")
                    break
                print(f"    [FIX] Cover v{r['version']} re-render attempt {attempt+1} failed")

    return fixed_assets


def print_results(results: dict) -> tuple:
    """Print QA results and return (issues, warnings, ok_count)."""
    issues = []
    warnings = []
    ok_count = 0

    # Reels
    print("\n  REELS:")
    for r in results["reels"]:
        v = r["version"]
        if not r["exists"]:
            issues.append(f"Reel v{v}: MISSING")
            print(f"    v{v}: MISSING")
        else:
            dur_str = f"{r.get('duration', '?')}s" if r.get("duration") else "duration unknown"
            res_str = f", {r['resolution']}" if r.get("resolution") else ""
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            if r.get("warning"):
                warnings.append(f"Reel v{v}: {r['warning']}")
                status += f" (warning: {r['warning']})"
            # Collect per-reel warnings (e.g. audio track)
            for w in r.get("warnings", []):
                warnings.append(f"Reel v{v}: {w}")
                status += f" (warning: {w})"
            print(f"    v{v}: {r.get('size_kb', '?')} KB, {dur_str}{res_str} — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Reel v{v}: {i}" for i in r["issues"])

    # Stories
    print("\n  STORIES:")
    for r in results["stories"]:
        v = r["version"]
        if not r["exists"]:
            issues.append(f"Story v{v}: MISSING")
            print(f"    v{v}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    v{v}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Story v{v}: {i}" for i in r["issues"])

    # Teasers
    print("\n  TEASER STORIES:")
    for r in results["teasers"]:
        v = r["version"]
        if not r["exists"]:
            issues.append(f"Teaser v{v}: MISSING")
            print(f"    v{v}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    v{v}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Teaser v{v}: {i}" for i in r["issues"])

    # Covers
    print("\n  COVERS:")
    for r in results["covers"]:
        v = r["version"]
        if not r["exists"]:
            issues.append(f"Cover v{v}: MISSING")
            print(f"    v{v}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    v{v}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Cover v{v}: {i}" for i in r["issues"])

    # Carousels (if present)
    if results.get("carousels"):
        print("\n  CAROUSEL SLIDES (1080x1350):")
        for r in results["carousels"]:
            v = r["version"]
            s = r.get("slide", "?")
            if not r["exists"]:
                issues.append(f"Carousel v{v} slide {s}: MISSING")
                print(f"    v{v}-s{s}: MISSING")
            else:
                dims_str = f", {r['dimensions']}" if r.get("dimensions") else ""
                status = "OK" if not r["issues"] else ", ".join(r["issues"])
                print(f"    v{v}-s{s}: {r.get('size_kb', '?')} KB{dims_str} — {status}")
                if not r["issues"]:
                    ok_count += 1
                else:
                    issues.extend(f"Carousel v{v} slide {s}: {i}" for i in r["issues"])

    # JSONs
    print("\n  VERSION JSONs:")
    for r in results["jsons"]:
        v = r["version"]
        if not r["exists"]:
            issues.append(f"JSON v{v}: MISSING")
            print(f"    v{v}: MISSING")
        else:
            print(f"    v{v}: OK")
            ok_count += 1

    # Hook readability warnings
    if results.get("hook_readability_warnings"):
        print("\n  HOOK READABILITY (thumbnail scale):")
        for w in results["hook_readability_warnings"]:
            warnings.append(w)
            print(f"    [!] {w}")

    # Visual diversity warnings
    if results.get("diversity_warnings"):
        print("\n  VISUAL DIVERSITY:")
        for w in results["diversity_warnings"]:
            warnings.append(w)
            print(f"    [!] {w}")

    return issues, warnings, ok_count


# --- Verse-based (angle) QA ---

def run_qa_checks_verse(verse_directory: Path, chapter: int, verse: int,
                        extract_frames: bool = False, extract_thumbs: bool = False) -> dict:
    """Run QA checks for the new verse-based layout (one angle per subdirectory)."""
    results = {"reels": [], "stories": [], "teasers": [], "covers": [], "jsons": []}
    qa_dir = verse_directory / "qa-frames"

    angles = list_angles(chapter, verse)

    if not angles:
        print("  [WARN] No angle directories found. Skipping QA.")
        return results

    # --- Per-angle asset checks ---
    for angle_slug in angles:
        angle_path = verse_directory / angle_slug
        label_prefix = display_angle(angle_slug)

        # Reel
        video_path = angle_path / "gita-irl-final.mp4"
        r = check_file(video_path, MIN_VIDEO_SIZE_KB, f"Reel ({label_prefix})")
        r["angle"] = angle_slug

        if r["exists"]:
            duration = get_video_duration(str(video_path))
            if duration:
                r["duration"] = round(duration, 1)
                if duration < TARGET_DURATION_MIN:
                    r["issues"].append(f"TOO SHORT ({duration:.1f}s)")
                    r["fix_hint"] = f"Likely missing slides. Review reelFlow in {angle_slug}/gita_verse.json"
                elif duration > TARGET_DURATION_MAX:
                    r["warning"] = f"LONG ({duration:.1f}s) — verify English is concise"

            resolution = check_resolution(str(video_path))
            if resolution:
                r["resolution"] = f"{resolution[0]}x{resolution[1]}"
                if resolution != (1080, 1920):
                    r["issues"].append(
                        f"WRONG RESOLUTION ({resolution[0]}x{resolution[1]}, expected 1080x1920)"
                    )
            else:
                r["issues"].append("RESOLUTION UNKNOWN (ffprobe failed)")

            if check_audio_stream(str(video_path)):
                r.setdefault("warnings", []).append(
                    "HAS AUDIO TRACK (reels should be silent; audio added in Instagram)"
                )

            if extract_frames and duration:
                qa_dir.mkdir(exist_ok=True)
                timestamps = [0, duration * 0.25, duration * 0.5, duration * 0.75, duration - 0.5]
                for t in timestamps:
                    frame_path = qa_dir / f"{angle_slug}-frame-{int(t*30)}.png"
                    extract_frame(str(video_path), t, str(frame_path))

            if extract_thumbs:
                qa_dir.mkdir(exist_ok=True)
                thumb_path = qa_dir / f"{angle_slug}-thumbnail.png"
                extract_thumbnail(str(video_path), str(thumb_path))

        results["reels"].append(r)

        # Story
        story_path = angle_path / "gita-story.png"
        r = check_file(story_path, MIN_IMAGE_SIZE_KB, f"Story ({label_prefix})")
        r["angle"] = angle_slug
        results["stories"].append(r)

        # Teaser
        teaser_path = angle_path / "gita-story-teaser.png"
        r = check_file(teaser_path, MIN_IMAGE_SIZE_KB, f"Teaser ({label_prefix})")
        r["angle"] = angle_slug
        results["teasers"].append(r)

        # Cover
        cover_path = angle_path / "cover.png"
        r = check_file(cover_path, MIN_IMAGE_SIZE_KB, f"Cover ({label_prefix})")
        r["angle"] = angle_slug
        results["covers"].append(r)

        # JSON
        json_path = angle_path / "gita_verse.json"
        r = {"label": f"JSON ({label_prefix})", "angle": angle_slug,
             "exists": json_path.exists(), "issues": []}
        if not r["exists"]:
            r["issues"].append("MISSING")
        results["jsons"].append(r)

    # --- Short-form reel detection ---
    for angle_slug in angles:
        json_path = verse_directory / angle_slug / "gita_verse.json"
        if not json_path.exists():
            continue
        try:
            vdata = json.loads(json_path.read_text())
            is_short = vdata.get("angle") == "Short-Form"
        except (json.JSONDecodeError, KeyError):
            is_short = False

        if is_short:
            results["has_short_form"] = True
            for reel_result in results["reels"]:
                if reel_result.get("angle") == angle_slug and reel_result.get("exists"):
                    reel_result["is_short"] = True
                    dur = reel_result.get("duration")
                    if dur:
                        if dur < SHORT_DURATION_MIN:
                            reel_result["issues"].append(f"TOO SHORT for short reel ({dur:.1f}s)")
                        elif dur > SHORT_DURATION_MAX:
                            reel_result["issues"].append(f"TOO LONG for short reel ({dur:.1f}s > {SHORT_DURATION_MAX}s)")
            break

    # --- Hook readability (verse layout) ---
    hook_warnings = []
    for angle_slug in angles:
        hook_warnings.extend(check_hook_readability_verse(angle_slug, verse_directory))
    if hook_warnings:
        results["hook_readability_warnings"] = hook_warnings

    # --- Cross-angle visual diversity ---
    diversity_warnings = check_visual_diversity_verse(results["reels"], verse_directory)
    if diversity_warnings:
        results["diversity_warnings"] = diversity_warnings

    return results


def check_hook_readability_verse(angle_slug: str, verse_directory: Path) -> list:
    """Check hook readability for a verse-layout angle (mirrors check_hook_readability)."""
    warnings = []
    json_path = verse_directory / angle_slug / "gita_verse.json"
    if not json_path.exists():
        return warnings

    try:
        with open(json_path) as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return warnings

    hook_text = data.get("hookQuestion") or data.get("overallSummary") or ""
    if not hook_text:
        return warnings

    char_count = len(hook_text)
    label = display_angle(angle_slug)

    config_path = PROJECT_ROOT / "remotion-template" / "src" / "config.ts"
    hook_sizes = {"small": 52, "medium": 60, "large": 68, "xlarge": 76}
    thresholds = {"small": 120, "medium": 90, "large": 60}
    if config_path.exists():
        import re
        config_text = config_path.read_text()
        thresh_m = re.search(r"HOOK_SIZE_THRESHOLDS.*?\{(.*?)\}", config_text, re.DOTALL)
        if thresh_m:
            for key in ("small", "medium", "large"):
                m = re.search(rf"{key}:\s*(\d+)", thresh_m.group(1))
                if m:
                    thresholds[key] = int(m.group(1))
        sizes_m = re.search(r"hook:\s*\{(.*?)\}", config_text, re.DOTALL)
        if sizes_m:
            for key in ("small", "medium", "large", "xlarge"):
                m = re.search(rf"{key}:\s*(\d+)", sizes_m.group(1))
                if m:
                    hook_sizes[key] = int(m.group(1))

    if char_count > thresholds["small"]:
        font_size = hook_sizes["small"]
    elif char_count > thresholds["medium"]:
        font_size = hook_sizes["medium"]
    elif char_count > thresholds["large"]:
        font_size = hook_sizes["large"]
    else:
        font_size = hook_sizes["xlarge"]

    scale_factor = 161 / 1080
    scaled_font = font_size * scale_factor

    if scaled_font < 8:
        warnings.append(
            f"{label}: Hook text likely unreadable at grid size — "
            f"{char_count} chars, {font_size}px font → {scaled_font:.1f}px at thumbnail. "
            f"Shorten hook to under 120 chars."
        )
    elif scaled_font < 9:
        warnings.append(
            f"{label}: Hook text is small at grid size — "
            f"{char_count} chars, {font_size}px font → {scaled_font:.1f}px at thumbnail."
        )

    return warnings


def check_visual_diversity_verse(reel_results: list, verse_directory: Path) -> list:
    """Compare frame 0 across angle reels using average hash."""
    warnings = []
    hashes = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        for r in reel_results:
            if not r["exists"]:
                continue
            angle = r["angle"]
            frame_path = str(Path(tmpdir) / f"diversity_{angle}.png")
            if extract_frame(r["path"], 0, frame_path):
                h = compute_average_hash(frame_path)
                if h != -1:
                    hashes[angle] = h

    for (a1, h1), (a2, h2) in combinations(hashes.items(), 2):
        dist = hamming_distance(h1, h2)
        label1 = display_angle(a1)
        label2 = display_angle(a2)
        if dist < 5:
            if dist == 0:
                warnings.append(
                    f"Reel {label1} and {label2}: IDENTICAL first frames (hamming distance 0)"
                )
            else:
                warnings.append(
                    f"Reel {label1} and {label2}: very similar first frames (hamming distance {dist})"
                )

    return warnings


def print_results_verse(results: dict) -> tuple:
    """Print QA results for verse-based layout. Returns (issues, warnings, ok_count)."""
    issues = []
    warnings = []
    ok_count = 0

    # Reels
    print("\n  REELS:")
    for r in results["reels"]:
        angle = r["angle"]
        label = display_angle(angle)
        if not r["exists"]:
            issues.append(f"Reel ({label}): MISSING")
            print(f"    {label}: MISSING")
        else:
            dur_str = f"{r.get('duration', '?')}s" if r.get("duration") else "duration unknown"
            res_str = f", {r['resolution']}" if r.get("resolution") else ""
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            if r.get("warning"):
                warnings.append(f"Reel ({label}): {r['warning']}")
                status += f" (warning: {r['warning']})"
            for w in r.get("warnings", []):
                warnings.append(f"Reel ({label}): {w}")
                status += f" (warning: {w})"
            print(f"    {label}: {r.get('size_kb', '?')} KB, {dur_str}{res_str} — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Reel ({label}): {i}" for i in r["issues"])

    # Stories
    print("\n  STORIES:")
    for r in results["stories"]:
        label = display_angle(r["angle"])
        if not r["exists"]:
            issues.append(f"Story ({label}): MISSING")
            print(f"    {label}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    {label}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Story ({label}): {i}" for i in r["issues"])

    # Teasers
    print("\n  TEASER STORIES:")
    for r in results["teasers"]:
        label = display_angle(r["angle"])
        if not r["exists"]:
            issues.append(f"Teaser ({label}): MISSING")
            print(f"    {label}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    {label}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Teaser ({label}): {i}" for i in r["issues"])

    # Covers
    print("\n  COVERS:")
    for r in results["covers"]:
        label = display_angle(r["angle"])
        if not r["exists"]:
            issues.append(f"Cover ({label}): MISSING")
            print(f"    {label}: MISSING")
        else:
            status = "OK" if not r["issues"] else ", ".join(r["issues"])
            print(f"    {label}: {r.get('size_kb', '?')} KB — {status}")
            if not r["issues"]:
                ok_count += 1
            else:
                issues.extend(f"Cover ({label}): {i}" for i in r["issues"])

    # JSONs
    print("\n  ANGLE JSONs:")
    for r in results["jsons"]:
        label = display_angle(r["angle"])
        if not r["exists"]:
            issues.append(f"JSON ({label}): MISSING")
            print(f"    {label}: MISSING")
        else:
            print(f"    {label}: OK")
            ok_count += 1

    # Hook readability warnings
    if results.get("hook_readability_warnings"):
        print("\n  HOOK READABILITY (thumbnail scale):")
        for w in results["hook_readability_warnings"]:
            warnings.append(w)
            print(f"    [!] {w}")

    # Visual diversity warnings
    if results.get("diversity_warnings"):
        print("\n  VISUAL DIVERSITY:")
        for w in results["diversity_warnings"]:
            warnings.append(w)
            print(f"    [!] {w}")

    return issues, warnings, ok_count


def main():
    parser = argparse.ArgumentParser(description="QA check for rendered Gita reels")
    parser.add_argument("--date", help="Date to check (YYYY-MM-DD), default: today (legacy layout)")
    parser.add_argument("--chapter", type=int, help="Chapter number (new verse-based layout)")
    parser.add_argument("--verse", type=int, help="Verse number (new verse-based layout)")
    parser.add_argument("--frames", action="store_true", help="Extract key frames for visual review")
    parser.add_argument("--thumbnails", action="store_true", help="Extract grid thumbnails (161x286) for visual review")
    parser.add_argument("--fix", action="store_true", help="Auto-rerender missing/broken assets")
    parser.add_argument("--fix-max", type=int, default=1, help="Max re-render attempts per asset (default: 1)")
    args = parser.parse_args()

    # --- Path resolution: verse-based > auto-detect > date-based ---
    use_verse_layout = False

    if args.chapter is not None and args.verse is not None:
        # Explicit chapter/verse provided
        today_dir = verse_dir(args.chapter, args.verse)
        use_verse_layout = True
        label = f"BG {args.chapter}.{args.verse}"
    elif args.chapter is not None or args.verse is not None:
        print("[ERROR] --chapter and --verse must both be provided.")
        sys.exit(1)
    elif args.date:
        # Explicit date provided (legacy)
        today_dir = legacy_date_dir(args.date)
        label = args.date
    else:
        # Auto-detect: try current_verse(), then fall back to today's date
        cv = current_verse()
        if cv:
            ch, vs = cv
            today_dir = verse_dir(ch, vs)
            use_verse_layout = True
            label = f"BG {ch}.{vs}"
        else:
            date_str = date.today().strftime("%Y-%m-%d")
            today_dir = legacy_date_dir(date_str)
            label = date_str

    if not today_dir.exists():
        print(f"[ERROR] {today_dir} does not exist.")
        sys.exit(1)

    print(f"[QA] Checking renders for {label}")
    print("=" * 60)

    if use_verse_layout:
        # --- New verse-based layout ---
        # Resolve chapter/verse for list_angles
        if args.chapter is not None:
            ch, vs = args.chapter, args.verse
        else:
            ch, vs = current_verse()

        results = run_qa_checks_verse(today_dir, ch, vs,
                                      extract_frames=args.frames,
                                      extract_thumbs=args.thumbnails)
        issues, warnings, ok_count = print_results_verse(results)

        # Thumbnail notification
        if args.thumbnails:
            qa_dir = today_dir / "qa-frames"
            thumb_count = len(list(qa_dir.glob("*-thumbnail.png"))) if qa_dir.exists() else 0
            if thumb_count:
                print(f"\n  [QA] {thumb_count} thumbnails saved to {qa_dir}/")
                print(f"  [QA] Visually verify hook text is readable at grid size.")

        total_expected = len(list_angles(ch, vs)) * ASSETS_PER_ANGLE
        print(f"\n{'='*60}")
        if issues:
            print(f"  ISSUES ({len(issues)}):")
            for issue in issues:
                print(f"    [X] {issue}")
        if warnings:
            print(f"  WARNINGS ({len(warnings)}):")
            for w in warnings:
                print(f"    [!] {w}")
        if not issues and not warnings:
            print(f"  ALL CLEAR — {ok_count}/{total_expected} assets verified")
        else:
            print(f"  {ok_count}/{total_expected} OK, {len(issues)} issues, {len(warnings)} warnings")
        print(f"{'='*60}")

        if args.fix and issues:
            print("\n  [NOTE] --fix is not yet supported for the verse-based layout.")

    else:
        # --- Legacy date-based layout ---
        results = run_qa_checks(today_dir, extract_frames=args.frames, extract_thumbs=args.thumbnails)

        # Print results
        issues, warnings, ok_count = print_results(results)

        # Thumbnail notification
        if args.thumbnails:
            qa_dir = today_dir / "qa-frames"
            thumb_count = len(list(qa_dir.glob("v*-thumbnail.png"))) if qa_dir.exists() else 0
            if thumb_count:
                print(f"\n  [QA] {thumb_count} thumbnails saved to {qa_dir}/")
                print(f"  [QA] Visually verify hook text is readable at grid size.")

        # Summary
        total_expected = len(get_active_versions(today_dir, fallback_max=13)) * ASSETS_PER_VERSION
        print(f"\n{'='*60}")
        if issues:
            print(f"  ISSUES ({len(issues)}):")
            for issue in issues:
                print(f"    [X] {issue}")
        if warnings:
            print(f"  WARNINGS ({len(warnings)}):")
            for w in warnings:
                print(f"    [!] {w}")
        if not issues and not warnings:
            print(f"  ALL CLEAR — {ok_count}/{total_expected} assets verified")
        else:
            print(f"  {ok_count}/{total_expected} OK, {len(issues)} issues, {len(warnings)} warnings")
        print(f"{'='*60}")

        # Attempt fixes if requested
        if args.fix and issues:
            print(f"\n[FIX] Attempting to fix {len(issues)} issues (max {args.fix_max} attempts each)...")
            fixed_assets = attempt_fixes(results, today_dir, args.fix_max)

            if fixed_assets:
                # Re-run QA only on fixed assets (selective re-check)
                print(f"\n[FIX] {len(fixed_assets)} assets re-rendered. Re-checking ONLY fixed assets...")
                print(f"  [OPTIMIZATION] Skipping {len(results['reels']) + len(results['stories']) + len(results['teasers']) + len(results['covers']) - len(fixed_assets)} unchanged assets")
                print("=" * 60)

                # Run selective QA on just the fixed assets
                fixed_results = run_selective_qa_checks(today_dir, fixed_assets)

                # Merge fixed results back into original results
                # Replace old entries with new checks
                for asset_type in ["reels", "stories", "teasers", "covers"]:
                    for fixed_item in fixed_results[asset_type]:
                        # Find and replace in original results
                        for idx, item in enumerate(results[asset_type]):
                            if item["version"] == fixed_item["version"]:
                                results[asset_type][idx] = fixed_item
                                break

                # Re-print only the fixed assets
                issues, warnings, ok_count = print_results(fixed_results)

                total_expected = len(get_active_versions(today_dir, fallback_max=13)) * ASSETS_PER_VERSION
                print(f"\n{'='*60}")
                if not issues:
                    print(f"  ALL FIXED — {len(fixed_assets)} re-rendered assets now passing QA")
                    print(f"  Overall: {ok_count}/{total_expected} assets verified")
                else:
                    print(f"  After fix: {len(fixed_assets) - len(issues)} fixed successfully, {len(issues)} still have issues")
                print(f"{'='*60}")

    if issues:
        sys.exit(1)


if __name__ == "__main__":
    main()
