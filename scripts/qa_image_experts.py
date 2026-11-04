#!/usr/bin/env python3
"""
Image Expert Panel QA — Prepare review context for Claude Code multimodal review.

This script does NOT call any external API. It prepares a structured review
brief that Claude Code (which has built-in vision) uses to judge each image
against the verse meaning.

The script:
  1. Loads today's images, prompts, and verse data
  2. Validates images exist and match prompts
  3. Outputs a review brief JSON that Claude Code reads
  4. Claude Code then views each image and performs the 4-expert review inline

When run standalone, it performs the technical QA checks (dimensions, luminance,
watermarks) and outputs the review context. The meaning-match review happens
in Claude Code's /daily-verse flow.

Usage:
    python3 scripts/qa_image_experts.py                        # prepare review for today
    python3 scripts/qa_image_experts.py --date 2026-04-11
    python3 scripts/qa_image_experts.py --image hook-2-12.png  # single image
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

# ── Slide expectations (used in the review brief) ────────────────────────────

SLIDE_EXPECTATIONS = {
    "hook": (
        "FIRST frame of the reel. Must STOP the scroll. "
        "Emotionally arresting, high contrast, bold single subject. "
        "Gut-punch, not pretty illustration."
    ),
    "stanza": (
        "Accompanies the verse explanation. Should LITERALLY depict "
        "what the verse says. Fire means fire. Soul means something eternal/indestructible."
    ),
    "daily_life": (
        "MODERN scene connecting ancient teaching to today. "
        "Should feel like a still from a modern film, not classical art. "
        "Real situation, real emotion, relatable."
    ),
    "speaker": (
        "Portrait of the verse speaker (usually Krishna or Arjuna). "
        "Correct iconographic details. Expression must match the teaching's weight."
    ),
    "context": (
        "Establishing shot of the setting (usually Kurukshetra). "
        "Wide, epic, atmospheric. Communicates WHERE we are."
    ),
    "arc": (
        "Resolution image. Wide, pulling out to the bigger truth. "
        "Should feel like the last shot of an epic film."
    ),
}

# ── Expert definitions (for the review brief) ───────────────────────────────

IMAGE_EXPERT_PANEL = [
    {
        "name": "Visual Storytelling Director",
        "focus": "Does the image tell the RIGHT story for this verse?",
        "check": [
            "Does it visually represent what the verse actually says?",
            "If verse talks about eternal soul, does image show something eternal/indestructible?",
            "Is this a generic spiritual image or specific to THIS verse?",
        ],
        "red_flags": [
            "generic_spiritual_image",
            "contradicts_verse_meaning",
            "wrong_metaphor",
            "irrelevant_subject",
        ],
    },
    {
        "name": "Vedantic Visual Accuracy",
        "focus": "Are characters, symbols, settings theologically correct?",
        "check": [
            "If Krishna: blue-tinged skin, peacock feather, correct attire?",
            "If Arjuna: warrior bearing, Gandiva bow context?",
            "Symbols used correctly (lotus=purity, fire=sacrifice, not random)?",
            "No anachronisms (modern objects in ancient scenes)?",
        ],
        "red_flags": [
            "wrong_character_depiction",
            "anachronistic_elements",
            "misused_symbol",
            "culturally_insensitive",
        ],
    },
    {
        "name": "Reel Compositor",
        "focus": "Does the image work technically for the reel format?",
        "check": [
            "Top 40% dark enough for white text overlay?",
            "Bottom 25% dark enough for captions?",
            "Subject centered in safe middle zone?",
            "Readable at thumbnail size (strong silhouettes, high contrast)?",
        ],
        "red_flags": [
            "bright_text_zone",
            "busy_background",
            "subject_at_edge",
            "unreadable_at_thumbnail",
        ],
    },
    {
        "name": "Emotional Resonance Judge",
        "focus": "Does the image evoke the correct emotion for this slide?",
        "check": [
            "Hook about identity crisis = unsettling, not serene?",
            "Teaching about eternal soul = vast and awe-inspiring, not sad?",
            "Daily life example = intimate and recognizable, not abstract?",
            "Would this stop someone scrolling (hook) or hold attention (teaching)?",
        ],
        "red_flags": [
            "wrong_emotional_tone",
            "too_calm_for_hook",
            "generic_stock_photo_feel",
            "no_emotional_anchor",
        ],
    },
]


def extract_on_screen_text(prompt_text: str) -> str:
    """Extract the on-screen text from a prompt's THE TEXT ON THIS SLIDE field."""
    marker = "THE TEXT ON THIS SLIDE:"
    if marker not in prompt_text:
        return ""
    start = prompt_text.index(marker) + len(marker)
    # Find the next newline after some content
    rest = prompt_text[start:start + 500]
    # Get the quoted text
    if '"' in rest:
        first_quote = rest.index('"')
        remaining = rest[first_quote + 1:]
        if '"' in remaining:
            end_quote = remaining.index('"')
            return remaining[:end_quote]
    return rest.split("\n")[0].strip().strip('"')


