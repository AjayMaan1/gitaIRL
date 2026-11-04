#!/usr/bin/env python3
"""
Hook Type Classifier for Gita Daily

Maps verse characteristics (yogaPath, theme, chapter, fame, angle) to a
structural hook type. Hook type controls the *format* of how the hook grabs
attention, independent of the tonal *strategy* (mirror/reversal/therapist).

The 12 hook types:
  paradox            — Two truths that seem incompatible
  pattern_interrupt  — Bold claim that challenges assumptions
  confession         — First-person vulnerability / admission
  micro_scenario     — Paint a scene the viewer is living right now
  open_question      — Question with no obvious answer (NOT yes/no)
  direct_address     — "This is for anyone who..." callout
  counterintuitive   — Advice that sounds wrong but is right
  cliffhanger        — Unfinished thought, brain demands closure
  nobody_talks       — Insider knowledge signal, hidden context
  statistical_anchor — Social proof + curiosity via numbers/facts
  emotional_timestamp— Names a feeling the viewer hasn't articulated
  what_if_reframe    — Reframes a negative as neutral/positive

Usage:
    python3 scripts/classify_hook_type.py                         # classify today's verse
    python3 scripts/classify_hook_type.py --verse-id "BG 2.47"   # classify specific verse

    # As a library:
    from classify_hook_type import classify_hook_type, get_hook_type_for_angle
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

# Famous verses with cultural recognition
import os as _os

# Canonical ids (no space) — fetch produces "BG2.47". Compared via _norm_id() so either spelling works.
FAMOUS_VERSES = [
    "BG2.47", "BG2.20", "BG3.21", "BG4.7", "BG4.8",
    "BG9.22", "BG11.32", "BG11.33", "BG12.13", "BG13.28",
    "BG15.15", "BG18.66",
]

# statistical_anchor invites fabricated numbers and names. Disabled until a sourced facts whitelist
# (scripts/data/hook-fact-whitelist.json) is populated. Enable with ENABLE_STATISTICAL_ANCHOR=1.
def _statistical_anchor_enabled() -> bool:
    """Enabled by env, or automatically once the facts store has enough VERIFIED facts (G9)."""
    if _os.environ.get("ENABLE_STATISTICAL_ANCHOR") == "1":
        return True
    if _os.environ.get("ENABLE_STATISTICAL_ANCHOR") == "0":
        return False
    try:
        facts = json.load(open(Path(__file__).resolve().parent / "data" / "facts.json"))
        verified = sum(1 for f in facts.get("facts", []) if f.get("verified"))
        return verified >= int(facts.get("minVerifiedForStatisticalAnchor", 20))
    except (OSError, json.JSONDecodeError, ValueError):
        return False


ENABLE_STATISTICAL_ANCHOR = _statistical_anchor_enabled()


def _norm_id(vid: str) -> str:
    return (vid or "").replace(" ", "").upper()


def is_famous(vid: str) -> bool:
    return _norm_id(vid) in FAMOUS_VERSES

# ── Hook Type Definitions ────────────────────────────────────────────────────

HOOK_TYPES = {
    "paradox": {
        "label": "Paradox/Contradiction",
        "description": "Two truths that seem incompatible. Brain can't resolve it, so it stays.",
        "examples": [
            "You rehearsed exactly what to say. Then said yes to everything anyway.",
            "You check your phone 300 times a day but call yourself disciplined.",
        ],
        "structural_cue": "Must contain two ideas in tension separated by a turn (but, yet, then, and yet).",
        "grounding_rule": (
            "Both sides of the paradox must reference recognizable daily actions or feelings, "
            "not abstract concepts. BAD: 'Do everything and want nothing.' "
            "GOOD: 'You check your phone 300 times a day but call yourself disciplined.'"
        ),
    },
    "pattern_interrupt": {
        "label": "Pattern Interrupt",
        "description": "Bold claim that challenges what the viewer assumes. Not a question, a declaration.",
        "examples": [
            "You don't have a discipline problem. You have a rest problem.",
            "The person you're trying to forgive hasn't crossed your mind in weeks. You're forgiving yourself.",
        ],
        "structural_cue": "Must be a declarative statement that contradicts a common belief.",
        "grounding_rule": (
            "The assumption being challenged must be one the viewer acted on today. "
            "Name the specific behavior, not the belief. "
            "BAD: 'Detachment is misunderstood.' "
            "GOOD: 'You don't have a discipline problem. You have a rest problem.'"
        ),
    },
    "confession": {
        "label": "Confession/Vulnerability",
        "description": "First-person admission. Authenticity signal that builds trust instantly.",
        "examples": [
            "I checked my ex's profile at 2 AM and told myself it was closure. It wasn't.",
            "I rehearsed that apology for a week. Then swallowed it over coffee and said 'I'm fine.'",
        ],
        "structural_cue": "Must use first-person ('I') and admit a past mistake, struggle, or shift.",
        "grounding_rule": (
            "The admission must reference a specific moment with sensory detail "
            "(time, place, what you did), not a generalized realization. "
            "BAD: 'I used to think surrender meant giving up.' "
            "GOOD: 'I rehearsed that apology for a week. Then swallowed it over coffee and said I'm fine.'"
        ),
    },
    "micro_scenario": {
        "label": "Micro-Scenario (Mirror)",
        "description": "Paint a scene the viewer is living right now. Recognition equals retention.",
        "examples": [
            "3 AM. You can't sleep. Your brain is replaying that conversation from six months ago.",
            "You said yes to something you wanted to say no to. Again.",
        ],
        "structural_cue": "Must describe a specific, vivid moment using present tense or second person ('you').",
        "grounding_rule": (
            "Already grounded by definition. Ensure at least one sensory detail "
            "(sound, sight, physical sensation). The scene must feel like a photograph, "
            "not a description. BAD: 'You feel anxious at work.' "
            "GOOD: '3 AM. You can't sleep. Your brain is replaying that conversation from six months ago.'"
        ),
    },
    "open_question": {
        "label": "Provocative Open Question",
        "description": "Question with no obvious answer. Forces internal dialogue. Never yes/no.",
        "examples": [
            "When was the last time you did something without checking if anyone noticed?",
            "What would you do differently if nobody could see the results?",
        ],
        "structural_cue": "Must be a question that cannot be answered with yes or no. Starts with what/when/why/how.",
        "grounding_rule": (
            "The question must reference a situation the viewer faced this week, "
            "not a timeless philosophical puzzle. "
            "BAD: 'What is the nature of true happiness?' "
            "GOOD: 'When was the last time you did something without checking if anyone noticed?'"
        ),
    },
    "direct_address": {
        "label": "Direct Address/Callout",
        "description": "'This is for you' targeting. Viewer self-selects. Strong share/tag trigger.",
        "examples": [
            "This is for anyone who rehearses conversations in the shower that will never happen.",
            "If you've ever stayed up rewriting a text you were never going to send, keep watching.",
        ],
        "structural_cue": "Must address the viewer directly with 'this is for' or 'if you've ever' framing.",
        "grounding_rule": (
            "The 'you' being called out must be identifiable by a specific recent behavior, "
            "not a personality type. "
            "BAD: 'This is for overthinkers.' "
            "GOOD: 'This is for anyone who rehearses conversations in the shower that will never happen.'"
        ),
    },
    "counterintuitive": {
        "label": "Counterintuitive Wisdom",
        "description": "Advice that sounds wrong but is right. Stops the scroll through confusion.",
        "examples": [
            "Stop trying to be a better person. Start being an honest one.",
            "The most productive thing you can do today is close your laptop.",
        ],
        "structural_cue": "Must present advice that seems backwards or contradictory on first read.",
        "grounding_rule": (
            "The 'wrong sounding' advice must be stated as a concrete action someone can "
            "take today, not a principle to understand. "
            "BAD: 'Attachment is the root of suffering.' "
            "GOOD: 'Stop trying to be a better person. Start being an honest one.'"
        ),
    },
    "cliffhanger": {
        "label": "Unfinished Thought / Cliffhanger",
        "description": "Incomplete sentence. Brain demands closure. Must watch to finish.",
        "examples": [
            "The reason you keep attracting the same type of person has nothing to do with them...",
            "That thing you keep putting off? The delay isn't laziness, it's...",
        ],
        "structural_cue": "Must end with an ellipsis or incomplete thought that demands continuation.",
        "grounding_rule": (
            "The unfinished thought must reference a specific modern situation, "
            "not an abstract teaching. The viewer should see their own life in the incomplete sentence. "
            "BAD: 'The ancient wisdom reveals that the nature of the soul...' "
            "GOOD: 'That thing you keep putting off? The delay isn't laziness, it's...'"
        ),
    },
    "nobody_talks": {
        "label": "'Nobody Talks About This'",
        "description": "Insider knowledge signal. 'You're about to learn something hidden.'",
        "examples": [
            "Everyone says 'just let go.' Nobody tells you what to do with your hands after.",
            "Most people share this verse as motivation. They skip the part that actually hurts.",
        ],
        "structural_cue": "Must reference hidden/overlooked/misunderstood information using 'nobody/everyone/most people'.",
        "grounding_rule": (
            "The 'hidden thing' must connect to a recognizable daily experience, "
            "not just an overlooked textual detail. "
            "BAD: 'Nobody reads the Sanskrit commentary on this verse.' "
            "GOOD: 'Everyone says just let go. Nobody tells you what to do with your hands after.'"
        ),
    },
    "statistical_anchor": {
        "label": "Statistical/Factual Anchor",
        "description": "Social proof plus curiosity. Numbers and names stop the scroll.",
        "examples": [
            "700 verses. One of them is the line you keep coming back to at 2 AM.",
            "Oppenheimer remembered this verse for the rest of his life after Trinity. He was not talking about war.",
        ],
        "structural_cue": "Must contain a specific number, name, or fact that appears in scripts/data/hook-fact-whitelist.json with a source.",
        "grounding_rule": (
            "ONLY whitelisted, sourced facts may be used. Never invent statistics. The fact must connect to a "
            "behavior or experience the viewer recognizes, not just an impressive credential. "
            "BAD: 'You make 35,000 decisions a day.' (unsourced) "
            "GOOD: '700 verses. One of them is the line you keep coming back to at 2 AM.'"
        ),
    },
    "emotional_timestamp": {
        "label": "Emotional Timestamp",
        "description": "Names a feeling the viewer has but hasn't articulated. Deep mirror.",
        "examples": [
            "That 10 PM silence after everyone leaves and you finally hear what you've been avoiding.",
            "The moment you realized you've been performing confidence, not feeling it.",
        ],
        "structural_cue": "Must name a specific, unarticulated emotional state or inner experience.",
        "grounding_rule": (
            "The feeling must be tied to a specific moment "
            "(the quiet drive home, the 2 AM phone check, the shower thought), "
            "not described as a general emotional state. "
            "BAD: 'That quiet ache of knowing you're capable of more.' "
            "GOOD: 'That 10 PM silence after everyone leaves and you finally hear what you've been avoiding.'"
        ),
    },
    "what_if_reframe": {
        "label": "'What If' Reframe",
        "description": "Reframes a negative as neutral or positive. Psychological shift.",
        "examples": [
            "What if the knot in your stomach before that meeting isn't fear but preparation?",
            "What if you're not stuck? What if you're just between versions of yourself?",
        ],
        "structural_cue": "Must start with 'What if' and reframe something typically seen as negative.",
        "grounding_rule": (
            "The 'what if' must reframe something the viewer did or felt today, "
            "not a general human condition. "
            "BAD: 'What if suffering is the path to wisdom?' "
            "GOOD: 'What if the knot in your stomach before that meeting isn't fear but preparation?'"
        ),
    },
}

# ── Verse-to-Type Classification Rules ────────────────────────────────────────

# Primary types per verse characteristic (ordered by priority)
VERSE_TYPE_MAP = {
    # Famous verses: leverage cultural recognition
    "famous": ["nobody_talks", "paradox", "micro_scenario"],
    # By path tag (shatka-based yogaPath)
    "Karma Yoga": ["counterintuitive", "paradox", "micro_scenario"],
    "Jnana Yoga": ["open_question", "pattern_interrupt", "what_if_reframe"],
    "Bhakti Yoga": ["confession", "emotional_timestamp", "direct_address"],
    "Dhyana Yoga": ["pattern_interrupt", "what_if_reframe", "micro_scenario"],
    # By speaker mode (v3): questions/laments/narration get describing formats, never reversals
    "mode:question": ["open_question", "micro_scenario", "emotional_timestamp"],
    "mode:lament": ["emotional_timestamp", "micro_scenario", "confession"],
    "mode:praise": ["what_if_reframe", "open_question", "direct_address"],
    "mode:narration": ["micro_scenario", "cliffhanger", "open_question"],
    "mode:resolution": ["pattern_interrupt", "micro_scenario", "direct_address"],
}

# Angle-specific type overrides (when angle suggests a better structural fit)
ANGLE_TYPE_MAP = {
    "Career/Professional": ["micro_scenario", "counterintuitive", "pattern_interrupt"],
    "Relationships": ["emotional_timestamp", "direct_address", "micro_scenario"],
    "Self-Awareness": ["open_question", "what_if_reframe", "emotional_timestamp"],
    "Modern Life": ["micro_scenario", "pattern_interrupt", "counterintuitive"],
    "Psychology": ["what_if_reframe", "emotional_timestamp", "pattern_interrupt"],
    "Philosophical": ["open_question", "paradox", "nobody_talks"],
    "Short-Form": ["paradox", "counterintuitive", "pattern_interrupt"],
    # Additional angles from full mode
    "Success/Achievement": ["counterintuitive", "micro_scenario", "paradox"],
    "Parents/Family": ["emotional_timestamp", "direct_address", "confession"],
    "Suffering/Pain": ["what_if_reframe", "emotional_timestamp", "direct_address"],
    "Life Transitions": ["direct_address", "emotional_timestamp", "what_if_reframe"],
    "Emotional States": ["micro_scenario", "emotional_timestamp", "what_if_reframe"],
}


# ── Tension-aware type inference ─────────────────────────────────────────────

# Map tension keywords to hook types that best surface that kind of tension.
# Used only when lockedMeaning.tension is available.
TENSION_TYPE_MAP = {
    "paradox": ["paradox", "counterintuitive", "what_if_reframe"],
    "contradiction": ["paradox", "counterintuitive", "pattern_interrupt"],
    "surrender": ["confession", "emotional_timestamp", "what_if_reframe"],
    "detach": ["counterintuitive", "paradox", "open_question"],
    "desire": ["micro_scenario", "emotional_timestamp", "what_if_reframe"],
    "ego": ["pattern_interrupt", "what_if_reframe", "open_question"],
    "duty": ["direct_address", "micro_scenario", "counterintuitive"],
    "fear": ["emotional_timestamp", "micro_scenario", "confession"],
    "action": ["counterintuitive", "pattern_interrupt", "direct_address"],
    "inaction": ["paradox", "counterintuitive", "what_if_reframe"],
    "knowledge": ["open_question", "nobody_talks", "pattern_interrupt"],
    "devotion": ["confession", "emotional_timestamp", "direct_address"],
}


def _tension_types(tension: str) -> list[str]:
    """Infer best hook types from the verse's tension string.

    Scans for keywords in the tension text and returns a ranked list
    of hook types that naturally surface that kind of tension.
    """
    if not tension:
        return []

    tension_lower = tension.lower()
    matched: list[str] = []
    seen: set[str] = set()

    for keyword, types in TENSION_TYPE_MAP.items():
        if keyword in tension_lower:
            for t in types:
                if t not in seen:
                    matched.append(t)
                    seen.add(t)

    return matched


def classify_hook_type(
    verse_data: dict[str, Any],
    angle: str | None = None,
    variant_index: int = 0,
) -> str:
    """
    Determine the best hook type for a verse + angle combination.

    Priority order:
    1. Famous verse? → nobody_talks / statistical_anchor
    2. Tension-inferred types (from lockedMeaning.tension)
    3. Angle-specific preference (if angle provided)
    4. Yoga path preference
    5. Theme preference
    6. Fallback: micro_scenario

    Performance boost: if verse_data contains "preferredHookTypes" (set by
    select_daily_strategy.py from retention data), those types get promoted
    to appear earlier in the candidate list without removing other types.

    The variant_index is used to pick different types from the candidate
    list so multiple variants of the same angle get different hook formats.

    Returns: hook type key (e.g., "paradox", "micro_scenario")
    """
    verse_id = verse_data.get("_id", "")
    yoga_path = verse_data.get("yogaPath", "")
    theme = verse_data.get("theme", "saffron")
    chapter = verse_data.get("chapter", 99)
    preferred_types = verse_data.get("preferredHookTypes", [])

    # Extract tension from locked meaning (if available)
    locked_meaning = verse_data.get("lockedMeaning", {})
    tension = locked_meaning.get("tension", "")
    tension_types = _tension_types(tension)

    # Build candidate lists from each source
    verse_types: list[str] = []
    angle_types: list[str] = []

    # 1. Famous verse check (highest verse-level priority)
    if is_famous(verse_id):
        verse_types = VERSE_TYPE_MAP["famous"][:]
    # 2. Yoga path types
    elif yoga_path:
        for path_key, types in VERSE_TYPE_MAP.items():
            if path_key in yoga_path:
                verse_types = types[:]
                break
    # 3. Speaker mode (v3) — theme colours no longer influence hook types
    mode_key = f"mode:{verse_data.get('verseMode', 'teaching')}"
    if mode_key in VERSE_TYPE_MAP:
        verse_types = VERSE_TYPE_MAP[mode_key][:] + [t for t in verse_types if t not in VERSE_TYPE_MAP[mode_key]]

    # 4. Angle-specific types
    if angle and angle in ANGLE_TYPE_MAP:
        angle_types = ANGLE_TYPE_MAP[angle][:]

    # 5. Interleave: tension > angle > verse types.
    #    Tension types lead because they surface the verse's own paradox.
    #    Angle and verse types add variety for multi-variant generation.
    all_sources = [tension_types, angle_types, verse_types]
    non_empty = [s for s in all_sources if s]

    if non_empty:
        candidates: list[str] = []
        seen: set[str] = set()
        max_len = max(len(s) for s in non_empty)
        for i in range(max_len):
            for source in non_empty:
                if i < len(source) and source[i] not in seen:
                    candidates.append(source[i])
                    seen.add(source[i])
    else:
        candidates = ["micro_scenario", "counterintuitive", "open_question"]

    # Performance boost: if preferred types are set (from retention data),
    # promote them within the candidate list. This doesn't add new types
    # that weren't already candidates — it only reorders.
    if preferred_types:
        boosted: list[str] = []
        remaining: list[str] = []
        for c in candidates:
            if c in preferred_types:
                boosted.append(c)
            else:
                remaining.append(c)
        # Boosted types first (in their performance-ranked order),
        # then remaining types in their original order
        boosted_ordered = [t for t in preferred_types if t in boosted]
        for c in boosted:
            if c not in boosted_ordered:
                boosted_ordered.append(c)
        candidates = boosted_ordered + remaining

    if not ENABLE_STATISTICAL_ANCHOR:
        candidates = [c for c in candidates if c != "statistical_anchor"] or ["micro_scenario"]

    # Use variant_index to rotate through candidates
    selected = candidates[variant_index % len(candidates)]
    return selected


def get_hook_type_for_angle(
    verse_data: dict[str, Any],
    angle: str,
    variant_index: int = 0,
) -> tuple[str, dict[str, Any]]:
    """
    Get hook type key and its full definition for a given verse + angle.

    Returns: (hook_type_key, hook_type_definition)
    """
    hook_type = classify_hook_type(verse_data, angle, variant_index)
    definition = HOOK_TYPES[hook_type]
    return hook_type, definition


def get_hook_type_prompt_block(hook_type: str) -> str:
    """
    Generate the prompt injection block for a specific hook type.

    This is the text that gets inserted into the Claude generation prompt
    to control the structural format of the hook.
    """
    defn = HOOK_TYPES[hook_type]

    examples_str = "\n".join(f'  - "{ex}"' for ex in defn["examples"])

    grounding = defn.get("grounding_rule", "")
    grounding_block = f"\nGrounding rule: {grounding}" if grounding else ""

    return f"""**Hook Type: {defn['label']}**
