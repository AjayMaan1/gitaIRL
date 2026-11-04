#!/usr/bin/env python3
"""
Image Prompt Expert Panel — 3-expert review of image prompts BEFORE generation.

Catches bad prompts before expensive Gemini renders (~3 min each). Three experts
with distinct perspectives review every prompt and auto-rewrite weak ones.

Experts:
  1. Art Director (40%) — Composition, visual storytelling, scroll-stop power
  2. Iconography Expert (30%) — Krishna/Arjuna accuracy, symbol meaning, no anachronisms
  3. Visual Strategist (30%) — Thumbnail readability, dark zone compliance, Instagram grid

Usage:
    python3 scripts/expert_panel_images.py
    python3 scripts/expert_panel_images.py --date 2026-04-12
    python3 scripts/expert_panel_images.py --fix           # auto-rewrite prompts scoring < 6
    python3 scripts/expert_panel_images.py --threshold 7   # custom rewrite threshold
"""

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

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

# ── Expert panel configuration ───────────────────────────────────────────────

IMAGE_PROMPT_PANEL = [
    {
        "name": "Art Director",
        "persona": "Vikram Rao",
        "background": (
            "20 years in cinematic visual design, former DOP for Indian mythological "
            "films, specialist in painterly digital art direction. Directed visual "
            "identity for 3 spiritual content channels with 2M+ combined followers."
        ),
        "weight": 0.40,
        "focus": "Composition, visual storytelling, cinematic quality, scroll-stop power",
        "criteria": {
            "visual_storytelling": (
                "Does this prompt ask for an image that TELLS the story of this verse? "
                "Not just illustrates a concept, but creates a visual narrative? (1-10)"
            ),
            "composition_quality": (
                "Does the prompt specify strong composition? Rule of thirds, leading lines, "
                "depth, contrast? Will the result have visual weight? (1-10)"
            ),
            "scroll_stop_power": (
                "For hook images: would this stop someone scrolling Instagram at 2 AM? "
                "For teaching images: would this hold attention for 5+ seconds? (1-10)"
            ),
        },
        "flags_to_watch": [
            "generic_meditation_scene",
            "no_visual_narrative",
            "flat_composition",
            "stock_photo_territory",
            "too_busy_for_text_overlay",
            "no_focal_point",
        ],
    },
    {
        "name": "Iconography Expert",
        "persona": "Dr. Meera Krishnamurthy",
        "background": (
            "PhD in Hindu Iconography from Jawaharlal Nehru University, curator of "
            "sacred art at National Museum Delhi, published authority on Vaishnava "
            "visual traditions. Consults for film studios on mythological accuracy."
        ),
        "weight": 0.30,
        "focus": "Krishna/Arjuna accuracy, symbol meaning, cultural respect, no anachronisms",
        "criteria": {
            "iconographic_accuracy": (
                "If depicting Krishna/Arjuna/any deity: are physical attributes, attire, "
                "symbols, and posture correct per tradition? No fusion with other "
                "traditions or modern elements? (1-10)"
            ),
            "symbol_meaning": (
                "Are visual symbols used meaningfully? Lotus=purity, fire=sacrifice/tapas, "
                "conch=dharma, chakra=cosmic order. No random spiritual decorations? (1-10)"
            ),
            "cultural_authenticity": (
                "Does the prompt respect Hindu visual traditions without exoticizing, "
                "stereotyping, or reducing them to aesthetic decoration? (1-10)"
            ),
        },
        "flags_to_watch": [
            "wrong_deity_attributes",
            "anachronistic_elements",
            "misused_symbol",
            "cultural_appropriation",
            "buddhist_hindu_fusion",
            "generic_eastern_mysticism",
        ],
    },
    {
        "name": "Visual Strategist",
        "persona": "Nadia Chen",
        "background": (
            "8 years as Instagram/TikTok visual strategist for wellness and spiritual "
            "brands. Manages visual identity for accounts totaling 4M+ followers. "
            "Expert in thumbnail psychology, grid aesthetics, and dark zone compliance."
        ),
        "weight": 0.30,
        "focus": "Thumbnail readability, dark zone compliance, Instagram grid coherence, text overlay safety",
        "criteria": {
            "dark_zone_compliance": (
                "Does the prompt explicitly request dark top 40% for text overlay AND "
                "dark bottom 25% for captions? Will the result have readable text zones? (1-10)"
            ),
            "thumbnail_readability": (
                "At Instagram grid size (161x286), will this image have a clear subject "
                "with strong silhouette? Or will it be a muddy blob? (1-10)"
            ),
            "text_overlay_safety": (
                "Does the prompt say 'no text, no watermarks'? Is the subject centered "
                "in the safe middle zone, leaving edges clear? (1-10)"
            ),
        },
        "flags_to_watch": [
            "no_dark_zone_instruction",
            "subject_at_edges",
            "too_detailed_for_thumbnail",
            "missing_no_text_instruction",
            "bright_top_zone",
            "busy_background_for_overlay",
        ],
    },
]


