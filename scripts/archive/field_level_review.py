#!/usr/bin/env python3
"""
Field-Level 3-Pass Compression Review

3 sequential passes that tighten each non-hook text field:
  Pass 1 — The Surgeon (structural): Kill throat-clearing, one sentence one idea,
           flag fields exceeding word budgets
  Pass 2 — The Poet (language): Verb-up weak sentences, replace passive voice,
           cut filler words, upgrade word density
  Pass 3 — The Reader (coherence): Read as newcomer, check emotional entry connects
           to application, verify meaning adherence to locked meaning after rewrites

Each pass builds on the previous pass's output. Rewrites are only applied if all
three passes confirm meaning is preserved.

Usage:
    python3 scripts/field_level_review.py --variants --fix   # PIPELINE MODE: tighten text-variants.json BEFORE the panel
    python3 scripts/field_level_review.py                # review selected angles (manual; invalidates QA certificate)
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
    text_variants_path,
)
from llm import call_claude_json, LLMError
from verse_context import load_base, compose_apply_today, IdentityError, update_state

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# applyTodayContext/Emphasis are the CANONICAL CTA fields (what Remotion renders);
# applyToday is derived from them. captionExpansion is published in the caption, so it is reviewed too.
REVIEWED_FIELDS = ["overallSummary", "takeaway", "dailyLifeExample", "applyTodayContext", "applyTodayEmphasis", "captionExpansion"]

# Word budgets tuned for reel timing (3.5 words/second reading pace)
FIELD_WORD_BUDGETS = {
    "hookQuestion": (6, 18),     # 3s display, <80 chars
    "overallSummary": (35, 55),  # hard 55w ceiling
    "takeaway": (8, 25),         # tightened from 8-30
    "dailyLifeExample": (25, 50),  # tightened from 25-65
    "applyTodayContext": (3, 20),
    "applyTodayEmphasis": (3, 14),
    "captionExpansion": (20, 140),
}

# ── ANSI colors ──────────────────────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

# ── 3-Pass Compression Configuration ────────────────────────────────────────

COMPRESSION_PASSES = [
    {
        "name": "The Surgeon",
        "pass_number": 1,
        "focus": "Structural tightening",
        "directive": (
            "You are a structural editor. Your job is to cut without mercy, "
            "but never cut meaning. One sentence, one idea. Every word must "
            "earn its place on a 1080x1920 reel slide."
        ),
        "operations": [
            "Kill throat-clearing: 'It is important to note...', 'In other words...', "
            "'This essentially means...', 'What this really tells us is...'",
            "One sentence, one idea. Split compound sentences.",
            "Flag fields exceeding word budgets.",
            "Remove redundant restatements (same idea said twice in different words).",
            "Cut setup sentences that delay the point.",
        ],
        "flags_to_catch": [
            "throat_clearing",
            "redundant_restatement",
            "exceeds_word_budget",
            "compound_sentence_overload",
            "setup_before_point",
        ],
    },
    {
        "name": "The Poet",
        "pass_number": 2,
        "focus": "Language quality",
        "directive": (
            "You are a language sharpener. The structure is already clean from Pass 1. "
            "Now make every verb punch, every phrase land. Upgrade weak language "
            "without changing meaning."
        ),
        "operations": [
            "Verb-up weak sentences: 'There is a need for detachment' > 'Detach.'",
            "Replace passive voice with active: 'was given' > 'received'",
            "Cut filler words: 'just', 'things', 'something', 'really', 'actually', "
            "'basically', 'very', 'quite', 'simply'",
            "Upgrade word density: replace vague nouns with specific ones.",
            "Ensure no hyphens or dashes anywhere. Use commas, periods, or restructure.",
        ],
        "flags_to_catch": [
            "passive_voice",
            "filler_words",
            "weak_verb",
            "vague_noun",
            "hyphen_or_dash",
        ],
    },
    {
        "name": "The Reader",
        "pass_number": 3,
        "focus": "Coherence, meaning adherence, and grounding",
        "directive": (
            "You are a first-time viewer who just saw this reel. Read through "
            "all fields as one continuous experience. Check that the arc makes sense, "
            "that meaning survived the previous two passes, and that a newcomer "
            "would understand and feel moved. "
            "ALSO check grounding: every field should feel like real life, not a lecture hall. "
            "dailyLifeExample must SHOW a scene (with sensory detail), not explain a concept. "
            "applyToday must have a trigger moment AND a doable action. "
            "takeaway must be quotable and screenshot worthy, not a restatement of the summary."
        ),
        "operations": [
            "Read as newcomer: where does clarity break? What confused you?",
            "Check: does the hook's emotional entry connect through to the application?",
            "Check: do all fields feel like one arc, not disconnected slides?",
            "Check: meaning adherence to locked meaning after rewrites from Pass 1 and 2.",
            "Check: would a sincere seeker feel this accurately represents the teaching?",
            "If any rewrite from Pass 1/2 broke meaning, flag it and restore.",
            (
                "Grounding check on dailyLifeExample: does it SHOW a scene or EXPLAIN a principle? "
                "If explaining ('This represents...', 'This illustrates...'), rewrite to show the "
                "moment as a camera would see it. Include at least one sensory detail."
            ),
            (
                "Grounding check on applyToday: does it have a TRIGGER MOMENT ('Next time you...', "
                "'When you catch yourself...') AND a CONCRETE ACTION (not 'Notice' or 'Observe')? "
                "If missing trigger, add one. If passive CTA, rewrite with a verb the viewer can do."
            ),
            (
                "Grounding check on takeaway: is it QUOTABLE (would it work on a black background "
                "as a standalone text) or is it a RESTATEMENT of the summary? If restatement, "
                "distill into parallel or rhythmic phrasing that sticks."
            ),
        ],
        "flags_to_catch": [
            "broken_arc",
            "meaning_drift_after_rewrite",
            "clarity_break",
            "disconnected_slides",
            "newcomer_confusion",
            "meaning_not_preserved",
            "daily_life_explains_not_shows",
            "passive_cta",
            "no_trigger_moment",
            "takeaway_restatement",
            "missing_sensory_detail",
        ],
    },
]


# ── Claude CLI helpers ───────────────────────────────────────────────────────

def call_claude_for_review(prompt: str) -> Dict[str, Any]:
    """Call the LLM and parse JSON (raises on failure; caller decides)."""
    result = call_claude_json(prompt)
    if not isinstance(result, dict):
        raise LLMError("pass returned non-object JSON")
    return result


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

def build_verse_context_block(verse_data: Dict) -> str:
    """Build verse context string shared across all passes."""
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

    # Locked meaning block
    locked = verse_data.get("lockedMeaning", {})
    locked_block = ""
    if locked.get("locked"):
        locked_block = f"""
