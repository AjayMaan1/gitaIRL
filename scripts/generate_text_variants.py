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
import os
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
from llm import LLMError, call_claude_json
from fidelity import require_locked, compose_apply_today, lock_hash, source_hash
from verse_context import load_base, resolve_verse, update_state, IdentityError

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
Constraint: the mirror reflects the viewer's life, never rewrites the verse. The anchor meaning is the ground you stand on.
""",
    },
    "reversal": {
        "label": "Reversal (challenge conventional wisdom)",
        "tone_instruction": """**Tonal Strategy: REVERSAL**
Write as if you're about to prove something everyone believes is wrong.
The tone should feel confident, slightly provocative, like a friend who knows a secret.
Instead of "try to be present" → "Being present is terrible advice. Here's what actually works."
The goal is pattern interrupt: "Wait, really? I need to hear this."
Constraint: reverse a POPULAR belief, never the verse. If your reversal contradicts the anchor meaning or the literal translation, it is wrong, not clever.
""",
    },
    "therapist": {
        "label": "Therapist (clinical psychological insights)",
        "tone_instruction": """**Tonal Strategy: THERAPIST**
Write as if you're a therapist naming something the client hasn't seen yet.
Clinical but warm. Use "your brain does X because Y" framing.
Instead of "you overthink" → "Your brain replays that conversation because it's trying to solve a problem that doesn't have a solution."
The goal is insight: "I never thought about it that way."
Constraint: describe experience, not anatomy. No neuroscience mechanisms (no amygdala, dopamine, cortex, "wired"), no diagnoses, no therapy jargon. The Gita names patterns of mind; stay at that level.
""",
    },
}

MODE_FRAMING = {
    "teaching": "This verse is Krishna's teaching. You may say what Krishna teaches, but only what the literal translation supports.",
    "question": (
        "This verse is ARJUNA'S QUESTION or doubt, not Krishna's teaching. Frame it honestly: 'Arjuna asks...', "
        "'Even Arjuna admitted...'. Any teaching you state must come from the answer verse named in the locked meaning "
        "(answeredIn), never from the question itself."
    ),
    "praise": "This verse is Arjuna's praise or description. Do not invent a command. Describe what is seen and what it reveals.",
    "narration": "This verse is narration (Sanjaya/Dhritarashtra). Do not invent a teaching. Describe the moment and why it matters.",
    "resolution": "This verse is Arjuna's resolution after the teaching. Show the shift, do not invent a new teaching.",
    "lament": "This verse is Arjuna's lament. Present it as the honest despair that precedes the teaching, never as Krishna's view.",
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
    ("Teaching/Devotion", "reverence: what this verse asks you to trust, stated plainly and without a modern costume", 1),
    ("Short-Form", "impact: the sharpest possible version", 1),
]  # = 7 variants

# Full distribution for --full-mode (12 variants for 4-6 final versions)
ANGLE_DISTRIBUTION_FULL = [
    ("Career/Professional", "agency: you have control over your effort", 2),
    ("Relationships", "connection: what this means for how you relate", 2),
    ("Self-Awareness", "recognition: the realization moment", 2),
    ("Modern Life", "integration: the Tuesday morning version", 2),
    ("Psychology", "clarity: why your mind works this way", 2),
    ("Philosophical", "depth: the cosmic dimension", 1),
    ("Teaching/Devotion", "reverence: what this verse asks you to trust, stated plainly and without a modern costume", 1),
    ("Short-Form", "impact: the sharpest possible version", 1),
]  # = 13 variants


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


_GLOSSARY_CACHE: Dict[str, Any] = {}
_PLAYBOOK_CACHE: Dict[str, Any] = {}


def _learning_blocks(verse_data: Dict[str, Any], angle: str) -> str:
    """guidance_block (L3) + exemplar_block (L4) from the Playbook. Empty strings when there is no
    Playbook yet or nothing learned — the prompt is then byte-identical to the pre-learning prompt."""
    if os.environ.get("GITA_DISABLE_LEARNING_BLOCKS") == "1":
        return ""
    try:
        if "pb" not in _PLAYBOOK_CACHE:
            from playbook import load as _load_pb
            _PLAYBOOK_CACHE["pb"] = _load_pb()
        pb = _PLAYBOOK_CACHE["pb"]
        from learn.qa_guidance import guidance_block
        from learn.exemplars import exemplar_block
        out = guidance_block(pb)
        out += exemplar_block(pb, angle, verse_data.get("_id", ""))
        return ("\n" + out) if out else ""
    except Exception as e:  # noqa: BLE001 — learning context is optional; generation must never fail because of it
        print(f"      [WARN] learning blocks unavailable: {e}")
        return ""


def _glossary_block() -> str:
    """Protected-term glossary injected into every generation prompt (WP10)."""
    if "text" in _GLOSSARY_CACHE:
        return _GLOSSARY_CACHE["text"]
    gp = Path(__file__).resolve().parent / "data" / "glossary.json"
    dp = Path(__file__).resolve().parent / "data" / "drift-phrases.json"
    lines = ["**TERMINOLOGY (protected terms; use an allowed rendering or the Sanskrit with a gloss):**"]
    try:
        terms = json.load(open(gp)).get("terms", {})
        for term, spec in terms.items():
            lines.append(f"- {term}: allowed = {', '.join(spec['allowed'][:3])}; never = {', '.join(spec['disallowed'][:3])}")
        drift = json.load(open(dp)).get("hard", [])
        lines.append("**BANNED PHRASES (hard fail):** " + ", ".join(drift[:30]))
    except (OSError, json.JSONDecodeError, KeyError):
        return ""
    _GLOSSARY_CACHE["text"] = "\n".join(lines) + "\n"
    return _GLOSSARY_CACHE["text"]


def create_variant(
    verse_data: Dict[str, Any],
    angle: str,
    approach: str,
    variant_index: int,
    research_notes: str = "",
    feedback: List[str] = None,
    slot_index: int = None,
) -> Dict[str, Any]:
    """
    Generate a single text variant for given angle.

    slot_index: position of this job across ALL variants of the run (0..n-1). Used for per-variant
    tone assignment (toneAssignments[slot_index]); variant_index is per-angle and is 0 for every angle
    in the default distribution, which is why it cannot be used for that.

    Returns variant dict, or a dict with "generationFailed": True (callers drop it).
    """
    verse_id = verse_data.get("_id", "")
    theme = verse_data.get("theme", "saffron")
    speaker = verse_data.get("speaker", "Sri Krishna")
    mode = verse_data.get("verseMode", "teaching")
    unit_label = (verse_data.get("verseRef") or {}).get("unitLabel", "")
    sanskrit_lines = verse_data.get("sanskritLines", [])
    literal = verse_data.get("literalTranslation") or {}

    # Two or three credited translations, tradition-tagged, literal first
    translations_block = []
    if literal.get("text"):
        translations_block.append(f"[LITERAL, shown to the viewer] {literal.get('author')} ({literal.get('tradition')}): {literal['text']}")
    for t in (verse_data.get("sources") or {}).get("verseTranslations", [])[:4]:
        if t.get("key") == literal.get("sourceKey"):
            continue
        translations_block.append(f"{t['author']} ({t['tradition']}): {t['text']}")
        if len(translations_block) >= 4:
            break

    hook_type_key, hook_type_def = get_hook_type_for_angle(verse_data, angle, variant_index)
    hook_type_block = get_hook_type_prompt_block(hook_type_key)

    # Tone per VARIANT (L1 via select_daily_strategy → toneAssignments; audit B9). Falls back to the
    # day-level activeStrategy when no per-variant assignment exists (legacy / standalone runs).
    tone_assignments = verse_data.get("toneAssignments") or []
    _slot = slot_index if slot_index is not None else variant_index
    active_strategy = (tone_assignments[_slot % len(tone_assignments)] if tone_assignments
                       else verse_data.get("activeStrategy", DEFAULT_STRATEGY))
    strategy_info = STRATEGY_PROMPTS.get(active_strategy, STRATEGY_PROMPTS[DEFAULT_STRATEGY])
    strategy_block = strategy_info["tone_instruction"]

    locked_meaning = require_locked(verse_data, "generate_text_variants")
    tension = locked_meaning.get("tension")
    tension_line = f"\nVerse Tension: {tension}" if tension else "\nVerse Tension: none. Do not manufacture a paradox; surface the most important implication instead."
    answered = locked_meaning.get("answeredIn") or verse_data.get("answeredIn")
    answered_line = f"\nAnswered in: {answered}" if answered else ""
    meaning_block = f"""
