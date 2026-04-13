#!/usr/bin/env python3
"""
Generate Verse Research — Deep analysis document for each verse.

Synthesizes all available translations, commentaries, and the locked meaning
into a permanent per-verse research file. This becomes the reference document
for understanding what the verse teaches before any content is generated.

Output: output/{chapter}/{verse}/verse-research.md

Usage:
    python3 scripts/generate_verse_research.py
    python3 scripts/generate_verse_research.py --chapter 2 --verse 47
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))

from output_paths import (
    LATEST_VERSE_FILE,
    verse_dir,
    current_verse,
    ensure_verse_dir,
)

PROJECT_ROOT = Path(__file__).parent.parent


def call_claude(prompt: str) -> str:
    """Call Claude Code CLI in print mode and return the response text."""
    result = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"claude CLI failed (exit {result.returncode}): "
            f"{result.stderr.strip()[:300]}"
        )
    return result.stdout.strip()


def load_verse_data(chapter=None, verse=None):
    """Load verse data from verse dir or latest_gita_verse.json."""
    if chapter is not None and verse is not None:
        verse_file = verse_dir(chapter, verse) / "gita_verse.json"
        if verse_file.exists():
            with open(verse_file) as f:
                return json.load(f)

    with open(LATEST_VERSE_FILE) as f:
        return json.load(f)


def build_research_prompt(verse_data):
    """Build the prompt for generating the verse research document."""
    verse_id = verse_data.get("_id", "unknown")
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    speaker = verse_data.get("speaker", "unknown")
    chapter_name = verse_data.get("chapterNameEnglish", "")
    chapter_meaning = verse_data.get("chapterMeaning", "")
    chapter_summary = verse_data.get("chapterSummary", "")
    yoga_path = verse_data.get("yogaPath", "")
    sanskrit_lines = verse_data.get("sanskritLines", [])
    transliteration = verse_data.get("transliteration", "")

    # All translations
    translations = verse_data.get("translations", {})
    translations_block = ""
    for author, text in translations.items():
        translations_block += f"**{author}:** {text}\n\n"

    # All commentaries
    commentaries = verse_data.get("commentaries", {})
    eng_commentaries = commentaries.get("english_commentaries", {})
    if not eng_commentaries:
        eng_commentaries = (
            commentaries
            if all(isinstance(v, str) for v in commentaries.values())
            else {}
        )
    commentaries_block = ""
    for author, text in eng_commentaries.items():
        commentaries_block += f"**{author}:** {text}\n\n"

    # Locked meaning if available
    locked = verse_data.get("lockedMeaning", {})
    locked_block = ""
    if locked.get("locked"):
        locked_block = f"""
## Locked Meaning (from 4-Expert Panel)

**Anchor Meaning:** {locked.get('anchorMeaning', '')}

**Universal Principle:** {locked.get('universalPrinciple', '')}

**Meaning Boundary:** {locked.get('meaningBoundary', '')}

**Expert Consensus:** {locked.get('expertConsensus', '')}

**Consensus Note:** {locked.get('consensusNote', '')}
"""
        # Individual expert statements
        expert_stmts = locked.get("expertStatements", [])
        if expert_stmts:
            locked_block += "\n### Expert Interpretations\n\n"
            for stmt in expert_stmts:
                locked_block += (
                    f"**{stmt.get('expert', 'Unknown')}** "
                    f"({stmt.get('tradition', '')}):\n"
                    f"{stmt.get('meaning_statement', '')}\n"
                    f"Key concept: {stmt.get('key_concept', '')}\n"
                    f"Not this: {stmt.get('not_this', '')}\n\n"
                )

    return f"""You are a Bhagavad Gita research scholar. Write a comprehensive research document for this verse. This document will be the permanent reference for all content created from this verse.

VERSE: {verse_id}
Chapter: {chapter} ({chapter_name})
Chapter Meaning: {chapter_meaning}
Yoga Path: {yoga_path}
Speaker: {speaker}

Sanskrit:
{chr(10).join(sanskrit_lines)}