Mechanism: {defn['description']}
Structural rule: {defn['structural_cue']}{grounding_block}

Examples of this hook type:
{examples_str}

Your hookQuestion MUST pass both the structural rule AND the grounding rule.
If it sounds like it could be said from a lecture stage, rewrite it
until it sounds like it was overheard in someone's kitchen at midnight."""


# ── CLI ──────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Classify hook type for a Gita verse")
    parser.add_argument("--verse-id", help="Specific verse ID (e.g., 'BG 2.47')")
    args = parser.parse_args()

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from output_paths import LATEST_VERSE_FILE as verse_file

    if not verse_file.exists():
        print(f"[ERROR] {verse_file} not found. Run fetch_gita_verse.py first.")
        sys.exit(1)

    with open(verse_file) as f:
        verse_data = json.load(f)

    if args.verse_id:
        verse_data["_id"] = args.verse_id

    verse_id = verse_data.get("_id", "Unknown")
    yoga_path = verse_data.get("yogaPath", "")
    theme = verse_data.get("theme", "saffron")
    is_famous_v = is_famous(verse_id)

    print(f"Hook Type Classification for {verse_id}")
    print(f"{'=' * 60}")
    print(f"  Yoga Path: {yoga_path}")
    print(f"  Theme:     {theme}")
    print(f"  Famous:    {'Yes' if is_famous_v else 'No'}")
    print()

    # Show classification for each angle
    angles = [
        "Career/Professional", "Relationships", "Self-Awareness",
        "Modern Life", "Psychology", "Short-Form",
    ]

    print(f"  {'Angle':<24s} {'Hook Type':<24s} {'Label'}")
    print(f"  {'-' * 72}")

    for angle in angles:
        hook_type, defn = get_hook_type_for_angle(verse_data, angle, 0)
        print(f"  {angle:<24s} {hook_type:<24s} {defn['label']}")

    # Show default (no angle)
    default_type = classify_hook_type(verse_data)
    print(f"\n  Default (no angle): {default_type} ({HOOK_TYPES[default_type]['label']})")

    # Show the prompt block for the default type
    print(f"\n{'=' * 60}")
    print("Prompt block for default type:")
    print(f"{'=' * 60}")
    print(get_hook_type_prompt_block(default_type))


if __name__ == "__main__":
    main()
