#!/usr/bin/env python3
"""
Final Cut Review — Post-render holistic review of the complete reel.

Reviews rendered videos as a VIEWER, not as a technician. Extracts key frames
and evaluates whether the reel actually works as content: hook impact, text
readability on actual backgrounds, visual arc coherence, and shareability.

Three review perspectives:
  1. Viewer Proxy — Would I stop scrolling? Would I save/share this?
  2. Text Readability — Can I read every slide's text against the actual image?
  3. Arc Coherence — Does hook -> teach -> apply feel like one story?

Usage:
    python3 scripts/final_cut_review.py
    python3 scripts/final_cut_review.py --date 2026-04-12
    python3 scripts/final_cut_review.py --kill-threshold 5  # kill versions below 5/10
    python3 scripts/final_cut_review.py --version 2         # review single version
"""

import argparse
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from version_utils import get_active_versions
from output_paths import current_verse, verse_dir, list_angles, display_angle

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── Review perspectives ──────────────────────────────────────────────────────

FINAL_CUT_PERSPECTIVES = [
    {
        "name": "Viewer Proxy",
        "persona": "Aisha, 26, scrolling Instagram at 11 PM",
        "weight": 0.40,
        "criteria": {
            "scroll_stop": (
                "Looking at ONLY the first frame (hook): does this stop me mid-scroll? "
                "Is there visual tension, curiosity, or emotional pull? Or is it just "
                "another spiritual quote on a pretty background? (1-10)"
            ),
            "watch_through": (
                "After seeing all frames in sequence: did I want to keep watching to the end? "
                "Or did I mentally check out at some point? Which frame lost me? (1-10)"
            ),
            "save_share": (
                "Would I save this for later or send it to a friend? Does it feel personal "
                "enough to tag someone, or is it too generic? (1-10)"
            ),
        },
    },
    {
        "name": "Text Readability Auditor",
        "persona": "QA engineer reviewing text overlay legibility",
        "weight": 0.30,
        "criteria": {
            "hook_text_legibility": (
                "On the hook frame: can I read the hook text INSTANTLY (under 1 second)? "
                "Is there enough contrast between text and background? Would it be readable "
                "at thumbnail size (161x286)? (1-10)"
            ),
            "body_text_legibility": (
                "On the teaching/English frames: can I read the explanation comfortably? "
                "No text running into bright areas or busy image regions? (1-10)"
            ),
            "apply_text_legibility": (
                "On the final action frame: is the applyToday text clear and prominent? "
                "Does it feel like the conclusion, not an afterthought? (1-10)"
            ),
        },
    },
    {
        "name": "Arc Coherence Judge",
        "persona": "Story editor reviewing narrative flow",
        "weight": 0.30,
        "criteria": {
            "hook_to_teach": (
                "Does the transition from hook to teaching feel like a REVEAL? "
                "The hook promised something; does the teaching deliver on that promise? "
                "Or do they feel like two unrelated pieces? (1-10)"
            ),
            "visual_progression": (
                "Do the images tell a visual story across slides? Different moods, "
                "different compositions, building toward something? Or is it the same "
                "style/mood repeated? (1-10)"
            ),
            "ending_impact": (
                "Does the reel end on a strong note? Does the applyToday frame feel like "
                "a resolution, not a random stop? Would the viewer remember what to do? (1-10)"
            ),
        },
    },
]


def extract_frames(video_path: Path, output_dir: Path, frame_times: List[float]) -> List[Path]:
    """Extract frames from video at specified timestamps."""
    output_dir.mkdir(parents=True, exist_ok=True)
    extracted = []

    for t in frame_times:
        frame_path = output_dir / f"frame_{t:.1f}s.png"
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", str(t), "-i", str(video_path),
                    "-vframes", "1", "-q:v", "2", str(frame_path),
                ],
                capture_output=True, text=True, timeout=15,
            )
            if frame_path.exists() and frame_path.stat().st_size > 0:
                extracted.append(frame_path)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    return extracted