**LOCKED MEANING (DO NOT CONTRADICT):**
Anchor: {locked_meaning.get('anchorMeaning', '')}
Principle: {locked_meaning.get('universalPrinciple', '')}
Boundary: {locked_meaning.get('meaningBoundary', '')}{tension_line}{answered_line}

Your variant MUST teach this same meaning. The angle changes WHO you are speaking to
and which emotional door you open, not WHAT you are teaching. Every field must be
traceable to the anchor meaning above.
"""

    glossary_block = _glossary_block()
    feedback_block = ""
    if feedback:
        notes = "\n".join(f"  - {x}" for x in feedback[:12])
        feedback_block = f"""
**PREVIOUS ATTEMPT FOR THIS ANGLE WAS REJECTED BY THE FIDELITY GATE. Reviewer notes:**
{notes}
Fix these specifically. Stay strictly inside the locked meaning and the literal translation. Do not repeat the rejected framing.
"""
    research_block = feedback_block
    # Cross-run learning (HLD §4.4): what recently FAILED on this account (L3) and what recently WON (L4).
    # Both are style/warning context only; every output still goes through lint → entailment → Judge →
    # Red Team for THIS verse, so neither block can carry a claim past the gates.
    research_block += _learning_blocks(verse_data, angle)
    if research_notes:
        research_block += f"\n**RESEARCH NOTES (context, do not quote commentators by name unless quoting verbatim):**\n{research_notes[:3500]}\n"

    generation_prompt = f"""Generate a Gita reel text variant for this verse:

