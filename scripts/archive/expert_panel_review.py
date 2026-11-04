#!/usr/bin/env python3
"""
Expert Panel Review System for Text Variants

v2 (DESIGN-FIDELITY-PHASE1.md WP5): gate, then rank.
  * every review is schema-validated (scripts/schemas/review.schema.json + the expert's criteria keys)
  * a failed/invalid Meaning Guardian or Vedantic Scholar review BLOCKS the variant (fail closed)
  * Guardian meaning_adherence < 6 or Scholar doctrinal_accuracy < 6 => vetoed (not selectable)
  * rankScore (engagement-side reviewers only) is computed ONLY for non-vetoed variants
  * the generator's self-rating (aiRating) no longer exists

Runs 6 expert reviewers (with distinct perspectives) to evaluate each variant:
1. Meaning Guardian (25%, VETO) - Adherence to locked meaning, drift detection
2. Vedantic Scholar (20%) - Theological accuracy, Sanskrit integrity
3. Social Media Growth Expert (15%) - Virality, retention, hook power
4. Modern Spiritual Practitioner (15%) - Relatability, daily practice integration
5. First-Time Viewer Proxy (15%) - Beginner comprehension, no-prior-knowledge test
6. Cultural Bridge Consultant (10%) - Authenticity, respectful accessibility

The Meaning Guardian has veto power: if meaning_adherence < 6/10, the variant
is flagged regardless of other scores.

Each reviewer provides ratings, reasoning, flags, and suggestions.
Consensus rating is calculated as weighted average.

Usage:
    python3 scripts/expert_panel_review.py
    python3 scripts/expert_panel_review.py --date 2026-04-12
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional
import asyncio
import subprocess

# Add project root to path
sys.path.append(str(Path(__file__).parent.parent))

from output_paths import verse_dir, current_verse, list_angles, legacy_date_dir, text_variants_path
from llm import call_claude_json, LLMError
from fidelity import validate_review, panel_gate_only, rank_score, FIDELITY_REVIEWERS, is_vetoed
from verse_context import load_base, IdentityError, update_state

PROJECT_ROOT = Path(__file__).parent.parent
PANEL_WEIGHTS_FILE = PROJECT_ROOT / "scripts" / "data" / "panel-weights.json"

# Bump whenever EXPERT_PANEL names/weights change. Calibrated weight files from
# another panel version are ignored (prevents silent weight drops on renamed experts).
PANEL_VERSION = "2026-05-text-panel-v2"


def _load_calibrated_weights() -> Dict[str, float]:
    """Load calibrated weights from panel-weights.json if they belong to THIS panel version."""
    if PANEL_WEIGHTS_FILE.exists():
        try:
            with open(PANEL_WEIGHTS_FILE) as f:
                data = json.load(f)
            if data.get("panelVersion") != PANEL_VERSION:
                return {}
            weights = data.get("textPanel", {})
            if weights and data.get("calibratedAt"):
                # Fidelity reviewers always keep their default weight, whatever calibration says
                for e in EXPERT_PANEL:
                    if e["name"] in FIDELITY_REVIEWERS:
                        weights[e["name"]] = e["weight"]
                return weights
        except (json.JSONDecodeError, IOError):
            pass
    return {}


# Expert panel configuration
# The Meaning Guardian has veto power: if meaning_adherence < 6, variant is flagged
# regardless of other scores.
EXPERT_PANEL = [
    {
        "name": "Meaning Guardian",
        "persona": "Meaning Guardian lens",
        "background": "Reads as a guardian of interpretive fidelity across Advaita, Vishishtadvaita and Dvaita readings; asks only whether the variant teaches the locked meaning",
        "weight": 0.25,
        "focus": "Meaning adherence to the locked interpretation, drift detection, integrity",
        "criteria": {
            "meaning_adherence": "Does this variant teach the LOCKED MEANING? Compare each field against the anchor meaning. Any drift from the core teaching? (1-10, VETO if below 6)",
            "principle_traceability": "Is the takeaway derivable from the universal principle? Does the daily life example illustrate the SAME principle, not a different one? (1-10)",
            "integrity": "Could Krishna say this? Would a sincere seeker feel this accurately represents the teaching? (1-10)"
        },
        "flags_to_watch": [
            "meaning_drift",
            "principle_mismatch",
            "forced_fit",
            "verse_decorative_only",
            "contradicts_locked_meaning",
            "krishna_voice_fail"
        ]
    },
    {
        "name": "Vedantic Scholar",
        "persona": "Vedantic Scholar lens",
        "background": "Reads as a Sanskrit-literate Vedanta scholar would: checks doctrine against the verse text and the bhashyas, and the correct use of Sanskrit terms",
        "weight": 0.20,
        "focus": "Theological accuracy, Sanskrit word integrity, philosophical depth",
        "criteria": {
            "doctrinal_accuracy": "Does this faithfully represent the verse's teaching without distortion? (1-10)",
            "philosophical_depth": "Does it capture the nuance or oversimplify? Are key concepts (karma, dharma, Atman, moksha) correctly used? (1-10)"
        },
        "flags_to_watch": [
            "misinterpretation",
            "missing_key_concept",
            "forced_analogy",
            "sanskrit_misuse",
            "theological_error"
        ]
    },
    {
        "name": "Social Media Growth Expert",
        "persona": "Social Media Growth lens",
        "background": "Reads as a short-form video strategist would: scroll-stopping power, retention, shareability, hook structure",
        "weight": 0.15,
        "focus": "Hook effectiveness, retention, shareability, viral mechanics, hook type structural fit",
        "criteria": {
            "hook_power": "Does this STOP the scroll in first 1-2 seconds? Paradox, pattern interrupt, urgent question? (1-10)",
            "hook_type_execution": "Does the hook correctly execute its assigned structural type? A Paradox hook must have tension, a Micro-Scenario must paint a scene, a Confession must use 'I', etc. (1-10)",
            "retention_prediction": "Will viewers watch to the end? Or drop off mid-reel? (1-10, where 10 = high completion rate)"
        },
        "flags_to_watch": [
            "weak_hook",
            "hook_type_mismatch",
            "boring_middle",
            "drop_off_risk",
            "low_shareability",
            "generic_messaging",
            "takeaway_restatement",
            "not_screenshot_worthy",
        ]
    },
    {
        "name": "Modern Spiritual Practitioner",
        "persona": "Modern Practitioner lens",
        "background": "Reads as a working professional who practises the Gita's teachings daily: is this livable on a Tuesday?",
        "weight": 0.15,
        "focus": "Relatability to modern life, practical integration, clarity for seekers",
        "criteria": {
            "relatability": (
                "Does this feel like something I've LIVED, or something I should KNOW? "
                "Score 9-10 if I can point to the exact moment this happened to me this week. "
                "Score 5-6 if I understand it intellectually but can't locate it in my life. "
                "Score 1-4 if it reads like a textbook or lecture. (1-10)"
            ),
            "practical_clarity": (
                "Score the applyToday specifically: Does it have a TRIGGER MOMENT (when to do it) "
                "AND a CONCRETE ACTION (what to do)? Score 9-10 if I know exactly the next situation "
                "where I'd use this and what I'd do differently. Score 5-6 if I understand the idea "
                "but wouldn't remember to apply it. Score 1-4 if it's passive observation "
                "('Notice...', 'Observe...', 'Reflect...'). (1-10)"
            ),
        },
        "flags_to_watch": [
            "too_abstract",
            "disconnected_from_reality",
            "vague_advice",
            "assumes_monk_lifestyle",
            "gatekeeping_language",
            "passive_cta",
            "no_trigger_moment",
            "abstract_daily_life",
        ]
    },
    {
        "name": "First-Time Viewer Proxy",
        "persona": "First-Time Viewer lens",
        "background": "Reads as someone with zero Gita background meeting this on the Explore page: is it understandable and usable?",
        "weight": 0.15,
        "focus": "Beginner comprehension, zero-knowledge accessibility, immediate value",
        "criteria": {
            "beginner_clarity": "Can someone with ZERO Gita knowledge understand this? No unexplained terms? (1-10)",
            "immediate_value": (
                "Two sub-scores to consider: "
                "(a) UNDERSTANDING: do I get what this is saying? (clarity) "
                "(b) USABILITY: could I DO something different today because of this? (action) "
                "Score 9-10 only if BOTH are true. Score 7-8 if I understand but can't act on it. "
                "Score 5-6 if it's interesting but I'll forget it in 5 minutes. (1-10)"
            ),
        },
        "flags_to_watch": [
            "insider_language",
            "unexplained_concepts",
            "requires_prior_knowledge",
            "preachy_tone",
            "no_standalone_value",
            "understand_but_cant_use",
        ]
    },
    {
        "name": "Cultural Bridge Consultant",
        "persona": "Cultural Bridge lens",
        "background": "Reads for cultural respect: does the adaptation honour the Hindu tradition it comes from without exoticising or flattening it?",
        "weight": 0.10,
        "focus": "Cultural authenticity, respectful adaptation, avoiding appropriation",
        "criteria": {
            "cultural_respect": "Does this honor the Hindu tradition it comes from? Avoids exoticization or reductionism? (1-10)",
            "accessible_authenticity": "Is it accessible to non-Hindu audiences WITHOUT stripping away its cultural roots? (1-10)"
        },
        "flags_to_watch": [
            "cultural_appropriation",
            "exoticization",
            "westernization_distortion",
            "stereotyping",
            "decontextualization"
        ]
    },
]


def _text_hash(variant: Dict[str, Any]) -> str:
    import hashlib
    fields = ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyTodayContext",
              "applyTodayEmphasis", "captionExpansion", "punchline", "setup"]
    payload = json.dumps({f: variant.get(f) for f in fields}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_text_variants(date_str: str = None,
                       chapter: int = None, verse: int = None) -> Dict[str, Any]:
    """Load text variants JSON for given date or chapter/verse."""
    if chapter is not None and verse is not None:
        variants_file = text_variants_path(chapter, verse)
    else:
        variants_file = legacy_date_dir(date_str) / "text-variants.json"

    if not variants_file.exists():
        print(f"[ERROR] Text variants not found: {variants_file}")
        print(f"\nGenerate variants first:")
        print(f"  python3 scripts/generate_text_variants.py")
        sys.exit(1)

    with open(variants_file) as f:
        return json.load(f)


def load_verse_data(date_str: str = None,
                    chapter: int = None, verse: int = None) -> Dict[str, Any]:
    """Load full verse data for context."""
    if chapter is not None and verse is not None:
        verse_file = verse_dir(chapter, verse) / "gita_verse.json"
    else:
        # Try date-specific first
        verse_file = legacy_date_dir(date_str) / "gita_verse.json"

    if not verse_file.exists():
        verse_file = PROJECT_ROOT / "output" / "latest_gita_verse.json"

    if not verse_file.exists():
        print(f"[WARNING] Verse data not found, proceeding without full context")
        return {}

    with open(verse_file) as f:
        return json.load(f)


def build_review_prompt(expert: Dict, variant: Dict, verse_data: Dict) -> str:
    """Build review prompt for a specific expert."""

    # Extract verse context
    verse_id = verse_data.get("_id", "unknown")
    sanskrit_lines = verse_data.get("sanskritLines", [])
    transliteration = verse_data.get("transliteration", "")
    if isinstance(transliteration, list):
        transliteration = " ".join(transliteration)
    literal = verse_data.get("literalTranslation") or {}
    mode = verse_data.get("verseMode", "teaching")

    # Credited translations, literal first (tradition-tagged when available)
    sample_translations = []
    if literal.get("text"):
        sample_translations.append(f"[LITERAL, shown to viewer] {literal.get('author')}: {literal['text']}")
    src_trans = (verse_data.get("sources") or {}).get("verseTranslations", [])
    if src_trans:
        for t in src_trans[:4]:
            if t.get("key") != literal.get("sourceKey"):
                sample_translations.append(f"{t['author']} ({t['tradition']}): {t['text']}")
    else:
        translations = verse_data.get("translations", {})
        for author, text in list(translations.items())[:3]:
            sample_translations.append(f"{author}: {text}")

    # Sample 2 commentaries (from english_commentaries sub-dict)
    commentaries = verse_data.get("commentaries", {})
    eng_commentaries = commentaries.get("english_commentaries", {})
    if not eng_commentaries:
        eng_commentaries = commentaries if all(isinstance(v, str) for v in commentaries.values()) else {}
    sample_commentaries = []
    for author, text in list(eng_commentaries.items())[:4]:
        sample_commentaries.append(f"{author}: {str(text)[:1500]}")

    # Locked meaning block (for Meaning Guardian and all experts)
    locked = verse_data.get("lockedMeaning", {})
    if locked.get("locked"):
        tension = locked.get("tension", "")
        tension_line = f"\n  Verse Tension: {tension}" if tension else ""
        locked_block = f"""