def _find_prompt_files(date_str: str, chapter: int = None, verse: int = None) -> List[Path]:
    """Find all image-prompts JSON files, checking new layout first, then legacy."""
    from output_paths import verse_dir as _verse_dir, current_verse as _current_verse

    # Auto-detect chapter/verse if not provided
    if chapter is None or verse is None:
        cv = _current_verse()
        if cv:
            chapter, verse = cv

    # New layout: output/{chapter}/{verse}/image-prompts-{angle}.json
    if chapter and verse:
        vdir = _verse_dir(chapter, verse)
        per_angle = sorted(vdir.glob("image-prompts-*.json"))
        if per_angle:
            return per_angle
        # Also check single file at verse level
        single = vdir / "image-prompts.json"
        if single.exists():
            return [single]

    # Legacy: output/{date}/image-prompts.json
    legacy = OUTPUT_DIR / date_str / "image-prompts.json"
    if legacy.exists():
        return [legacy]

    return []


def load_image_prompts(date_str: str, chapter: int = None, verse: int = None) -> List[tuple]:
    """Load image prompts JSONs. Returns list of (path, prompts_list) tuples."""
    files = _find_prompt_files(date_str, chapter, verse)
    if not files:
        print(f"{RED}[ERROR] Image prompts not found.{RESET}")
        print(f"\nSearched:")
        if chapter and verse:
            from output_paths import verse_dir as _verse_dir
            print(f"  {_verse_dir(chapter, verse)}/image-prompts-*.json")
        print(f"  {OUTPUT_DIR / date_str / 'image-prompts.json'}")
        print(f"\nGenerate prompts first:")
        print(f"  python3 scripts/generate_image_prompts.py")
        sys.exit(1)

    results = []
    for f in files:
        with open(f) as fh:
            results.append((f, json.load(fh)))
    return results


def load_verse_data(date_str: str, chapter: int = None, verse: int = None) -> Dict:
    """Load verse data for context."""
    from output_paths import verse_dir as _verse_dir, current_verse as _current_verse

    if chapter is None or verse is None:
        cv = _current_verse()
        if cv:
            chapter, verse = cv

    # Try new layout first
    if chapter and verse:
        vdir = _verse_dir(chapter, verse)
        # Try any angle's gita_verse.json for context
        for gv in vdir.glob("*/gita_verse.json"):
            with open(gv) as f:
                return json.load(f)

    # Legacy paths
    verse_file = OUTPUT_DIR / date_str / "gita_verse.json"
    if not verse_file.exists():
        verse_file = OUTPUT_DIR / "latest_gita_verse.json"
    if not verse_file.exists():
        print(f"{YELLOW}[WARNING] Verse data not found, proceeding without context{RESET}")
        return {}
    with open(verse_file) as f:
        return json.load(f)


def _rules_brief(speaker: str, chapter: int) -> str:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from iconography import rules_brief
        return rules_brief(speaker, int(chapter or 0))
    except Exception:  # noqa: BLE001
        return ""


