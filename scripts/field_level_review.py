#!/usr/bin/env python3
"""
Field-Level Prose & Meaning Review Panel

3-expert panel that scores each non-hook text field INDIVIDUALLY:
  1. Precision Editor (35%) — Word economy, tightening, redundancy removal
  2. Voice Specialist (30%) — Tone, conversational voice, audience fit
  3. Meaning Guardian (35%) — Doctrinal accuracy, meaning preservation per field

Unlike the holistic 7-expert panel (expert_panel_review.py), this panel:
  - Runs only on SELECTED angles (2-4, not all 6-12 variants)
  - Scores each field separately: overallSummary, takeaway, dailyLifeExample, applyToday
  - Provides per-field rewrites when quality is below threshold
  - Auto-applies rewrites with --fix (only if Meaning Guardian confirms meaning preserved)

Usage:
    python3 scripts/field_level_review.py                # review selected angles
    python3 scripts/field_level_review.py --fix           # auto-apply rewrites for weak fields
    python3 scripts/field_level_review.py --threshold 7   # custom threshold (default: 7.0)
    python3 scripts/field_level_review.py --chapter 2 --verse 11
"""

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from output_paths import (
    current_verse,
    list_angles,
    verse_dir,
    angle_json,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

REVIEWED_FIELDS = ["overallSummary", "takeaway", "dailyLifeExample", "applyToday"]

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── Expert panel configuration ───────────────────────────────────────────────

FIELD_LEVEL_PANEL = [
    {
        "name": "Precision Editor",
        "persona": "Kavitha Rao",
        "background": (
            "20 years as a copy editor at The Hindu and Indian Express, "
            "specializes in distilling complex ideas into minimal prose. "
            "Former subtitle editor for documentary films: trained to make "
            "every word earn its place on screen. Published style guide on "
            "writing for mobile-first audiences."
        ),
        "weight": 0.35,
        "focus": "Word economy, redundancy elimination, tightening without losing meaning",
        "field_criteria": {
            "overallSummary": {
                "word_economy": (
                    "Is every word necessary? Could the same meaning be expressed "
                    "in fewer words without losing clarity or nuance? (1-10)"
                ),
                "sentence_flow": (
                    "Do the sentences read naturally aloud at reel pace (3-4 words/second)? "
                    "Any tongue-twisters or awkward constructions? (1-10)"
                ),
            },
            "takeaway": {
                "punch": (
                    "Does this land as a memorable one-liner? Could someone recall "
                    "this at the end of the day? (1-10)"
                ),
                "word_economy": (
                    "Any filler words? Is it tight enough to feel like a mic drop? (1-10)"
                ),
            },
            "dailyLifeExample": {
                "specificity": (
                    "Is the scenario hyper-specific (named situation, sensory details) "
                    "or generic (could apply to anything)? (1-10)"
                ),
                "word_economy": (
                    "Does it paint the scene efficiently? No wasted sentences? (1-10)"
                ),
            },
            "applyToday": {
                "clarity": (
                    "Is the action crystal clear? Could someone start doing this "
                    "in the next 60 seconds? (1-10)"
                ),
                "verb_strength": (
                    "Does it start with a strong, specific verb? Not 'Try to' or "
                    "'Think about' but 'Notice' or 'Write down'? (1-10)"
                ),
            },
        },
        "flags_to_watch": [
            "filler_words",
            "redundant_phrase",
            "passive_voice",
            "abstract_when_concrete_possible",
            "wall_of_text",
            "weak_verb_opening",
        ],
    },
    {
        "name": "Voice Specialist",
        "persona": "Nikhil Desai",
        "background": (
            "12 years writing for wellness and spiritual Instagram accounts "
            "(3M+ followers managed). Former copywriter at a Mumbai ad agency. "
            "Specialist in conversational prose that feels like a wise friend, "
            "not a lecture. Writes for 20-35 year old English-speaking audience "
            "and global spiritual seekers."
        ),
        "weight": 0.30,
        "focus": "Tonal consistency, conversational voice, audience fit, emotional resonance",
        "field_criteria": {
            "overallSummary": {
                "tone_fit": (
                    "Does this sound like a wise friend explaining, not a textbook? "
                    "No lecturing, no preaching, no 'this verse teaches'? (1-10)"
                ),
                "emotional_landing": (
                    "Does the reader feel something after reading this, or is it "
                    "purely informational? (1-10)"
                ),
            },
            "takeaway": {
                "emotional_weight": (
                    "Does this hit emotionally? Does it feel like a truth the reader "
                    "already knew but hadn't named? (1-10)"
                ),
                "voice_consistency": (
                    "Is the voice consistent with the hook and summary? Or does it "
                    "suddenly shift tone? (1-10)"
                ),
            },
            "dailyLifeExample": {
                "immersion": (
                    "Can the reader SEE themselves in this scene? Does it trigger "
                    "'that's me' recognition? (1-10)"
                ),
                "modern_voice": (
                    "Does it sound like a real person's experience, not a constructed "
                    "parable? No 'Imagine a person who...' framing? (1-10)"
                ),
            },
            "applyToday": {
                "motivational_pull": (
                    "Does this make the reader actually want to do it? Not should, "
                    "but want? (1-10)"
                ),
                "tone_fit": (
                    "Does the CTA feel like the natural conclusion of the reel, "
                    "not a jarring add-on? (1-10)"
                ),
            },
        },
        "flags_to_watch": [
            "preachy_tone",
            "textbook_voice",
            "tone_shift_between_fields",
            "generic_scenario",
            "motivational_poster_cliche",
            "disconnected_cta",
        ],
    },
    {
        "name": "Meaning Guardian",
        "persona": "Dr. Raghunath Sharma",
        "background": (
            "30 years teaching Bhagavad Gita at Chinmaya Mission, authored "
            "6 books on Vedantic philosophy in modern context. Fluent in Sanskrit. "
            "Specializes in verifying that simplified explanations preserve the "
            "verse's actual teaching without distortion. Reviews content for "
            "3 major Hindu spiritual channels."
        ),
        "weight": 0.35,
        "focus": "Meaning preservation across each field, no distortion for brevity, doctrinal accuracy",
        "field_criteria": {
            "overallSummary": {
                "meaning_preserved": (
                    "Does this accurately convey the verse's core teaching? Nothing "
                    "added that the verse doesn't say, nothing essential removed? (1-10)"
                ),
                "no_distortion": (
                    "Has brevity caused any distortion? Did the simplification change "
                    "the meaning or create a false teaching? (1-10)"
                ),
            },
            "takeaway": {
                "doctrinally_sound": (
                    "Is the takeaway something the verse actually supports? Or is it "
                    "a tangential self-help message loosely inspired by the verse? (1-10)"
                ),
                "meaning_preserved": (
                    "If someone only read the takeaway and nothing else, would they "
                    "get the right message from this verse? (1-10)"
                ),
            },
            "dailyLifeExample": {
                "analogy_accuracy": (
                    "Does the modern scenario accurately mirror the verse's teaching? "
                    "Or does it stretch the analogy to the point of distortion? (1-10)"
                ),
                "no_false_equivalence": (
                    "Is the example honest to what the verse says, or does it force-fit "
                    "a modern situation that doesn't quite match? (1-10)"
                ),
            },
            "applyToday": {
                "grounded_in_verse": (
                    "Does this action flow from the verse's actual teaching? Or could "
                    "it be attached to any spiritual quote? (1-10)"
                ),
                "meaning_preserved": (
                    "If someone does this action, are they practicing what the verse "
                    "teaches? (1-10)"
                ),
            },
        },
        "flags_to_watch": [
            "meaning_distorted_by_brevity",
            "false_teaching",
            "forced_analogy",
            "verse_says_X_but_content_says_Y",
            "generic_self_help_detached_from_verse",
            "incorrect_sanskrit_usage",
        ],
    },
]


# ── Claude CLI helpers ───────────────────────────────────────────────────────

def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode."""
    result = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"claude CLI failed (exit {result.returncode}): "
            f"{result.stderr.strip()[:300]}"
        )
    return result.stdout.strip()


def extract_json(text: str) -> Any:
    """Extract JSON from a response that may contain markdown code blocks."""
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0].strip()
    elif "```" in text:
        text = text.split("```")[1].split("```")[0].strip()
    return json.loads(text)


def call_claude_for_review(prompt: str) -> Dict[str, Any]:
    """Call Claude CLI and parse the field-level review response."""
    try:
        review_text = call_claude(prompt)
        return extract_json(review_text)
    except Exception as e:
        print(f"      {YELLOW}[WARNING] Review call failed: {e}{RESET}")
        return {
            "reviewer": "Error",
            "field_ratings": {},
            "overall_rating": 5.0,
            "reasoning": f"Review failed: {str(e)}",
            "flags": ["review_error"],
            "cross_field_note": "",
        }


# ── Data loading ─────────────────────────────────────────────────────────────

def find_angle_jsons(chapter: int, verse: int) -> List[Path]:
    """Find all angle-specific gita_verse JSONs for a verse."""
    vdir = verse_dir(chapter, verse)
    if not vdir.is_dir():
        return []

    # New layout: output/{ch}/{v}/{angle}/gita_verse.json
    angle_slugs = list_angles(chapter, verse)
    if angle_slugs:
        return [vdir / slug / "gita_verse.json" for slug in angle_slugs]

    # Flat layout: output/{ch}/{v}/gita_verse_{angle}.json
    flat = sorted(vdir.glob("gita_verse_*.json"))
    return flat


def load_verse_context(chapter: int, verse: int) -> Dict:
    """Load verse data (translations, commentaries, Sanskrit) for context."""
    vdir = verse_dir(chapter, verse)

    # Try base verse JSON first
    base = vdir / "gita_verse.json"
    if base.exists():
        with open(base) as f:
            return json.load(f)

    # Try any angle's JSON for verse context
    angle_jsons = find_angle_jsons(chapter, verse)
    if angle_jsons:
        with open(angle_jsons[0]) as f:
            return json.load(f)

    # Try latest
    latest = OUTPUT_DIR / "latest_gita_verse.json"
    if latest.exists():
        with open(latest) as f:
            return json.load(f)

    print(f"{YELLOW}[WARNING] Verse data not found, proceeding without context{RESET}")
    return {}


def angle_slug_from_path(path: Path) -> str:
    """Extract angle slug from a gita_verse JSON path."""
    # Subdirectory layout: output/{ch}/{v}/{angle}/gita_verse.json
    if path.name == "gita_verse.json" and path.parent.name not in ("output",):
        return path.parent.name

    # Flat layout: output/{ch}/{v}/gita_verse_{angle}.json
    name = path.stem  # gita_verse_career-professional
    if name.startswith("gita_verse_"):
        return name[len("gita_verse_"):]

    return path.stem


# ── Prompt building ──────────────────────────────────────────────────────────

def build_field_review_prompt(
    expert: Dict, version_data: Dict, verse_data: Dict
) -> str:
    """Build review prompt for a field-level expert."""
    verse_id = verse_data.get("_id", "unknown")
    sanskrit_lines = verse_data.get("sanskritLines", [])
    transliteration = verse_data.get("transliteration", [])

    translations = verse_data.get("translations", {})
    sample_translations = []
    for author, text in list(translations.items())[:3]:
        sample_translations.append(f"  {author}: {text}")

    commentaries = verse_data.get("commentaries", {})
    eng_commentaries = commentaries.get("english_commentaries", {})
    if not eng_commentaries:
        eng_commentaries = (
            commentaries
            if all(isinstance(v, str) for v in commentaries.values())
            else {}
        )
    sample_commentaries = []
    for author, text in list(eng_commentaries.items())[:2]:
        sample_commentaries.append(f"  {author}: {str(text)[:200]}...")

    # Build per-field criteria block
    criteria_block = ""
    for field_name in REVIEWED_FIELDS:
        criteria = expert["field_criteria"].get(field_name, {})
        criteria_block += f"\n  {field_name}:\n"
        for dim_name, dim_desc in criteria.items():
            criteria_block += f"    - {dim_name}: {dim_desc}\n"

    return f"""You are {expert['persona']}, an expert reviewer for spiritual Instagram content.

BACKGROUND: {expert['background']}

YOUR ROLE: {expert['focus']}

VERSE CONTEXT:
Verse: {verse_id}
Sanskrit: {chr(10).join(sanskrit_lines[:2])}
Transliteration: {chr(10).join(transliteration[:2])}

Sample Translations:
{chr(10).join(sample_translations) if sample_translations else "  Not available"}

Sample Commentaries:
{chr(10).join(sample_commentaries) if sample_commentaries else "  Not available"}

CONTENT TO REVIEW:
Angle: {version_data.get('variantId', version_data.get('angle', 'unknown'))}
Hook (for context only, DO NOT score): "{version_data.get('hookQuestion', '')}"

overallSummary: "{version_data.get('overallSummary', '')}"

takeaway: "{version_data.get('takeaway', '')}"

dailyLifeExample: "{version_data.get('dailyLifeExample', '')}"

applyToday: "{version_data.get('applyToday', '')}"

REVIEW EACH FIELD SEPARATELY. Rate each dimension 1-10:
{criteria_block}

FLAGS TO WATCH FOR: {', '.join(expert['flags_to_watch'])}

IMPORTANT RULES:
- The audience is English-speaking Instagram viewers (20-35) who relate Gita teachings to daily life.
- Sanskrit should appear inline as a small accent on English slides only. Never as standalone content.
- NEVER use hyphens or dashes in any rewrite. Use commas, periods, or restructure the sentence instead.
- Clarity and meaning ALWAYS trump brevity. Never suggest compressing if it loses the verse's teaching.
- If you suggest a rewrite, it MUST preserve the verse's teaching accurately.
- Use Sanskrit terms only, never Hindi translations.

Return ONLY valid JSON in this exact structure:
{{
  "reviewer": "{expert['name']}",
  "field_ratings": {{
    "overallSummary": {{
      "ratings": {{"dimension_name": 8, "dimension_name": 7}},
      "field_score": 7.5,
      "meaning_preserved": true,
      "suggestion": "Specific rewording suggestion or null if good as-is",
      "rewrite": "Full rewritten field text or null if score >= 8"
    }},
    "takeaway": {{
      "ratings": {{}},
      "field_score": 0.0,
      "meaning_preserved": true,
      "suggestion": null,
      "rewrite": null
    }},
    "dailyLifeExample": {{
      "ratings": {{}},
      "field_score": 0.0,
      "meaning_preserved": true,
      "suggestion": null,
      "rewrite": null
    }},
    "applyToday": {{
      "ratings": {{}},
      "field_score": 0.0,
      "meaning_preserved": true,
      "suggestion": null,
      "rewrite": null
    }}
  }},
  "overall_rating": 7.5,
  "reasoning": "2-3 sentence overall assessment across all 4 fields.",
  "flags": [],
  "cross_field_note": "Note about how the 4 fields work together or any coherence issues."
}}

For each field:
- field_score = average of that field's dimension ratings
- meaning_preserved = true unless the content misrepresents the verse
- suggestion = specific note on what to improve (null if score >= 8)
- rewrite = full replacement text ONLY if score < 8 (null otherwise)

Be honest and critical. Rate each field independently."""


# ── Async review execution ───────────────────────────────────────────────────

async def review_angle_with_expert(
    version_data: Dict, verse_data: Dict, expert: Dict
) -> Dict[str, Any]:
    """Review one angle with one expert (async wrapper for parallel execution)."""
    prompt = build_field_review_prompt(expert, version_data, verse_data)
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, call_claude_for_review, prompt)


async def run_panel_for_angle(
    version_data: Dict, verse_data: Dict
) -> Dict[str, Any]:
    """Run all 3 experts in parallel on one angle's content."""
    tasks = [
        review_angle_with_expert(version_data, verse_data, expert)
        for expert in FIELD_LEVEL_PANEL
    ]
    reviews = await asyncio.gather(*tasks)

    # Calculate per-field consensus (weighted average across experts)
    weight_map = {e["name"]: e["weight"] for e in FIELD_LEVEL_PANEL}
    field_consensus = {}

    for field_name in REVIEWED_FIELDS:
        weighted_sum = 0.0
        total_weight = 0.0
        all_meaning_preserved = True

        for review in reviews:
            reviewer_name = review.get("reviewer", "Unknown")
            if reviewer_name == "Error":
                continue

            field_data = review.get("field_ratings", {}).get(field_name, {})
            score = field_data.get("field_score", 5.0)
            weight = weight_map.get(reviewer_name, 0.1)

            weighted_sum += score * weight
            total_weight += weight

            # Meaning Guardian's meaning_preserved is the authority
            if reviewer_name == "Meaning Guardian":
                all_meaning_preserved = field_data.get("meaning_preserved", True)

        consensus_score = (
            round(weighted_sum / total_weight, 1) if total_weight > 0 else 5.0
        )

        field_consensus[field_name] = {
            "score": consensus_score,
            "meaning_preserved": all_meaning_preserved,
            "needs_revision": consensus_score < 7.0,
        }

    # Overall consensus (average of field scores)
    field_scores = [fc["score"] for fc in field_consensus.values()]
    overall_consensus = (
        round(sum(field_scores) / len(field_scores), 1) if field_scores else 5.0
    )

    # Collect fields needing revision
    fields_needing_revision = [
        f for f, fc in field_consensus.items() if fc["needs_revision"]
    ]

    # Collect best rewrites per field (highest-weighted expert who offered one,
    # but ONLY if Meaning Guardian confirms meaning preserved)
    top_rewrites = {}
    for field_name in REVIEWED_FIELDS:
        if not field_consensus[field_name]["meaning_preserved"]:
            continue  # Never auto-rewrite if meaning is at risk

        best_rewrite = None
        best_weight = 0.0

        for review in reviews:
            reviewer_name = review.get("reviewer", "Unknown")
            if reviewer_name == "Error":
                continue

            field_data = review.get("field_ratings", {}).get(field_name, {})
            rewrite = field_data.get("rewrite")

            if rewrite:
                weight = weight_map.get(reviewer_name, 0.1)
                if weight > best_weight:
                    best_rewrite = rewrite
                    best_weight = weight

        if best_rewrite:
            top_rewrites[field_name] = best_rewrite

    # Aggregate flags
    all_flags = []
    for review in reviews:
        all_flags.extend(
            f for f in review.get("flags", []) if f != "review_error"
        )
    red_flags = list(set(all_flags))

    return {
        "experts": reviews,
        "fieldConsensus": field_consensus,
        "overallConsensus": overall_consensus,
        "fieldsNeedingRevision": fields_needing_revision,
        "topRewrites": top_rewrites,
        "redFlags": red_flags,
    }


async def run_all_angle_panels(
    angles_data: List[Dict], verse_data: Dict
) -> List[Dict[str, Any]]:
    """Run panels for ALL angles simultaneously."""
    tasks = [
        run_panel_for_angle(version_data, verse_data)
        for version_data in angles_data
    ]
    return await asyncio.gather(*tasks)


# ── Display helpers ──────────────────────────────────────────────────────────

def print_field_score(field_name: str, consensus: Dict, indent: str = "    "):
    """Print a color-coded field score line."""
    score = consensus["score"]
    preserved = consensus["meaning_preserved"]
    needs_rev = consensus["needs_revision"]

    if score >= 8.0:
        color = GREEN
    elif score >= 7.0:
        color = YELLOW
    else:
        color = RED

    meaning_tag = "" if preserved else f" {RED}[MEANING AT RISK]{RESET}"
    rev_tag = f" {YELLOW}[needs revision]{RESET}" if needs_rev else ""

    print(f"{indent}{field_name:20s} {color}{score}/10{RESET}{meaning_tag}{rev_tag}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Field-level prose & meaning review panel"
    )
    parser.add_argument(
        "--chapter", type=int, help="Chapter number (auto-detected if omitted)"
    )
    parser.add_argument(
        "--verse", type=int, help="Verse number (auto-detected if omitted)"
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Auto-apply rewrites for fields scoring below threshold",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=7.0,
        help="Revision threshold (default: 7.0)",
    )
    args = parser.parse_args()

    # Resolve chapter/verse
    chapter, verse_num = args.chapter, args.verse
    if chapter is None or verse_num is None:
        cv = current_verse()
        if cv:
            chapter, verse_num = cv
        else:
            print(f"{RED}[ERROR] Cannot detect current verse. Use --chapter and --verse.{RESET}")
            sys.exit(1)

    print(f"\n{BOLD}{CYAN}Field-Level Prose & Meaning Review{RESET}")
    print(f"{DIM}Verse: BG {chapter}.{verse_num} | Threshold: {args.threshold} | Fix: {args.fix}{RESET}")
    print(f"{'=' * 60}\n")

    # Find angle JSONs
    angle_paths = find_angle_jsons(chapter, verse_num)
    if not angle_paths:
        print(f"{RED}[ERROR] No angle JSONs found for BG {chapter}.{verse_num}{RESET}")
        print(f"  Searched: {verse_dir(chapter, verse_num)}")
        print(f"\n  Run content generation first:")
        print(f"  python3 scripts/daily_pipeline.py")
        sys.exit(1)

    # Load verse context
    verse_data = load_verse_context(chapter, verse_num)

    # Load all angle data
    angles_data = []
    for path in angle_paths:
        with open(path) as f:
            angles_data.append(json.load(f))

    angle_slugs = [angle_slug_from_path(p) for p in angle_paths]

    total_reviews = len(angles_data) * len(FIELD_LEVEL_PANEL)
    print(f"Found {len(angle_paths)} angle(s): {', '.join(angle_slugs)}")
    print(
        f"Launching {total_reviews} reviews "
        f"({len(angles_data)} angles x {len(FIELD_LEVEL_PANEL)} experts) "
        f"in parallel...\n"
    )

    # Run all panels
    results = asyncio.run(run_all_angle_panels(angles_data, verse_data))

    rewrites_applied = 0

    for i, (angle_data, angle_path, slug, panel_result) in enumerate(
        zip(angles_data, angle_paths, angle_slugs, results), 1
    ):
        overall = panel_result["overallConsensus"]

        if overall >= 8.0:
            rating_color = GREEN
        elif overall >= 7.0:
            rating_color = YELLOW
        else:
            rating_color = RED

        print(f"[{i}/{len(angles_data)}] {BOLD}{slug}{RESET}: {rating_color}{overall}/10{RESET}")

        # Show per-field scores
        for field_name in REVIEWED_FIELDS:
            fc = panel_result["fieldConsensus"].get(field_name, {})
            if fc:
                print_field_score(field_name, fc)

        # Show flags
        if panel_result["redFlags"]:
            print(f"    {YELLOW}Flags: {', '.join(panel_result['redFlags'])}{RESET}")

        # Show expert cross-field notes
        for review in panel_result["experts"]:
            note = review.get("cross_field_note", "")
            if note and review.get("reviewer") != "Error":
                print(f"    {DIM}{review['reviewer']}: {note}{RESET}")

        # Auto-apply rewrites if --fix
        if args.fix and panel_result["topRewrites"]:
            for field_name, rewrite in panel_result["topRewrites"].items():
                fc = panel_result["fieldConsensus"].get(field_name, {})
                if fc.get("score", 10) < args.threshold:
                    old_text = angle_data.get(field_name, "")
                    angle_data[field_name] = rewrite
                    print(
                        f"    {CYAN}[FIX] {field_name}: rewritten "
                        f"({fc['score']}/10 < {args.threshold}){RESET}"
                    )
                    print(f"      {DIM}Was:  {old_text[:80]}...{RESET}")
                    print(f"      {DIM}Now:  {rewrite[:80]}...{RESET}")
                    rewrites_applied += 1

        # Store review data on the angle JSON
        angle_data["fieldLevelReview"] = {
            "reviewedAt": datetime.now().isoformat(),
            "experts": panel_result["experts"],
            "fieldConsensus": panel_result["fieldConsensus"],
            "overallConsensus": panel_result["overallConsensus"],
            "fieldsNeedingRevision": panel_result["fieldsNeedingRevision"],
            "topRewrites": panel_result["topRewrites"],
            "redFlags": panel_result["redFlags"],
        }

        # Save updated angle JSON
        with open(angle_path, "w") as f:
            json.dump(angle_data, f, indent=2, ensure_ascii=False)
            f.write("\n")

        print()

    # Summary
    avg_overall = (
        sum(r["overallConsensus"] for r in results) / len(results)
        if results
        else 0
    )
    total_needing_revision = sum(
        len(r["fieldsNeedingRevision"]) for r in results
    )

    print(f"{'=' * 60}")
    print(f"{BOLD}FIELD-LEVEL REVIEW COMPLETE{RESET}")
    print(f"{'=' * 60}")
    print(f"  Angles reviewed:       {len(angles_data)}")
    print(f"  Average overall:       {avg_overall:.1f}/10")
    print(f"  Fields needing work:   {total_needing_revision}")
    if args.fix:
        print(f"  Rewrites applied:      {rewrites_applied}")
    print(f"  Threshold:             {args.threshold}")

    if total_needing_revision > 0 and not args.fix:
        print(
            f"\n  {YELLOW}[TIP] Run with --fix to auto-apply rewrites "
            f"for weak fields{RESET}"
        )

    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