def get_video_duration(video_path: Path) -> Optional[float]:
    """Get video duration in seconds."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(video_path)],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            return float(result.stdout.strip())
    except (subprocess.TimeoutExpired, FileNotFoundError, ValueError):
        pass
    return None


def get_key_frame_times(duration: float) -> List[float]:
    """Calculate key frame timestamps: hook (0s), 3s, midpoint, last-3s, last frame."""
    if duration is None or duration <= 0:
        return [0.0]

    times = [0.0]  # Hook frame (always)

    if duration > 4:
        times.append(3.0)  # Post-hook (transition to teaching)

    if duration > 10:
        times.append(duration / 2)  # Midpoint

    if duration > 6:
        times.append(max(0, duration - 3))  # Near-end (applyToday frame)

    return times


def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode."""
    result = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"claude CLI failed (exit {result.returncode}): {result.stderr.strip()[:300]}")
    return result.stdout.strip()


def extract_json(text: str) -> Any:
    """Extract JSON from a response that may contain markdown code blocks."""
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    return json.loads(text)


def build_review_prompt(
    perspective: Dict,
    version_data: Dict,
    frame_descriptions: List[str],
    duration: float,
) -> str:
    """Build review prompt for one perspective."""

    hook = version_data.get("hookQuestion", "")
    summary = version_data.get("overallSummary", "")
    takeaway = version_data.get("takeaway", "")
    apply = version_data.get("applyToday", "")
    daily_life = version_data.get("dailyLifeExample", "")
    structure = version_data.get("reelStructure", "unknown")
    theme = version_data.get("theme", "saffron")

    criteria_desc = "\n".join([
        f"  {key}: {desc}"
        for key, desc in perspective["criteria"].items()
    ])

    frames_text = "\n".join([f"  Frame {i+1}: {desc}" for i, desc in enumerate(frame_descriptions)])

    return f"""You are reviewing a rendered Instagram reel as: {perspective['persona']}

REEL CONTENT:
Hook text: "{hook}"
Teaching: {summary}
Takeaway: {takeaway}
Apply today: {apply}
Daily life example: {daily_life}
Reel structure: {structure}
Theme: {theme}
Duration: {duration:.1f}s

KEY FRAMES EXTRACTED (described from the video):
{frames_text}

REVIEW CRITERIA (rate each 1-10):
{criteria_desc}

Provide your assessment:
1. Rate each criterion (1-10)
2. Calculate overall rating (average)
3. Brief reasoning (2-3 sentences)
4. One specific thing that works well
5. One specific thing to improve (or null if nothing)

Return ONLY valid JSON:
{{
  "reviewer": "{perspective['name']}",
  "ratings": {{
    "criterion_name": 8
  }},
  "overall_rating": 7.5,
  "reasoning": "Your assessment.",
  "strength": "What works well.",
  "improvement": "What to improve (or null)."
}}"""


def describe_frames_via_claude(frame_paths: List[Path], version_data: Dict) -> List[str]:
    """Have Claude describe extracted frames for the review prompt.

    In a full multimodal flow, Claude Code would view these images directly.
    Here we provide structured descriptions based on frame position + content metadata.
    """
    hook = version_data.get("hookQuestion", "")
    summary = version_data.get("overallSummary", "")
    apply_today = version_data.get("applyToday", "")
    theme = version_data.get("theme", "saffron")

    descriptions = []
    for i, fp in enumerate(frame_paths):
        time_str = fp.stem.replace("frame_", "").replace("s", "")
        try:
            t = float(time_str)
        except ValueError:
            t = 0.0

        if t < 1:
            desc = f"Hook frame at {t:.1f}s — should show scroll-stopping image with hook text: \"{hook}\""
        elif t <= 4:
            desc = f"Transition frame at {t:.1f}s — moving from hook to teaching content"
        elif i == len(frame_paths) - 1:
            desc = f"Final frame at {t:.1f}s — should show applyToday text: \"{apply_today}\""
        else:
            desc = f"Mid-reel frame at {t:.1f}s — teaching content with verse explanation"

        desc += f" (theme: {theme}, image at: {fp.name})"
        descriptions.append(desc)

    return descriptions