def build_review_prompt(expert: Dict, prompt_entry: Dict, verse_data: Dict) -> str:
    """Build review prompt for a specific expert reviewing a specific image prompt."""

    verse_id = verse_data.get("_id", "unknown")
    hook = verse_data.get("hookQuestion", "")
    summary = verse_data.get("overallSummary", "")
    theme = verse_data.get("theme", "saffron")
    speaker = verse_data.get("speaker", "Sri Krishna")

    stanza_text = ""
    for s in verse_data.get("stanzas", []):
        if s.get("simplifiedEnglish"):
            stanza_text = s["simplifiedEnglish"]
            break

    criteria_desc = "\n".join([
        f"  {key}: {desc}"
        for key, desc in expert["criteria"].items()
    ])

    slide_type = prompt_entry.get("slide", "unknown")
    prompt_text = prompt_entry.get("prompt", "")
    role = prompt_entry.get("role", "")

    return f"""You are {expert['persona']}, an expert reviewer for visual content in spiritual Instagram reels.

BACKGROUND: {expert['background']}

YOUR ROLE: {expert['focus']}

VERSE CONTEXT:
Verse: {verse_id}
Speaker: {speaker}
Theme: {theme}
Hook: "{hook}"
Summary: {summary}
Stanza meaning: {stanza_text[:300]}

{_rules_brief(speaker, verse_data.get("chapter", 0))}

IMAGE PROMPT TO REVIEW:
Slide type: {slide_type}
Slide role: {role}
Prompt text:
---
{prompt_text}
---

REVIEW CRITERIA (rate each 1-10):
{criteria_desc}

FLAGS TO WATCH FOR: {', '.join(expert['flags_to_watch'])}

Provide your expert assessment:
1. Rate each criterion (1-10)
2. Calculate overall rating (average of criteria)
3. Brief reasoning (2-3 sentences) about what works and what doesn't
4. List any flags detected (empty list if none)
5. If overall rating < 7, provide a REWRITTEN prompt that fixes the issues.
   The rewrite should keep the same slide type and verse meaning but improve
   the visual direction. Keep the same format and length as the original.

Return ONLY valid JSON:
{{
  "reviewer": "{expert['name']}",
  "ratings": {{
    "criterion_name": 8
  }},
  "overall_rating": 7.5,
  "reasoning": "Your assessment here.",
  "flags": ["flag_name"],
  "ruleViolations": [],
  "rewrite": null
}}

Set "rewrite" to null if the prompt is good (7+) AND ruleViolations is empty. Any iconography rule violation
REQUIRES a rewritten prompt that removes it, regardless of the score.
Be honest and critical. Catching a bad prompt HERE saves 3 minutes of wasted Gemini rendering."""


