#!/usr/bin/env python3
"""
Visual regression test — renders a fixture and compares against golden reference frames.

Uses ffmpeg SSIM to detect unintended visual changes from code modifications.
Golden references are stored in scripts/data/golden-frames/ and should be committed.

Usage:
    python3 scripts/regression_test.py --update-golden    # render fixture, save as golden reference
    python3 scripts/regression_test.py                    # render fixture, compare against golden
    python3 scripts/regression_test.py --quick            # compare latest output (skip re-render)
    python3 scripts/regression_test.py --threshold 0.90   # custom SSIM threshold (default 0.92)
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REMOTION_DIR = PROJECT_ROOT / "remotion-template"
GOLDEN_DIR = PROJECT_ROOT / "scripts" / "data" / "golden-frames"
FIXTURE_DIR = PROJECT_ROOT / "scripts" / "data" / "regression-fixture"

SSIM_PASS = 0.92   # Above this = pass (expected visual similarity)
SSIM_WARN = 0.85   # Below pass but above this = warning
# Below SSIM_WARN = fail

# Key frames: content frames + transition boundary regions
# The 0.10/0.20/0.40/0.60 positions target likely slide boundaries
# where crossfade, white flash, or parallax bugs would show
FRAME_POSITIONS = [0.0, 0.10, 0.20, 0.35, 0.40, 0.55, 0.60, 0.75, 0.95]


def ensure_fixture() -> Path:
    """Ensure a regression fixture JSON exists. Creates one from latest output if needed."""
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    fixture_path = FIXTURE_DIR / "fixture.json"

    if fixture_path.exists():
        return fixture_path

    # Find the most recent version JSON to use as a fixture
    candidates = []
    output_dir = PROJECT_ROOT / "output"
    for date_dir in sorted(output_dir.iterdir(), reverse=True):
        if date_dir.is_dir() and re.match(r"\d{4}-\d{2}-\d{2}", date_dir.name):
            v1 = date_dir / "gita_verse_v1.json"
            if v1.exists():
                candidates.append(v1)
                break

    if not candidates:
        # Fall back to latest_gita_verse.json
        latest = output_dir / "latest_gita_verse.json"
        if latest.exists():
            candidates.append(latest)

    if not candidates:
        print("[ERROR] No verse JSON found to create fixture. Run the pipeline first.")
        sys.exit(1)

    # Copy and sanitize (replace image paths with library references)
    source = candidates[0]
    with open(source) as f:
        data = json.load(f)

    # Replace absolute image paths with relative ones that work from remotion-template
    if "imageSet" in data:
        library_dir = REMOTION_DIR / "public" / "library"
        if library_dir.exists():
            # Find some library images to use as stable references
            lib_images = []
            for subdir in sorted(library_dir.iterdir()):
                if subdir.is_dir() and subdir.name != "_quarantine":
                    for img in sorted(subdir.glob("*.jpg"))[:2]:
                        lib_images.append(f"/library/{subdir.name}/{img.name}")
                if len(lib_images) >= 6:
                    break

            if lib_images:
                # Pad to match original imageSet length
                while len(lib_images) < len(data["imageSet"]):
                    lib_images.append(lib_images[-1])
                data["imageSet"] = lib_images[:len(data["imageSet"])]

    with open(fixture_path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"[SETUP] Created regression fixture from {source.name}")
    print(f"  Path: {fixture_path}")
    return fixture_path


def render_fixture(fixture_path: Path, output_path: Path) -> bool:
    """Render the fixture JSON to a video file."""
    rel_fixture = f"../{fixture_path.relative_to(PROJECT_ROOT)}"
    rel_output = str(output_path)

    print(f"[RENDER] Rendering fixture...")
    result = subprocess.run(
        ["npx", "remotion", "render", "src/index.ts", "GitaVerseDaily",
         f"--props={rel_fixture}", "--codec=h264", f"--output={rel_output}"],
        capture_output=True, text=True, timeout=300, cwd=str(REMOTION_DIR)
    )

    if result.returncode != 0:
        print(f"[ERROR] Render failed:\n{result.stderr[-500:]}")
        return False

    print(f"[RENDER] Done: {output_path}")
    return True


def get_duration(video_path: str) -> float:
    """Get video duration in seconds."""
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", video_path],
        capture_output=True, text=True, timeout=10
    )
    if result.returncode == 0 and result.stdout.strip():
        return float(result.stdout.strip())
    return 0


def extract_frames(video_path: str, output_dir: Path, prefix: str = "frame") -> list[Path]:
    """Extract key frames from a video at predefined positions."""
    duration = get_duration(video_path)
    if duration <= 0:
        return []

    frames = []
    for i, pos in enumerate(FRAME_POSITIONS):
        timestamp = max(0, min(pos * duration, duration - 0.1))
        out_path = output_dir / f"{prefix}_{i:02d}.png"
        result = subprocess.run(
            ["ffmpeg", "-y", "-ss", str(timestamp), "-i", video_path,
             "-frames:v", "1", "-q:v", "2", str(out_path)],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0 and out_path.exists():
            frames.append(out_path)

    return frames


def compute_ssim(img_a: str, img_b: str) -> float:
    """Compute SSIM between two images using ffmpeg. Returns -1 on failure."""
    result = subprocess.run(
        ["ffmpeg", "-i", img_a, "-i", img_b,
         "-lavfi", "ssim", "-f", "null", "-"],
        capture_output=True, text=True, timeout=15
    )

    # Parse SSIM from stderr (ffmpeg writes filter output there)
    output = result.stderr
    match = re.search(r"All:([\d.]+)", output)
    if match:
        return float(match.group(1))
    return -1


def update_golden(fixture_path: Path) -> None:
    """Render fixture and save frames as golden reference."""
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        video_path = Path(tmpdir) / "regression-render.mp4"

        if not render_fixture(fixture_path, video_path):
            sys.exit(1)

        # Extract key frames
        frames = extract_frames(str(video_path), Path(tmpdir), "golden")
        if not frames:
            print("[ERROR] Failed to extract frames from render.")
            sys.exit(1)

        # Copy to golden dir
        for old_frame in GOLDEN_DIR.glob("golden_*.png"):
            old_frame.unlink()

        for frame in frames:
            dest = GOLDEN_DIR / frame.name
            dest.write_bytes(frame.read_bytes())

        # Save metadata
        meta = {
            "frameCount": len(frames),
            "positions": FRAME_POSITIONS[:len(frames)],
            "fixture": str(fixture_path.relative_to(PROJECT_ROOT)),
            "duration": get_duration(str(video_path)),
        }
        with open(GOLDEN_DIR / "metadata.json", "w") as f:
            json.dump(meta, f, indent=2)
            f.write("\n")

    print(f"\n[GOLDEN] Saved {len(frames)} golden reference frames to {GOLDEN_DIR}/")
    print(f"  Commit these frames to version control for CI comparison.")


def run_comparison(fixture_path: Path, threshold: float, quick: bool = False) -> bool:
    """Render fixture (or use existing), compare against golden, report SSIM."""
    # Check golden frames exist
    golden_frames = sorted(GOLDEN_DIR.glob("golden_*.png"))
    if not golden_frames:
        print("[ERROR] No golden reference frames found.")
        print("  Run: python3 scripts/regression_test.py --update-golden")
        sys.exit(1)

    with tempfile.TemporaryDirectory() as tmpdir:
        if quick:
            # Use latest rendered output
            output_dir = PROJECT_ROOT / "output"
            latest_video = None
            for date_dir in sorted(output_dir.iterdir(), reverse=True):
                if date_dir.is_dir() and re.match(r"\d{4}-\d{2}-\d{2}", date_dir.name):
                    # Dynamic: find any rendered video (handles any version count or naming)
                    candidates = sorted(date_dir.glob("gita-irl-v*-final.mp4"))
                    if not candidates:
                        candidates = sorted(date_dir.glob("gita-daily-v*-final.mp4"))
                    if candidates:
                        latest_video = candidates[0]
                if latest_video:
                    break

            if not latest_video:
                print("[ERROR] No rendered video found for --quick comparison.")
                sys.exit(1)

            print(f"[QUICK] Using existing render: {latest_video.name}")
            video_path = latest_video
        else:
            video_path = Path(tmpdir) / "regression-render.mp4"
            if not render_fixture(fixture_path, video_path):
                sys.exit(1)

        # Extract frames from current render
        current_frames = extract_frames(str(video_path), Path(tmpdir), "current")
        if not current_frames:
            print("[ERROR] Failed to extract frames from current render.")
            sys.exit(1)

        # Compare each pair
        print(f"\n{'='*60}")
        print(f"  VISUAL REGRESSION TEST")
        print(f"  Golden: {len(golden_frames)} frames  |  Current: {len(current_frames)} frames")
        print(f"  Threshold: SSIM >= {threshold}")
        print(f"{'='*60}\n")

        pairs = min(len(golden_frames), len(current_frames))
        results = []
        all_pass = True

        for i in range(pairs):
            ssim = compute_ssim(str(golden_frames[i]), str(current_frames[i]))

            if ssim < 0:
                status = "ERROR"
                all_pass = False
            elif ssim >= threshold:
                status = "PASS"
            elif ssim >= SSIM_WARN:
                status = "WARN"
            else:
                status = "FAIL"
                all_pass = False

            pos_label = f"{FRAME_POSITIONS[i]*100:.0f}%" if i < len(FRAME_POSITIONS) else "?"
            results.append({"frame": i, "position": pos_label, "ssim": ssim, "status": status})
            print(f"  Frame {i} ({pos_label:>4s}):  SSIM={ssim:.4f}  [{status}]")

        # Summary
        print(f"\n{'='*60}")
        fails = sum(1 for r in results if r["status"] == "FAIL")
        warns = sum(1 for r in results if r["status"] == "WARN")
        passes = sum(1 for r in results if r["status"] == "PASS")
        avg_ssim = sum(r["ssim"] for r in results if r["ssim"] >= 0) / max(
            sum(1 for r in results if r["ssim"] >= 0), 1
        )

        if all_pass and warns == 0:
            print(f"  ALL PASS — {passes}/{pairs} frames, avg SSIM {avg_ssim:.4f}")
        elif all_pass:
            print(f"  PASS with {warns} warnings — {passes} pass, {warns} warn, avg SSIM {avg_ssim:.4f}")
        else:
            print(f"  FAILED — {fails} failures, {warns} warnings, {passes} pass")
            print(f"  Avg SSIM: {avg_ssim:.4f}")
            print(f"\n  If this is intentional, update golden references:")
            print(f"    python3 scripts/regression_test.py --update-golden")

        print(f"{'='*60}")
        return all_pass


def main():
    parser = argparse.ArgumentParser(description="Visual regression test for Gita Daily reels")
    parser.add_argument("--update-golden", action="store_true",
                        help="Render fixture and save as golden reference")
    parser.add_argument("--quick", action="store_true",
                        help="Compare latest output (skip re-render)")
    parser.add_argument("--threshold", type=float, default=SSIM_PASS,
                        help=f"SSIM threshold for pass (default: {SSIM_PASS})")
    args = parser.parse_args()

    fixture_path = ensure_fixture()

    if args.update_golden:
        update_golden(fixture_path)
    else:
        passed = run_comparison(fixture_path, args.threshold, quick=args.quick)
        sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
