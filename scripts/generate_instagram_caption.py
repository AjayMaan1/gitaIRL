#!/usr/bin/env python3
"""
Generate Instagram Captions for Gita Daily

Reads verse JSON(s) and generates ready-to-post Instagram captions with:
- Hook question
- Key insight (condensed overallSummary)
- Verse reference
- Comment-prompting CTA
- Hashtags (auto-selected by yogaPath/theme)

Usage:
    python3 scripts/generate_instagram_caption.py                    # all versions for today
    python3 scripts/generate_instagram_caption.py --version 1        # specific version
    python3 scripts/generate_instagram_caption.py --date 2026-04-11  # specific date
    python3 scripts/generate_instagram_caption.py --json             # write captions into version JSONs
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# --- Hashtag Sets (from HASHTAG_STRATEGY.md) ---

HASHTAG_SETS = {
    "karma": ["#BhagavadGita", "#GitaIRL", "#KarmaYoga", "#GitaForModernLife", "#KrishnaSays"],
    "bhakti": ["#BhagavadGita", "#GitaIRL", "#BhaktiYoga", "#GitaForModernLife", "#KrishnaSays"],
    "jnana": ["#BhagavadGita", "#GitaIRL", "#JnanaYoga", "#BhagavadGitaExplained", "#KrishnaSays"],
    "general": ["#BhagavadGita", "#GitaIRL", "#GitaForModernLife", "#KrishnaSays"],
}

# Rotation pool for the 3rd/4th niche slot — keeps hashtags fresh across days
ROTATION_POOL = [
    "#SpiritualGrowth",
    "#ConsciousLiving",
    "#GitaWisdom",
    "#DailyWisdom",
    "#GitaVerse",
    "#SpiritualReels",
    "#InnerPeace",
    "#GitaDailyChallenge",
    "#SelfAwareness",
    "#BhagavadGitaExplained",
    "#ModernSpirituality",
    "#WisdomReels",
]

# Map yogaPath / theme to hashtag set key
YOGA_PATH_MAP = {
    "Karma Yoga": "karma",
    "Bhakti Yoga": "bhakti",
    "Jnana Yoga": "jnana",
    "Dhyana Yoga": "general",
    "Raja Yoga": "general",
}

THEME_MAP = {
    "saffron": "karma",
    "gold": "general",
    "blue": "bhakti",
    "teal": "general",
    "purple": "jnana",
    "crimson": "general",
}

# --- CTA Pools (by intent) ---

# Save CTAs: best for actionable/practical verses (Karma Yoga, "apply today" heavy)
CTAS_SAVE = [
    "Save this for the next time life gets loud.",
    "Save this. You'll need it on a hard day.",
    "Bookmark this one. You'll come back to it.",
    "Save this before you scroll past it.",
    "Save this for 3 AM when your brain won't shut up.",
    "Pin this. Future you will thank present you.",
]

# Comment CTAs: best for controversial/thought-provoking verses (reversals, Jnana)
CTAS_COMMENT = [
    "Which line hit different for you? Drop it below.",
    "Be honest: does this describe you or someone you know?",
    "Drop a word that describes how this made you feel.",
    "What's your version of this? Tell me in the comments.",
    "Agree or disagree? Tell me which part and why.",
    "Which half of this verse do you struggle with more?",
]

# Share CTAs: best for emotional/relatable verses (mirror hooks, Bhakti)
CTAS_SHARE = [
    "Send this to your overthinker best friend.",
    "Send this to someone going through it right now.",
    "Your roommate at 3 AM needs this. Forward it.",
    "Share this with someone who's overthinking right now.",
    "Tag your friend who keeps saying 'I'll start tomorrow.'",
    "Someone in your life needs to read this today. You know who.",
]

# Flat pool for backward compat
CTAS = CTAS_SAVE + CTAS_COMMENT + CTAS_SHARE

# --- Pinned Comment Pools (Strategic) ---

PINNED_COMMENTS_SECOND_HOOK = [
    "The last line hit me hard. Read it twice.",
    "This is the verse I wish I heard at 20.",
    "I've read this 5 times and each time I find something new.",
    "This one stopped me mid scroll. Not even joking.",
    "I keep coming back to this verse. Something about it just stays.",
    "Read the last slide again. Let it sit.",
    "This verse changed how I see everything.",
    "If this doesn't make you pause, read it one more time.",
]

PINNED_COMMENTS_CONTROVERSY = [
    "Disagree? Tell me which part you'd change.",
    "Some people say this verse is misunderstood. What do you think?",
    "Hot take: most people get this verse completely wrong.",
    "I know this will start a debate. Prove me wrong.",
    "Unpopular opinion: this is the hardest verse to actually live by.",
    "Most people skip this verse. That's exactly why they need it.",
    "Tell me you understand this without telling me you understand this.",
    "This verse exposes a truth nobody wants to admit.",
]

PINNED_COMMENTS_VERSE_SPECIFIC = [
    "I used to think BG {chapter}.{verse} was just philosophy. Then I tried applying it for one day. Completely different experience.",
    "BG {chapter}.{verse} is one of those verses that sounds simple until you actually try to live it.",
    "If you only read one verse from the Gita this week, make it {chapter}.{verse}. Trust me.",
    "I've been sitting with BG {chapter}.{verse} all day. Every time I re-read it, I notice something new.",
    "This is the verse I send to friends who say the Gita is outdated. BG {chapter}.{verse} proves otherwise.",
    "The gap between understanding BG {chapter}.{verse} and actually living it is where all the growth happens.",
]

# TikTok trending hashtags
TIKTOK_HASHTAGS = ["#spiritualtiktok", "#bhagavadgita", "#lifelesson", "#mindset", "#growth"]


def select_hashtags(yoga_path: str, theme: str, day_seed: int) -> list[str]:
    """Select hashtags based on yogaPath and theme, with one rotated tag."""
    set_key = YOGA_PATH_MAP.get(yoga_path, THEME_MAP.get(theme, "general"))
    base_tags = list(HASHTAG_SETS[set_key])

    # Swap one niche tag with a rotation tag for freshness (seeded by day)
    rng = random.Random(day_seed)
    rotation_tag = rng.choice([t for t in ROTATION_POOL if t not in base_tags])
    if len(base_tags) >= 4:
        base_tags[3] = rotation_tag

    return base_tags


def _cta_intent(yoga_path: str, strategy: str, reel_structure: str) -> str:
    """Determine the best CTA intent based on verse characteristics."""
    # Reversal hooks and Jnana = thought-provoking -> comment
    if strategy == "reversal" or yoga_path == "Jnana Yoga":
        return "comment"
    # Mirror hooks and Bhakti = emotional/relatable -> share
    if strategy == "mirror" or yoga_path == "Bhakti Yoga":
        return "share"
    # Karma Yoga and actionable structures -> save
    if yoga_path == "Karma Yoga" or reel_structure in ("Problem Solver", "Challenge"):
        return "save"
    return "save"


def select_cta(day_seed: int, version: int, yoga_path: str = "",
               strategy: str = "", reel_structure: str = "") -> str:
    """Pick a CTA matched to verse type, varied by day and version."""
    intent = _cta_intent(yoga_path, strategy, reel_structure)
    pool = {"save": CTAS_SAVE, "comment": CTAS_COMMENT, "share": CTAS_SHARE}[intent]
    rng = random.Random(day_seed + version)
    return rng.choice(pool)


def select_pinned_comment(day_seed: int) -> str:
    """Pick a pinned comment suggestion for the day (legacy, kept for compat)."""
    rng = random.Random(day_seed)
    pool = PINNED_COMMENTS_SECOND_HOOK if day_seed % 2 == 0 else PINNED_COMMENTS_CONTROVERSY
    return rng.choice(pool)


def select_pinned_comment_strategic(
    hook_question: str, day_seed: int, version: int,
    chapter: str = "", verse: str = "",
) -> dict:
    """Select a contextually relevant pinned comment.

    Cycles through three types: 'second_hook', 'controversy', and 'verse_specific'
    based on day_seed mod 3. Uses hook_question length + version as entropy
    so each version gets a different comment.

    Returns:
        dict with 'text' and 'type' fields.
    """
    comment_cycle = day_seed % 3
    if comment_cycle == 0:
        comment_type = "second_hook"
        pool = PINNED_COMMENTS_SECOND_HOOK
    elif comment_cycle == 1:
        comment_type = "controversy"
        pool = PINNED_COMMENTS_CONTROVERSY
    else:
        comment_type = "verse_specific"
        pool = PINNED_COMMENTS_VERSE_SPECIFIC

    hook_entropy = len(hook_question) if hook_question else 0
    rng = random.Random(day_seed + version + hook_entropy)
    text = rng.choice(pool)

    if comment_type == "verse_specific" and chapter and verse:
        text = text.format(chapter=chapter, verse=verse)

    return {"text": text, "type": comment_type}


def generate_poll_story(verse_data: dict, version: int) -> dict:
    """Generate an Instagram poll story ('Which one are you?') from the verse.

    Derives two relatable, opposing options from overallSummary and applyToday
    so the poll feels native to the verse's teaching.

    Returns:
        dict with 'question', 'optionA', 'optionB'.
    """
    summary = verse_data.get("overallSummary", "")
    apply = verse_data.get("applyToday", "")
    hook = verse_data.get("hookQuestion", "")
    yoga_path = verse_data.get("yogaPath", "")

    # Predefined option pairs keyed by yoga path / general themes
    option_pairs = {
        "Karma Yoga": [
            ("The overthinker who plans but never starts", "The doer who starts before thinking"),
            ("Wait for the perfect moment", "Jump in and figure it out"),
            ("Obsess over results", "Focus only on the action"),
        ],
        "Bhakti Yoga": [
            ("Love with expectations", "Love without keeping score"),
            ("Need proof before I believe", "Trust the process completely"),
            ("Hold on tight to control", "Surrender and let things flow"),
        ],
        "Jnana Yoga": [
            ("Follow the crowd without questioning", "Question everything, even my own beliefs"),
            ("Mistake information for wisdom", "Know the difference between knowing and understanding"),
            ("Live on autopilot", "Stay awake to what's really happening"),
        ],
        "general": [
            ("React first, reflect later", "Pause before I respond"),
            ("Avoid the hard conversation", "Say the uncomfortable truth"),
            ("Scroll past this and forget", "Actually try this today"),
            ("Talk about changing", "Quietly put in the work"),
            ("Blame the situation", "Own my response to it"),
        ],
    }

    path_key = yoga_path if yoga_path in option_pairs else "general"
    rng = random.Random(hash(summary) + version)
    pair = rng.choice(option_pairs[path_key])

    return {
        "question": "Which one are you?",
        "optionA": pair[0],
        "optionB": pair[1],
    }


def generate_tiktok_caption(
    verse_data: dict, version: int, day_seed: int
) -> str:
    """Generate a short TikTok caption (under 300 chars).

    TikTok discovery relies on different hashtags, so we skip the
    Instagram rotation logic and append fixed trending tags.

    Returns:
        str: ready to paste TikTok caption.
    """
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    hook = verse_data.get("hookQuestion", "")
    apply = verse_data.get("applyToday", "")

    tags_str = " ".join(TIKTOK_HASHTAGS)

    # Start with hook, add verse ref, then tags
    # Budget: 300 chars total
    base = f"{hook}\n\nBG {chapter}.{verse}"
    remaining = 300 - len(base) - len(tags_str) - 2  # 2 for \n\n

    # If applyToday fits, include a trimmed version as extra context
    if apply and remaining > 40:
        trimmed_apply = apply if len(apply) <= remaining else apply[: remaining - 3] + "..."
        caption = f"{base}\n\n{trimmed_apply}\n\n{tags_str}"
    else:
        caption = f"{base}\n\n{tags_str}"

    return caption


def generate_carousel_caption(verse_data: dict, version: int, day_seed: int) -> str:
    """Generate an Instagram carousel caption (different structure from reels).

    Carousels get higher save rates, so the caption emphasizes save CTA
    and includes a swipe prompt.
    """
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    hook = verse_data.get("hookQuestion", "")
    summary = verse_data.get("overallSummary", "")
    yoga_path = verse_data.get("yogaPath", "")
    theme = verse_data.get("theme", "saffron")

    hashtags = select_hashtags(yoga_path, theme, day_seed)

    lines = [
        hook,
        "",
        "Swipe to read the full verse breakdown.",
        "",
        summary,
        "",
        f"BG {chapter}.{verse}",
        "",
        "Save this for when you need it.",
        "",
        " ".join(hashtags),
    ]
    return "\n".join(lines)


def generate_youtube_title(verse_data: dict) -> str:
    """Generate a YouTube Shorts title (under 40 chars for mobile display).

    Front-loads the emotional hook before the verse reference.
    """
    hook = verse_data.get("hookQuestion", "")
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")

    # Extract the punchiest part of the hook (first clause, under 30 chars)
    short_hook = hook.split("?")[0].split(",")[0].strip()
    if len(short_hook) > 30:
        short_hook = short_hook[:27] + "..."

    title = f"{short_hook} | BG {chapter}.{verse}"
    if len(title) > 40:
        title = title[:37] + "..."
    return title


def generate_alt_text(verse_data: dict) -> str:
    """Generate alt-text for Instagram cover/carousel images.

    Repurposes verse content into accessible image descriptions.
    """
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    summary = verse_data.get("overallSummary", "")
    yoga_path = verse_data.get("yogaPath", "")

    alt = f"Bhagavad Gita Chapter {chapter} Verse {verse}"
    if yoga_path:
        alt += f" ({yoga_path})"
    if summary:
        trimmed = summary if len(summary) <= 100 else summary[:97] + "..."
        alt += f": {trimmed}"
    return alt


def generate_caption(verse_data: dict, version: int, day_seed: int) -> dict:
    """Generate a complete Instagram caption from verse data."""
    chapter = verse_data.get("chapter", "?")
    verse = verse_data.get("verse", "?")
    hook = verse_data.get("hookQuestion", "")
    summary = verse_data.get("overallSummary", "")
    apply_today = verse_data.get("applyToday", "")
    yoga_path = verse_data.get("yogaPath", "")
    theme = verse_data.get("theme", "saffron")
    strategy = verse_data.get("activeStrategy", "")
    reel_structure = verse_data.get("reelStructure", "")

    hashtags = select_hashtags(yoga_path, theme, day_seed)
    # CTA intent (save|comment|share) is a learnable arm (HLD L1). Priority: the arm assigned by
    # select_daily_strategy for this verse, else the verse-type rule. The sentence is then drawn from
    # that intent's pool with the same seeded RNG select_cta() uses, so behaviour without an arm is
    # byte-identical to before.
    _arm = ((verse_data.get("armAssignments") or {}).get("cta_intent") or {}).get("arm")
    cta_intent = _arm if _arm in ("save", "comment", "share") else _cta_intent(yoga_path, strategy, reel_structure)
    cta = random.Random(day_seed + version).choice({"save": CTAS_SAVE, "comment": CTAS_COMMENT, "share": CTAS_SHARE}[cta_intent])
    pinned_comment = select_pinned_comment(day_seed)
    pinned_strategic = select_pinned_comment_strategic(hook, day_seed, version, str(chapter), str(verse))
    poll_story = generate_poll_story(verse_data, version)
    tiktok_caption = generate_tiktok_caption(verse_data, version, day_seed)
    carousel_caption = generate_carousel_caption(verse_data, version, day_seed)
    youtube_title = generate_youtube_title(verse_data)
    alt_text = generate_alt_text(verse_data)

    # Build the caption — CTA immediately after hook so it appears above Instagram's fold
    # (Instagram shows only ~125 chars before "...more").
    # Translation ≠ interpretation: the credited literal translation ALWAYS precedes the paraphrase.
    literal = verse_data.get("literalTranslation") or {}
    transliteration = verse_data.get("transliteration", "")
    vref = verse_data.get("verseRef") or {}
    unit_label = vref.get("unitLabel") or f"{chapter}.{verse}"
    alt = vref.get("altNumbering") or {}
    if alt.get("display"):
        unit_label = alt["display"]
    # Brand rule "no hyphens or dashes, anywhere" is enforced on captions by pre_post_check; multi-verse
    # unit labels arrive as "2.62–63" (en dash) from verse-units.json and failed render QA on BG 2.62
    # during the loop verification. Spell the range out instead.
    unit_label = unit_label.replace("\u2013", " to ").replace("\u2014", " to ").replace("-", " to ")
    lines = []
    lines.append(hook)
    lines.append("")
    lines.append(cta)
    lines.append("")
    if transliteration:
        lines.append(transliteration)
        lines.append("")
    if literal.get("text"):
        speaker_prefix = ""
        if verse_data.get("speakerRole") and verse_data.get("speakerRole") != "teacher":
            speaker_prefix = f"{verse_data.get('speaker')} speaking. "
        lines.append(f"Bhagavad Gita {unit_label}, translation by {literal.get('author', '')}: {speaker_prefix}\"{literal['text']}\"")
        lines.append("")
        lines.append("In today's words:")
    lines.append(summary)

    # Rich layer for caption readers (life examples, philosophy, deeper reflection).
    # This content was deliberately kept off the reel to keep duration short.
    caption_expansion = verse_data.get("captionExpansion", "")
    if caption_expansion:
        lines.append("")
        lines.append(caption_expansion)

    lines.append("")
    lines.append(f"BG {unit_label}")
    lines.append("")
    lines.append(" ".join(hashtags))

    caption = "\n".join(lines)

    return {
        "caption": caption,
        "hashtags": hashtags,
        "cta": cta,
        "ctaIntent": cta_intent,
        "pinnedComment": pinned_strategic["text"],
        "pinnedCommentType": pinned_strategic["type"],
        "hashtagSet": next(
            (k for k, v in HASHTAG_SETS.items() if v[2] == hashtags[2]),
            "general",
        ),
        "pollStory": poll_story,
        "tiktokCaption": tiktok_caption,
        "carouselCaption": carousel_caption,
        "youtubeTitle": youtube_title,
        "altText": alt_text,
    }


def get_output_dir(date_str: str | None = None, chapter: int | None = None, verse: int | None = None) -> Path:
    """Get the output folder — verse-based or date-based."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from output_paths import verse_dir as _verse_dir, current_verse as _current_verse, legacy_date_dir

    if chapter is not None and verse is not None:
        return _verse_dir(chapter, verse)
    cv = _current_verse()
    if cv:
        return _verse_dir(*cv)
    if date_str:
        return legacy_date_dir(date_str)
    today = datetime.now().strftime("%Y-%m-%d")
    return legacy_date_dir(today)


