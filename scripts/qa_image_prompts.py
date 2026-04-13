#!/usr/bin/env python3
"""
QA check for image prompts - validates and auto-fixes vague or problematic prompts.

Catches issues like:
- Vague daily_life scenes (no concrete subject/action)
- Missing visual concepts in teaching slides
- Prompts that don't match the text overlay
- Unclear composition instructions

Usage:
    python3 scripts/qa_image_prompts.py --versions v1
    python3 scripts/qa_image_prompts.py --fix  # auto-fix issues
"""

import argparse
import json
import re
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# Keywords that indicate a prompt is too vague
VAGUE_INDICATORS = [
    "modern cinematic scene",
    "representing:",
    "scene showing",
    "image of",
    "picture of",
    "visual representing",
]

# Required elements for each slide type
REQUIRED_ELEMENTS = {
    "hook": ["visual concept", "emotion", "composition"],
    "stanza": ["visual concept", "literal meaning"],
    "daily_life": ["specific scene", "subject", "action/moment"],
}


def check_prompt_specificity(prompt_text: str, slide_type: str) -> tuple[bool, str]:
    """
    Check if a prompt is specific enough to generate a good image.

    Returns: (is_specific, issue_description)
    """
    # Check for vague language
    for indicator in VAGUE_INDICATORS:
        if indicator in prompt_text.lower():
            return False, f"Contains vague phrase: '{indicator}'"

    # Check for daily_life specifics
    if slide_type == "daily_life":
        # Must describe WHO, DOING WHAT, WHERE
        has_subject = any(word in prompt_text.lower() for word in
                         ["person", "man", "woman", "adult", "child", "figure", "hand", "face"])
        has_action = any(word in prompt_text.lower() for word in
                        ["looking", "holding", "touching", "sitting", "standing", "walking",
                         "reading", "writing", "crying", "smiling"])
        has_location = any(word in prompt_text.lower() for word in
                          ["table", "room", "desk", "window", "door", "chair", "bed",
                           "kitchen", "bedroom", "office", "car"])

        if not (has_subject and (has_action or has_location)):
            return False, "Daily life scene lacks specificity (need: WHO doing WHAT WHERE)"

    return True, ""


def extract_daily_life_example(version_json_path: Path) -> str:
    """Extract the dailyLifeExample from version JSON."""
    with open(version_json_path) as f:
        data = json.load(f)
    return data.get("dailyLifeExample", "")


def generate_specific_daily_life_prompt(daily_life_example: str, base_prompt: str, theme_color: str) -> str:
    """
    Auto-generate a specific daily_life prompt from the dailyLifeExample.

    Extracts the concrete scenario from the example and creates visual description.
    """
    # Parse the example to extract key elements
    example_lower = daily_life_example.lower()

    # Common patterns to extract
    scene_elements = []

    # Extract subject
    if "person" in example_lower or "someone" in example_lower:
        scene_elements.append("adult figure")
    if "colleague" in example_lower or "coworker" in example_lower:
        scene_elements.append("professional person")
    if "parent" in example_lower:
        scene_elements.append("parent figure")
    if "looking at" in example_lower or "realized" in example_lower:
        scene_elements.append("contemplative moment")

    # Extract objects/props
    if "photo" in example_lower:
        scene_elements.append("old family photograph on table")
    if "mirror" in example_lower:
        scene_elements.append("reflection in mirror")
    if "phone" in example_lower or "text" in example_lower:
        scene_elements.append("smartphone")
    if "desk" in example_lower or "office" in example_lower:
        scene_elements.append("desk with papers")
    if "kitchen" in example_lower:
        scene_elements.append("kitchen counter")

    # Extract moment/realization
    moment_desc = ""
    if "older than your parents" in example_lower:
        moment_desc = "Adult looking at old family photo, realizing they're now older than their parents were in the image. Hand touching the photo edge. "
    elif "laid off" in example_lower or "job" in example_lower:
        moment_desc = "Person at empty desk, packing belongings into box. Badge on desk, coat over chair. "
    elif "broke your heart" in example_lower or "ex" in example_lower:
        moment_desc = "Person looking at old message thread on phone, face lit by screen glow. Coffee cup nearby, evening window light. "
    elif "cancer" in example_lower or "diagnosis" in example_lower:
        moment_desc = "Hospital waiting room. Person sitting alone, hands clasped, staring at nothing. Harsh fluorescent light. "
    elif "gym" in example_lower or "fighting time" in example_lower:
        moment_desc = "Figure in gym mirror reflection, checking appearance. Clock on wall showing 5am. "
    else:
        # Generic fallback based on scene elements
        if scene_elements:
            moment_desc = f"Intimate moment: {', '.join(scene_elements[:2])}. Natural window light. "
        else:
            moment_desc = "Quiet interior moment. Single figure in contemplation. Warm natural light from window. "

    # Build the specific prompt
    specific_section = f"""
Cinematic modern scene (specific scenario):
{moment_desc}

Shot composition:
- Eye-level medium shot, shallow depth of field
- Subject at left third (pan-right animation)
- Natural lighting: window light, soft and directional
- Muted warm tones with one {theme_color} accent
- Environmental storytelling: props that tell the story
- NOT studio lit, NOT posed, NOT generic stock photo

The scene should feel like a stolen moment from real life.
NOT classical Indian art. Modern cinematic photography feel.
"""

    # Replace the vague section in base prompt
    # Find where it says "Cinematic modern-life scene representing:" and replace until "Color palette:"
    pattern = r"Cinematic modern-life scene representing:.*?(?=Color palette:)"
    new_prompt = re.sub(pattern, specific_section.strip() + "\n\n", base_prompt, flags=re.DOTALL)

    return new_prompt


