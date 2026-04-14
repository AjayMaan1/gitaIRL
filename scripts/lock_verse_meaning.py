#!/usr/bin/env python3
"""
Lock Verse Meaning — 4-Expert Interpretation Panel

Before any content variants are generated, this script establishes the
verse's core meaning via 4 expert lenses. The locked meaning becomes an
invariant constraint: all downstream content must teach the same truth.

Experts:
  1. The Scholar (Shankaracharya lens) — philosophical/absolute principle
  2. The Devotee (Ramanujacharya lens) — relational/heart truth
  3. The Pragmatist (Tilak/Karma Yoga lens) — action truth
  4. The Psychologist (modern lens) — inner/mind truth

Output: lockedMeaning object added to gita_verse.json
  - anchorMeaning (40-50 words): the verse's core teaching
  - universalPrinciple (10-15 words): one-sentence truth
  - meaningBoundary (2-3 sentences): what this verse does NOT mean
  - expertConsensus: 3/4 or 4/4 agreement level
  - expertStatements: individual expert interpretations

Usage:
    python3 scripts/lock_verse_meaning.py
    python3 scripts/lock_verse_meaning.py --chapter 2 --verse 47
"""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.append(str(Path(__file__).parent.parent))

from output_paths import (
    LATEST_VERSE_FILE,
    verse_dir,
    current_verse,
    ensure_verse_dir,
)

PROJECT_ROOT = Path(__file__).parent.parent

# ── Expert Panel ────────────────────────────────────────────────────────────

MEANING_EXPERTS = [
    {
        "name": "The Scholar",
        "tradition": "Advaita Vedanta (Shankaracharya)",
        "lens": "Philosophical truth",
        "question": "What is the absolute principle this verse teaches?",
        "focus": (
            "You interpret through Adi Shankaracharya's Advaita lens. "
            "Focus on the verse's philosophical core: what eternal truth does it express? "
            "Identify the key Sanskrit concepts and their precise meaning. "
            "Distinguish between the literal teaching and common misreadings."
        ),
    },
    {
        "name": "The Devotee",
        "tradition": "Vishishtadvaita (Ramanujacharya)",
        "lens": "Relational/heart truth",
        "question": "What does this verse say about connection and surrender?",
        "focus": (
            "You interpret through Ramanujacharya's Vishishtadvaita lens. "
            "Focus on the devotional and relational dimension: what does this verse "
            "teach about the relationship between the individual and the divine? "
            "How does a practitioner embody this teaching through love and surrender?"
        ),
    },
    {
        "name": "The Pragmatist",
        "tradition": "Karma Yoga (Tilak/Vivekananda)",
        "lens": "Action truth",
        "question": "What does this verse tell you to do?",
        "focus": (
            "You interpret through the action-oriented lens of Tilak and Vivekananda. "
            "Focus on the practical directive: what concrete action or shift in behavior "
            "does this verse call for? How does someone live this teaching in the world, "
            "not in withdrawal from it?"
        ),
    },
    {
        "name": "The Psychologist",
        "tradition": "Modern psychological lens",
        "lens": "Inner truth",
        "question": "What does this verse say about the human mind and ego?",
        "focus": (
            "You interpret through a modern psychological lens. "
            "Focus on the inner dimension: what pattern of mind, ego, or emotion "
            "does this verse address? What cognitive or behavioral trap does it name? "
            "What inner transformation does understanding this verse enable?"
        ),
    },
]


# ── Claude CLI helpers ──────────────────────────────────────────────────────