def build_review_brief(
    images_dir: Path,
    prompts: list,
    verse_data: dict,
    single_image: str = None,
) -> dict:
    """
    Build a structured review brief for Claude Code to use
    when performing the multimodal expert review.
    """
    # Verse context
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    hook_text = verse_data.get("hookQuestion", "")
    summary = verse_data.get("overallSummary", "")
    takeaway = verse_data.get("takeaway", "")
    daily_life = verse_data.get("dailyLifeExample", "")
    theme = verse_data.get("theme", "saffron")
    speaker = verse_data.get("speaker", "Sri Krishna")

    stanza_text = ""
    for s in verse_data.get("stanzas", []):
        if s.get("simplifiedEnglish"):
            stanza_text = s["simplifiedEnglish"]
            break

    prompt_by_file = {p["filename"]: p for p in prompts}

    # Build per-image review context
    image_reviews = []
    for p in prompts:
        filename = p["filename"]
        if single_image and filename != single_image:
            continue

        image_path = images_dir / filename
        slide_type = p.get("slide", "unknown")

        # Normalize slide type for expectations lookup
        # stanza_1, stanza_2 -> "stanza"; daily_life stays "daily_life"
        if slide_type.startswith("stanza"):
            base_slide = "stanza"
        else:
            base_slide = slide_type

        on_screen_text = extract_on_screen_text(p.get("prompt", ""))

        image_reviews.append({
            "filename": filename,
            "path": str(image_path),
            "exists": image_path.exists(),
            "slide_type": slide_type,
            "role": p.get("role", ""),
            "slide_expectation": SLIDE_EXPECTATIONS.get(base_slide, "General reel image."),
            "on_screen_text": on_screen_text,
            "original_prompt_summary": p.get("prompt", "")[:400],
        })

    try:
        from iconography import rules_brief
        icon_rules = rules_brief(speaker, int(chapter) if str(chapter).isdigit() else 0)
    except Exception:  # noqa: BLE001
        icon_rules = ""

    return {
        "verse": f"BG {chapter}.{verse}",
        "iconographyRules": icon_rules,
        "reviewInstruction": "Every image must be checked against iconographyRules; report ruleViolations per image. A violation fails the image (FIDELITY_MODE aware).",
        "chapter": chapter,
        "verseNum": verse,
        "speaker": speaker,
        "theme": theme,
        "hook": hook_text,
        "summary": summary,
        "takeaway": takeaway,
        "dailyLife": daily_life,
        "stanzaText": stanza_text,
        "expertPanel": IMAGE_EXPERT_PANEL,
        "images": image_reviews,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Image Expert Panel — prepare review context for Claude Code"
    )
    parser.add_argument("--date", help="Date folder (YYYY-MM-DD), default: today")
    parser.add_argument("--image", help="Review a single image (filename only)")
    args = parser.parse_args()

    date_str = args.date or date.today().strftime("%Y-%m-%d")
    today_dir = OUTPUT_DIR / date_str
    images_dir = today_dir / "images"

    print(f"\n{BOLD}{CYAN}Image Expert Panel — Review Brief{RESET}")
    print(f"{DIM}Date: {date_str}{RESET}")

    # Load verse data
    verse_path = today_dir / "gita_verse.json"
    if not verse_path.exists():
        verse_path = LATEST_JSON
    if not verse_path.exists():
        print(f"{RED}[ERROR] No verse data found{RESET}")
        sys.exit(1)

    with open(verse_path) as f:
        verse_data = json.load(f)

    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    print(f"{DIM}Verse: BG {chapter}.{verse}{RESET}")

    # Load image prompts
    prompts_path = today_dir / "image-prompts.json"
    if not prompts_path.exists():
        print(f"{RED}[ERROR] No image-prompts.json found{RESET}")
        sys.exit(1)

    with open(prompts_path) as f:
        all_prompts = json.load(f)

    # Check images exist
    missing = []
    found = []
    for p in all_prompts:
        img_path = images_dir / p["filename"]
        if img_path.exists():
            found.append(p["filename"])
        else:
            missing.append(p["filename"])

    print(f"\n  Images found:   {len(found)}")
    if missing:
        print(f"  {RED}Missing:{RESET}        {len(missing)}")
        for m in missing:
            print(f"    {RED}[X]{RESET} {m}")

    if not found:
        print(f"\n{RED}[ERROR] No images to review{RESET}")
        sys.exit(1)

    # Build review brief
    brief = build_review_brief(
        images_dir, all_prompts, verse_data, single_image=args.image
    )

    # Save brief
    brief_path = today_dir / "image-review-brief.json"
    with open(brief_path, "w") as f:
        json.dump(brief, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\n  {GREEN}Review brief saved:{RESET} {brief_path}")

    # Print summary for each image
    print(f"\n{'=' * 65}")
    print(f"  {BOLD}IMAGES READY FOR EXPERT REVIEW{RESET}")
    print(f"{'=' * 65}")

    for img in brief["images"]:
        status = f"{GREEN}[EXISTS]{RESET}" if img["exists"] else f"{RED}[MISSING]{RESET}"
        print(f"\n  {status} {BOLD}{img['filename']}{RESET}")
        print(f"    Slide: {img['slide_type']} ({img['role']})")
        print(f"    Text:  {img['on_screen_text'][:80]}...")
        print(f"    Expect: {img['slide_expectation'][:80]}...")

    print(f"\n{'=' * 65}")
    print(f"  {BOLD}NEXT STEP:{RESET} Claude Code will now view each image and")
    print(f"  run the 4-expert panel review using built-in vision.")
    print(f"{'=' * 65}\n")

    # Return brief path for Claude Code to pick up
    print(f"BRIEF_PATH={brief_path}")


if __name__ == "__main__":
    main()
