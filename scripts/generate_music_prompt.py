#!/usr/bin/env python3
"""
Generate a Gemini music prompt from a Gita verse JSON.

Reads the verse props (reelFlow, theme, content), computes per-slide durations
matching Remotion's computeSlideDuration(), and builds a structured prompt
describing mood transitions at exact timestamps.

Usage:
    python scripts/generate_music_prompt.py                     # use latest_gita_verse.json
    python scripts/generate_music_prompt.py --json path/to.json # custom input
    python scripts/generate_music_prompt.py --print-only        # don't write file
"""

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"
LATEST_JSON = OUTPUT_DIR / "latest_gita_verse.json"

# Mirror remotion-template/src/config.ts SLIDE_DURATIONS
SLIDE_DURATIONS = {
    "hook": 3,
    "hindi": 3,
    "sanskrit": 2,
    "english": 0,  # auto-calculated
    "dailyLife": 5,
    "applyToday": 4,
    "commentary": 5,
    "outro": 3,
}

ENGLISH_WORDS_PER_SECOND = 3.5
ENGLISH_BUFFER_SECONDS = 1
SENTENCE_GAP_SECONDS = 0.3

# Slide type → mood descriptor for the music prompt
SLIDE_MOODS = {
    "hook": "attention-grabbing, dramatic tension, mysterious opening",
    "hindi": "devotional, reverent, traditional Indian warmth",
    "sanskrit": "sacred, meditative, ancient chanting atmosphere",
    "english": "contemplative, gentle, flowing narration",
    "dailyLife": "modern, relatable, energy building gradually",
    "applyToday": "inspiring, uplifting crescendo, call to action",
    "commentary": "philosophical, deep, reflective and expansive",
    "outro": "peaceful resolution, gentle fade",
}

# Theme → musical palette
THEME_MUSIC = {
    "saffron": {
        "style": "warm, devotional Indian classical",
        "instruments": "sitar, tabla, tanpura, gentle harmonium",
    },
    "gold": {
        "style": "majestic, warm Indian classical with depth",
        "instruments": "sitar, tabla, sarangi, tanpura drone",
    },
    "blue": {
        "style": "calm, serene, water-like flow",
        "instruments": "bansuri (bamboo flute), santoor, light tabla",
    },
    "teal": {
        "style": "tranquil, oceanic, meditative",
        "instruments": "bansuri, santoor, soft tanpura, wind chimes",
    },
    "purple": {
        "style": "intense, transformative, mystical",
        "instruments": "veena, deep tabla, tanpura, esraj",
    },
    "crimson": {
        "style": "powerful, passionate, dramatic",
        "instruments": "shehnai, pakhawaj, veena, intense tanpura",
    },
}


def compute_english_duration(text: str) -> float:
    """Estimate english slide duration matching Remotion's computeEnglishDuration."""
    sentences = [s.strip() for s in _split_sentences(text) if s.strip()]
    total_seconds = 0.0

    for i, sentence in enumerate(sentences):
        words = len(sentence.split())
        total_seconds += words / ENGLISH_WORDS_PER_SECOND
        if i < len(sentences) - 1:
            total_seconds += SENTENCE_GAP_SECONDS

    total_seconds += ENGLISH_BUFFER_SECONDS
    return total_seconds


def _split_sentences(text: str) -> list[str]:
    """Split on sentence-ending punctuation followed by whitespace."""
    import re
    return re.split(r"(?<=[.!?])\s+", text)


def compute_slide_duration(slide: dict, props: dict) -> float:
    """Compute duration in seconds for a single slide, matching Remotion logic."""
    if slide.get("durationSeconds"):
        return slide["durationSeconds"]

    slide_type = slide["type"]

    if slide_type == "english":
        text = props.get("overallSummary", "")
        return compute_english_duration(text)

    return SLIDE_DURATIONS.get(slide_type, 4)