def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode and return the response text."""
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


# ── Verse data loading ──────────────────────────────────────────────────────

def load_verse_data(
    chapter: Optional[int] = None, verse: Optional[int] = None
) -> Dict[str, Any]:
    """Load verse data from verse dir or latest_gita_verse.json."""
    if chapter is not None and verse is not None:
        verse_file = verse_dir(chapter, verse) / "gita_verse.json"
        if verse_file.exists():
            with open(verse_file) as f:
                return json.load(f)

    with open(LATEST_VERSE_FILE) as f:
        return json.load(f)


def build_verse_context(verse_data: Dict[str, Any]) -> str:
    """Build verse context string for expert prompts."""
    verse_id = verse_data.get("_id", "unknown")
    speaker = verse_data.get("speaker", "unknown")
    theme = verse_data.get("chapterMeaning", "")
    yoga_path = verse_data.get("yogaPath", "")
    sanskrit_lines = verse_data.get("sanskritLines", [])
    transliteration = verse_data.get("transliteration", "")

    # Sample translations
    translations = verse_data.get("translations", {})
    sample_translations = []
    for author, text in list(translations.items())[:4]:
        sample_translations.append(f"  {author}: {text}")

    # Sample commentaries
    commentaries = verse_data.get("commentaries", {})
    eng_commentaries = commentaries.get("english_commentaries", {})
    if not eng_commentaries:
        eng_commentaries = (
            commentaries
            if all(isinstance(v, str) for v in commentaries.values())
            else {}
        )
    sample_commentaries = []
    for author, text in list(eng_commentaries.items())[:3]:
        sample_commentaries.append(f"  {author}: {str(text)[:300]}")

    return f"""Verse: {verse_id}
Speaker: {speaker}
Chapter Theme: {theme}
Yoga Path: {yoga_path}

Sanskrit:
{chr(10).join(sanskrit_lines)}

Transliteration: {transliteration}

Translations:
{chr(10).join(sample_translations) if sample_translations else "  (not available)"}

Commentaries:
{chr(10).join(sample_commentaries) if sample_commentaries else "  (not available)"}"""


# ── Expert prompts ──────────────────────────────────────────────────────────

def build_expert_prompt(expert: Dict, verse_context: str) -> str:
    """Build the prompt for one meaning expert."""
    return f"""You are {expert['name']}, interpreting Bhagavad Gita verses through the {expert['tradition']} tradition.

{expert['focus']}

{verse_context}

Your guiding question: {expert['question']}

Provide your interpretation:

1. **meaning_statement** (2-3 sentences): What does this verse teach, through your lens?
2. **key_concept** (1 phrase): The single most important concept in this verse.
3. **not_this** (1-2 sentences): What does this verse NOT mean? Name the most common misreading.
4. **confidence** (1-10): How clearly does this verse speak to your tradition's lens?

RULES:
- Use Sanskrit terms where precise (with English meaning inline)
- Never use hyphens or dashes
- Be specific to THIS verse, not generic Gita wisdom
- If your tradition's lens doesn't strongly apply to this verse, say so honestly with a lower confidence score

Return ONLY valid JSON:
{{
  "expert": "{expert['name']}",
  "tradition": "{expert['tradition']}",
  "meaning_statement": "...",
  "key_concept": "...",
  "not_this": "...",
  "confidence": 8
}}"""


def build_synthesis_prompt(
    expert_statements: List[Dict], verse_context: str
) -> str:
    """Build the prompt to synthesize expert interpretations into a locked meaning."""
    statements_text = ""
    for stmt in expert_statements:
        statements_text += f"""
**{stmt['expert']}** ({stmt['tradition']}):
  Meaning: {stmt['meaning_statement']}
  Key concept: {stmt['key_concept']}
  Not this: {stmt['not_this']}
  Confidence: {stmt['confidence']}/10
"""

    return f"""You are a master synthesizer of Bhagavad Gita interpretations. Four experts have analyzed a verse through different lenses. Your job is to find what they AGREE on and lock the meaning.

{verse_context}

EXPERT INTERPRETATIONS:
{statements_text}

SYNTHESIS TASK:

1. **anchorMeaning** (40-50 words): Write the verse's core teaching as a single paragraph. This must capture what ALL experts agree on. Use plain modern English. This is the invariant truth that all downstream content must serve.