LOCKED MEANING (invariant constraint):
  Anchor: {locked.get('anchorMeaning', '')}
  Principle: {locked.get('universalPrinciple', '')}
  Boundary: {locked.get('meaningBoundary', '')}
"""

    literal = verse_data.get("literalTranslation") or {}
    literal_line = f"\nLITERAL TRANSLATION ({literal.get('author','')}): {literal.get('text','')}\n" if literal.get("text") else ""
    transliteration = transliteration if isinstance(transliteration, str) else " ".join(transliteration)
    mode_line = f"Speaker: {verse_data.get('speaker','')} (mode: {verse_data.get('verseMode','teaching')})"

    return f"""Verse: {verse_id}
{mode_line}
Sanskrit: {chr(10).join(sanskrit_lines[:4])}
Transliteration: {transliteration}
{literal_line}
Sample Translations:
{chr(10).join(sample_translations) if sample_translations else "  Not available"}

Sample Commentaries:
{chr(10).join(sample_commentaries) if sample_commentaries else "  Not available"}
{locked_block}"""


def build_content_block(version_data: Dict) -> str:
    """Build the content fields block for review."""
    word_counts = {}
    for field in REVIEWED_FIELDS:
        text = version_data.get(field, "")
        word_counts[field] = len(text.split())

    budget_notes = []
    for field in REVIEWED_FIELDS:
        lo, hi = FIELD_WORD_BUDGETS.get(field, (0, 999))
        wc = word_counts[field]
        status = "OK" if lo <= wc <= hi else f"OVER ({wc}w, budget {lo}-{hi}w)" if wc > hi else f"UNDER ({wc}w, budget {lo}-{hi}w)"
        budget_notes.append(f"  {field}: {wc} words [{status}]")

    fields_block = "\n\n".join(f'{f}: "{version_data.get(f, "")}"' for f in REVIEWED_FIELDS)
    return f"""Angle: {version_data.get('variantId', version_data.get('angle', 'unknown'))}
