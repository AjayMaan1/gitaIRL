#!/usr/bin/env python3
"""
QA check for AI-generated images (Gemini Imagen) before video rendering.

Validates image dimensions, file size, luminance zones for text overlays,
watermark artifacts, and optional theme color matching.

Checks images in two locations:
  1. output/YYYY-MM-DD/images/     (daily generated images)
  2. remotion-template/public/library/generated/  (library images)

Usage:
    python scripts/qa_images.py                          # QA today's images
    python scripts/qa_images.py --date 2026-04-11
    python scripts/qa_images.py --theme saffron          # include theme color check
    python scripts/qa_images.py --path path/to/images/   # check specific directory
    python scripts/qa_images.py --strict                  # treat warnings as errors
"""

import argparse
import sys
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
REMOTION_GENERATED_DIR = (
    PROJECT_ROOT / "remotion-template" / "public" / "library" / "generated"
)

# ── Image constraints ─────────────────────────────────────────────────────
EXPECTED_WIDTH = 1080
EXPECTED_HEIGHT = 1920

MIN_FILE_SIZE_KB = 200      # below this: likely blank or corrupt
WARN_FILE_SIZE_MB = 5       # above this: worth flagging for render performance

TOP_ZONE_FRACTION = 0.40    # top 40% reserved for text overlay
TOP_LUMINANCE_MAX = 135     # dark-ish (0-255 scale); gradient overlay handles remaining contrast

BOTTOM_ZONE_FRACTION = 0.25 # bottom 25% reserved for captions
BOTTOM_LUMINANCE_MAX = 140  # dark-ish; gradient overlay + vignette handle remaining

# Watermark detection region (bottom-right corner)
WATERMARK_REGION_W = 200
WATERMARK_REGION_H = 80
WATERMARK_BRIGHT_THRESHOLD = 200   # pixel luminance considered "bright"
WATERMARK_BRIGHT_RATIO = 0.15      # flag if >15% of region is bright

