#!/usr/bin/env python3
"""
Automated Reel Structure Classifier for Gita Daily

Analyzes verse characteristics (theme, yogaPath, length, content) and
automatically selects the best reel structure (Problem Solver, Revelation, Story, or Punchy).

Usage:
    python3 scripts/classify_reel_structure.py
    python3 scripts/classify_reel_structure.py --force="Revelation"
    python3 scripts/classify_reel_structure.py --candidates   # show ranked candidates
    python3 scripts/classify_reel_structure.py --ab-test      # write candidates for A/B testing
"""

import json
import os
from pathlib import Path
import sys
from typing import Dict, List, Any, Tuple

# Famous verses that should always use Revelation structure with extended Sanskrit
FAMOUS_VERSES = [
    "BG2.47",  # Karmanye vadhikaraste - Most famous verse
    "BG2.20",  # The Self is unborn and undying
    "BG3.21",  # Great leaders set the example
    "BG4.7",   # Whenever dharma declines, I manifest Myself
    "BG4.8",   # Protection of the good, destruction of the wicked, establishing dharma
    "BG9.22",  # I carry what My devotees lack and preserve what they have
    "BG11.32", # kalo'smi - I am Time, destroyer of worlds (the verse Oppenheimer recalled)
    "BG11.33", # Be merely the instrument, O Savyasachin
    "BG12.13", # The ideal devotee (beloved in South Indian tradition)
    "BG13.28", # Seeing the Lord equally in all beings (dataset numbering, 35-verse chapter 13)
    "BG15.15", # I am seated in the hearts of all
    "BG18.66", # Surrender to Me alone
]


# For A/B testing: which alternate structures can work for each primary pick
STRUCTURE_ALTERNATIVES = {
    "Problem Solver": ["Punchy", "Story"],
    "Revelation": ["Story", "Problem Solver"],
    "Punchy": ["Problem Solver", "Story"],
    "Story": ["Problem Solver", "Revelation"],
}

# Map structure names to their builder functions (populated after function defs)
STRUCTURE_BUILDERS = {}


def is_famous_verse(verse_id: str) -> bool:
    """Check if verse is culturally famous and deserves extended Sanskrit treatment (id spelling agnostic)."""
    return (verse_id or "").replace(" ", "").upper() in FAMOUS_VERSES


def estimate_english_word_count(verse_data: Dict[str, Any]) -> int:
    """Count total words in simplified English stanzas, falling back to translations.

    Pre-Step 3, simplifiedEnglish is empty. Fall back to the first available
    translation so the classifier can estimate verse length before content generation.
    """
    stanzas = verse_data.get("stanzas", [])
    total_words = 0

    for stanza in stanzas:
        simplified = stanza.get("simplifiedEnglish", "")
        words = simplified.split()
        total_words += len(words)

    # Fallback: if simplifiedEnglish is empty (pre-Step 3), estimate from translations
    if total_words == 0:
        translations = verse_data.get("translations", {})
        if translations:
            first_translation = next(iter(translations.values()), "")
            total_words = len(first_translation.split())

    return total_words


def has_valid_content(verse_data: Dict[str, Any], field: str, min_length: int = 20) -> bool:
    """Check if a content field exists and has meaningful content."""
    content = verse_data.get(field, "")
    if isinstance(content, dict):
        content = content.get("text", "")
    return len(content) >= min_length


