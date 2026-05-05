#!/usr/bin/env python3
"""
Generate text variants for a Gita verse across diverse content angles.

This script generates text-only variants (no images, no rendering) to allow
user to review and select favorites before committing to expensive image generation
and video rendering.

Output: output/{chapter}/{verse}/text-variants.json

Default: 6 variants (optimized for 1-2 final versions)
Full mode: 12 variants (use --full-mode flag)
"""

import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Tuple
import subprocess

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from output_paths import (
    normalize_angle,
    verse_dir,
    text_variants_path,
    ensure_verse_dir,
    current_verse,
    LATEST_VERSE_FILE,
    legacy_date_dir,
)

from classify_hook_type import (
    get_hook_type_for_angle,
    get_hook_type_prompt_block,
    HOOK_TYPES,
)

from creation_history import get_created_angle_slugs

# ── Tonal Strategy Definitions ────────────────────────────────────────────────
# Strategy = HOW the hook sounds (tone/voice)
# Hook type = WHAT structural format the hook uses (paradox, scenario, etc.)
# These are orthogonal: a paradox can be written in mirror, reversal, or therapist tone.

STRATEGY_PROMPTS = {
    "mirror": {
        "label": "Mirror (hyper-specific relatable moments)",
        "tone_instruction": """**Tonal Strategy: MIRROR**
Write as if you're describing a moment the viewer is living RIGHT NOW.
Use second person ("you"). Be hyper-specific. Name the exact situation, not the category.
Instead of "relationships are hard" → "You texted back immediately. They took six hours."
The goal is instant recognition: "How does this account know my life?"
""",
    },
    "reversal": {
        "label": "Reversal (challenge conventional wisdom)",
        "tone_instruction": """**Tonal Strategy: REVERSAL**
Write as if you're about to prove something everyone believes is wrong.
The tone should feel confident, slightly provocative, like a friend who knows a secret.
Instead of "try to be present" → "Being present is terrible advice. Here's what actually works."
The goal is pattern interrupt: "Wait, really? I need to hear this."
""",
    },
    "therapist": {
        "label": "Therapist (clinical psychological insights)",
        "tone_instruction": """**Tonal Strategy: THERAPIST**
Write as if you're a therapist naming something the client hasn't seen yet.
Clinical but warm. Use "your brain does X because Y" framing.
Instead of "you overthink" → "Your brain replays that conversation because it's trying to solve a problem that doesn't have a solution."
The goal is insight: "I never thought about it that way."
""",
    },
}

DEFAULT_STRATEGY = "mirror"  # Fallback if activeStrategy not set

# Content angle definitions - OPTIMIZED DEFAULT (6 variants for 1-2 final versions)
# Each angle is an emotional ENTRY POINT to the same locked meaning, not a different teaching.
ANGLE_DISTRIBUTION = [
    ("Career/Professional", "agency: you have control over your effort", 1),
    ("Relationships", "connection: what this means for how you relate", 1),
    ("Self-Awareness", "recognition: the realization moment", 1),
    ("Modern Life", "integration: the Tuesday morning version", 1),
    ("Psychology", "clarity: why your mind works this way", 1),
    ("Short-Form", "impact: the sharpest possible version", 1),
]  # = 6 variants

# Full distribution for --full-mode (12 variants for 4-6 final versions)
ANGLE_DISTRIBUTION_FULL = [
    ("Career/Professional", "agency: you have control over your effort", 2),
    ("Relationships", "connection: what this means for how you relate", 2),
    ("Self-Awareness", "recognition: the realization moment", 2),
    ("Modern Life", "integration: the Tuesday morning version", 2),
    ("Psychology", "clarity: why your mind works this way", 2),
    ("Philosophical", "depth: the cosmic dimension", 1),
    ("Short-Form", "impact: the sharpest possible version", 1),
]  # = 12 variants