# Keep old name for backward compat
get_date_folder = lambda date_str: get_output_dir(date_str=date_str)


def process_versions(output_folder: Path, target_angle: str | None, write_json: bool):
    """Process one or all angles (or legacy versions) in the output folder."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from version_utils import get_active_versions

    day_seed = int(hashlib.sha1(str(output_folder).encode()).hexdigest()[:8], 16)  # deterministic across processes
    versions_found = []

    # New layout: angle subdirectories with gita_verse.json
    angle_dirs = [d for d in sorted(output_folder.iterdir())
                  if d.is_dir() and (d / "gita_verse.json").exists()] if output_folder.is_dir() else []

    if angle_dirs:
        for idx, adir in enumerate(angle_dirs):
            angle_slug = adir.name
            if target_angle and angle_slug != target_angle:
                continue
            json_path = adir / "gita_verse.json"
            with open(json_path) as f:
                verse_data = json.load(f)
            result = generate_caption(verse_data, idx + 1, day_seed)
            versions_found.append((angle_slug, result, json_path, verse_data))
    else:
        # Flat angle-slugged files: gita_verse_{angle-slug}.json
        angle_files = sorted(output_folder.glob("gita_verse_*.json"))
        # Filter out legacy numbered files (handled below) — keep only non-numeric slugs
        slug_files = [f for f in angle_files if not f.stem.split("gita_verse_")[1].lstrip("v").isdigit()]

        if slug_files:
            for idx, json_path in enumerate(slug_files):
                angle_slug = json_path.stem[len("gita_verse_"):]  # e.g. "career-professional"
                if target_angle and angle_slug != target_angle:
                    continue
                with open(json_path) as f:
                    verse_data = json.load(f)
                result = generate_caption(verse_data, idx + 1, day_seed)
                versions_found.append((angle_slug, result, json_path, verse_data))
        else:
            # Legacy: version-numbered files (gita_verse_v1.json, etc.)
            active = get_active_versions(output_folder, fallback_max=13)
            for v in active:
                if target_angle:
                    try:
                        if v != int(target_angle):
                            continue
                    except ValueError:
                        continue
                json_path = output_folder / f"gita_verse_v{v}.json"
                if not json_path.exists():
                    continue
                with open(json_path) as f:
                    verse_data = json.load(f)
                result = generate_caption(verse_data, v, day_seed)
                versions_found.append((f"v{v}", result, json_path, verse_data))

    if not versions_found:
        print(f"No version/angle JSONs found in {output_folder}")
        sys.exit(1)

    # Display captions
    for v, result, json_path, verse_data in versions_found:
        print(f"\n{'='*60}")
        print(f"ANGLE: {v}")
        print(f"{'='*60}")
        print()
        print("CAPTION (copy-paste ready):")
        print("-" * 40)
        print(result["caption"])
        print("-" * 40)
        print()
        print(f"Pinned comment [{result['pinnedCommentType']}]: {result['pinnedComment']}")
        print(f"Hashtag set: {result['hashtagSet']}")
        print()
        poll = result["pollStory"]
        print(f"Poll Story: {poll['question']}")
        print(f"  A) {poll['optionA']}")
        print(f"  B) {poll['optionB']}")
        print()
        print("TikTok Caption:")
        print("-" * 40)
        print(result["tiktokCaption"])
        print("-" * 40)
        print()
        print(f"YouTube Title: {result['youtubeTitle']}")
        print(f"Alt Text: {result['altText']}")
        print()
        print("Carousel Caption:")
        print("-" * 40)
        print(result["carouselCaption"])
        print("-" * 40)
        print()

        # Write back into JSON if requested
        if write_json:
            verse_data["instagram"] = {
                "caption": result["caption"],
                "hashtags": result["hashtags"],
                "ctaIntent": result["ctaIntent"],
                "cta": result["cta"],
                "pinnedComment": result["pinnedComment"],
                "pinnedCommentType": result["pinnedCommentType"],
                "hashtagSet": result["hashtagSet"],
                "pollStory": result["pollStory"],
                "tiktokCaption": result["tiktokCaption"],
                "carouselCaption": result["carouselCaption"],
                "youtubeTitle": result["youtubeTitle"],
                "altText": result["altText"],
            }
            with open(json_path, "w") as f:
                json.dump(verse_data, f, indent=2, ensure_ascii=False)
            print(f"  Written to {json_path.name}")

    # Write all captions to a single markdown file for easy copy-paste
    captions_md = output_folder / "instagram-captions.md"
    with open(captions_md, "w") as f:
        f.write(f"# Instagram Captions — {output_folder.name}\n\n")
        for v, result, _, _ in versions_found:
            f.write(f"## {v}\n\n")
            f.write("### Caption\n```\n")
            f.write(result["caption"])
            f.write("\n```\n\n")
            f.write(f"### Pinned Comment [{result['pinnedCommentType']}]\n")
            f.write(f"`{result['pinnedComment']}`\n\n")
            f.write(f"### Hashtag Set\n{result['hashtagSet']}\n\n")
            poll = result["pollStory"]
            f.write("### Poll Story\n")
            f.write(f"**{poll['question']}**\n\n")
            f.write(f"A) {poll['optionA']}\n\n")
            f.write(f"B) {poll['optionB']}\n\n")
            f.write("### TikTok Caption\n```\n")
            f.write(result["tiktokCaption"])
            f.write("\n```\n\n")
            f.write(f"### YouTube Title\n`{result['youtubeTitle']}`\n\n")
            f.write(f"### Alt Text\n`{result['altText']}`\n\n")
            f.write("### Carousel Caption\n```\n")
            f.write(result["carouselCaption"])
            f.write("\n```\n\n")
            f.write("---\n\n")

    print(f"\nAll captions saved to: {captions_md}")


def main():
    parser = argparse.ArgumentParser(description="Generate Instagram captions for Gita Daily")
    parser.add_argument("--chapter", type=int, help="Chapter number")
    parser.add_argument("--verse", type=int, help="Verse number")
    parser.add_argument("--angle", type=str, help="Specific angle slug (e.g., career-professional)")
    parser.add_argument("--version", type=int, help="(Legacy) Specific version number (1-6)")
    parser.add_argument("--date", type=str, help="(Legacy) Date folder (YYYY-MM-DD)")
    parser.add_argument("--json", action="store_true", help="Write caption data into version JSONs")
    args = parser.parse_args()

    output_folder = get_output_dir(date_str=args.date, chapter=args.chapter, verse=args.verse)
    if not output_folder.exists():
        print(f"Output folder not found: {output_folder}")
        sys.exit(1)

    target = args.angle or (str(args.version) if args.version else None)
    process_versions(output_folder, target, args.json)


if __name__ == "__main__":
    main()