def build_problem_solver_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Generate Problem Solver reelFlow (Practical Karma Yoga verses).
    Structure: hook → english → applyToday → outro
    NOTE: dailyLife content is now used for Instagram Stories, not in reels
    """
    flow = [
        {"type": "hook", "durationSeconds": 3},
        {"type": "english"},
    ]

    reasoning_parts = ["Problem Solver structure"]

    # Check if commentary should be added (variant)
    commentary_text = ""
    if verse_data.get("commentaryHighlight"):
        commentary_obj = verse_data["commentaryHighlight"]
        if isinstance(commentary_obj, dict):
            commentary_text = commentary_obj.get("text", "")
        else:
            commentary_text = str(commentary_obj)

    has_insightful_commentary = len(commentary_text) > 80

    # Add commentary if insightful (will check duration later)
    if has_insightful_commentary:
        flow.append({"type": "commentary", "durationSeconds": 5})
        reasoning_parts.append("added commentary (insightful)")

    # Add apply today (should always exist for practical verses)
    if has_valid_content(verse_data, "applyToday", 10):
        flow.append({"type": "applyToday", "durationSeconds": 4})

    flow.append({"type": "outro", "durationSeconds": 3})

    reasoning = " → ".join(reasoning_parts)
    return flow, reasoning


def build_revelation_flow(verse_data: Dict[str, Any], is_famous: bool = False) -> Tuple[List[Dict[str, Any]], str]:
    """
    Generate Revelation reelFlow (Metaphysical verses).
    Structure: hook → sanskrit → english → commentary → outro
    """
    sanskrit_duration = 4 if is_famous else 3

    flow = [
        {"type": "hook", "durationSeconds": 3},
    ]

    reasoning_parts = ["Revelation structure"]

    # Sanskrit is shown inline on the English slide, no standalone slide needed
    flow.append({"type": "english"})

    # Check for commentary
    has_commentary = verse_data.get("commentaryHighlight") is not None

    # Check for strong actionable takeaway (alternative to commentary)
    has_strong_action = has_valid_content(verse_data, "applyToday", 30)

    if has_commentary:
        flow.append({"type": "commentary", "durationSeconds": 5})
        reasoning_parts.append("included commentary")
    elif has_strong_action:
        # Variant: use applyToday instead of commentary for metaphysical verses with practical applications
        flow.append({"type": "applyToday", "durationSeconds": 4})
        reasoning_parts.append("used applyToday variant (strong action step)")

    flow.append({"type": "outro", "durationSeconds": 3})

    reasoning = " → ".join(reasoning_parts)
    return flow, reasoning


def build_story_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Generate Story reelFlow (Emotional/devotional verses).
    Structure: hook → sanskrit → english → applyToday → outro
    """
    flow = [
        {"type": "hook", "durationSeconds": 3},
    ]

    reasoning_parts = ["Story structure"]

    # Sanskrit is shown inline on the English slide
    flow.append({"type": "english"})

    # Add apply today (action step)
    if has_valid_content(verse_data, "applyToday", 10):
        flow.append({"type": "applyToday", "durationSeconds": 4})
        reasoning_parts.append("actionable takeaway")

    flow.append({"type": "outro", "durationSeconds": 3})

    reasoning = " → ".join(reasoning_parts)
    return flow, reasoning