def load_verse_data(date_str: str = None, chapter: int = None, verse: int = None) -> Dict[str, Any]:
    """Load verse data from latest_gita_verse.json, verse dir, or date-specific file."""
    project_root = Path(__file__).parent.parent

    # New layout: output/{chapter}/{verse}/gita_verse.json
    if chapter is not None and verse is not None:
        verse_file = verse_dir(chapter, verse) / "gita_verse.json"
        if verse_file.exists():
            with open(verse_file) as f:
                return json.load(f)

    # Legacy layout: output/YYYY-MM-DD/gita_verse.json
    if date_str:
        verse_file = legacy_date_dir(date_str) / "gita_verse.json"
        if verse_file.exists():
            with open(verse_file) as f:
                return json.load(f)

    # Fallback: latest_gita_verse.json
    with open(LATEST_VERSE_FILE) as f:
        return json.load(f)


def estimate_duration(variant: Dict[str, Any]) -> int:
    """
    Estimate reel duration based on word count.
    Uses 3.5 words/second as baseline.
    """
    text_fields = [
        variant.get("hookQuestion", ""),
        variant.get("overallSummary", ""),
        variant.get("takeaway", ""),
        variant.get("dailyLifeExample", ""),
        variant.get("applyToday", ""),
    ]

    # For stanzas, use simplifiedEnglish
    if "stanzas" in variant:
        for stanza in variant["stanzas"]:
            text_fields.append(stanza.get("simplifiedEnglish", ""))

    total_words = sum(len(text.split()) for text in text_fields)

    # 3.5 words/second + 8 seconds for transitions/pauses
    duration = int((total_words / 3.5) + 8)

    return duration


def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode and return the response text."""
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


def rate_variant(variant: Dict[str, Any]) -> Dict[str, float]:
    """
    Rate variant on 5 dimensions using Claude Code CLI.
    Returns rating dict with scores 1-10 for each dimension.
    """
    rating_prompt = f"""Rate this Gita verse reel variant on 5 dimensions (scale 1-10):

Hook: "{variant['hookQuestion']}"
Daily Life Example: "{variant['dailyLifeExample']}"
Takeaway: "{variant['takeaway']}"
Apply Today: "{variant['applyToday']}"

Dimensions:
1. hookStrength: Does it stop the scroll? Gut-punch/paradox/urgent question > bland statement.
2. specificity: Hyper-specific scenario > generic advice. Names archetype > describes category.
3. emotionalAngle: Fresh entry point > repeated pattern. Triggers tag-a-friend instinct.
4. coherence: Hook through takeaway feels like one arc > disconnected slides.
5. shareability: Would someone save or tag a friend in this?

Return ONLY valid JSON:
{{
  "hookStrength": 8,
  "specificity": 9,
  "emotionalAngle": 7,
  "coherence": 9,
  "shareability": 8,
  "overall": 8.2
}}"""

    try:
        rating_text = call_claude(rating_prompt)
        rating = extract_json(rating_text)

        # Calculate overall if not provided
        if "overall" not in rating:
            dimensions = ["hookStrength", "specificity", "emotionalAngle", "coherence", "shareability"]
            rating["overall"] = round(sum(rating[d] for d in dimensions) / len(dimensions), 1)

        return rating

    except Exception as e:
        print(f"      [WARNING] Rating failed: {e}")
        # Return neutral ratings on failure
        return {
            "hookStrength": 5,
            "specificity": 5,
            "emotionalAngle": 5,
            "coherence": 5,
            "shareability": 5,
            "overall": 5.0
        }


def create_variant(
    verse_data: Dict[str, Any],
    angle: str,
    approach: str,
    variant_index: int,
) -> Dict[str, Any]:
    """
    Generate a single text variant for given angle using Claude Code CLI.

    Returns variant dict with hook, summary, takeaway, example, applyToday.
    """

    # Build context from verse data
    verse_id = verse_data.get("_id", "")
    theme = verse_data.get("theme", "saffron")
    yoga_path = verse_data.get("yogaPath", "")
    speaker = verse_data.get("speaker", "Sri Krishna")

    # Get Sanskrit and translations for context
    sanskrit_lines = verse_data.get("sanskritLines", [])
    translations = verse_data.get("translations", {})

    # Sample 2-3 translations for context
    sample_translations = []
    for author, text in list(translations.items())[:3]:
        sample_translations.append(f"{author}: {text}")

    # Classify hook type for this verse + angle combination
    hook_type_key, hook_type_def = get_hook_type_for_angle(
        verse_data, angle, variant_index
    )
    hook_type_block = get_hook_type_prompt_block(hook_type_key)

    # Get today's tonal strategy
    active_strategy = verse_data.get("activeStrategy", DEFAULT_STRATEGY)
    strategy_info = STRATEGY_PROMPTS.get(active_strategy, STRATEGY_PROMPTS[DEFAULT_STRATEGY])
    strategy_block = strategy_info["tone_instruction"]

    # Build locked meaning constraint block (if available)
    locked_meaning = verse_data.get("lockedMeaning", {})
    if locked_meaning.get("locked"):
        tension = locked_meaning.get("tension", "")
        tension_line = f"\nVerse Tension: {tension}" if tension else ""
        meaning_block = f"""