LOCKED MEANING (established by 4-expert interpretation panel):
  Anchor: {locked.get('anchorMeaning', '')}
  Principle: {locked.get('universalPrinciple', '')}
  Boundary: {locked.get('meaningBoundary', '')}
  Consensus: {locked.get('expertConsensus', '')}{tension_line}

Your first check before scoring any dimension:
Does this variant preserve the anchor meaning without distortion?
Does the hook surface the verse's own tension, not a manufactured one?
If meaning is distorted, set your lowest criterion to 1 and flag it.
"""
    else:
        locked_block = ""

    # Build criteria description
    criteria_desc = "\n".join([
        f"  {key}: {desc}"
        for key, desc in expert["criteria"].items()
    ])

    prompt = f"""You are the {expert['persona']}, an expert reviewer for spiritual content.
REVIEWER NAME: {expert['name']}

BACKGROUND: {expert['background']}

YOUR ROLE: {expert['focus']}

VERSE CONTEXT:
Verse: {verse_id}
Speaker: {verse_data.get('speaker', '')} (mode: {mode}). If the speaker is Arjuna or Sanjaya, the variant must not present the verse as Krishna's teaching.
Sanskrit: {chr(10).join(sanskrit_lines[:4])}
Transliteration: {transliteration}

Sample Translations:
{chr(10).join(sample_translations) if sample_translations else "Not available"}