2. **universalPrinciple** (10-15 words): Extract the ONE sentence that captures the teaching. This should feel timeless and complete on its own.

3. **meaningBoundary** (2-3 sentences): What does this verse NOT mean? What are the most common ways people misapply or distort this teaching? Be specific.

4. **tension** (1 sentence): What is the inherent paradox or counterintuitive truth in this verse? Every great verse contains a tension: two ideas that seem incompatible but resolve into deeper wisdom. Name that tension. This becomes the raw material for the hook. If the verse has no real paradox, state the single most surprising implication of the teaching.

5. **expertConsensus**: How many of the 4 experts substantially agree on the core meaning? Count experts whose meaning_statement points to the same fundamental truth, even if expressed through different lenses.
   - "4/4" = all four agree (different words, same truth)
   - "3/4" = three agree, one diverges
   - "2/4" = split interpretation (flag for manual review)

6. **consensusNote** (1 sentence): What do the experts agree on? Or where do they diverge?

RULES:
- The anchorMeaning must be traceable to at least 3 expert statements
- Never use hyphens or dashes
- Use Sanskrit terms only when they carry meaning that English cannot (with English meaning inline)
- If experts disagree, favor the interpretation supported by the most experts
- The universalPrinciple must be something Krishna would recognize as his teaching

Return ONLY valid JSON:
{{
  "anchorMeaning": "...",
  "universalPrinciple": "...",
  "meaningBoundary": "...",
  "tension": "...",
  "expertConsensus": "4/4",
  "consensusNote": "..."
}}"""


# ── Async execution ─────────────────────────────────────────────────────────

async def get_expert_interpretation(
    expert: Dict, verse_context: str
) -> Dict[str, Any]:
    """Get one expert's interpretation (async for parallel execution)."""
    prompt = build_expert_prompt(expert, verse_context)
    loop = asyncio.get_event_loop()
    try:
        response = await loop.run_in_executor(None, call_claude, prompt)
        result = extract_json(response)
        return result
    except Exception as e:
        print(f"    [WARNING] {expert['name']} failed: {e}")
        return {
            "expert": expert["name"],
            "tradition": expert["tradition"],
            "meaning_statement": f"(interpretation failed: {e})",
            "key_concept": "(failed)",
            "not_this": "(failed)",
            "confidence": 0,
        }