**LOCKED MEANING (DO NOT CONTRADICT):**
Anchor: {locked_meaning.get('anchorMeaning', '')}
Principle: {locked_meaning.get('universalPrinciple', '')}
Boundary: {locked_meaning.get('meaningBoundary', '')}{tension_line}

Your variant MUST teach this same meaning. The angle changes WHO you are speaking to
and which emotional door you open, not WHAT you are teaching. Every field must be
traceable to the anchor meaning above.

The verse tension is the raw material for the hook. Surface it, do not invent a
different tension. The hook should make the viewer feel this specific paradox.
"""
    else:
        meaning_block = ""

    generation_prompt = f"""Generate a Gita reel text variant for this verse:

**Verse:** {verse_id}
**Speaker:** {speaker}
**Theme:** {theme}
**Yoga Path:** {yoga_path}

**Sanskrit:**
{chr(10).join(sanskrit_lines)}

**Sample Translations:**
{chr(10).join(sample_translations)}
{meaning_block}
**Angle:** {angle} (emotional entry: {approach}, variant {variant_index + 1})

{strategy_block}

Generate content for a 9:16 vertical reel with these fields:

1. **hookQuestion** (aim for under 80 characters, but prioritize impact over brevity)

   {hook_type_block}

   Additional hook rules:
   - Must match the {angle} angle specifically
   - NEVER: "This verse teaches us..." or "In the Bhagavad Gita..."
   - Must work standalone without Gita context
   - Must be grounded in a moment the viewer has LIVED, not a concept they should KNOW.
     Test: could you overhear this at a coffee shop, in a group chat, or on a late night drive?
     If it sounds like a lecture stage or a philosophy podcast intro, rewrite it.
   - The verse tension is your engine, but the viewer's Tuesday afternoon is your fuel.
     Surface the tension through THEIR experience, not through the verse's vocabulary.

2. **overallSummary** (2-3 sentences, STRICT 35-50 word limit)
   - This text appears word-by-word on screen at 3.5 words/second
   - Over 50 words = the English slide alone exceeds 15 seconds
   - Must directly express the anchor meaning in this angle's language
   - Deliver ONLY the verse teaching: what the speaker says and what it means
   - Do NOT include life examples, philosophical extensions, or lists of analogies
   - Life examples belong in dailyLifeExample. Philosophy belongs in takeaway.
   - Plain English, direct, modern language. Write like you're explaining to a friend, not a student.
   - NO Sanskrit terms (no kṛpayā, no dehatma buddhi, no technical vocabulary)
   - NO commentator names or references (no Prabhupada, no Madhusūdana, no Shankaracharya)
   - NO scholarly analogies from commentaries (no drowning man parable, no rope/snake analogy)
   - Sanskrit terms and commentator insights belong in captionExpansion, NOT here
   - If the verse has multiple ideas, pick the ONE most powerful
   - This slide should feel like a wise friend telling you something over coffee, not a lecture

3. **takeaway** (1-2 bold sentences that land with impact)
   - Must be derivable from the universal principle
   - Must be the kind of line someone screenshots and sends to a friend at 1 AM
   - Test: would this work as a standalone text on a black background?
   - Rhythm matters: short sentences land harder. Parallel structure sticks.
   - BAD: "We should remember that our actions define us more than our intentions." (restatement, passive, forgettable)
   - GOOD: "Your intentions comfort you. Your actions define you." (quotable, parallel, screenshot worthy)
   - Better to be sharp than comprehensive