def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode."""
    result = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True,
        text=True,
        timeout=120,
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


def call_claude_for_review(prompt: str) -> Dict[str, Any]:
    """Call Claude CLI and parse the review response."""
    try:
        review_text = call_claude(prompt)
        return extract_json(review_text)
    except Exception as e:
        print(f"      {YELLOW}[WARNING] Review call failed: {e}{RESET}")
        return {
            "reviewer": "Error",
            "ratings": {},
            "overall_rating": 5.0,
            "reasoning": f"Review failed: {str(e)}",
            "flags": ["review_error"],
            "rewrite": None,
        }


async def review_prompt_with_expert(
    prompt_entry: Dict,
    verse_data: Dict,
    expert: Dict,
) -> Dict[str, Any]:
    """Review a single prompt with one expert (async for parallel execution)."""
    review_prompt = build_review_prompt(expert, prompt_entry, verse_data)
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, call_claude_for_review, review_prompt)


async def run_panel_for_prompt(
    prompt_entry: Dict,
    verse_data: Dict,
) -> Dict[str, Any]:
    """Run all 3 experts in parallel on one image prompt."""

    tasks = [
        review_prompt_with_expert(prompt_entry, verse_data, expert)
        for expert in IMAGE_PROMPT_PANEL
    ]
    reviews = await asyncio.gather(*tasks)

    # Calculate weighted consensus — exclude failed reviews instead of polluting with 5.0
    weight_map = {e["name"]: e["weight"] for e in IMAGE_PROMPT_PANEL}
    weighted_sum = 0.0
    total_weight = 0.0

    for review in reviews:
        name = review.get("reviewer", "Unknown")
        if name == "Error" or "review_error" in review.get("flags", []):
            continue
        rating = review.get("overall_rating", 5.0)
        weight = weight_map.get(name, 0.1)
        weighted_sum += rating * weight
        total_weight += weight

    consensus_rating = round(weighted_sum / total_weight, 1) if total_weight > 0 else 5.0

    # Aggregate flags — exclude review_error (internal, not content issue)
    all_flags = []
    for review in reviews:
        all_flags.extend(f for f in review.get("flags", []) if f != "review_error")
    red_flags = list(set(all_flags))

    # Collect rewrites (prefer highest-weighted expert's rewrite)
    best_rewrite = None
    best_rewrite_weight = 0.0
    for review in reviews:
        if review.get("rewrite"):
            name = review.get("reviewer", "Unknown")
            weight = weight_map.get(name, 0.1)
            if weight > best_rewrite_weight:
                best_rewrite = review["rewrite"]
                best_rewrite_weight = weight

    # Iconography rule violations are not a score: any violation forces a rewrite
    rule_violations = []
    for review in reviews:
        for rv in review.get("ruleViolations") or []:
            if rv and rv not in rule_violations:
                rule_violations.append(str(rv))

    return {
        "reviews": reviews,
        "consensusRating": consensus_rating,
        "redFlags": red_flags + (["iconography_violation"] if rule_violations else []),
        "ruleViolations": rule_violations,
        "suggestedRewrite": best_rewrite,
    }


async def run_all_prompt_panels_async(
    prompts: List[Dict],
    verse_data: Dict,
) -> List[Dict[str, Any]]:
    """Run ALL prompt panels simultaneously. All expert x prompt reviews launch at once."""
    tasks = [run_panel_for_prompt(prompt_entry, verse_data) for prompt_entry in prompts]
    return await asyncio.gather(*tasks)


def main():
    parser = argparse.ArgumentParser(description="Image prompt expert panel review")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--chapter", type=int, help="Chapter number (auto-detected if omitted)")
    parser.add_argument("--verse", type=int, help="Verse number (auto-detected if omitted)")
    parser.add_argument("--fix", action="store_true", help="Auto-rewrite prompts scoring below threshold")
    parser.add_argument("--threshold", type=float, default=6.0, help="Rewrite threshold (default: 6.0)")
    args = parser.parse_args()

    date_str = args.date or date.today().strftime("%Y-%m-%d")
    chapter, verse = args.chapter, args.verse

    print(f"\n{BOLD}{CYAN}Image Prompt Expert Panel{RESET}")
    print(f"{DIM}Date: {date_str}{RESET}")
    print(f"{'=' * 60}\n")

    # Load data — returns list of (path, prompts_list) tuples
    prompt_files = load_image_prompts(date_str, chapter, verse)
    verse_data = load_verse_data(date_str, chapter, verse)

    # Flatten all prompts for parallel review, tracking which file each came from
    all_prompts = []
    file_ranges = []  # (path, start_idx, count)
    for pfile, plist in prompt_files:
        start = len(all_prompts)
        all_prompts.extend(plist)
        file_ranges.append((pfile, start, len(plist)))

    total_reviews = len(all_prompts) * len(IMAGE_PROMPT_PANEL)
    print(f"Found {len(prompt_files)} prompt file(s), {len(all_prompts)} total prompts")
    print(f"Launching {total_reviews} reviews ({len(all_prompts)} prompts x {len(IMAGE_PROMPT_PANEL)} experts) in parallel...\n")

    # Run ALL prompt panels in a single parallel batch
    results = asyncio.run(run_all_prompt_panels_async(all_prompts, verse_data))

    rewrites_applied = 0
    for i, (prompt_entry, panel_result) in enumerate(zip(all_prompts, results), 1):
        slide = prompt_entry.get("slide", "unknown")
        filename = prompt_entry.get("filename", "unknown")

        rating = panel_result["consensusRating"]
        flags = panel_result["redFlags"]

        # Color-code the rating
        if rating >= 7.0:
            rating_color = GREEN
        elif rating >= 5.0:
            rating_color = YELLOW
        else:
            rating_color = RED

        print(f"[{i}/{len(all_prompts)}] {filename} ({slide}): {rating_color}{rating}/10{RESET}")

        if flags:
            print(f"    {YELLOW}Flags: {', '.join(flags)}{RESET}")

        if panel_result.get("ruleViolations"):
            print(f"    {RED}[ICONOGRAPHY] {'; '.join(panel_result['ruleViolations'])}{RESET}")
        # Auto-rewrite if below threshold OR any iconography rule violation, and --fix is set
        must_fix = rating < args.threshold or bool(panel_result.get("ruleViolations"))
        if args.fix and must_fix and panel_result["suggestedRewrite"]:
            print(f"    {CYAN}[FIX] Rewriting prompt (was {rating}/10, below {args.threshold}){RESET}")
            prompt_entry["prompt"] = panel_result["suggestedRewrite"]
            prompt_entry["_rewritten_by_panel"] = True
            prompt_entry["_original_rating"] = rating
            rewrites_applied += 1

        # Store review metadata on the prompt entry
        prompt_entry["_panelRating"] = rating
        prompt_entry["_panelFlags"] = flags
        prompt_entry["_panelReviews"] = panel_result["reviews"]

    # Save updated prompts back to their original files
    for pfile, start, count in file_ranges:
        updated_prompts = all_prompts[start:start + count]
        with open(pfile, "w") as f:
            json.dump(updated_prompts, f, indent=2, ensure_ascii=False)
            f.write("\n")

    # Save panel review report next to the prompt files
    report_dir = file_ranges[0][0].parent if file_ranges else OUTPUT_DIR / date_str
    report = {
        "date": date_str,
        "reviewedAt": datetime.now().isoformat(),
        "promptCount": len(all_prompts),
        "rewritesApplied": rewrites_applied,
        "threshold": args.threshold,
        "results": [
            {
                "slide": all_prompts[i].get("slide", "unknown"),
                "filename": all_prompts[i].get("filename", "unknown"),
                "consensusRating": r["consensusRating"],
                "redFlags": r["redFlags"],
                "hadRewrite": r["suggestedRewrite"] is not None,
            }
            for i, r in enumerate(results)
        ],
    }

    report_file = report_dir / "image-prompt-panel-review.json"
    with open(report_file, "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")

    # Summary
    avg_rating = sum(r["consensusRating"] for r in results) / len(results) if results else 0
    low_count = sum(1 for r in results if r["consensusRating"] < args.threshold)

    print(f"{'=' * 60}")
    print(f"{BOLD}IMAGE PROMPT PANEL COMPLETE{RESET}")
    print(f"{'=' * 60}")
    print(f"  Prompts reviewed:  {len(all_prompts)}")
    print(f"  Average rating:    {avg_rating:.1f}/10")
    print(f"  Below threshold:   {low_count}")
    if args.fix:
        print(f"  Rewrites applied:  {rewrites_applied}")
    print(f"  Report saved:      {report_file}")
    for pfile, _, _ in file_ranges:
        print(f"  Prompts updated:   {pfile}")

    if low_count > 0 and not args.fix:
        print(f"\n  {YELLOW}[TIP] Run with --fix to auto-rewrite weak prompts{RESET}")

    print(f"{'=' * 60}\n")

    # Exit with code 1 if any prompt is critically low (< 4) even after fix
    critical = sum(1 for r in results if r["consensusRating"] < 4.0)
    if critical > 0:
        print(f"  {RED}[CRITICAL] {critical} prompt(s) rated below 4/10. Manual review required.{RESET}")
        sys.exit(1)


if __name__ == "__main__":
    main()