# ── Theme hue ranges ──────────────────────────────────────────────────────
THEME_HUE_RANGES = {
    "saffron": [(15, 45)],
    "gold":    [(40, 60)],
    "blue":    [(200, 260)],
    "teal":    [(160, 200)],
    "purple":  [(260, 310)],
    "crimson": [(340, 360), (0, 15)],
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


# ── Helpers ───────────────────────────────────────────────────────────────

def get_luminance(pixels: np.ndarray) -> float:
    """Compute average luminance from an RGB pixel array using Rec. 709 weights."""
    if pixels.ndim == 3 and pixels.shape[2] >= 3:
        lum = 0.2126 * pixels[:, :, 0] + 0.7152 * pixels[:, :, 1] + 0.0722 * pixels[:, :, 2]
        return float(np.mean(lum))
    return float(np.mean(pixels))


def get_dominant_hue(img: Image.Image) -> float:
    """Return the dominant hue (0-360) of the image by sampling the most saturated pixels."""
    hsv = img.convert("HSV")
    arr = np.array(hsv)
    h = arr[:, :, 0].astype(float) * 2.0   # PIL HSV hue is 0-179, scale to 0-358
    s = arr[:, :, 1].astype(float)

    # Only consider pixels with meaningful saturation (>30 out of 255)
    mask = s > 30
    if np.sum(mask) < 100:
        return -1.0  # image is mostly desaturated, skip hue check

    weighted_hue = np.average(h[mask], weights=s[mask])
    return float(weighted_hue)


def hue_in_range(hue: float, ranges: list) -> bool:
    """Check if a hue value falls within any of the given (min, max) ranges."""
    for lo, hi in ranges:
        if lo <= hue <= hi:
            return True
    return False


# ── Check functions ───────────────────────────────────────────────────────

def check_image(path: Path, theme: str = None) -> dict:
    """Run all QA checks on a single image. Returns structured result."""
    result = {
        "path": str(path),
        "name": path.name,
        "issues": [],
        "warnings": [],
    }

    # ── File size ──
    size_bytes = path.stat().st_size
    size_kb = size_bytes / 1024
    result["size_kb"] = round(size_kb, 1)

    if size_kb < MIN_FILE_SIZE_KB:
        result["issues"].append(f"File too small ({size_kb:.0f} KB < {MIN_FILE_SIZE_KB} KB), likely blank or corrupt")
    elif size_kb > WARN_FILE_SIZE_MB * 1024:
        result["warnings"].append(f"File very large ({size_kb / 1024:.1f} MB > {WARN_FILE_SIZE_MB} MB)")

    # ── Open image ──
    try:
        img = Image.open(path)
        img.load()  # force full decode to catch corrupt files
    except Exception as e:
        result["issues"].append(f"Cannot open image: {e}")
        return result

    width, height = img.size
    result["dimensions"] = f"{width}x{height}"

    # ── Dimensions ──
    if width != EXPECTED_WIDTH or height != EXPECTED_HEIGHT:
        result["issues"].append(
            f"Wrong dimensions {width}x{height}, expected {EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
        )

    # Convert to RGB for analysis
    rgb = img.convert("RGB")
    pixels = np.array(rgb)

    # ── Top zone luminance ──
    top_cutoff = int(height * TOP_ZONE_FRACTION)
    top_pixels = pixels[:top_cutoff, :, :]
    top_lum = get_luminance(top_pixels)
    result["top_luminance"] = round(top_lum, 1)

    if top_lum >= TOP_LUMINANCE_MAX:
        result["issues"].append(
            f"Top {int(TOP_ZONE_FRACTION * 100)}% too bright (luminance {top_lum:.0f} >= {TOP_LUMINANCE_MAX}), text overlay will be hard to read"
        )

    # ── Bottom zone luminance ──
    bottom_start = int(height * (1 - BOTTOM_ZONE_FRACTION))
    bottom_pixels = pixels[bottom_start:, :, :]
    bottom_lum = get_luminance(bottom_pixels)
    result["bottom_luminance"] = round(bottom_lum, 1)

    if bottom_lum >= BOTTOM_LUMINANCE_MAX:
        result["issues"].append(
            f"Bottom {int(BOTTOM_ZONE_FRACTION * 100)}% too bright (luminance {bottom_lum:.0f} >= {BOTTOM_LUMINANCE_MAX}), caption zone will be hard to read"
        )

    # ── Watermark detection ──
    # Primary: GeminiEngine (detects modern star/sparkle watermarks)
    _wm_detected_by_engine = False
    try:
        from remove_ai_watermarks.gemini_engine import GeminiEngine
        import cv2 as _cv2
        _engine = GeminiEngine()
        _img_cv = _cv2.imread(str(path))
        if _img_cv is not None:
            _wm_result = _engine.detect_watermark(_img_cv)
            if _wm_result.detected and _wm_result.confidence >= 0.50:
                _wm_detected_by_engine = True
                result["issues"].append(
                    f"Gemini watermark detected (confidence: {_wm_result.confidence:.0%})"
                )
    except ImportError:
        pass
    except Exception:
        pass

    # Fallback: brightness heuristics (catches old-style bright text watermarks)
    if not _wm_detected_by_engine:
        wm_x = max(0, width - WATERMARK_REGION_W)
        wm_y = max(0, height - WATERMARK_REGION_H)
        wm_region = pixels[wm_y:, wm_x:, :]
        wm_lum = 0.2126 * wm_region[:, :, 0] + 0.7152 * wm_region[:, :, 1] + 0.0722 * wm_region[:, :, 2]
        total_wm_pixels = wm_lum.size
        bright_count = int(np.sum(wm_lum > WATERMARK_BRIGHT_THRESHOLD))
        bright_ratio = bright_count / total_wm_pixels if total_wm_pixels > 0 else 0

        if bright_ratio > WATERMARK_BRIGHT_RATIO:
            result["warnings"].append(
                f"Possible watermark in bottom-right corner ({bright_ratio:.0%} bright pixels > {WATERMARK_BRIGHT_RATIO:.0%} threshold)"
            )

    # ── Theme color match (soft check) ──
    if theme and theme in THEME_HUE_RANGES:
        dominant_hue = get_dominant_hue(img)
        result["dominant_hue"] = round(dominant_hue, 1)

        if dominant_hue < 0:
            result["warnings"].append(
                f"Image is mostly desaturated, cannot verify theme '{theme}'"
            )
        elif not hue_in_range(dominant_hue, THEME_HUE_RANGES[theme]):
            expected_ranges = ", ".join(f"{lo}-{hi}" for lo, hi in THEME_HUE_RANGES[theme])
            result["warnings"].append(
                f"Dominant hue {dominant_hue:.0f} does not match theme '{theme}' (expected hue {expected_ranges})"
            )

    return result


# ── Directory scanning ────────────────────────────────────────────────────

def find_images(directory: Path) -> list:
    """Find all image files in a directory (non-recursive)."""
    if not directory.exists():
        return []
    return sorted(
        p for p in directory.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def collect_image_dirs(date_str: str, custom_path: str = None) -> list:
    """Build list of (label, directory) pairs to scan."""
    dirs = []

    if custom_path:
        p = Path(custom_path).resolve()
        dirs.append((str(p), p))
        return dirs

    # New layout: output/{chapter}/{verse}/{angle}/images/
    from output_paths import current_verse, verse_dir, list_angles
    cv = current_verse()
    if cv:
        ch, vs = cv
        vdir = verse_dir(ch, vs)
        # Verse-level images
        verse_images = vdir / "images"
        if verse_images.exists():
            dirs.append((f"output/{ch}/{vs}/images", verse_images))
        # Per-angle images
        for angle in list_angles(ch, vs):
            angle_images = vdir / angle / "images"
            if angle_images.exists():
                dirs.append((f"output/{ch}/{vs}/{angle}/images", angle_images))

    # Legacy fallback: output/{date}/images/
    if not dirs:
        daily_images = OUTPUT_DIR / date_str / "images"
        dirs.append((f"output/{date_str}/images", daily_images))

    return dirs


# ── Display ───────────────────────────────────────────────────────────────

def print_result(r: dict):
    """Print a single image result line."""
    name = r["name"]
    dims = r.get("dimensions", "???")
    size = r.get("size_kb", 0)

    if r["issues"]:
        status = "FAIL"
        marker = "[X]"
    elif r["warnings"]:
        status = "WARNING"
        marker = "[!]"
    else:
        status = "OK"
        marker = "[+]"

    print(f"    {marker} {name} ({dims}, {size:.0f} KB) ... {status}")

    for issue in r["issues"]:
        print(f"        FAIL: {issue}")
    for warning in r["warnings"]:
        print(f"        WARN: {warning}")


def print_summary(all_results: list, strict: bool = False):
    """Print final summary counts."""
    ok = sum(1 for r in all_results if not r["issues"] and not r["warnings"])
    warnings = sum(1 for r in all_results if r["warnings"] and not r["issues"])
    fails = sum(1 for r in all_results if r["issues"])
    total = len(all_results)

    all_issues = []
    all_warnings = []
    for r in all_results:
        for issue in r["issues"]:
            all_issues.append(f"{r['name']}: {issue}")
        for w in r["warnings"]:
            all_warnings.append(f"{r['name']}: {w}")

    print(f"\n{'=' * 65}")

    if all_issues:
        print(f"  FAILURES ({len(all_issues)}):")
        for issue in all_issues:
            print(f"    [X] {issue}")

    if all_warnings:
        print(f"  WARNINGS ({len(all_warnings)}):")
        for w in all_warnings:
            print(f"    [!] {w}")

    if not all_issues and not all_warnings:
        print(f"  ALL CLEAR ... {ok}/{total} images passed all checks")
    else:
        print(f"  {ok} OK, {warnings} warnings, {fails} failures out of {total} images")

    print(f"{'=' * 65}")

    return all_issues, all_warnings


# ── Main ──────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="QA check for AI-generated Gita verse images"
    )
    parser.add_argument("--date", help="Date to check (YYYY-MM-DD), default: today")
    parser.add_argument("--theme", choices=list(THEME_HUE_RANGES.keys()),
                        help="Check dominant color against theme")
    parser.add_argument("--path", help="Check a specific directory instead of defaults")
    parser.add_argument("--strict", action="store_true",
                        help="Treat warnings as errors (exit 1)")
    args = parser.parse_args()

    date_str = args.date or date.today().strftime("%Y-%m-%d")
    dirs = collect_image_dirs(date_str, custom_path=args.path)

    print(f"[IMAGE QA] {date_str}")
    if args.theme:
        print(f"[IMAGE QA] Theme check: {args.theme}")
    print("=" * 65)

    all_results = []
    found_any = False

    for label, directory in dirs:
        images = find_images(directory)
        print(f"\n  {label}/ ({len(images)} images)")
        if not images:
            print(f"    (no images found)")
            continue

        found_any = True
        for img_path in images:
            r = check_image(img_path, theme=args.theme)
            all_results.append(r)
            print_result(r)

    if not found_any:
        print(f"\n[ERROR] No images found in any checked directory.")
        sys.exit(1)

    all_issues, all_warnings = print_summary(all_results, strict=args.strict)

    if all_issues or (args.strict and all_warnings):
        sys.exit(1)


if __name__ == "__main__":
    main()