async def run_meaning_panel(verse_data: Dict[str, Any]) -> Dict[str, Any]:
    """Run all 4 experts in parallel, then synthesize."""
    verse_context = build_verse_context(verse_data)
    verse_id = verse_data.get("_id", "unknown")

    print(f"\n  Locking meaning for {verse_id}...")
    print(f"    Running 4 experts in parallel...")

    # Phase 1: All 4 experts run in parallel
    tasks = [
        get_expert_interpretation(expert, verse_context)
        for expert in MEANING_EXPERTS
    ]
    expert_statements = await asyncio.gather(*tasks)

    # Check how many succeeded
    valid = [s for s in expert_statements if s.get("confidence", 0) > 0]
    print(f"    {len(valid)}/4 experts responded successfully")

    for stmt in expert_statements:
        confidence = stmt.get("confidence", 0)
        marker = "+" if confidence >= 7 else "~" if confidence >= 4 else "-"
        print(
            f"      [{marker}] {stmt['expert']}: "
            f"{stmt.get('key_concept', '(none)')} "
            f"(confidence {confidence}/10)"
        )

    if len(valid) < 2:
        print("    [ERROR] Too few experts responded. Cannot lock meaning.")
        return {
            "anchorMeaning": "",
            "universalPrinciple": "",
            "meaningBoundary": "",
            "expertConsensus": f"{len(valid)}/4",
            "consensusNote": "Insufficient expert responses",
            "expertStatements": expert_statements,
            "locked": False,
        }

    # Phase 2: Synthesize
    print(f"    Synthesizing locked meaning...")
    synthesis_prompt = build_synthesis_prompt(expert_statements, verse_context)

    loop = asyncio.get_event_loop()
    synthesis_response = await loop.run_in_executor(
        None, call_claude, synthesis_prompt
    )
    synthesis = extract_json(synthesis_response)

    # Build final locked meaning object
    locked_meaning = {
        "anchorMeaning": synthesis.get("anchorMeaning", ""),
        "universalPrinciple": synthesis.get("universalPrinciple", ""),
        "meaningBoundary": synthesis.get("meaningBoundary", ""),
        "tension": synthesis.get("tension", ""),
        "expertConsensus": synthesis.get("expertConsensus", ""),
        "consensusNote": synthesis.get("consensusNote", ""),
        "expertStatements": expert_statements,
        "locked": True,
    }

    # Flag if consensus is weak
    consensus = synthesis.get("expertConsensus", "0/4")
    if consensus in ("2/4", "1/4", "0/4"):
        locked_meaning["locked"] = False
        print(
            f"    [WARNING] Weak consensus ({consensus}). "
            f"Flagged for manual review."
        )
    else:
        print(f"    Meaning locked ({consensus} consensus)")

    print(f"    Anchor: {locked_meaning['anchorMeaning'][:120]}...")
    print(f"    Principle: {locked_meaning['universalPrinciple']}")
    if locked_meaning["tension"]:
        print(f"    Tension: {locked_meaning['tension'][:120]}...")

    # Phase 3: Score life area suitability against the locked meaning
    if locked_meaning["locked"]:
        print(f"    Scoring life area suitability...")
        area_result = await score_life_areas(
            anchor_meaning=locked_meaning["anchorMeaning"],
            universal_principle=locked_meaning["universalPrinciple"],
            tension=locked_meaning["tension"],
            meaning_boundary=locked_meaning["meaningBoundary"],
        )
        locked_meaning["approved_areas"] = area_result["approved_areas"]
        locked_meaning["rejected_areas"] = area_result["rejected_areas"]
        locked_meaning["area_scores"] = area_result["area_scores"]
    else:
        # Weak consensus — approve all areas, let downstream handle
        locked_meaning["approved_areas"] = ALL_LIFE_AREAS[:]
        locked_meaning["rejected_areas"] = []
        locked_meaning["area_scores"] = {}

    return locked_meaning


# ── Life Area Suitability Scoring ──────────────────────────────────────────

# All areas that generate_text_variants.py can produce
ALL_LIFE_AREAS = [
    "Career/Professional",
    "Relationships",
    "Self-Awareness",
    "Modern Life",
    "Psychology",
    "Short-Form",
]

AREA_SCORING_PROMPT_TEMPLATE = """You are scoring whether a Bhagavad Gita verse's teaching naturally applies to specific life areas.

ANCHOR MEANING: {anchor_meaning}
UNIVERSAL PRINCIPLE: {universal_principle}
VERSE TENSION: {tension}
MEANING BOUNDARY: {meaning_boundary}

For EACH life area below, answer 4 questions (1 point each, 0-4 total):
1. Does the anchor meaning survive in this area WITHOUT modification or stretching?
2. Would a traditional commentator (Shankaracharya, Ramanujacharya, Tilak) accept this application?
3. Does the verse's tension translate naturally to this area?
4. Does this area add genuine new understanding, not just repackaging the same point?

Score 3-4 = approved. Score 0-2 = rejected. For rejected areas, give a brief reason.

Life areas to score:
{areas_list}

Return ONLY valid JSON:
{{
  "scores": {{
    "Career/Professional": {{"score": 3, "reason": ""}},
    "Relationships": {{"score": 1, "reason": "verse about battlefield duty, forced fit"}},
    ...
  }}
}}"""