Hook (context only, DO NOT modify): "{version_data.get('hookQuestion', '')}"

{fields_block}

(applyTodayContext is the trigger, rendered small; applyTodayEmphasis is the action, rendered large.
captionExpansion is published in the Instagram caption, not on screen.)

WORD COUNTS:
{chr(10).join(budget_notes)}"""


def build_pass_prompt(
    pass_config: Dict,
    version_data: Dict,
    verse_context: str,
    previous_rewrites: Optional[Dict] = None,
) -> str:
    """Build prompt for one compression pass."""
    content_data = dict(version_data)
    # If previous passes produced rewrites, use those as input
    if previous_rewrites:
        for field, text in previous_rewrites.items():
            if text:
                content_data[field] = text

    content_block = build_content_block(content_data)
    operations = "\n".join(f"  - {op}" for op in pass_config["operations"])
    flags = ", ".join(pass_config["flags_to_catch"])

    budget_block = "\n".join(
        f"  {f}: {lo}-{hi} words"
        for f, (lo, hi) in FIELD_WORD_BUDGETS.items()
        if f in REVIEWED_FIELDS
    )

    field_template = ",\n".join(
        f'    "{f}": {{"score": 0, "word_count": 0, "within_budget": true, "meaning_preserved": true, "flags": [], "note": null, "rewrite": null}}'
        for f in REVIEWED_FIELDS
    )

    previous_context = ""
    if previous_rewrites:
        changed = [f for f, t in previous_rewrites.items() if t]
        if changed:
            previous_context = (
                f"\nNOTE: Previous passes rewrote these fields: {', '.join(changed)}. "
                f"You are reviewing the REWRITTEN versions above, not the originals.\n"
            )

    return f"""You are {pass_config['name']} (Pass {pass_config['pass_number']}/3).

{pass_config['directive']}

VERSE CONTEXT:
{verse_context}

CONTENT TO REVIEW:
{content_block}
{previous_context}
YOUR OPERATIONS:
{operations}

WORD BUDGETS (hard limits for reel timing):
{budget_block}

FLAGS TO CATCH: {flags}

IMPORTANT RULES:
- The audience is English-speaking Instagram viewers (20-35) who relate Gita teachings to daily life.
- Sanskrit should appear inline as a small accent on English slides only. Never standalone.
- NEVER use hyphens or dashes in any rewrite. Use commas, periods, or restructure.
- Clarity and meaning ALWAYS trump brevity. Never compress if it loses the verse's teaching.
- If you rewrite, the rewrite MUST preserve the verse's teaching accurately and must not contradict the LITERAL TRANSLATION or the LOCKED MEANING.
- Never introduce commentator names, statistics, neuroscience claims, or New Age vocabulary in a rewrite.
- applyTodayEmphasis must start with a capital letter and be a doable action or sharp question.
- Use Sanskrit terms only, never Hindi translations.
- Only rewrite fields that need improvement. Leave good fields unchanged.

Return ONLY valid JSON:
{{
  "pass": "{pass_config['name']}",
  "field_results": {{
{field_template}
  }},
  "overall_score": 7.5,
  "arc_note": "How the fields work together as one reel experience."
}}

For each field:
- score: 1-10 rating through YOUR lens ({pass_config['focus']})
- word_count: actual word count of the field (or rewrite if provided)
- within_budget: true if word count is within budget
- meaning_preserved: true unless the content misrepresents the verse
- flags: list of flags from your FLAGS TO CATCH list (empty if none)
- note: what specifically needs fixing, or null if good
- rewrite: full replacement text if score < 8 AND you can improve it. null otherwise.