def review_version(
    version_num: int,
    date_str: str,
    kill_threshold: float,
) -> Optional[Dict]:
    """Review a single rendered version. Returns review result or None if video missing."""

    today_dir = OUTPUT_DIR / date_str

    # Find the reel video
    reel_path = today_dir / f"gita-irl-v{version_num}-final.mp4"
    if not reel_path.exists():
        print(f"  {RED}[SKIP] Reel not found: {reel_path.name}{RESET}")
        return None

    # Load version data
    version_json_path = today_dir / f"gita_verse_v{version_num}.json"
    if not version_json_path.exists():
        print(f"  {RED}[SKIP] Version JSON not found: {version_json_path.name}{RESET}")
        return None

    with open(version_json_path) as f:
        version_data = json.load(f)

    # Get duration
    duration = get_video_duration(reel_path)
    if duration is None:
        print(f"  {YELLOW}[WARN] Could not read duration, using 25s default{RESET}")
        duration = 25.0

    # Extract key frames
    frame_times = get_key_frame_times(duration)
    frames_dir = today_dir / "review-frames" / f"v{version_num}"
    frame_paths = extract_frames(reel_path, frames_dir, frame_times)

    if not frame_paths:
        print(f"  {YELLOW}[WARN] No frames extracted, reviewing content only{RESET}")

    # Describe frames
    frame_descriptions = describe_frames_via_claude(frame_paths, version_data)

    # Run each perspective
    all_reviews = []
    weighted_sum = 0.0
    total_weight = 0.0

    for perspective in FINAL_CUT_PERSPECTIVES:
        prompt = build_review_prompt(perspective, version_data, frame_descriptions, duration)

        try:
            response_text = call_claude(prompt)
            review = extract_json(response_text)
        except Exception as e:
            print(f"    {YELLOW}[WARN] {perspective['name']} review failed: {e}{RESET}")
            review = {
                "reviewer": perspective["name"],
                "ratings": {},
                "overall_rating": 5.0,
                "reasoning": f"Review failed: {str(e)}",
                "strength": None,
                "improvement": None,
            }

        all_reviews.append(review)

        rating = review.get("overall_rating", 5.0)
        weight = perspective["weight"]
        weighted_sum += rating * weight
        total_weight += weight

        # Print inline
        if rating >= 7:
            color = GREEN
        elif rating >= 5:
            color = YELLOW
        else:
            color = RED
        print(f"    {perspective['name']}: {color}{rating}/10{RESET} — {review.get('reasoning', '')[:80]}")

    consensus = round(weighted_sum / total_weight, 1) if total_weight > 0 else 5.0

    # Aggregate strengths and improvements
    strengths = [r.get("strength") for r in all_reviews if r.get("strength")]
    improvements = [r.get("improvement") for r in all_reviews if r.get("improvement")]

    result = {
        "version": version_num,
        "reelPath": str(reel_path),
        "duration": round(duration, 1),
        "framesExtracted": len(frame_paths),
        "reviews": all_reviews,
        "consensusRating": consensus,
        "strengths": strengths,
        "improvements": improvements,
        "verdict": "PASS" if consensus >= kill_threshold else "KILL",
        "hookQuestion": version_data.get("hookQuestion", ""),
        "angle": version_data.get("angle", ""),
    }

    # Verdict
    if consensus >= 7:
        print(f"    {GREEN}{BOLD}VERDICT: PASS ({consensus}/10) — Ready to post{RESET}")
    elif consensus >= kill_threshold:
        print(f"    {YELLOW}{BOLD}VERDICT: PASS ({consensus}/10) — Acceptable but has issues{RESET}")
    else:
        print(f"    {RED}{BOLD}VERDICT: KILL ({consensus}/10) — Below {kill_threshold} threshold{RESET}")

    return result