4. **dailyLifeExample** (2-3 sentences, STRICT 35-50 word limit, {angle} focus, be visceral)
   - Must illustrate the same principle as the anchor meaning, not a different one
   - This text may appear word-by-word on screen at 3.5 words/second
   - Over 50 words = the dailyLife slide alone exceeds 15 seconds
   - SHOW the moment, don't EXPLAIN the principle
   - Include at least ONE sensory detail: what does the moment look, sound, or feel like?
   - Use archetypal characters: "That friend who...", "Your coworker who..."
   - BAD: "That friend who reads every self help book but never changes." (explains)
   - GOOD: "That friend who highlights every page of Atomic Habits. Dog eared, tabbed, annotated. Still hits snooze six times every morning." (shows)
   - Test: does the reader SEE a specific person in their life? Can they picture the scene?
   - Triggers share instinct (tag a friend psychology)

5. **applyTodayContext** (1 sentence, the trigger moment that activates the action)
   - Must specify WHEN this applies: a trigger moment from daily life
   - Pattern: "Next time you [specific recognizable trigger],"
   - The trigger must be something that happens at least weekly (not rare events)
   - BAD: "When you reflect on your choices," (passive, no trigger)
   - GOOD: "Next time you open your mouth to give advice nobody asked for,"
   - This renders smaller and muted on screen, it is the runway not the landing

6. **applyTodayEmphasis** (1 sentence, the concrete action or sharp question)
   - MUST start with a capital letter
   - MUST be something the viewer can DO in under 60 seconds, or a question that changes what they do next
   - BANNED: "Notice...", "Observe...", "Reflect on...", "Be mindful of...", "Pay attention to...", "Consider...", "Think about...", "Remember that..."
   - PREFERRED patterns:
     * Sharp question: "Is this my voice or my fear talking?"
     * Concrete action: "Close your mouth. Let them figure it out."
     * Stop doing: "Stop explaining yourself to people who didn't ask."
   - Test: if the viewer does this, will something DIFFERENT happen in the next 5 minutes? If nothing changes, the CTA is too passive.
   - This renders LARGE and BOLD on screen, it is the visual anchor

7. **captionExpansion** (3-6 sentences, optional but encouraged)
   - The rich emotional layer that does not fit on the reel screen
   - Life examples, philosophical extensions, "here is why this matters"
   - This goes in the Instagram caption only, NOT in the video
   - Write as if continuing the overallSummary for readers who want depth
   - This is where vivid imagery, analogy lists, and deeper reflection belong

**CRITICAL RULES:**
- NO hyphens or dashes (use commas or periods instead)
- NO Hindi words (Sanskrit is OK if inline with English)
- PRIORITIZE CLARITY AND MEANING over word count, but respect the 50 word ceiling on overallSummary
- If the verse teaching needs more than 50 words to land, put the overflow in captionExpansion
- Don't cut essential concepts; redistribute them across the right fields
- {angle} angle must be OBVIOUS in the hook and daily life example

**ALSO self-rate your output on these 5 dimensions (scale 1-10):**
1. hookStrength: Does it stop the scroll? Gut-punch/paradox/urgent question > bland statement.
2. specificity: Hyper-specific scenario > generic advice. Names archetype > describes category.
3. emotionalAngle: Fresh entry point > repeated pattern. Triggers tag-a-friend instinct.
4. coherence: Hook through takeaway feels like one arc > disconnected slides.
5. shareability: Would someone save or tag a friend in this?
6. overall: Weighted average (be honest, not generous).