async def score_life_areas(
    anchor_meaning: str,
    universal_principle: str,
    tension: str,
    meaning_boundary: str,
) -> dict:
    """Score each life area for suitability against the locked anchor meaning.

    Returns dict with approved_areas, rejected_areas, and per-area scores.
    """
    areas_list = "\n".join(f"- {area}" for area in ALL_LIFE_AREAS)

    prompt = AREA_SCORING_PROMPT_TEMPLATE.format(
        anchor_meaning=anchor_meaning,
        universal_principle=universal_principle,
        tension=tension,
        meaning_boundary=meaning_boundary,
        areas_list=areas_list,
    )

    loop = asyncio.get_event_loop()
    try:
        response = await loop.run_in_executor(None, call_claude, prompt)
        result = extract_json(response)
    except Exception as e:
        print(f"    [WARNING] Area scoring failed: {e}")
        # Fallback: approve all areas
        return {
            "approved_areas": ALL_LIFE_AREAS[:],
            "rejected_areas": [],
            "area_scores": {},
        }

    scores = result.get("scores", {})
    approved = []
    rejected = []

    for area in ALL_LIFE_AREAS:
        area_data = scores.get(area, {})
        score = area_data.get("score", 4)
        reason = area_data.get("reason", "")

        if score >= 3:
            approved.append(area)
        else:
            rejected.append(area)
            print(f"      [REJECT] {area} (score {score}/4): {reason}")

    # Short-Form is always approved (it's a format constraint, not a life area)
    if "Short-Form" not in approved:
        approved.append("Short-Form")
        rejected = [r for r in rejected if r != "Short-Form"]

    print(f"    Approved areas: {', '.join(approved)}")
    if rejected:
        print(f"    Rejected areas: {', '.join(rejected)}")

    return {
        "approved_areas": approved,
        "rejected_areas": rejected,
        "area_scores": scores,
    }


# ── Save to verse JSON ──────────────────────────────────────────────────────

def save_locked_meaning(
    locked_meaning: Dict[str, Any],
    chapter: Optional[int] = None,
    verse: Optional[int] = None,
) -> None:
    """Save locked meaning into the verse's gita_verse.json."""
    # Determine file path
    if chapter is not None and verse is not None:
        verse_file = verse_dir(chapter, verse) / "gita_verse.json"
    else:
        verse_file = LATEST_VERSE_FILE

    if not verse_file.exists():
        print(f"  [ERROR] Verse file not found: {verse_file}")
        sys.exit(1)

    with open(verse_file) as f:
        data = json.load(f)

    data["lockedMeaning"] = locked_meaning

    with open(verse_file, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"    Saved to {verse_file}")

    # Also update latest_gita_verse.json if we wrote to a verse dir
    if chapter is not None and verse is not None:
        if LATEST_VERSE_FILE.exists():
            with open(LATEST_VERSE_FILE) as f:
                latest = json.load(f)
            latest["lockedMeaning"] = locked_meaning
            with open(LATEST_VERSE_FILE, "w") as f:
                json.dump(latest, f, indent=2, ensure_ascii=False)


# ── CLI ─────────────────────────────────────────────────────────────────────

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Lock verse meaning via 4-expert interpretation panel"
    )
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    args = parser.parse_args()

    chapter = args.chapter
    verse = args.verse

    # Auto-detect from latest verse if not specified
    if chapter is None or verse is None:
        cv = current_verse()
        if cv:
            chapter, verse = cv
        else:
            print("[ERROR] No chapter/verse specified and no latest_gita_verse.json found")
            sys.exit(1)

    print(f"\n{'=' * 60}")
    print(f"  MEANING LOCK: Bhagavad Gita {chapter}.{verse}")
    print(f"{'=' * 60}")

    verse_data = load_verse_data(chapter, verse)
    locked_meaning = asyncio.run(run_meaning_panel(verse_data))
    save_locked_meaning(locked_meaning, chapter, verse)

    if locked_meaning.get("locked"):
        print(f"\n  Meaning LOCKED for BG {chapter}.{verse}")
    else:
        print(f"\n  Meaning FLAGGED for manual review (weak consensus)")

    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