**Verse:** {verse_id} ({unit_label})
**Speaker:** {speaker} (mode: {mode})
**Speaker framing:** {MODE_FRAMING.get(mode, MODE_FRAMING['teaching'])}
**Theme:** {theme}

**Sanskrit:**
{chr(10).join(sanskrit_lines)}

**Translations (the first one is shown verbatim to the viewer under the Sanskrit):**
{chr(10).join(translations_block)}
{meaning_block}{research_block}
**Angle:** {angle} (emotional entry: {approach}, variant {variant_index + 1})

{strategy_block}
{glossary_block}
YOU ARE NOT TRANSLATING. The literal translation above is displayed to the viewer, credited. Your job is to
explain it in this angle's language. Never write "Krishna says X" or "this verse says X" unless X is present in
the literal translation. Do not adopt tradition specific vocabulary (e.g. "Krishna consciousness",
"Supreme Personality of Godhead") unless it appears in the literal translation.

Generate content for a 9:16 vertical reel with these fields:

1. **hookQuestion** (aim for under 80 characters, but prioritize impact over brevity)

   {hook_type_block}

   Additional hook rules:
   - Must match the {angle} angle specifically
   - NEVER: "This verse teaches us..." or "In the Bhagavad Gita..."
   - Must work standalone without Gita context
   - Must be grounded in a moment the viewer has LIVED, not a concept they should KNOW.
   - NO statistics, percentages, or named public figures. Times of day are fine.
   - If the hook uses "I", the "I" is the viewer's own voice, never Krishna's.

2. **overallSummary** (2-3 sentences, STRICT 35-50 word limit)
   - This text appears word-by-word on screen BELOW the credited literal translation
   - Must directly express the anchor meaning in this angle's language
   - Deliver ONLY the verse meaning: what the speaker says and what it means
   - Do NOT include life examples, philosophical extensions, or lists of analogies
   - Plain English, direct, modern language. Sanskrit terms only inline with an English gloss, and only if they carry meaning English cannot
   - NO commentator names (no Prabhupada, no Shankaracharya) and NO scholarly analogies from commentaries
   - If the verse has multiple ideas, pick the ONE most powerful

3. **takeaway** (1-2 bold sentences that land with impact)
   - Must be derivable from the universal principle
   - Test: would this work as a standalone text on a black background?
   - Rhythm matters: short sentences land harder. Parallel structure sticks.

4. **dailyLifeExample** (2-3 sentences, STRICT 35-50 word limit, {angle} focus, be visceral)
   - Must illustrate the same principle as the anchor meaning, not a different one
   - SHOW the moment, don't EXPLAIN the principle. Include at least ONE sensory detail.
   - Use archetypal characters: "That friend who...", "Your coworker who..."

5. **applyTodayContext** (1 sentence, the trigger moment that activates the action)
   - Pattern: "Next time you [specific recognizable trigger],"
   - The trigger must be something that happens at least weekly