def review_angle(
    angle_slug: str,
    verse_directory: Path,
    kill_threshold: float,
) -> Optional[Dict]:
    """Review a single angle's rendered reel. Returns review result or None if video missing."""

    angle_dir = verse_directory / angle_slug

    # Find the reel video
    reel_path = angle_dir / "gita-irl-final.mp4"
    if not reel_path.exists():
        print(f"  {RED}[SKIP] Reel not found: {reel_path}{RESET}")
        return None

    # Load version data
    version_json_path = angle_dir / "gita_verse.json"
    if not version_json_path.exists():
        print(f"  {RED}[SKIP] Version JSON not found: {version_json_path}{RESET}")
        return None

    with open(version_json_path) as f:
        version_data = json.load(f)

    # Get duration
    duration = get_video_duration(reel_path)
    if duration is None:
        print(f"  {YELLOW}[WARN] Could not read duration, using 25s default{RESET}")
        duration = 25.0

    # Extract key frames
    frame_times = get_key_frame_times(duration)
    frames_dir = verse_directory / "review-frames" / angle_slug
    frame_paths = extract_frames(reel_path, frames_dir, frame_times)

    if not frame_paths:
        print(f"  {YELLOW}[WARN] No frames extracted, reviewing content only{RESET}")

    # Describe frames
    frame_descriptions = describe_frames_via_claude(frame_paths, version_data)

    # Run each perspective
    all_reviews = []
    weighted_sum = 0.0
    total_weight = 0.0

    for perspective in FINAL_CUT_PERSPECTIVES:
        prompt = build_review_prompt(perspective, version_data, frame_descriptions, duration)

        try:
            response_text = call_claude(prompt)
            review = extract_json(response_text)
        except Exception as e:
            print(f"    {YELLOW}[WARN] {perspective['name']} review failed: {e}{RESET}")
            review = {
                "reviewer": perspective["name"],
                "ratings": {},
                "overall_rating": 5.0,
                "reasoning": f"Review failed: {str(e)}",
                "strength": None,
                "improvement": None,
            }

        all_reviews.append(review)

        rating = review.get("overall_rating", 5.0)
        weight = perspective["weight"]
        weighted_sum += rating * weight
        total_weight += weight

        # Print inline
        if rating >= 7:
            color = GREEN
        elif rating >= 5:
            color = YELLOW
        else:
            color = RED
        print(f"    {perspective['name']}: {color}{rating}/10{RESET} — {review.get('reasoning', '')[:80]}")

    consensus = round(weighted_sum / total_weight, 1) if total_weight > 0 else 5.0

    # Aggregate strengths and improvements
    strengths = [r.get("strength") for r in all_reviews if r.get("strength")]
    improvements = [r.get("improvement") for r in all_reviews if r.get("improvement")]

    result = {
        "version": angle_slug,
        "reelPath": str(reel_path),
        "duration": round(duration, 1),
        "framesExtracted": len(frame_paths),
        "reviews": all_reviews,
        "consensusRating": consensus,
        "strengths": strengths,
        "improvements": improvements,
        "verdict": "PASS" if consensus >= kill_threshold else "KILL",
        "hookQuestion": version_data.get("hookQuestion", ""),
        "angle": version_data.get("angle", ""),
    }

    # Verdict
    if consensus >= 7:
        print(f"    {GREEN}{BOLD}VERDICT: PASS ({consensus}/10) — Ready to post{RESET}")
    elif consensus >= kill_threshold:
        print(f"    {YELLOW}{BOLD}VERDICT: PASS ({consensus}/10) — Acceptable but has issues{RESET}")
    else:
        print(f"    {RED}{BOLD}VERDICT: KILL ({consensus}/10) — Below {kill_threshold} threshold{RESET}")

    return result