def build_timeline(props: dict) -> list[dict]:
    """Build a timeline with start/end times and moods for each slide."""
    reel_flow = props["reelFlow"]
    timeline = []
    cursor = 0.0

    for slide in reel_flow:
        duration = compute_slide_duration(slide, props)
        entry = {
            "type": slide["type"],
            "start": round(cursor, 1),
            "end": round(cursor + duration, 1),
            "duration": round(duration, 1),
            "mood": SLIDE_MOODS.get(slide["type"], "gentle, ambient"),
        }
        timeline.append(entry)
        cursor += duration

    return timeline


def format_timestamp(seconds: float) -> str:
    """Format seconds as M:SS."""
    m = int(seconds) // 60
    s = int(seconds) % 60
    return f"{m}:{s:02d}"


def build_prompt(props: dict) -> tuple[str, float]:
    """Build the Gemini music generation prompt. Returns (prompt, total_duration)."""
    timeline = build_timeline(props)
    total_duration = timeline[-1]["end"] if timeline else 0

    theme = props.get("theme", "saffron")
    music = THEME_MUSIC.get(theme, THEME_MUSIC["saffron"])
    hook = props.get("hookQuestion", props.get("overallSummary", ""))

    # Build timeline section
    timeline_lines = []
    for entry in timeline:
        start = format_timestamp(entry["start"])
        end = format_timestamp(entry["end"])
        slide_label = entry["type"]
        mood = entry["mood"]
        timeline_lines.append(f"- {start}–{end} ({slide_label}, {entry['duration']}s) — {mood}")

    timeline_str = "\n".join(timeline_lines)

    prompt = f"""Generate a single continuous instrumental background music track, exactly {math.ceil(total_duration)} seconds long.

Style: {music['style']}.
Instruments: {music['instruments']}.
Context: Background music for a Bhagavad Gita verse video about: "{hook}"

Emotional timeline — the music should shift mood at these timestamps:
{timeline_str}

Requirements:
- Purely instrumental, no vocals or lyrics
- Smooth transitions between mood sections — no abrupt cuts
- Consistent volume throughout (this will be mixed at 30% volume under narration)
- Indian classical instruments preferred: {music['instruments']}
- Start with a gentle but attention-grabbing opening
- End with a peaceful fade-out in the last 3 seconds
- Keep the overall feel spiritual and contemplative, not dramatic or cinematic"""

    return prompt, total_duration


def main():
    parser = argparse.ArgumentParser(description="Generate Gemini music prompt from verse JSON")
    parser.add_argument("--json", type=str, help="Path to verse JSON file (default: latest_gita_verse.json)")
    parser.add_argument("--print-only", action="store_true", help="Only print prompt, don't write file")
    args = parser.parse_args()

    json_path = Path(args.json) if args.json else LATEST_JSON
    if not json_path.exists():
        print(f"[ERROR] JSON not found: {json_path}", file=sys.stderr)
        sys.exit(1)

    with open(json_path) as f:
        props = json.load(f)

    prompt, total_duration = build_prompt(props)

    chapter = props.get("chapter", "?")
    verse = props.get("verse", "?")
    print(f"\n{'=' * 60}")
    print(f"  MUSIC PROMPT — BG {chapter}.{verse}")
    print(f"  Total duration: {total_duration:.1f}s ({math.ceil(total_duration)}s ceiled)")
    print(f"  Theme: {props.get('theme', 'saffron')}")
    print(f"  Slides: {len(props.get('reelFlow', []))}")
    print(f"{'=' * 60}\n")
    print(prompt)
    print()

    if not args.print_only:
        today_str = props.get("date", date.today().strftime("%Y-%m-%d"))
        out_dir = OUTPUT_DIR / today_str
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "music-prompt.txt"
        out_file.write_text(prompt + "\n")
        print(f"  Written to: {out_file}")

    return prompt, total_duration


if __name__ == "__main__":
    main()