Sample Commentaries:
{chr(10).join(sample_commentaries) if sample_commentaries else "Not available"}
{locked_block}
VARIANT TO REVIEW:
Hook: "{variant.get('hookQuestion', '')}"
Hook Type: {variant.get('hookTypeLabel', variant.get('hookType', 'not assigned'))}
Hook Strategy (tone): {variant.get('hookStrategy', 'not assigned')}
Content Angle: {variant.get('angle', 'not specified')}

Summary: {variant.get('overallSummary', '')}

Takeaway: {variant.get('takeaway', '')}

Daily Life Example: {variant.get('dailyLifeExample', '')}

Apply Today: {variant.get('applyToday', '')}

Caption Expansion (published in the Instagram caption): {variant.get('captionExpansion', '')}

Estimated Duration: {variant.get('estimatedDuration', 'unknown')}

REVIEW CRITERIA (rate each 1-10):
{criteria_desc}

HOOK TYPE FIT (additional review dimension):
The hook was assigned type "{variant.get('hookTypeLabel', 'unknown')}". Evaluate whether
the hook text actually matches this structural format. A "Paradox" hook should contain
two ideas in tension. A "Micro-Scenario" should paint a vivid scene. A "Confession"
should use first-person. If the hook doesn't match its assigned type, flag it as
"hook_type_mismatch" and suggest a rewrite that better fits the assigned structure.