Be honest and critical. Only rewrite what genuinely needs improvement."""


# ── Sequential 3-pass execution ─────────────────────────────────────────────

async def run_single_pass(
    pass_config: Dict,
    version_data: Dict,
    verse_context: str,
    previous_rewrites: Optional[Dict] = None,
) -> Dict[str, Any]:
    """Run one compression pass (async wrapper)."""
    prompt = build_pass_prompt(pass_config, version_data, verse_context, previous_rewrites)
    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(None, call_claude_for_review, prompt)
        # Normalize: ensure pass name is present
        result["pass"] = result.get("pass", pass_config["name"])
        return result
    except Exception as e:
        print(f"      {YELLOW}[WARNING] {pass_config['name']} failed: {e}{RESET}")
        return {
            "pass": pass_config["name"],
            "passFailed": True,
            "field_results": {},
            "overall_score": None,
            "arc_note": f"Pass failed: {e}",
        }


def merge_rewrites(
    current_rewrites: Dict[str, Optional[str]],
    pass_result: Dict[str, Any],
) -> Dict[str, Optional[str]]:
    """Merge a pass's rewrites into the cumulative rewrite map.

    Only accepts a rewrite if meaning_preserved is True.
    """
    field_results = pass_result.get("field_results", {})
    for field_name in REVIEWED_FIELDS:
        fr = field_results.get(field_name, {})
        rewrite = fr.get("rewrite")
        meaning_ok = fr.get("meaning_preserved", True)
        if rewrite and meaning_ok:
            current_rewrites[field_name] = rewrite
    return current_rewrites


async def run_3pass_for_angle(
    version_data: Dict, verse_data: Dict
) -> Dict[str, Any]:
    """Run all 3 passes SEQUENTIALLY on one angle's content.

    Each pass receives the rewrites from previous passes as input.
    """
    verse_context = build_verse_context_block(verse_data)
    pass_results = []
    cumulative_rewrites: Dict[str, Optional[str]] = {f: None for f in REVIEWED_FIELDS}

    for pass_config in COMPRESSION_PASSES:
        pass_num = pass_config["pass_number"]
        print(f"      Pass {pass_num}/3: {pass_config['name']} ({pass_config['focus']})...")

        prev = {f: t for f, t in cumulative_rewrites.items() if t} or None
        result = await run_single_pass(pass_config, version_data, verse_context, prev)
        pass_results.append(result)
        cumulative_rewrites = merge_rewrites(cumulative_rewrites, result)

    # Build field consensus from all 3 passes
    field_consensus = {}
    for field_name in REVIEWED_FIELDS:
        scores = []
        all_meaning_preserved = True
        all_flags = []

        for pr in pass_results:
            if pr.get("passFailed"):
                continue
            fr = pr.get("field_results", {}).get(field_name, {})
            score = fr.get("score")
            if isinstance(score, (int, float)):
                scores.append(score)
            if not fr.get("meaning_preserved", True):
                all_meaning_preserved = False
            all_flags.extend(fr.get("flags", []))

        avg_score = round(sum(scores) / len(scores), 1) if scores else 5.0

        # Check word budget on final text
        final_text = cumulative_rewrites.get(field_name) or version_data.get(field_name, "")
        wc = len(final_text.split())
        lo, hi = FIELD_WORD_BUDGETS.get(field_name, (0, 999))
        within_budget = lo <= wc <= hi

        field_consensus[field_name] = {
            "score": avg_score,
            "meaning_preserved": all_meaning_preserved,
            "needs_revision": avg_score < 7.0 or not all_meaning_preserved,
            "within_budget": within_budget,
            "word_count": wc,
            "flags": list(set(all_flags)),
        }

    # If Reader (Pass 3) flagged meaning drift, discard rewrites for that field
    reader_result = pass_results[2] if len(pass_results) > 2 else {}
    reader_fields = reader_result.get("field_results", {})
    for field_name in REVIEWED_FIELDS:
        rfr = reader_fields.get(field_name, {})
        if not rfr.get("meaning_preserved", True):
            # Reader says meaning broke: discard all rewrites for this field
            cumulative_rewrites[field_name] = None
            field_consensus[field_name]["meaning_preserved"] = False
            if "meaning_drift_after_rewrite" not in field_consensus[field_name]["flags"]:
                field_consensus[field_name]["flags"].append("meaning_drift_after_rewrite")

    # Overall consensus
    field_scores = [fc["score"] for fc in field_consensus.values()]
    overall_consensus = (
        round(sum(field_scores) / len(field_scores), 1) if field_scores else 5.0
    )

    # Final rewrites: only those where meaning is preserved across all passes
    top_rewrites = {}
    for field_name in REVIEWED_FIELDS:
        rewrite = cumulative_rewrites.get(field_name)
        if rewrite and field_consensus[field_name]["meaning_preserved"]:
            top_rewrites[field_name] = rewrite

    # Collect all flags
    all_flags = []
    for fc in field_consensus.values():
        all_flags.extend(fc.get("flags", []))
    red_flags = list(set(all_flags))

    fields_needing_revision = [
        f for f, fc in field_consensus.items() if fc["needs_revision"]
    ]

    return {
        "passes": pass_results,
        "fieldConsensus": field_consensus,
        "overallConsensus": overall_consensus,
        "fieldsNeedingRevision": fields_needing_revision,
        "topRewrites": top_rewrites,
        "redFlags": red_flags,
    }


async def run_all_angle_passes(
    angles_data: List[Dict], verse_data: Dict
) -> List[Dict[str, Any]]:
    """Run 3-pass compression for ALL angles.

    Angles run in parallel; within each angle, the 3 passes run sequentially.
    """
    tasks = [
        run_3pass_for_angle(version_data, verse_data)
        for version_data in angles_data
    ]
    return await asyncio.gather(*tasks)


# ── Display helpers ──────────────────────────────────────────────────────────

def print_field_score(field_name: str, consensus: Dict, indent: str = "    "):
    """Print a color-coded field score line."""
    score = consensus["score"]
    preserved = consensus["meaning_preserved"]
    needs_rev = consensus["needs_revision"]
    wc = consensus.get("word_count", 0)
    within = consensus.get("within_budget", True)

    if score >= 8.0:
        color = GREEN
    elif score >= 7.0:
        color = YELLOW
    else:
        color = RED

    meaning_tag = "" if preserved else f" {RED}[MEANING AT RISK]{RESET}"
    rev_tag = f" {YELLOW}[needs revision]{RESET}" if needs_rev else ""
    budget_tag = "" if within else f" {YELLOW}[over budget]{RESET}"
    flags = consensus.get("flags", [])
    flag_tag = f" {DIM}flags: {', '.join(flags[:3])}{RESET}" if flags else ""

    print(
        f"{indent}{field_name:20s} {color}{score}/10{RESET} "
        f"({wc}w){budget_tag}{meaning_tag}{rev_tag}{flag_tag}"
    )


# ── Pipeline mode: operate on text-variants.json BEFORE the panel ───────────

def apply_rewrites(data: Dict[str, Any], panel_result: Dict[str, Any], threshold: float) -> int:
    """Apply top rewrites below threshold into `data`; keep applyToday derived. Returns count."""
    applied = 0
    for field_name, rewrite in panel_result["topRewrites"].items():
        fc = panel_result["fieldConsensus"].get(field_name, {})
        if fc.get("score", 10) < threshold:
            old_text = data.get(field_name, "")
            data[field_name] = rewrite
            print(f"    {CYAN}[FIX] {field_name}: rewritten ({fc['score']}/10 < {threshold}){RESET}")
            print(f"      {DIM}Was:  {old_text[:80]}...{RESET}")
            print(f"      {DIM}Now:  {rewrite[:80]}...{RESET}")
            applied += 1
    if applied:
        data["applyToday"] = compose_apply_today(data)
    return applied


def run_variants_mode(chapter: int, verse_num: int, fix: bool, threshold: float, ids: Optional[List[str]] = None) -> int:
    try:
        verse_data = load_base(chapter, verse_num)
    except IdentityError as e:
        print(f"{RED}[ERROR] {e}{RESET}")
        return 2
    tv_path = text_variants_path(chapter, verse_num)
    if not tv_path.exists():
        print(f"{RED}[ERROR] {tv_path} not found. Run generate_text_variants.py first.{RESET}")
        return 1
    with open(tv_path) as f:
        tv = json.load(f)
    all_variants = tv.get("variants", [])
    variants = [v for v in all_variants if (ids is None or v.get("id") in ids)]
    if not variants:
        print(f"{RED}[ERROR] No variants in {tv_path}{RESET}")
        return 1
    print(f"Found {len(variants)} variant(s): {', '.join(v.get('id', '?') for v in variants)}")
    results = asyncio.run(run_all_angle_passes(variants, verse_data))
    total_applied = 0
    for v, res in zip(variants, results):
        overall = res["overallConsensus"]
        print(f"[{v.get('id')}] {BOLD}{overall}/10{RESET}")
        for field_name in REVIEWED_FIELDS:
            fc = res["fieldConsensus"].get(field_name, {})
            if fc:
                print_field_score(field_name, fc)
        if fix and res["topRewrites"]:
            total_applied += apply_rewrites(v, res, threshold)
        v["fieldLevelReview"] = {
            "reviewedAt": datetime.now().isoformat(),
            "method": "3-pass-compression",
            "stage": "pre-panel",
            "fieldConsensus": res["fieldConsensus"],
            "overallConsensus": res["overallConsensus"],
            "fieldsNeedingRevision": res["fieldsNeedingRevision"],
            "redFlags": res["redFlags"],
            "rewritesApplied": bool(fix and res["topRewrites"]),
        }
        # Any text change must be re-reviewed by the panel (pipeline runs the panel next)
        v.setdefault("fidelity", {})["panelStage"] = "pending"
    with open(tv_path, "w") as f:
        json.dump(tv, f, indent=2, ensure_ascii=False)
        f.write("\n")
    update_state(chapter, verse_num, "field_review", "ok", rewrites=total_applied)
    print(f"\n{'=' * 60}")
    print(f"{BOLD}PRE-PANEL FIELD REVIEW COMPLETE{RESET}  variants={len(variants)}  rewrites applied={total_applied}")
    print(f"{'=' * 60}\n")
    return 0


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
    parser.add_argument(
        "--variants",
        action="store_true",
        help="Operate on text-variants.json (pipeline mode, runs BEFORE the expert panel)",
    )
    parser.add_argument("--ids", type=str, default=None, help="Comma-separated variant ids to review (variants mode)")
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

    print(f"\n{BOLD}{CYAN}Field-Level 3-Pass Compression Review{RESET}")
    print(f"{DIM}Verse: BG {chapter}.{verse_num} | Threshold: {args.threshold} | Fix: {args.fix} | Mode: {'variants' if args.variants else 'angles'}{RESET}")
    print(f"{DIM}Passes: Surgeon (structure) > Poet (language) > Reader (coherence){RESET}")
    print(f"{'=' * 60}\n")

    if args.variants:
        ids = [x.strip() for x in args.ids.split(",") if x.strip()] if args.ids else None
        sys.exit(run_variants_mode(chapter, verse_num, args.fix, args.threshold, ids))

    print(f"{YELLOW}[WARN] Angle mode edits rendered JSON after QA. Any rewrite invalidates the QA certificate; "
          f"re-run qa_content.py before rendering.{RESET}")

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

    total_passes = len(angles_data) * len(COMPRESSION_PASSES)
    print(f"Found {len(angle_paths)} angle(s): {', '.join(angle_slugs)}")
    print(
        f"Running {total_passes} passes "
        f"({len(angles_data)} angles x {len(COMPRESSION_PASSES)} sequential passes)...\n"
    )

    # Run 3-pass compression (angles in parallel, passes sequential within each)
    results = asyncio.run(run_all_angle_passes(angles_data, verse_data))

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

        # Show per-pass arc notes
        for pass_result in panel_result.get("passes", []):
            note = pass_result.get("arc_note", "")
            pass_name = pass_result.get("pass", "Unknown")
            if note and pass_name != "Error":
                print(f"    {DIM}{pass_name}: {note}{RESET}")

        # Auto-apply rewrites if --fix
        if args.fix and panel_result["topRewrites"]:
            rewrites_applied += apply_rewrites(angle_data, panel_result, args.threshold)
            cert = angle_path.parent / "qa-certificate.json"
            if cert.exists():
                cert.unlink()
                print(f"    {YELLOW}[CERT] Removed stale qa-certificate.json (text changed). Re-run qa_content.py.{RESET}")

        # Store review data on the angle JSON
        angle_data["fieldLevelReview"] = {
            "reviewedAt": datetime.now().isoformat(),
            "method": "3-pass-compression",
            "passes": panel_result["passes"],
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
    print(f"{BOLD}3-PASS COMPRESSION REVIEW COMPLETE{RESET}")
    print(f"{'=' * 60}")
    print(f"  Angles reviewed:       {len(angles_data)}")
    print(f"  Average overall:       {avg_overall:.1f}/10")
    print(f"  Fields needing work:   {total_needing_revision}")
    if args.fix:
        print(f"  Rewrites applied:      {rewrites_applied}")
    print(f"  Threshold:             {args.threshold}")
    print(f"  Method:                Surgeon > Poet > Reader (sequential)")

    if total_needing_revision > 0 and not args.fix:
        print(
            f"\n  {YELLOW}[TIP] Run with --fix to auto-apply rewrites "
            f"for weak fields{RESET}"
        )

    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