Return ONLY valid JSON with content AND ratings in a single object:
{{
  "hookQuestion": "...",
  "overallSummary": "...",
  "takeaway": "...",
  "dailyLifeExample": "...",
  "applyTodayContext": "...",
  "applyTodayEmphasis": "...",
  "captionExpansion": "...",
  "aiRating": {{
    "hookStrength": 8,
    "specificity": 9,
    "emotionalAngle": 7,
    "coherence": 9,
    "shareability": 8,
    "overall": 8.2
  }}
}}"""

    try:
        variant_text = call_claude(generation_prompt)
        variant = extract_json(variant_text)

        # Compose applyToday from split fields for backward compat
        if "applyTodayContext" in variant and "applyTodayEmphasis" in variant:
            variant["applyToday"] = f'{variant["applyTodayContext"]} {variant["applyTodayEmphasis"]}'
        elif "applyToday" not in variant:
            variant["applyToday"] = variant.get("applyTodayEmphasis", variant.get("applyTodayContext", ""))

        # Extract inline rating (P2: merged generate+rate)
        if "aiRating" in variant:
            rating = variant["aiRating"]
            # Ensure overall is present
            if "overall" not in rating:
                dims = ["hookStrength", "specificity", "emotionalAngle", "coherence", "shareability"]
                present = [rating[d] for d in dims if d in rating]
                rating["overall"] = round(sum(present) / len(present), 1) if present else 5.0
        else:
            # Model didn't include rating; fall back to separate call
            variant["aiRating"] = rate_variant(variant)

        # Add metadata
        variant["angle"] = angle
        variant["approach"] = approach
        variant["hookType"] = hook_type_key
        variant["hookTypeLabel"] = hook_type_def["label"]
        variant["hookStrategy"] = active_strategy

        return variant

    except Exception as e:
        print(f"      [ERROR] Failed to generate variant for {angle}: {e}")
        # Return fallback variant
        return {
            "hookQuestion": f"[Generation failed for {angle}]",
            "overallSummary": "Error generating content.",
            "takeaway": "Please regenerate this variant.",
            "dailyLifeExample": "Content generation encountered an error.",
            "applyToday": "Retry generation.",
            "applyTodayContext": "",
            "applyTodayEmphasis": "Retry generation.",
            "angle": angle,
            "approach": approach,
            "aiRating": {"hookStrength": 5, "specificity": 5, "emotionalAngle": 5,
                         "coherence": 5, "shareability": 5, "overall": 5.0},
        }


# Angles where dailyLife scenario is the default main content slide
RELATABLE_ANGLES = {"Relationships", "Psychology", "Modern Life"}

# Structure flow templates keyed by content slide type
STRUCTURE_FLOWS = {
    "dailyLife": [
        {"type": "hook", "durationSeconds": 3},
        {"type": "dailyLife"},
        {"type": "applyToday", "durationSeconds": 4},
    ],
    "english": [
        {"type": "hook", "durationSeconds": 3},
        {"type": "english"},
        {"type": "applyToday", "durationSeconds": 4},
    ],
}


def determine_reel_structure(angle: str, estimated_duration: int) -> tuple[str, List[Dict]]:
    """
    Determine reel structure based on angle.

    Relatable angles (Relationships, Psychology, Modern Life) default to dailyLife
    as the main content slide. Teaching angles use english. User can override
    per-variant at selection time with :dailyLife or :english suffix.

    Returns: (structure_name, reel_flow)
    """
    if angle == "Short-Form":
        return "Punchy", [
            {"type": "hook", "durationSeconds": 3},
            {"type": "english"},
            {"type": "applyToday", "durationSeconds": 3},
        ]

    if angle in RELATABLE_ANGLES:
        return "Relatable", list(STRUCTURE_FLOWS["dailyLife"])

    return "Teaching", list(STRUCTURE_FLOWS["english"])


def generate_text_variants(
    verse_data: Dict[str, Any],
    num_variants: int = None,
    full_mode: bool = False,
    include_created: bool = False,
) -> List[Dict[str, Any]]:
    """
    Generate text variants across different content angles.

    Args:
        verse_data: Dict from latest_gita_verse.json
        num_variants: Exact number of variants to generate (overrides full_mode if set)
        full_mode: If True, generate 12 variants. If False, generate 6 (default optimized)
        include_created: If True, include angles already in creation history

    Returns:
        List of variant dicts with hook, summary, takeaway, example, rating
    """
    # Determine distribution and count
    if num_variants is not None:
        # Explicit count provided - use appropriate distribution
        if num_variants >= 10:
            distribution = ANGLE_DISTRIBUTION_FULL
            total_variants = num_variants
        else:
            distribution = ANGLE_DISTRIBUTION
            total_variants = num_variants
    elif full_mode:
        # Full mode: 12 variants
        distribution = ANGLE_DISTRIBUTION_FULL
        total_variants = 12
    else:
        # Default: 6 variants (optimized)
        distribution = ANGLE_DISTRIBUTION
        total_variants = 6

    # Gate by approved life areas (from lock_verse_meaning.py)
    ch = verse_data.get("chapter", 0)
    vs = verse_data.get("verse", 0)
    locked_meaning = verse_data.get("lockedMeaning", {})
    approved_areas = locked_meaning.get("approved_areas", [])

    if approved_areas and locked_meaning.get("locked"):
        before_count = len(distribution)
        gated = []
        for angle_name, approach, count in distribution:
            if angle_name in approved_areas:
                gated.append((angle_name, approach, count))
            else:
                print(f"  [AREA GATE] Skipping {angle_name} (not in approved_areas)")
        if gated:
            distribution = gated
            total_variants = sum(c for _, _, c in distribution)
            gated_count = before_count - len(distribution)
            if gated_count > 0:
                print(f"  Approved {len(distribution)} of {before_count} areas ({gated_count} gated)\n")

    # Check creation history and filter out already-created angles
    created_slugs = set()

    if not include_created and ch and vs:
        created_slugs = get_created_angle_slugs(ch, vs)
        if created_slugs:
            print(f"\n[DEDUP] BG {ch}.{vs} already has these angles: {', '.join(sorted(created_slugs))}")
            filtered = []
            for angle_name, approach, count in distribution:
                slug = normalize_angle(angle_name)
                if slug in created_slugs:
                    print(f"  Skipping {angle_name} (already created)")
                else:
                    filtered.append((angle_name, approach, count))

            if not filtered:
                print(f"\n[DEDUP] All angles already created for BG {ch}.{vs}.")
                print(f"  Use --include-created to regenerate anyway.")
                return []

            distribution = filtered
            total_variants = sum(c for _, _, c in distribution)
            print(f"  Generating {total_variants} new angle(s)\n")

    # Build list of all (angle, approach, index, tag, id) jobs to generate
    jobs: List[Tuple[str, str, int, str, str]] = []
    for angle_name, approach, count in distribution:
        for i in range(count):
            slug = normalize_angle(angle_name)
            tag = f"{slug}-{i + 1}" if count > 1 else slug
            vid = f"{slug}-{i + 1}" if count > 1 else slug
            jobs.append((angle_name, approach, i, tag, vid))

    total_jobs = len(jobs)

    # Run all variant generation in parallel (P1)
    # Semaphore limits concurrency to avoid API rate limits
    MAX_CONCURRENT = 3

    async def generate_one_async(
        sem: asyncio.Semaphore,
        job_index: int,
        angle_name: str,
        approach: str,
        variant_index: int,
        tag: str,
        vid: str,
    ) -> Dict[str, Any]:
        """Generate a single variant in the thread pool (async wrapper)."""
        async with sem:
            print(f"  [{job_index + 1}/{total_jobs}] Creating {tag} ({angle_name})...")
            loop = asyncio.get_event_loop()
            variant = await loop.run_in_executor(
                None, create_variant, verse_data, angle_name, approach, variant_index
            )

            # Post-process: duration, structure, ID
            duration = estimate_duration(variant)
            variant["estimatedDuration"] = f"{duration}s"

            structure, flow = determine_reel_structure(angle_name, duration)
            variant["reelStructure"] = structure
            variant["reelFlow"] = flow
            variant["id"] = vid

            rating = variant.get("aiRating", {})
            overall = rating.get("overall", 5.0)
            print(f"      ✓ {vid} complete (Rating: {overall}/10, {duration}s)")

            return variant

    async def generate_all_async() -> List[Dict[str, Any]]:
        sem = asyncio.Semaphore(MAX_CONCURRENT)
        tasks = [
            generate_one_async(sem, idx, angle, approach, vi, tag, vid)
            for idx, (angle, approach, vi, tag, vid) in enumerate(jobs)
        ]
        return await asyncio.gather(*tasks)

    print(f"Generating {total_jobs} variant(s) in parallel (max {MAX_CONCURRENT} concurrent)...\n")
    variants = asyncio.run(generate_all_async())

    return list(variants)


def save_text_variants(variants: List[Dict[str, Any]], verse_data: Dict[str, Any], output_dir: Path = None):
    """Save text variants to JSON file.

    Args:
        variants: List of variant dicts
        verse_data: Base verse data dict
        output_dir: Override output directory. If None, uses verse-based path.
    """
    ch = verse_data.get("chapter", 0)
    vs = verse_data.get("verse", 0)

    output = {
        "verse": verse_data.get("_id", ""),
        "chapter": ch,
        "verse_number": vs,
        "theme": verse_data.get("theme", "saffron"),
        "yogaPath": verse_data.get("yogaPath", ""),
        "speaker": verse_data.get("speaker", "Sri Krishna"),
        "generatedAt": datetime.now().isoformat(),
        "variants": variants
    }

    if output_dir:
        output_file = output_dir / "text-variants.json"
    else:
        vdir = ensure_verse_dir(ch, vs)
        output_file = vdir / "text-variants.json"

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        json.dump(output, f, indent=2)

    print(f"\n✓ Saved {len(variants)} text variants to {output_file}")

    return output_file


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Generate text variants for Gita verse")
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (legacy mode)")
    parser.add_argument("--num-variants", type=int, default=None,
                        help="Exact number of variants to generate (overrides --full-mode)")
    parser.add_argument("--full-mode", action="store_true",
                        help="Generate 12 variants (default: 6 optimized for 1-2 final versions)")
    parser.add_argument("--include-created", action="store_true",
                        help="Include angles already in creation history (force regenerate)")
    args = parser.parse_args()

    # Resolve chapter/verse
    ch, vs = args.chapter, args.verse
    date_str = args.date

    if ch is None or vs is None:
        # Try to auto-detect from latest_gita_verse.json
        cv = current_verse()
        if cv:
            ch, vs = cv
        elif date_str is None:
            date_str = datetime.now().strftime("%Y-%m-%d")

    # Setup output directory
    if ch is not None and vs is not None:
        output_dir = ensure_verse_dir(ch, vs)
        label = f"BG {ch}.{vs}"
    else:
        output_dir = legacy_date_dir(date_str)
        output_dir.mkdir(parents=True, exist_ok=True)
        label = date_str

    # Determine how many variants we're generating
    if args.num_variants:
        variant_count = args.num_variants
        mode_str = f"{variant_count} variants (custom)"
    elif args.full_mode:
        variant_count = 12
        mode_str = "12 variants (full mode)"
    else:
        variant_count = 6
        mode_str = "6 variants (optimized for 1-2 final versions)"

    print(f"Generating text variants for {label}...")
    print(f"Mode: {mode_str}\n")

    # Load verse data
    print("Loading verse data...")
    verse_data = load_verse_data(date_str=date_str, chapter=ch, verse=vs)
    print(f"✓ Loaded {verse_data.get('_id', 'unknown verse')}\n")

    # Generate variants
    variants = generate_text_variants(
        verse_data,
        num_variants=args.num_variants,
        full_mode=args.full_mode,
        include_created=args.include_created,
    )

    # Sort by rating (highest first)
    variants_sorted = sorted(variants, key=lambda v: v["aiRating"]["overall"], reverse=True)

    # Save to file
    output_file = save_text_variants(variants_sorted, verse_data, output_dir)

    # Print summary
    print("\n" + "="*60)
    print("TEXT VARIANTS GENERATED")
    print("="*60)
    print(f"Verse: {verse_data.get('_id', 'unknown')}")
    print(f"Total variants: {len(variants)}")
    print(f"Output: {output_file}")
    print("\nTop 3 by AI rating:")
    for v in variants_sorted[:3]:
        print(f"  {v['id']} ({v['angle']}): {v['aiRating']['overall']}/10 — \"{v['hookQuestion']}\"")
    print("\nNext step: Review variants with:")
    print(f"  python3 scripts/present_variants.py --chapter {ch} --verse {vs}")
    print("="*60)


if __name__ == "__main__":
    main()