def build_punchy_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Generate Punchy reelFlow (Short, simple verses).
    Structure: hook → english → applyToday → outro
    """
    flow = [
        {"type": "hook", "durationSeconds": 3},
        {"type": "english"},
    ]

    reasoning_parts = ["Punchy structure (short verse)"]

    # Add apply today if it exists
    if has_valid_content(verse_data, "applyToday", 10):
        flow.append({"type": "applyToday", "durationSeconds": 4})

    flow.append({"type": "outro", "durationSeconds": 3})

    reasoning = " → ".join(reasoning_parts)
    return flow, reasoning


def classify_verse_structure(verse_data: Dict[str, Any], force_structure: str = None) -> Dict[str, Any]:
    """
    Main classification function using decision tree logic.

    Returns: {
        "structure_name": str,
        "reel_flow": list,
        "reasoning": str
    }
    """
    verse_id = verse_data.get("_id", "Unknown")

    # Manual override if specified
    if force_structure:
        print(f"[CLASSIFIER] Force override: {force_structure}")
        if force_structure == "Revelation":
            flow, reasoning = build_revelation_flow(verse_data, is_famous=False)
        elif force_structure == "Story":
            flow, reasoning = build_story_flow(verse_data)
        elif force_structure == "Punchy":
            flow, reasoning = build_punchy_flow(verse_data)
        else:  # Default to Problem Solver
            flow, reasoning = build_problem_solver_flow(verse_data)

        return {
            "structure_name": force_structure,
            "reel_flow": flow,
            "reasoning": f"Manual override → {reasoning}"
        }

    # Step 1: Check if famous verse
    if is_famous_verse(verse_id):
        print(f"[CLASSIFIER] Famous verse detected: {verse_id}")
        flow, reasoning = build_revelation_flow(verse_data, is_famous=True)
        return {
            "structure_name": "Revelation",
            "reel_flow": flow,
            "reasoning": f"Famous verse → {reasoning}"
        }

    # Step 2: Check theme and yoga path (before word count, which may be 0 pre-Step 3)
    theme = verse_data.get("theme", "saffron")
    yoga_path = verse_data.get("yogaPath", "")
    chapter = verse_data.get("chapter", 99)

    print(f"[CLASSIFIER] Theme: {theme}, Yoga Path: {yoga_path}, Chapter: {chapter}")

    # Metaphysical verses
    if theme == "purple" or "Jnana" in yoga_path:
        print(f"[CLASSIFIER] Metaphysical verse → Revelation structure")
        flow, reasoning = build_revelation_flow(verse_data, is_famous=False)
        return {
            "structure_name": "Revelation",
            "reel_flow": flow,
            "reasoning": f"Metaphysical (theme={theme}, path={yoga_path}) → {reasoning}"
        }

    # Emotional/devotional verses
    if theme == "blue" or "Bhakti" in yoga_path:
        print(f"[CLASSIFIER] Devotional verse → Story structure")
        flow, reasoning = build_story_flow(verse_data)
        return {
            "structure_name": "Story",
            "reel_flow": flow,
            "reasoning": f"Devotional (theme={theme}, path={yoga_path}) → {reasoning}"
        }

    # Arjuna's despair (early chapters)
    if theme == "crimson" and chapter <= 2:
        print(f"[CLASSIFIER] Arjuna's despair (Ch {chapter}) → Story structure")
        flow, reasoning = build_story_flow(verse_data)
        return {
            "structure_name": "Story",
            "reel_flow": flow,
            "reasoning": f"Arjuna's despair (Ch {chapter}, theme={theme}) → {reasoning}"
        }

    # Step 3: Check verse length (uses translation fallback if simplifiedEnglish is empty)
    word_count = estimate_english_word_count(verse_data)
    print(f"[CLASSIFIER] Word count: {word_count}")

    if word_count < 50:
        print(f"[CLASSIFIER] Short verse → Punchy structure")
        flow, reasoning = build_punchy_flow(verse_data)
        return {
            "structure_name": "Punchy",
            "reel_flow": flow,
            "reasoning": f"Short verse ({word_count} words) → {reasoning}"
        }

    # Step 4: Default to Problem Solver (practical/Karma Yoga)
    print(f"[CLASSIFIER] Default to Problem Solver (practical verse)")
    flow, reasoning = build_problem_solver_flow(verse_data)
    return {
        "structure_name": "Problem Solver",
        "reel_flow": flow,
        "reasoning": f"Practical/Karma Yoga (default) → {reasoning}"
    }


def estimate_total_duration(reel_flow: List[Dict[str, Any]], verse_data: Dict[str, Any]) -> float:
    """Estimate total video duration including auto-calculated english slide."""
    total = 0.0

    for slide in reel_flow:
        if "durationSeconds" in slide:
            total += slide["durationSeconds"]
        elif slide["type"] == "english":
            # Use overallSummary if available (post-generation), else fall back
            # to stanza estimate. The Remotion renderer reads overallSummary,
            # not stanzas, so this must match for accurate duration estimates.
            summary = verse_data.get("overallSummary", "")
            summary_wc = len(summary.split()) if summary else 0
            if summary_wc > 0:
                english_duration = max(4, summary_wc / 3.5) + 1  # +1s buffer
            else:
                wc = estimate_english_word_count(verse_data)
                english_duration = max(4, wc / 3.5)
            total += english_duration
        elif slide["type"] == "dailyLife":
            daily_life = verse_data.get("dailyLifeExample", "")
            dl_words = len(daily_life.split()) if daily_life else 0
            if dl_words > 0:
                total += max(4, dl_words / 3.5) + 1  # +1s buffer
            else:
                total += 5  # fallback to fixed
        elif slide["type"] == "punchline":
            punchline = verse_data.get("punchline", "")
            punchline_words = len(punchline.split()) if punchline else 0
            total += max(4, punchline_words / 3.5) + 1  # +1s buffer
        elif slide["type"] == "setup":
            total += 5  # default setup duration

    return total


# Populate builder map now that functions are defined
STRUCTURE_BUILDERS = {
    "Problem Solver": lambda vd: build_problem_solver_flow(vd),
    "Revelation": lambda vd: build_revelation_flow(vd, is_famous=False),
    "Story": lambda vd: build_story_flow(vd),
    "Punchy": lambda vd: build_punchy_flow(vd),
}


def build_short_mirror_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Short reel: Mirror structure (15-20s).
    hook(3s) → punchline(auto) → verseStamp(3s)
    """
    flow = [
        {"type": "hook", "durationSeconds": 3},
        {"type": "punchline"},
        {"type": "verseStamp", "durationSeconds": 3},
    ]
    return flow, "Mirror (hook → punchline → stamp)"