Transliteration: {transliteration}

TRANSLATIONS (all available):
{translations_block if translations_block else "(none available)"}

ENGLISH COMMENTARIES (all available):
{commentaries_block if commentaries_block else "(none available)"}

CHAPTER SUMMARY:
{chapter_summary}
{locked_block}

Write a research document in MARKDOWN format with these sections:

# {verse_id}: [Short title capturing the verse's essence]

## Sanskrit & Translation
- Show the Sanskrit with transliteration
- Provide a clear, faithful English rendering that captures the original meaning

## Core Teaching
- What is this verse actually saying? Synthesize across all translations.
- Identify the central concept(s) with Sanskrit terms (and inline English meaning).
- Where do translators agree? Where do they diverge?

## Key Sanskrit Terms
- List 3-5 key Sanskrit words from this verse with their precise meaning
- Note where English approximations fall short

## Commentary Synthesis
- What do the major commentators emphasize?
- Group by philosophical tradition where relevant (Advaita, Vishishtadvaita, etc.)
- Note any surprising or minority interpretations worth preserving

## Context in the Chapter
- Where does this verse sit in the chapter's argument?
- What comes before and after it? What is Krishna/speaker building toward?
- How does this verse connect to the chapter's yoga path ({yoga_path})?

## What This Verse Does NOT Mean
- Common misreadings or oversimplifications
- Modern misapplications to watch for
- Where the teaching has boundaries

## Content Creation Notes
- What emotional entry points does this verse naturally support?
- What modern scenarios genuinely parallel this teaching?
- What tone fits this verse (urgent, gentle, provocative, meditative)?
- Potential hooks: what would make someone stop scrolling for this verse?

RULES:
- Use Sanskrit terms where they carry meaning English cannot, with English inline
- Never use hyphens or dashes. Use commas, periods, or restructure.
- Be specific to THIS verse, not generic Gita wisdom
- Write for someone who will create Instagram content from this research
- If the locked meaning exists, your research should be consistent with it
- Be honest about interpretive disagreements rather than forcing false consensus"""


def main():
    parser = argparse.ArgumentParser(
        description="Generate verse research document"
    )
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    args = parser.parse_args()

    chapter = args.chapter
    verse = args.verse

    if chapter is None or verse is None:
        cv = current_verse()
        if cv:
            chapter, verse = cv
        else:
            print("[ERROR] No chapter/verse specified and no latest_gita_verse.json found")
            sys.exit(1)

    print(f"\n{'=' * 60}")
    print(f"  VERSE RESEARCH: Bhagavad Gita {chapter}.{verse}")
    print(f"{'=' * 60}")

    verse_data = load_verse_data(chapter, verse)
    verse_id = verse_data.get("_id", f"BG{chapter}.{verse}")

    print(f"  Generating deep research for {verse_id}...")

    prompt = build_research_prompt(verse_data)
    research_text = call_claude(prompt)

    # Clean markdown fences if Claude wrapped the response
    if research_text.startswith("```markdown"):
        research_text = research_text.split("```markdown", 1)[1]
        if research_text.endswith("```"):
            research_text = research_text[:-3]
        research_text = research_text.strip()
    elif research_text.startswith("```"):
        research_text = research_text.split("```", 1)[1]
        if research_text.endswith("```"):
            research_text = research_text[:-3]
        research_text = research_text.strip()

    # Save to verse directory
    vdir = ensure_verse_dir(chapter, verse)
    research_path = vdir / "verse-research.md"
    with open(research_path, "w") as f:
        f.write(research_text)
        f.write("\n")

    print(f"  Saved: {research_path}")

    # Print first few lines as preview
    lines = research_text.split("\n")
    preview = "\n".join(lines[:8])
    print(f"\n  Preview:")
    for line in preview.split("\n"):
        print(f"    {line}")
    print(f"    ...")

    print(f"\n{'=' * 60}")
    print(f"  Research complete for {verse_id}")
    print(f"{'=' * 60}\n")


if __name__ == "__main__":
    main()