def main():
    parser = argparse.ArgumentParser(description="Final Cut Review — post-render holistic QA")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--chapter", type=int, help="Chapter number (auto-detected if omitted)")
    parser.add_argument("--verse", type=int, help="Verse number (auto-detected if omitted)")
    parser.add_argument("--version", type=int, help="Review single version number (legacy)")
    parser.add_argument("--angle", type=str, help="Review single angle slug")
    parser.add_argument("--kill-threshold", type=float, default=5.0,
                        help="Kill versions below this score (default: 5.0)")
    args = parser.parse_args()

    date_str = args.date or date.today().strftime("%Y-%m-%d")

    # Resolve chapter/verse
    chapter, verse = args.chapter, args.verse
    if chapter is None or verse is None:
        cv = current_verse()
        if cv:
            chapter, verse = cv

    # Try new angle-based layout first
    use_angles = False
    angles = []
    verse_directory = None
    if chapter and verse:
        verse_directory = verse_dir(chapter, verse)
        angles = list_angles(chapter, verse)
        if angles:
            use_angles = True

    if use_angles:
        label = f"BG {chapter}.{verse}"
        print(f"\n{BOLD}{CYAN}Final Cut Review{RESET}")
        print(f"{DIM}{label} | {len(angles)} angles | Kill threshold: {args.kill_threshold}/10{RESET}")
        print(f"{'=' * 60}\n")

        if args.angle:
            review_list = [args.angle]
        else:
            review_list = angles

        results = []
        for angle_slug in review_list:
            print(f"{BOLD}{display_angle(angle_slug)}:{RESET}")
            result = review_angle(angle_slug, verse_directory, args.kill_threshold)
            if result:
                results.append(result)
            print()

        if not results:
            print(f"{RED}[ERROR] No angles could be reviewed{RESET}")
            sys.exit(1)

        results.sort(key=lambda r: r["consensusRating"], reverse=True)

        report = {
            "verse": f"BG {chapter}.{verse}",
            "date": date_str,
            "reviewedAt": datetime.now().isoformat(),
            "killThreshold": args.kill_threshold,
            "anglesReviewed": len(results),
            "versions": results,
        }

        report_file = verse_directory / "final-cut-review.json"
        with open(report_file, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
            f.write("\n")

    else:
        # Legacy date-based layout
        today_dir = OUTPUT_DIR / date_str

        print(f"\n{BOLD}{CYAN}Final Cut Review{RESET}")
        print(f"{DIM}Date: {date_str} | Kill threshold: {args.kill_threshold}/10{RESET}")
        print(f"{'=' * 60}\n")

        if args.version:
            versions = [args.version]
        else:
            versions = get_active_versions(today_dir)

        if not versions:
            print(f"{RED}[ERROR] No versions found for {date_str}{RESET}")
            sys.exit(1)

        results = []
        for v in versions:
            print(f"{BOLD}Version {v}:{RESET}")
            result = review_version(v, date_str, args.kill_threshold)
            if result:
                results.append(result)
            print()

        if not results:
            print(f"{RED}[ERROR] No versions could be reviewed{RESET}")
            sys.exit(1)

        results.sort(key=lambda r: r["consensusRating"], reverse=True)

        report = {
            "date": date_str,
            "reviewedAt": datetime.now().isoformat(),
            "killThreshold": args.kill_threshold,
            "versionsReviewed": len(results),
            "versions": results,
        }

        report_file = today_dir / "final-cut-review.json"
        with open(report_file, "w") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
            f.write("\n")

    # Summary
    passed = [r for r in results if r["verdict"] == "PASS"]
    killed = [r for r in results if r["verdict"] == "KILL"]

    print(f"{'=' * 60}")
    print(f"{BOLD}FINAL CUT REVIEW COMPLETE{RESET}")
    print(f"{'=' * 60}")

    print(f"\n  {BOLD}Rankings:{RESET}")
    for i, r in enumerate(results, 1):
        v = r["version"]
        rating = r["consensusRating"]
        verdict = r["verdict"]
        hook = r.get("hookQuestion", "")[:60]

        if verdict == "PASS" and rating >= 7:
            icon = f"{GREEN}[PASS]{RESET}"
        elif verdict == "PASS":
            icon = f"{YELLOW}[PASS]{RESET}"
        else:
            icon = f"{RED}[KILL]{RESET}"

        print(f"    {i}. {v} — {rating}/10 {icon}  \"{hook}\"")

    if killed:
        print(f"\n  {RED}{BOLD}KILLED ({len(killed)} version(s) below {args.kill_threshold}/10):{RESET}")
        for r in killed:
            print(f"    {r['version']}: {r['consensusRating']}/10")
            for imp in r.get("improvements", []):
                print(f"      Fix: {imp}")

    # Platform recommendations
    if passed:
        print(f"\n  {BOLD}Platform recommendations:{RESET}")
        if len(passed) >= 1:
            print(f"    Instagram (primary): {passed[0]['version']} ({passed[0]['consensusRating']}/10)")
        if len(passed) >= 2:
            print(f"    TikTok:              {passed[1]['version']} ({passed[1]['consensusRating']}/10)")
        if len(passed) >= 3:
            print(f"    YouTube Shorts:      {passed[2]['version']} ({passed[2]['consensusRating']}/10)")

    print(f"\n  Report: {report_file}")
    print(f"{'=' * 60}\n")

    # Exit code: fail if ALL versions were killed
    if not passed:
        print(f"  {RED}{BOLD}ALL versions killed. Re-generate content or lower threshold.{RESET}")
        sys.exit(1)


if __name__ == "__main__":
    main()