def build_short_sanskrit_drop_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Short reel: Sanskrit Drop (15-20s, for famous verses).
    hook(3s) → sanskrit(1.5s) → punchline(auto) → verseStamp(2.5s)
    """
    flow = [
        {"type": "hook", "durationSeconds": 3},
        {"type": "punchline"},
        {"type": "verseStamp", "durationSeconds": 2.5},
    ]
    return flow, "Sanskrit Drop (hook → punchline → stamp)"


def build_short_gut_punch_flow(verse_data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], str]:
    """
    Short reel: Gut Punch (15-20s, for practical verses).
    setup(5s) → punchline(auto) → verseStamp(2s)
    """
    flow = [
        {"type": "setup", "durationSeconds": 5},
        {"type": "punchline"},
        {"type": "verseStamp", "durationSeconds": 2},
    ]
    return flow, "Gut Punch (setup → punchline → stamp)"


def classify_short_structure(verse_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Classify the best short reel (15-20s) structure for a verse.

    - Sanskrit Drop: famous verses where Sanskrit is recognizable
    - Gut Punch: practical/Karma Yoga verses with strong daily life angle
    - Mirror: default for everything else
    """
    verse_id = verse_data.get("_id", "Unknown")
    theme = verse_data.get("theme", "saffron")
    yoga_path = verse_data.get("yogaPath", "")

    # Famous verses get Sanskrit flash
    if is_famous_verse(verse_id):
        flow, reasoning = build_short_sanskrit_drop_flow(verse_data)
        return {
            "structure_name": "Short Sanskrit Drop",
            "reel_flow": flow,
            "reasoning": f"Famous verse → {reasoning}",
        }

    # Practical/Karma Yoga verses get Gut Punch if setup field exists
    if theme in ("saffron", "crimson") or "Karma" in yoga_path:
        if has_valid_content(verse_data, "setup", 10):
            flow, reasoning = build_short_gut_punch_flow(verse_data)
            return {
                "structure_name": "Short Gut Punch",
                "reel_flow": flow,
                "reasoning": f"Practical verse with setup → {reasoning}",
            }

    # Default: Mirror
    flow, reasoning = build_short_mirror_flow(verse_data)
    return {
        "structure_name": "Short Mirror",
        "reel_flow": flow,
        "reasoning": f"Default short → {reasoning}",
    }