6. **applyTodayEmphasis** (1 sentence, the concrete action or sharp question)
   - MUST start with a capital letter
   - MUST be something the viewer can DO in under 60 seconds, or a question that changes what they do next
   - BANNED: "Notice...", "Observe...", "Reflect on...", "Be mindful of...", "Pay attention to...", "Consider...", "Think about...", "Remember that..."
   - The action must enact the universal principle, never contradict the boundary

7. **captionExpansion** (3-6 sentences)
   - The rich layer for the Instagram caption, continuing the overallSummary for readers who want depth
   - You MAY name a Sanskrit term with its meaning. You may NOT attribute statements to named commentators
     unless you quote them verbatim from the translations above, in quotation marks.
   - No New Age vocabulary (manifest, vibration, universe has a plan), no therapy jargon, no neuroscience claims

**CRITICAL RULES:**
- NO hyphens or dashes (use commas or periods instead)
- NO Hindi words (Sanskrit is OK if inline with English)
- PRIORITIZE CLARITY AND MEANING over word count, but respect the 50 word ceiling on overallSummary
- {angle} angle must be OBVIOUS in the hook and daily life example

Return ONLY valid JSON:
{{
  "hookQuestion": "...",
  "overallSummary": "...",
  "takeaway": "...",
  "dailyLifeExample": "...",
  "applyTodayContext": "...",
  "applyTodayEmphasis": "...",
  "captionExpansion": "..."
}}"""

    try:
        variant = call_claude_json(generation_prompt)
        if not isinstance(variant, dict):
            raise LLMError("variant is not a JSON object")
        required = ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyTodayContext", "applyTodayEmphasis"]
        missing = [k for k in required if not str(variant.get(k, "")).strip()]
        if missing:
            raise LLMError(f"variant missing fields: {missing}")
        variant.pop("aiRating", None)  # self-rating is not a signal
        variant.setdefault("captionExpansion", "")
        variant["applyToday"] = compose_apply_today(variant)
        variant["angle"] = angle
        variant["approach"] = approach
        variant["hookType"] = hook_type_key
        variant["hookTypeLabel"] = hook_type_def["label"]
        variant["hookStrategy"] = active_strategy
        variant["verseId"] = verse_id
        variant["verseMode"] = mode
        variant["sourceHash"] = verse_data.get("sourceHash") or source_hash(verse_data)
        variant["lockHash"] = lock_hash(locked_meaning)
        variant["literalTranslation"] = literal
        variant["fidelity"] = {"gatePassed": False, "vetoed": False, "vetoReasons": [], "panelStage": "pending"}
        return variant
    except Exception as e:
        print(f"      [ERROR] Failed to generate variant for {angle}: {e}")
        return {"generationFailed": True, "angle": angle, "approach": approach, "error": str(e)}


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
    if angle == "Teaching/Devotion":
        return "Teaching", list(STRUCTURE_FLOWS["english"])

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
    only_angles: List[str] = None,
    feedback: Dict[str, List[str]] = None,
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

    # Fidelity precondition: the meaning must be locked (or manually approved) before anything is generated.
    ch = verse_data.get("chapter", 0)
    vs = verse_data.get("verse", 0)
    locked_meaning = require_locked(verse_data, "generate_text_variants")
    approved_areas = locked_meaning.get("approved_areas", [])
    if not approved_areas:
        print("  [AREA GATE] No approved life areas in the lock; generating Self-Awareness and Short-Form only")
        approved_areas = ["Self-Awareness", "Short-Form"]

    # Research notes (generated after the lock) are context for the writer
    research_notes = ""
    try:
        rp = verse_dir(ch, vs) / "verse-research.md"
        if rp.exists():
            research_notes = rp.read_text()
    except OSError:
        research_notes = ""

    if only_angles:
        wanted = {normalize_angle(a) for a in only_angles}
        distribution = [(a, ap, c) for a, ap, c in distribution if normalize_angle(a) in wanted]
        total_variants = sum(c for _, _, c in distribution)
        include_created = True   # repairs regenerate angles that already exist
    feedback = feedback or {}

    if approved_areas:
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
    # Bounded by the orchestrator's global LLM semaphore when run through the DAG; this is only the local cap.
    MAX_CONCURRENT = int(os.environ.get("GITA_WRITER_CONCURRENCY", "12"))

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
            fb = feedback.get(normalize_angle(angle_name)) or feedback.get(angle_name)
            variant = await loop.run_in_executor(
                None, create_variant, verse_data, angle_name, approach, variant_index, research_notes, fb, job_index
            )
            if fb and not variant.get("generationFailed"):
                variant["repairFeedback"] = fb
            if variant.get("generationFailed"):
                print(f"      ✗ {vid} dropped (generation failed: {variant.get('error', '')[:80]})")
                return variant

            # Post-process: duration, structure, ID
            duration = estimate_duration(variant)
            variant["estimatedDuration"] = f"{duration}s"

            structure, flow = determine_reel_structure(angle_name, duration)
            variant["reelStructure"] = structure
            variant["reelFlow"] = flow
            variant["id"] = vid

            print(f"      ✓ {vid} complete ({duration}s)")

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

    kept = [v for v in variants if not v.get("generationFailed")]
    dropped = len(variants) - len(kept)
    if dropped:
        print(f"  [DROP] {dropped} variant(s) failed generation and were discarded (no placeholder content is kept)")
    return kept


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
        "schemaVersion": 2,
        "verse": verse_data.get("_id", ""),
        "verseRef": verse_data.get("verseRef", {}),
        "chapter": ch,
        "verse_number": vs,
        "sourceHash": verse_data.get("sourceHash", ""),
        "lockHash": lock_hash(verse_data.get("lockedMeaning", {})),
        "theme": verse_data.get("theme", "saffron"),
        "yogaPath": verse_data.get("yogaPath", ""),
        "speaker": verse_data.get("speaker", "Sri Krishna"),
        "verseMode": verse_data.get("verseMode", "teaching"),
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
    parser.add_argument("--angles", type=str, default=None,
                        help="Comma-separated angle slugs/names to (re)generate only (repair mode)")
    parser.add_argument("--feedback-file", type=str, default=None,
                        help="JSON {angleSlug: [reviewer notes]} injected into the prompt (repair mode)")
    parser.add_argument("--replace", action="store_true",
                        help="Merge into the existing text-variants.json, replacing same-id variants")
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

    # Load verse data (base JSON with identity assertion)
    print("Loading verse data...")
    if ch is not None and vs is not None:
        try:
            verse_data = load_base(ch, vs)
        except IdentityError as e:
            print(f"[ERROR] {e}")
            sys.exit(2)
    else:
        verse_data = load_verse_data(date_str=date_str, chapter=ch, verse=vs)
    print(f"✓ Loaded {verse_data.get('_id', 'unknown verse')}\n")

    only_angles = [a.strip() for a in args.angles.split(",") if a.strip()] if args.angles else None
    feedback = {}
    if args.feedback_file:
        with open(args.feedback_file) as f:
            feedback = {normalize_angle(k): v for k, v in json.load(f).items()}

    # Generate variants
    variants = generate_text_variants(
        verse_data,
        num_variants=args.num_variants,
        full_mode=args.full_mode,
        include_created=args.include_created,
        only_angles=only_angles,
        feedback=feedback,
    )

    if not variants:
        print("[ERROR] No variants generated (all failed or all angles gated). Nothing saved.")
        sys.exit(1)
    variants_sorted = list(variants)
    if args.replace:
        existing_path = output_dir / "text-variants.json"
        if existing_path.exists():
            with open(existing_path) as f:
                existing = json.load(f).get("variants", [])
            new_ids = {v["id"] for v in variants_sorted}
            rounds = {v["id"]: int(v.get("repairRound", 0)) for v in existing}
            for v in variants_sorted:
                v["repairRound"] = rounds.get(v["id"], 0) + 1
            variants_sorted = [v for v in existing if v["id"] not in new_ids] + variants_sorted
            print(f"  [REPLACE] merged {len(new_ids)} regenerated variant(s) into {len(variants_sorted)} total")
    if ch is not None and vs is not None:
        update_state(ch, vs, "generate", "ok", count=len(variants_sorted))

    # Save to file
    output_file = save_text_variants(variants_sorted, verse_data, output_dir)

    # Print summary
    print("\n" + "="*60)
    print("TEXT VARIANTS GENERATED")
    print("="*60)
    print(f"Verse: {verse_data.get('_id', 'unknown')}")
    print(f"Total variants: {len(variants)}")
    print(f"Output: {output_file}")
    print("\nVariants (unranked until the expert panel gate runs):")
    for v in variants_sorted:
        print(f"  {v['id']} ({v['angle']}): \"{v['hookQuestion']}\"")
    print("\nNext step: Review variants with:")
    print(f"  python3 scripts/present_variants.py --chapter {ch} --verse {vs}")
    print("="*60)


if __name__ == "__main__":
    main()