FLAGS TO WATCH FOR: {', '.join(expert['flags_to_watch'])}, hook_type_mismatch

Provide your expert assessment:
1. Rate each criterion (1-10)
2. Calculate overall rating (average of criteria)
3. Brief reasoning (2-3 sentences) explaining your ratings
4. List any flags you detected (empty list if none)
5. Provide 1-2 actionable suggestions (empty list if content is excellent as-is)

Return ONLY valid JSON. The "ratings" object MUST use exactly these keys: {', '.join(expert['criteria'].keys())}
{{
  "reviewer": "{expert['name']}",
  "ratings": {{
{chr(10).join(f'    "{k}": 8,' for k in expert['criteria'].keys()).rstrip(',')}
  }},
  "overall_rating": 7.5,
  "reasoning": "Your 2-3 sentence assessment here.",
  "flags": ["flag_name_1", "flag_name_2"],
  "suggestions": ["Suggestion 1", "Suggestion 2"]
}}

Be honest and critical. Your role is to catch issues BEFORE expensive rendering happens."""

    return prompt


def call_claude_for_review(prompt: str, expert: Dict[str, Any]) -> Dict[str, Any]:
    """Call the LLM for one review; validate against schema + criteria; retry once; fail closed."""
    last_problems: List[str] = []
    for attempt in range(2):
        try:
            review = call_claude_json(prompt)
        except LLMError as e:
            last_problems = [f"llm: {e}"]
            continue
        if not isinstance(review, dict):
            last_problems = ["review is not a JSON object"]
            continue
        problems = validate_review(review, expert)
        if not problems:
            review["reviewFailed"] = False
            return review
        last_problems = problems
        prompt = prompt + f"\n\nYOUR PREVIOUS ANSWER WAS REJECTED: {'; '.join(problems)}. Return valid JSON with exactly the required keys."
    print(f"      [REVIEW FAILED] {expert['name']}: {'; '.join(last_problems)[:200]}")
    return {
        "reviewer": expert["name"],
        "reviewFailed": True,
        "ratings": {},
        "overall_rating": None,
        "reasoning": f"Review failed validation: {'; '.join(last_problems)[:300]}",
        "flags": ["review_error"],
        "suggestions": [],
    }


async def review_variant_async(
    variant: Dict,
    verse_data: Dict,
    expert: Dict,
) -> Dict[str, Any]:
    """Review a variant with one expert (async for parallel execution)."""
    prompt = build_review_prompt(expert, variant, verse_data)

    # Run in thread pool (claude CLI is sync)
    loop = asyncio.get_event_loop()
    review = await loop.run_in_executor(None, call_claude_for_review, prompt, expert)

    return review


async def run_panel_review_async(
    variant: Dict,
    verse_data: Dict,
) -> Dict[str, Any]:
    """Run all 7 experts in parallel for one variant, collect and synthesize reviews."""

    # Create review tasks for all experts (run in parallel)
    tasks = [
        review_variant_async(variant, verse_data, expert)
        for expert in EXPERT_PANEL
    ]

    # Wait for all reviews to complete
    reviews = await asyncio.gather(*tasks)

    # Calculate consensus
    consensus = calculate_consensus(reviews)

    # Aggregate flags — exclude review_error (internal, not content issue)
    all_flags = []
    for review in reviews:
        all_flags.extend(f for f in review.get("flags", []) if f != "review_error")
    red_flags = list(set(all_flags))

    # Prioritize suggestions (skip failed reviews)
    all_suggestions = []
    for review in reviews:
        all_suggestions.extend(review.get("suggestions", []))
    top_suggestions = prioritize_suggestions(all_suggestions, reviews)

    # Gate (fail closed): Guardian/Scholar missing or vetoing => not selectable
    tmp = {"panelReviews": reviews}
    fid = panel_gate_only(tmp)
    meaning_vetoed = "meaning_guardian_veto" in fid["panelVetoReasons"]
    fidelity_vetoed = bool(fid["panelVetoReasons"])
    if fidelity_vetoed:
        red_flags.extend(r for r in fid["panelVetoReasons"] if r not in red_flags)

    return {
        "panelReviews": reviews,
        "consensusRating": consensus["rating"],
        "consensusNotes": consensus["notes"],
        "redFlags": red_flags,
        "topSuggestions": top_suggestions,
        "meaningVetoed": meaning_vetoed,
        "fidelityVetoed": fidelity_vetoed,
        "fidelity": fid,
    }


async def run_all_panels_async(
    variants: List[Dict],
    verse_data: Dict,
) -> List[Dict[str, Any]]:
    """Run ALL variant panels simultaneously. All expert x variant reviews launch at once."""
    tasks = [run_panel_review_async(variant, verse_data) for variant in variants]
    return await asyncio.gather(*tasks)


def calculate_consensus(reviews: List[Dict]) -> Dict:
    """Calculate weighted consensus rating from panel reviews."""

    # Use calibrated weights if available, otherwise use defaults
    calibrated = _load_calibrated_weights()
    if calibrated:
        weight_map = calibrated
    else:
        weight_map = {expert["name"]: expert["weight"] for expert in EXPERT_PANEL}

    # Calculate weighted average — exclude failed reviews instead of polluting with 5.0
    weighted_sum = 0.0
    total_weight = 0.0

    for review in reviews:
        reviewer_name = review.get("reviewer", "Unknown")
        if review.get("reviewFailed") or reviewer_name == "Error" or "review_error" in review.get("flags", []):
            continue
        rating = review.get("overall_rating")
        if rating is None:
            continue
        weight = weight_map.get(reviewer_name, 0.1)

        weighted_sum += rating * weight
        total_weight += weight

    consensus_rating = weighted_sum / total_weight if total_weight > 0 else 5.0

    # Generate consensus notes (summary of panel)
    notes = generate_consensus_notes(reviews)

    return {
        "rating": round(consensus_rating, 1),
        "notes": notes
    }


def generate_consensus_notes(reviews: List[Dict]) -> str:
    """Generate 1-2 sentence consensus summary from panel reviews."""

    # Filter out failed reviews before counting
    valid_reviews = [r for r in reviews if r.get("reviewer") != "Error" and not r.get("reviewFailed")
                     and "review_error" not in r.get("flags", [])]

    # Count high ratings (8+), medium (6-8), low (<6)
    high_ratings = sum(1 for r in valid_reviews if r.get("overall_rating", 0) >= 8)
    low_ratings = sum(1 for r in valid_reviews if r.get("overall_rating", 0) < 6)

    # Extract common themes from reasoning
    reasonings = [r.get("reasoning", "") for r in valid_reviews]

    # Simple heuristic for consensus
    if high_ratings >= 5:
        consensus = "Strong consensus: excellent variant across all dimensions."
    elif high_ratings >= 3 and low_ratings == 0:
        consensus = "Positive consensus with minor suggestions for refinement."
    elif low_ratings >= 3:
        consensus = "Mixed reviews: significant concerns raised by multiple experts."
    else:
        consensus = "Moderate consensus: solid variant with room for improvement."

    # Add one specific insight if available
    insight = ""
    if any("relat" in r.lower() for r in reasonings):
        insight = " High relatability noted."
    elif any("doctrinal" in r.lower() or "accurate" in r.lower() for r in reasonings):
        insight = " Doctrinally sound."
    elif any("hook" in r.lower() for r in reasonings):
        insight = " Strong hook effectiveness."

    return consensus + insight


def prioritize_suggestions(suggestions: List[str], reviews: List[Dict]) -> List[str]:
    """Prioritize suggestions by expert weight and frequency."""

    if not suggestions:
        return []

    # Count suggestion frequency
    suggestion_counts = {}
    for sugg in suggestions:
        # Normalize (lowercase, strip)
        normalized = sugg.lower().strip()
        suggestion_counts[normalized] = suggestion_counts.get(normalized, 0) + 1

    # Sort by frequency (most common first)
    sorted_suggestions = sorted(
        suggestion_counts.items(),
        key=lambda x: x[1],
        reverse=True
    )

    # Return top 3 unique suggestions (original casing)
    top_3 = []
    seen = set()
    for sugg in suggestions:
        normalized = sugg.lower().strip()
        if normalized in [s[0] for s in sorted_suggestions[:3]] and normalized not in seen:
            top_3.append(sugg)
            seen.add(normalized)
            if len(top_3) >= 3:
                break

    return top_3


def run_panel_review_sync(
    variant: Dict,
    verse_data: Dict,
) -> Dict[str, Any]:
    """Synchronous wrapper for single-variant panel review."""
    return asyncio.run(run_panel_review_async(variant, verse_data))


def run_all_panels_sync(
    variants: List[Dict],
    verse_data: Dict,
) -> List[Dict[str, Any]]:
    """Synchronous wrapper — launches ALL reviews in one parallel batch."""
    return asyncio.run(run_all_panels_async(variants, verse_data))


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run expert panel review on text variants")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--chapter", type=int, help="Gita chapter number (new verse-based layout)")
    parser.add_argument("--verse", type=int, help="Gita verse number (new verse-based layout)")
    parser.add_argument("--only-pending", action="store_true",
                        help="Review only variants whose fidelity.panelStage != 'done' (repair rounds)")
    args = parser.parse_args()

    # Resolve chapter/verse: explicit args > current_verse() > fall back to date
    ch, vs = args.chapter, args.verse
    use_verse_layout = ch is not None and vs is not None

    if not use_verse_layout:
        cv = current_verse()
        if cv and args.date is None:
            ch, vs = cv
            use_verse_layout = True

    if use_verse_layout:
        label = f"BG {ch}.{vs}"
    else:
        date_str = args.date or datetime.now().strftime("%Y-%m-%d")
        label = date_str

    print(f"Expert Panel Review for {label}")
    print(f"{'='*60}\n")

    # Load data
    print("Loading data...")
    if use_verse_layout:
        variants_data = load_text_variants(chapter=ch, verse=vs)
        try:
            verse_data = load_base(ch, vs)
        except IdentityError as e:
            print(f"[ERROR] {e}")
            sys.exit(2)
    else:
        variants_data = load_text_variants(date_str=date_str)
        verse_data = load_verse_data(date_str=date_str)

    all_variants = variants_data["variants"]
    if args.only_pending:
        variants = [v for v in all_variants if (v.get("fidelity") or {}).get("panelStage") != "done"]
        print(f"Loaded {len(all_variants)} variants; {len(variants)} pending review\n")
    else:
        variants = all_variants
        print(f"Loaded {len(variants)} variants for {variants_data.get('verse', 'unknown')}\n")
    if not variants:
        print("Nothing to review.")
        return

    # Run ALL variant panels in a single parallel batch
    total_reviews = len(variants) * len(EXPERT_PANEL)
    print(f"Launching {total_reviews} reviews ({len(variants)} variants x {len(EXPERT_PANEL)} experts) in parallel...\n")

    all_panel_results = run_all_panels_sync(variants, verse_data)

    weight_map = _load_calibrated_weights() or {e["name"]: e["weight"] for e in EXPERT_PANEL}
    reviewed_variants = []
    for i, (variant, panel_results) in enumerate(zip(variants, all_panel_results), 1):
        variant_reviewed = variant.copy()
        variant_reviewed.update(panel_results)
        variant_reviewed.pop("aiRating", None)
        variant_reviewed.pop("finalScore", None)
        fid = dict(variant.get("fidelity") or {})
        fid.update(panel_results["fidelity"])
        variant_reviewed["fidelity"] = fid
        variant_reviewed["fidelity"]["reviewedTextHash"] = _text_hash(variant)

        panel_rating = panel_results["consensusRating"]
        rs = rank_score(variant_reviewed, weight_map)
        variant_reviewed["scores"] = {"panelEngagement": rs, "rankScore": rs}

        reviewed_variants.append(variant_reviewed)

        status = "BLOCKED" if is_vetoed(variant_reviewed) else "eligible"
        print(f"[{i}/{len(variants)}] {variant['id']} ({variant['angle']}) — {status}")
        print(f"    Panel (all reviewers): {panel_rating}/10 | Rank score (engagement reviewers): {rs if rs is not None else 'n/a'}")
        if panel_results["redFlags"]:
            print(f"    Flags: {', '.join(panel_results['redFlags'])}")

    if args.only_pending:
        reviewed_ids = {v["id"] for v in reviewed_variants}
        reviewed_variants = [v for v in all_variants if v["id"] not in reviewed_ids] + reviewed_variants
    # Eligible first (ranked), then blocked
    reviewed_variants.sort(key=lambda v: (is_vetoed(v), -((v.get("scores") or {}).get("rankScore") or 0)))

    # Save reviewed variants
    output_data = variants_data.copy()
    output_data["variants"] = reviewed_variants
    output_data["panelReviewedAt"] = datetime.now().isoformat()

    if use_verse_layout:
        output_file = text_variants_path(ch, vs)
    else:
        output_file = legacy_date_dir(date_str) / "text-variants.json"

    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, "w") as f:
        json.dump(output_data, f, indent=2)

    print(f"{'='*60}")
    print(f"PANEL REVIEW COMPLETE")
    print(f"{'='*60}")
    print(f"Reviewed: {len(reviewed_variants)} variants")
    print(f"Saved to: {output_file}")

    if use_verse_layout:
        update_state(ch, vs, "panel", "ok",
                     eligible=sum(1 for v in reviewed_variants if not is_vetoed(v)),
                     blocked=sum(1 for v in reviewed_variants if is_vetoed(v)))

    print(f"\nTop eligible variants by rank score:")
    for v in [x for x in reviewed_variants if not is_vetoed(x)][:3]:
        red_flags = v.get("redFlags", [])
        flag_str = "No red flags" if not red_flags else f"Red flags: {', '.join(red_flags)}"
        print(f"\n  {v['id']} — {v['angle']} (Rank Score: {v['scores']['rankScore']}/10)")
        print(f"    Panel Consensus: {v['consensusRating']}/10 | Duration: {v.get('estimatedDuration', '?')}")
        print(f"    Hook: \"{v['hookQuestion']}\"")
        print(f"    Summary: {v['overallSummary']}")
        print(f"    Takeaway: {v['takeaway']}")
        print(f"    Apply: {v['applyToday']}")
        print(f"    Panel verdict: \"{v['consensusNotes']}\"")
        print(f"    {flag_str}")

    print(f"\nNext step: Review variants with:")
    if use_verse_layout:
        print(f"  python3 scripts/present_variants.py --chapter {ch} --verse {vs}")
    else:
        print(f"  python3 scripts/present_variants.py --date {date_str}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