def classify_verse_candidates(verse_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Return ranked list of 2-3 candidate structures for A/B testing.

    Primary pick gets confidence 0.85, alternatives get 0.55 and 0.35.
    Each candidate includes the full reelFlow so versions can use different structures.
    """
    # Get primary classification
    primary = classify_verse_structure(verse_data)
    primary_name = primary["structure_name"]

    candidates = [{
        "rank": 1,
        "structure": primary_name,
        "confidence": 0.85,
        "reelFlow": primary["reel_flow"],
        "reasoning": primary["reasoning"],
        "duration_estimate": round(estimate_total_duration(primary["reel_flow"], verse_data), 1),
    }]

    # Build alternatives
    alternatives = STRUCTURE_ALTERNATIVES.get(primary_name, [])
    confidences = [0.55, 0.35]

    for i, alt_name in enumerate(alternatives[:2]):
        builder = STRUCTURE_BUILDERS.get(alt_name)
        if not builder:
            continue

        alt_flow, alt_reasoning = builder(verse_data)
        alt_duration = estimate_total_duration(alt_flow, verse_data)

        candidates.append({
            "rank": i + 2,
            "structure": alt_name,
            "confidence": confidences[i],
            "reelFlow": alt_flow,
            "reasoning": f"Alternative → {alt_reasoning}",
            "duration_estimate": round(alt_duration, 1),
        })

    return candidates


def main():
    """Main execution function."""
    import os

    import argparse

    parser = argparse.ArgumentParser(description="Classify reel structure for Gita verse")
    parser.add_argument("--force", help="Force a specific structure (e.g., Revelation)")
    parser.add_argument("--candidates", action="store_true", help="Show ranked candidate structures")
    parser.add_argument("--ab-test", action="store_true", help="Write structure candidates for A/B testing")
    args = parser.parse_args()

    # Support legacy --force= syntax
    force_structure = args.force
    if not force_structure:
        for arg in sys.argv[1:]:
            if arg.startswith("--force="):
                force_structure = arg.split("=", 1)[1]

    # Load verse JSON
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from output_paths import LATEST_VERSE_FILE, OUTPUT_DIR
    json_path = str(LATEST_VERSE_FILE)

    if not os.path.exists(json_path):
        print(f"[ERROR] Verse JSON not found at: {json_path}")
        print("[ERROR] Run 'python3 scripts/fetch_gita_verse.py' first")
        sys.exit(1)

    print(f"[CLASSIFIER] Loading verse data from {json_path}...")

    with open(json_path, "r", encoding="utf-8") as f:
        verse_data = json.load(f)

    verse_id = verse_data.get("_id", "Unknown")
    print(f"[CLASSIFIER] Analyzing verse {verse_id}...")
    print()

    # --- Candidates mode ---
    if args.candidates or args.ab_test:
        candidates = classify_verse_candidates(verse_data)

        print(f"[CLASSIFIER] Structure Candidates ({len(candidates)}):")
        for c in candidates:
            flow_str = " → ".join([
                f"{s['type']}({s.get('durationSeconds', 'auto')}s)"
                for s in c["reelFlow"]
            ])
            print(f"  #{c['rank']} {c['structure']} (confidence: {c['confidence']:.2f}, ~{c['duration_estimate']}s)")
            print(f"     Flow: {flow_str}")
            print(f"     Reasoning: {c['reasoning']}")
            print()

        if args.ab_test:
            # Write candidates file
            candidates_path = str(OUTPUT_DIR / "structure-candidates.json")
            with open(candidates_path, "w", encoding="utf-8") as f:
                json.dump(candidates, f, indent=2, ensure_ascii=False)
            print(f"[CLASSIFIER] ✓ Candidates written to {candidates_path}")

            # Also apply primary to the verse JSON (standard behavior)
            primary = candidates[0]
            verse_data["reelFlow"] = primary["reelFlow"]
            verse_data["reelStructure"] = primary["structure"]

            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(verse_data, f, indent=2, ensure_ascii=False)

            print(f"[CLASSIFIER] ✓ Primary structure ({primary['structure']}) applied to {json_path}")
            print(f"[CLASSIFIER] v1-v3 use: {primary['structure']}")
            if len(candidates) > 1:
                print(f"[CLASSIFIER] v4 use: {candidates[1]['structure']}")
            if len(candidates) > 2:
                print(f"[CLASSIFIER] v5 use: {candidates[2]['structure']}")

        return

    # --- Standard mode ---
    result = classify_verse_structure(verse_data, force_structure)

    print()
    print(f"[CLASSIFIER] ✓ Selected: {result['structure_name']}")
    print(f"[CLASSIFIER] Reasoning: {result['reasoning']}")
    print()

    flow_str = " → ".join([
        f"{slide['type']}({slide.get('durationSeconds', 'auto')}s)"
        for slide in result["reel_flow"]
    ])
    print(f"[CLASSIFIER] Reel flow: {flow_str}")

    duration = estimate_total_duration(result["reel_flow"], verse_data)
    print(f"[CLASSIFIER] Estimated duration: {duration:.0f}s")

    if duration > 35:
        print(f"[CLASSIFIER] NOTE: Longer reel ({duration:.0f}s) — verify English is concise before accepting")

    print()

    verse_data["reelFlow"] = result["reel_flow"]
    verse_data["reelStructure"] = result["structure_name"]

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(verse_data, f, indent=2, ensure_ascii=False)

    print(f"[CLASSIFIER] ✓ Updated {json_path}")
    print(f"[CLASSIFIER] Field 'reelFlow' written with {len(result['reel_flow'])} slides")
    print()


if __name__ == "__main__":
    main()