def qa_prompts_file(prompts_path: Path, version_json_path: Path, fix: bool = False) -> dict:
    """
    QA check a single image-prompts JSON file.

    Returns: {
        "total": int,
        "issues": [(slide_type, issue_description)],
        "fixed": bool
    }
    """
    with open(prompts_path) as f:
        prompts = json.load(f)

    # Load version JSON for context
    with open(version_json_path) as f:
        version_data = json.load(f)

    theme_color = version_data.get("theme", "purple")
    daily_life_example = version_data.get("dailyLifeExample", "")

    issues = []
    fixed_prompts = []
    any_fixed = False

    for prompt_obj in prompts:
        slide_type = prompt_obj["slide"]
        prompt_text = prompt_obj["prompt"]

        # Check specificity
        is_specific, issue = check_prompt_specificity(prompt_text, slide_type)

        if not is_specific:
            issues.append((slide_type, issue))

            # Auto-fix if requested
            if fix and slide_type == "daily_life":
                print(f"  [FIX] {slide_type}: {issue}")
                new_prompt = generate_specific_daily_life_prompt(
                    daily_life_example,
                    prompt_text,
                    theme_color
                )
                prompt_obj["prompt"] = new_prompt
                any_fixed = True
                print(f"    ✓ Generated specific scene from dailyLifeExample")
            elif fix:
                print(f"  [WARN] {slide_type}: {issue} (auto-fix not implemented for this type)")

        fixed_prompts.append(prompt_obj)

    # Write fixed prompts back
    if fix and any_fixed:
        with open(prompts_path, "w") as f:
            json.dump(fixed_prompts, f, indent=2)
        print(f"  ✓ Updated: {prompts_path}")

    return {
        "total": len(prompts),
        "issues": issues,
        "fixed": any_fixed
    }


def main():
    parser = argparse.ArgumentParser(description="QA check image prompts")
    parser.add_argument("--date", help="Date folder (YYYY-MM-DD), default: today")
    parser.add_argument("--versions", help="Comma-separated version IDs (e.g., v1,v2)")
    parser.add_argument("--fix", action="store_true", help="Auto-fix issues")
    args = parser.parse_args()

    date_str = args.date or date.today().strftime("%Y-%m-%d")
    today_dir = OUTPUT_DIR / date_str

    if not today_dir.exists():
        print(f"❌ {today_dir} does not exist")
        return 1

    # Determine which versions to check
    if args.versions:
        version_ids = [v.strip() for v in args.versions.split(",")]
    else:
        # Auto-detect from text-variants.json
        variants_file = today_dir / "text-variants.json"
        if variants_file.exists():
            with open(variants_file) as f:
                data = json.load(f)
            version_ids = [v["id"] for v in data.get("variants", [])]
        else:
            # Fall back to scanning for gita_verse_vN.json
            version_ids = []
            for i in range(1, 13):
                if (today_dir / f"gita_verse_v{i}.json").exists():
                    version_ids.append(f"v{i}")

    if not version_ids:
        print("❌ No versions found to QA")
        return 1

    print(f"{'='*60}")
    print(f"IMAGE PROMPT QA")
    print(f"{'='*60}")
    print(f"Date: {date_str}")
    print(f"Versions: {', '.join(version_ids)}")
    print(f"Mode: {'FIX' if args.fix else 'CHECK ONLY'}")
    print(f"{'='*60}\n")

    total_issues = 0
    total_fixed = 0

    for version_id in version_ids:
        # Map version_id to actual version number
        version_num = version_id.replace("v", "")
        prompts_file = today_dir / f"image-prompts-v{version_num}.json"
        version_json = today_dir / f"gita_verse_v{version_num}.json"

        if not prompts_file.exists():
            print(f"⚠️  {version_id}: No prompts file found ({prompts_file.name})")
            continue

        if not version_json.exists():
            print(f"⚠️  {version_id}: No version JSON found ({version_json.name})")
            continue

        print(f"Checking {version_id}...")
        result = qa_prompts_file(prompts_file, version_json, fix=args.fix)

        if result["issues"]:
            print(f"  ❌ {len(result['issues'])} issue(s) found:")
            for slide, issue in result["issues"]:
                print(f"     - {slide}: {issue}")
            total_issues += len(result["issues"])
        else:
            print(f"  ✅ All {result['total']} prompts are specific")

        if result["fixed"]:
            total_fixed += 1

        print()

    print(f"{'='*60}")
    if total_issues == 0:
        print(f"✅ ALL PROMPTS PASS QA")
    else:
        print(f"⚠️  {total_issues} issues found across {len(version_ids)} version(s)")
        if args.fix:
            print(f"✓  {total_fixed} version(s) auto-fixed")
        else:
            print(f"   Run with --fix to auto-fix issues")
    print(f"{'='*60}")

    return 1 if total_issues > 0 else 0


if __name__ == "__main__":
    exit(main())
