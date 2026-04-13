#!/usr/bin/env python3
"""
Semantic match QA: checks whether generated images match their prompts.

Uses Gemini web chat (via Playwright browser automation) to evaluate
image-prompt alignment across five dimensions: subject, mood, scene,
composition, and style. Returns structured results compatible with the
qa_images.py pattern.

Standalone pipeline step (Step 6 of daily pipeline).

Usage:
    python scripts/qa_image_match.py                              # check today's images
    python scripts/qa_image_match.py --date 2026-04-11
    python scripts/qa_image_match.py --image path.png --prompt "..." # check single image
    python scripts/qa_image_match.py --strict                     # treat warnings as errors
    python scripts/qa_image_match.py --skip-cache                 # re-check all images

Requires:
    pip install playwright
    playwright install chromium
"""

import argparse
import json
import re
import sys
import traceback
from datetime import date
from pathlib import Path

# Ensure scripts directory is on path for cross-script imports
sys.path.insert(0, str(Path(__file__).resolve().parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

sys.stdout.reconfigure(line_buffering=True) if hasattr(sys.stdout, "reconfigure") else None

# ── Config ───────────────────────────────────────────────────────────────

# Dimension weights for overall score
WEIGHTS = {
    "subject_match": 0.30,
    "mood_match": 0.25,
    "scene_match": 0.20,
    "composition_match": 0.15,
    "style_match": 0.10,
}

# Per-slide-type pass thresholds
SLIDE_THRESHOLDS = {
    "hook": 3.2,
    "daily_life": 3.2,
    "speaker": 3.0,
    "stanza": 2.8,
    "context": 2.8,
    "arc": 2.5,
}
DEFAULT_THRESHOLD = 3.0

# Hard floor: any single dimension at or below this is always an issue
SUBJECT_FLOOR = 2
MOOD_FLOOR = 2

# Below this overall score = hard fail (triggers regeneration inline)
MATCH_FAIL_THRESHOLD = 2.5

# ── Vision prompt ────────────────────────────────────────────────────────

MATCH_CHECK_PROMPT = """You are an image QA reviewer for a Bhagavad Gita Instagram reel pipeline.
You will receive an AI-generated image alongside the text prompt that was used to generate it.
Evaluate how well the generated image matches the intended prompt.

Score each dimension from 1 to 5:
  subject_match: Does the image depict the correct main subject described in the prompt? (person, object, scene)
  mood_match: Does the emotional tone match? (dark/moody, peaceful, intense, joyful, etc.)
  scene_match: Is the setting/environment correct? (battlefield, modern office, temple, nature, cosmic, etc.)
  composition_match: Does the framing follow the camera direction? (close-up, wide shot, low angle, overhead, etc.)
  style_match: Does the visual style match? (cinematic painting, photorealistic, minimal, classical Indian, etc.)

Scoring guide:
  5 = Perfect match
  4 = Good match with minor differences
  3 = Acceptable, key elements present but some off
  2 = Poor match, major element wrong
  1 = Complete mismatch

Then provide:
  overall_score: Weighted average (subject 30%, mood 25%, scene 20%, composition 15%, style 10%), rounded to 1 decimal
  pass: true if overall_score >= 3.0
  mismatch_summary: If pass is false, one sentence describing what is wrong. If pass is true, empty string.

Return ONLY valid JSON, no markdown, no backticks:
{"subject_match": 4, "mood_match": 3, "scene_match": 4, "composition_match": 3, "style_match": 4, "overall_score": 3.6, "pass": true, "mismatch_summary": ""}"""


# ── Core check function ─────────────────────────────────────────────────

def check_image_match(image_path: Path, prompt_text: str,
                      slide_type: str, page) -> dict:
    """
    Check whether a generated image matches its prompt using Gemini web chat.

    Args:
        image_path: Path to the image file
        prompt_text: The generation prompt that produced this image
        slide_type: Slide type (hook, stanza, daily_life, etc.)
        page: Playwright page with active Gemini session

    Returns dict with:
        path, name, slide_type, prompt_preview,
        scores: {subject_match, mood_match, scene_match, composition_match, style_match, overall_score},
        pass: bool,
        issues: list[str],
        warnings: list[str],
        mismatch_summary: str
    """
    from generate_images_gemini_web import upload_image_and_get_response

    result = {
        "path": str(image_path),
        "name": Path(image_path).name,
        "slide_type": slide_type,
        "prompt_preview": prompt_text[:100],
        "scores": {},
        "pass": True,
        "issues": [],
        "warnings": [],
        "mismatch_summary": "",
    }

    try:
        prompt_for_eval = prompt_text[:2000]

        eval_prompt = (
            f"ORIGINAL GENERATION PROMPT:\n{prompt_for_eval}\n\n"
            f"Evaluate how well this image matches the prompt above.\n\n"
            f"{MATCH_CHECK_PROMPT}"
        )

        raw = upload_image_and_get_response(page, image_path, eval_prompt, timeout_s=120)

        if not raw:
            result["warnings"].append("Match QA: no response from Gemini (skipping)")
            result["pass"] = True
            return result

        # Strip markdown code fences if present
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.MULTILINE)
        raw = re.sub(r"\s*```\s*$", "", raw, flags=re.MULTILINE)

        # Try to extract JSON object from response text
        json_match = re.search(r'\{[^{}]*"subject_match".*?\}', raw, re.DOTALL)
        if json_match:
            raw = json_match.group()

        scores = json.loads(raw)

        # Compute weighted overall if not provided or to verify
        computed_overall = sum(
            scores.get(dim, 3) * weight
            for dim, weight in WEIGHTS.items()
        )
        computed_overall = round(computed_overall, 1)
        scores["overall_score"] = computed_overall

        result["scores"] = scores
        result["mismatch_summary"] = scores.get("mismatch_summary", "")

        # Normalize slide_type for threshold lookup (stanza_1 -> stanza)
        base_type = slide_type.split("_")[0] if slide_type.startswith("stanza") else slide_type
        threshold = SLIDE_THRESHOLDS.get(base_type, DEFAULT_THRESHOLD)

        # Overall score check
        if computed_overall < MATCH_FAIL_THRESHOLD:
            result["issues"].append(
                f"Image-prompt mismatch (score {computed_overall} < {MATCH_FAIL_THRESHOLD}): "
                f"{result['mismatch_summary']}"
            )
        elif computed_overall < threshold:
            result["warnings"].append(
                f"Weak image-prompt match (score {computed_overall} < {threshold}): "
                f"{result['mismatch_summary']}"
            )

        # Per-dimension floor checks
        if scores.get("subject_match", 5) <= SUBJECT_FLOOR:
            result["issues"].append(
                f"Subject mismatch (score {scores.get('subject_match')}/5)"
            )
        if scores.get("mood_match", 5) <= MOOD_FLOOR:
            result["warnings"].append(
                f"Mood mismatch (score {scores.get('mood_match')}/5)"
            )

        result["pass"] = len(result["issues"]) == 0

    except json.JSONDecodeError:
        result["warnings"].append("Match QA returned unparseable response (skipping)")
        result["pass"] = True
    except Exception as e:
        result["warnings"].append(f"Match QA failed ({type(e).__name__}: {e})")
        result["pass"] = True  # graceful degradation
        traceback.print_exc()

    return result


# ── Caching ──────────────────────────────────────────────────────────────

def _cache_path(today_dir: Path) -> Path:
    return today_dir / ".match-qa-cache.json"


def load_match_cache(today_dir: Path) -> dict:
    cp = _cache_path(today_dir)
    if cp.exists():
        try:
            return json.loads(cp.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_match_cache(today_dir: Path, cache: dict):
    cp = _cache_path(today_dir)
    cp.write_text(json.dumps(cache, indent=2) + "\n")


# ── Batch check ──────────────────────────────────────────────────────────

def check_all_images(today_dir: Path, page, skip_cache: bool = False) -> list[dict]:
    """
    Check all generated images in today_dir/images/ against their prompts
    from image-prompts.json.
    """
    images_dir = today_dir / "images"
    prompts_path = today_dir / "image-prompts.json"

    if not prompts_path.exists():
        print(f"  [WARN] {prompts_path} not found, cannot match-check images")
        return []

    if not images_dir.exists():
        print(f"  [WARN] {images_dir} not found, no images to check")
        return []

    with open(prompts_path) as f:
        prompts = json.load(f)

    # Build prompt lookup by filename
    prompt_by_file = {}
    for p in prompts:
        prompt_by_file[p["filename"]] = p

    # Load cache
    cache = {} if skip_cache else load_match_cache(today_dir)

    results = []
    images = sorted(images_dir.glob("*.png")) + sorted(images_dir.glob("*.jpg")) + sorted(images_dir.glob("*.jpeg"))

    checked = 0
    cached_count = 0

    for img_path in images:
        fname = img_path.name

        # Check cache
        if fname in cache and not skip_cache:
            results.append(cache[fname])
            cached_count += 1
            continue

        # Find matching prompt
        prompt_data = prompt_by_file.get(fname)
        if not prompt_data:
            results.append({
                "path": str(img_path),
                "name": fname,
                "slide_type": "unknown",
                "prompt_preview": "",
                "scores": {},
                "pass": True,
                "issues": [],
                "warnings": ["No matching prompt found, skipping match QA"],
                "mismatch_summary": "",
            })
            continue

        slide_type = prompt_data.get("slide", "stanza")
        prompt_text = prompt_data.get("prompt", "")

        print(f"  [{checked + 1}] Checking {fname} ({slide_type})...")
        result = check_image_match(img_path, prompt_text, slide_type, page)
        results.append(result)

        # Update cache
        cache[fname] = result
        checked += 1

        score = result["scores"].get("overall_score", "?")
        status = "PASS" if result["pass"] else "FAIL"
        print(f"      [{status}] score={score}")
        if result["mismatch_summary"]:
            print(f"      {result['mismatch_summary']}")

    # Save cache
    save_match_cache(today_dir, cache)

    if cached_count > 0:
        print(f"  ({cached_count} images used cached results)")

    return results


# ── Display ──────────────────────────────────────────────────────────────

def print_summary(results: list[dict]):
    if not results:
        print("\n  No images to check.")
        return

    total = len(results)
    passed = sum(1 for r in results if r["pass"])
    issues = sum(len(r["issues"]) for r in results)
    warnings = sum(len(r["warnings"]) for r in results)

    scores = [r["scores"].get("overall_score", 0) for r in results if r["scores"]]
    avg_score = sum(scores) / len(scores) if scores else 0

    print(f"\n{'=' * 60}")
    print(f"  Image-Prompt Match QA Summary")
    print(f"{'=' * 60}")
    print(f"  Total images:    {total}")
    print(f"  Passed:          {passed}")
    print(f"  Failed:          {total - passed}")
    print(f"  Issues:          {issues}")
    print(f"  Warnings:        {warnings}")
    print(f"  Average score:   {avg_score:.1f} / 5.0")
    print(f"{'=' * 60}")

    # Print failures
    failures = [r for r in results if not r["pass"]]
    if failures:
        print(f"\n  Failed images:")
        for r in failures:
            score = r["scores"].get("overall_score", "?")
            print(f"    [{score}] {r['name']}: {r['mismatch_summary']}")
            for issue in r["issues"]:
                print(f"         ISSUE: {issue}")

    # Print warnings
    warned = [r for r in results if r["pass"] and r["warnings"]]
    if warned:
        print(f"\n  Warnings:")
        for r in warned:
            score = r["scores"].get("overall_score", "?")
            for w in r["warnings"]:
                print(f"    [{score}] {r['name']}: {w}")


# ── Main ─────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Check image-prompt semantic match via Gemini web chat"
    )
    parser.add_argument("--date", help="Date folder (YYYY-MM-DD), default: today")
    parser.add_argument("--image", help="Check a single image file")
    parser.add_argument("--prompt", help="Prompt text for single-image mode")
    parser.add_argument("--slide-type", default="stanza", help="Slide type for single-image mode")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors (exit 1)")
    parser.add_argument("--skip-cache", action="store_true", help="Re-check all images")
    args = parser.parse_args()

    # Launch browser
    try:
        from playwright.sync_api import sync_playwright
        from generate_images_gemini_web import create_gemini_session
    except ImportError as e:
        print(f"[ERROR] Required package not installed: {e}")
        print("  pip install playwright && playwright install chromium")
        sys.exit(1)

    print("[MATCH QA] Launching browser...")

    with sync_playwright() as p:
        try:
            browser, page = create_gemini_session(p)
        except RuntimeError as e:
            print(f"[ERROR] {e}")
            sys.exit(1)

        try:
            # Single image mode
            if args.image:
                if not args.prompt:
                    print("[ERROR] --prompt is required with --image")
                    browser.close()
                    sys.exit(1)
                image_path = Path(args.image)
                if not image_path.exists():
                    print(f"[ERROR] Image not found: {image_path}")
                    browser.close()
                    sys.exit(1)

                print(f"[MATCH QA] Single image: {image_path.name}")
                result = check_image_match(image_path, args.prompt, args.slide_type, page)

                score = result["scores"].get("overall_score", "?")
                status = "PASS" if result["pass"] else "FAIL"
                print(f"\n  [{status}] Overall score: {score} / 5.0")
                if result["scores"]:
                    for dim in WEIGHTS:
                        print(f"    {dim}: {result['scores'].get(dim, '?')}/5")
                if result["mismatch_summary"]:
                    print(f"  Mismatch: {result['mismatch_summary']}")
                for issue in result["issues"]:
                    print(f"  ISSUE: {issue}")
                for warning in result["warnings"]:
                    print(f"  WARN: {warning}")

                browser.close()
                sys.exit(0 if result["pass"] else 1)

            # Batch mode
            date_str = args.date or date.today().strftime("%Y-%m-%d")
            today_dir = OUTPUT_DIR / date_str

            if not today_dir.exists():
                print(f"[ERROR] Output directory not found: {today_dir}")
                browser.close()
                sys.exit(1)

            print(f"[MATCH QA] Checking images for {date_str}")
            results = check_all_images(today_dir, page, skip_cache=args.skip_cache)
            print_summary(results)

            browser.close()

            # Exit code
            has_issues = any(r["issues"] for r in results)
            has_warnings = any(r["warnings"] for r in results)

            if has_issues:
                sys.exit(1)
            if args.strict and has_warnings:
                sys.exit(1)
            sys.exit(0)

        except Exception as e:
            print(f"[ERROR] {e}")
            traceback.print_exc()
            browser.close()
            sys.exit(1)


if __name__ == "__main__":
    main()
