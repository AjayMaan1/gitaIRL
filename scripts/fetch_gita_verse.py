#!/usr/bin/env python3
"""
Fetch today's Bhagavad Gita verse and produce enriched props JSON for Remotion.

Usage:
    python scripts/fetch_gita_verse.py                # fetch next sequential verse
    python scripts/fetch_gita_verse.py --chapter 2 --verse 47  # fetch specific verse
    python scripts/fetch_gita_verse.py --dry-run       # show what would be fetched without writing

Data source: vedicscriptures/bhagavad-gita GitHub dataset
    Primary:  https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/slok/...
    Chapter:  https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita/main/chapter/...

Output:
    output/latest_gita_verse.json   (always overwritten — Remotion reads this)
    output/YYYY-MM-DD/gita_verse.json (daily archive copy)
"""

import argparse
import json
import os
import re
import shutil
import sys
import urllib.request
from datetime import date, datetime
from pathlib import Path

# --- Paths ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"
TRACKER_PATH = DATA_DIR / "verse-tracker.json"
CHAPTER_META_PATH = DATA_DIR / "chapter-metadata.json"
LATEST_JSON_PATH = OUTPUT_DIR / "latest_gita_verse.json"

# --- API URLs ---
GITHUB_SLOK_URL = (
    "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita"
    "/main/slok/bhagavadgita_chapter_{ch}_slok_{sl}.json"
)
GITHUB_CHAPTER_URL = (
    "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita"
    "/main/chapter/bhagavadgita_chapter_{ch}.json"
)

# --- Special date overrides (month, day) -> (chapter, verse, reason) ---
SPECIAL_DATES = {
    (1, 1):   (2, 47, "New Year — duty without attachment"),
    (1, 14):  (8, 24, "Makar Sankranti — the bright path / Uttarayana"),
    (1, 26):  (2, 47, "Republic Day — duty without attachment"),
    (6, 21):  (6, 5,  "International Yoga Day — elevate yourself"),
}
# Gita Jayanti, Janmashtami, Dussehra, Diwali, Guru Purnima vary by year.
# Add them here with fixed dates or handle via a calendar lookup.

# --- Yoga path classification per chapter ---
YOGA_PATHS = {
    1: "Arjuna's Dilemma",
    2: "Jnana Yoga",
    3: "Karma Yoga",
    4: "Jnana Yoga",
    5: "Karma Yoga",
    6: "Dhyana Yoga",
    7: "Jnana Yoga",
    8: "Bhakti Yoga",
    9: "Bhakti Yoga",
    10: "Bhakti Yoga",
    11: "Bhakti Yoga",
    12: "Bhakti Yoga",
    13: "Jnana Yoga",
    14: "Jnana Yoga",
    15: "Jnana Yoga",
    16: "Karma Yoga",
    17: "Karma Yoga",
    18: "Moksha / Synthesis",
}

# --- Speaker map (Sanskrit -> English) ---
SPEAKER_MAP = {
    "धृतराष्ट्र": "Dhritarashtra",
    "सञ्जय": "Sanjaya",
    "अर्जुन": "Arjuna",
    "श्रीभगवान्": "Sri Krishna",
    "श्रीभगवान": "Sri Krishna",
}

# --- Verse ranges to skip (narrative/scene-setting, no spiritual teaching) ---
# Each tuple is (start_chapter, start_verse, end_chapter, end_verse) inclusive.
# Skipped during sequential traversal. CLI --chapter/--verse and SPECIAL_DATES bypass this.
SKIP_RANGES = [
    (1, 1, 2, 10),   # Ch1 battlefield narrative + Ch2 Arjuna's despair before Krishna teaches
    # (11, 9, 11, 14),  # Sanjaya describing the cosmic form (narrative)
    # (18, 74, 18, 78), # Sanjaya/Dhritarashtra conclusion (narrative frame)
]


def is_verse_skipped(ch: int, vs: int) -> bool:
    """Check if a verse falls within any skip range."""
    for start_ch, start_vs, end_ch, end_vs in SKIP_RANGES:
        if (start_ch, start_vs) <= (ch, vs) <= (end_ch, end_vs):
            return True
    return False


def fetch_json(url: str, retries: int = 3) -> dict:
    """Fetch JSON from a URL with exponential backoff retry."""
    req = urllib.request.Request(url, headers={"User-Agent": "gita-daily-pipeline/1.0"})
    import time as _time
    for attempt in range(retries):
        try:
            resp = urllib.request.urlopen(req, timeout=15)
            return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            wait = 2 ** (attempt + 1)
            if attempt < retries - 1:
                print(f"  [RETRY] Fetch failed ({e}), retrying in {wait}s...", file=sys.stderr)
                _time.sleep(wait)
            else:
                print(f"  [WARN] Failed to fetch {url} after {retries} attempts: {e}", file=sys.stderr)
    return {}


def load_tracker() -> dict:
    """Load the verse tracker state with file locking."""
    import fcntl
    with open(TRACKER_PATH) as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        data = json.load(f)
        fcntl.flock(f, fcntl.LOCK_UN)
    return data


def save_tracker(tracker: dict) -> None:
    """Save the verse tracker state with exclusive file lock (atomic write)."""
    import fcntl
    import tempfile
    tmp_fd, tmp_path = tempfile.mkstemp(dir=str(TRACKER_PATH.parent), suffix=".tmp")
    try:
        with os.fdopen(tmp_fd, "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            json.dump(tracker, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
            fcntl.flock(f, fcntl.LOCK_UN)
        os.replace(tmp_path, str(TRACKER_PATH))
    except Exception:
        os.unlink(tmp_path)
        raise


def load_chapter_metadata() -> dict:
    """Load cached chapter metadata."""
    with open(CHAPTER_META_PATH) as f:
        return json.load(f)


def get_next_verse(tracker: dict, chapters_meta: dict) -> tuple[int, int, bool]:
    """Determine the next verse to fetch. Returns (ch, vs, should_advance)."""
    ch = tracker["current_chapter"]
    vs = tracker["current_verse"]

    # Check for special date override
    today = date.today()
    key = (today.month, today.day)
    if key in SPECIAL_DATES:
        override_ch, override_vs, reason = SPECIAL_DATES[key]
        print(f"  [SPECIAL] {reason} — overriding to {override_ch}.{override_vs}")
        return override_ch, override_vs, False

    # If already run today, return current (don't advance)
    if tracker["last_run"] == today.isoformat():
        print(f"  [INFO] Already ran today, returning current: {ch}.{vs}")
        return ch, vs, False

    return ch, vs, True


def _increment_verse(tracker: dict, chapters_meta: dict) -> None:
    """Advance tracker by exactly one verse, handling chapter/cycle wraps."""
    ch = tracker["current_chapter"]
    vs = tracker["current_verse"]
    max_verses = int(chapters_meta[str(ch)]["verses_count"])
    if vs >= max_verses:
        if ch >= 18:
            tracker["current_chapter"] = 1
            tracker["current_verse"] = 1
            tracker["cycle"] += 1
            print(f"  [CYCLE] Completed cycle {tracker['cycle'] - 1}, starting cycle {tracker['cycle']}")
        else:
            tracker["current_chapter"] = ch + 1
            tracker["current_verse"] = 1
    else:
        tracker["current_verse"] = vs + 1


def advance_tracker(tracker: dict, chapters_meta: dict) -> None:
    """Advance the tracker to the next non-skipped verse."""
    ch = tracker["current_chapter"]
    vs = tracker["current_verse"]
    today = date.today().isoformat()

    # Record in history (keep last 30 entries)
    tracker["history"].append({"date": today, "chapter": ch, "verse": vs})
    tracker["history"] = tracker["history"][-30:]
    tracker["last_run"] = today

    # Advance one step
    _increment_verse(tracker, chapters_meta)

    # Skip over narrative ranges
    skipped_from = None
    while is_verse_skipped(tracker["current_chapter"], tracker["current_verse"]):
        if skipped_from is None:
            skipped_from = (tracker["current_chapter"], tracker["current_verse"])
        _increment_verse(tracker, chapters_meta)

    if skipped_from is not None:
        print(
            f"  [SKIP] Skipped narrative verses from BG {skipped_from[0]}.{skipped_from[1]}"
            f" to BG {tracker['current_chapter']}.{tracker['current_verse']}"
        )


def extract_translations(verse_data: dict) -> dict:
    """Extract key English translations from commentary fields."""
    translations = {}
    # English translations (et field)
    for key, label in [
        ("siva", "Swami Sivananda"),
        ("prabhu", "Swami Prabhupada"),
        ("purohit", "Shri Purohit Swami"),
        ("san", "Dr. S. Sankaranarayan"),
        ("adi", "Swami Adidevananda"),
        ("gambir", "Swami Gambirananda"),
        ("sankar", "Sri Shankaracharya"),
        ("raman", "Sri Ramanuja"),
        ("abhinav", "Sri Abhinavagupta"),
    ]:
        commentary = verse_data.get(key, {})
        if commentary.get("et"):
            translations[label] = commentary["et"].strip()
    return translations


def extract_commentaries(verse_data: dict) -> dict:
    """Extract all available commentaries organized by type."""
    commentaries = {
        "english_translations": {},
        "english_commentaries": {},
        "hindi_translations": {},
        "hindi_commentaries": {},
        "sanskrit_commentaries": {},
    }

    field_map = {
        "et": "english_translations",
        "ec": "english_commentaries",
        "ht": "hindi_translations",
        "hc": "hindi_commentaries",
        "sc": "sanskrit_commentaries",
    }

    for key in verse_data:
        val = verse_data[key]
        if isinstance(val, dict) and "author" in val:
            author = val["author"]
            for field_key, category in field_map.items():
                if val.get(field_key):
                    commentaries[category][author] = val[field_key].strip()

    return commentaries


def _pick_hindi_meaning(commentaries: dict) -> str:
    """Pick the best Hindi translation from available commentaries."""
    hindi = commentaries.get("hindi_translations", {})
    # Prefer concise translators in order
    for author in ["Swami Tejomayananda", "Swami Ramsukhdas", "Sri Shankaracharya"]:
        if author in hindi:
            text = hindi[author].strip()
            text = re.sub(r"^।।[\d.]+।।\s*", "", text)
            return text
    # Fallback to first available
    if hindi:
        text = next(iter(hindi.values())).strip()
        text = re.sub(r"^।।[\d.]+।।\s*", "", text)
        return text
    return ""


def build_props(verse_data: dict, chapter_data: dict, ch: int, vs: int) -> dict:
    """Build the enriched props JSON for Remotion."""
    today = date.today().isoformat()
    speaker_sanskrit = verse_data.get("speaker", "")
    speaker_english = SPEAKER_MAP.get(speaker_sanskrit, speaker_sanskrit)

    # Parse Sanskrit lines from slok field
    slok_text = verse_data.get("slok", "")
    # Split on newlines, filter out empty and speaker attribution lines
    raw_lines = [line.strip() for line in slok_text.split("\n") if line.strip()]
    # Remove the "X uvaca |" attribution line if present
    sanskrit_lines = [
        line for line in raw_lines
        if not line.endswith("उवाच |") and not line.endswith("उवाच।")
    ]
    # If filtering removed everything, keep all lines
    if not sanskrit_lines:
        sanskrit_lines = raw_lines

    translations = extract_translations(verse_data)
    commentaries = extract_commentaries(verse_data)

    yoga_path = YOGA_PATHS.get(ch, "")

    props = {
        "_id": f"BG{ch}.{vs}",
        "chapter": ch,
        "verse": vs,
        "chapterName": chapter_data.get("name", ""),
        "chapterNameEnglish": chapter_data.get("translation", ""),
        "chapterMeaning": chapter_data.get("meaning_en", ""),
        "chapterSummary": chapter_data.get("summary_en", ""),
        "yogaPath": yoga_path,
        "speaker": speaker_english,
        "speakerSanskrit": speaker_sanskrit,
        "date": today,
        "sanskritLines": sanskrit_lines,
        "transliteration": verse_data.get("transliteration", ""),
        "hindiMeaning": _pick_hindi_meaning(commentaries),

        # --- Fields to be filled by /daily-verse skill ---
        "hookQuestion": "",
        "overallSummary": "",
        "takeaway": "",
        "dailyLifeExample": "",
        "applyToday": "",
        "applyTodayContext": "",
        "applyTodayEmphasis": "",
        "stanzas": [
            {
                "id": "s1",
                "label": "The Teaching",
                "sanskritLines": sanskrit_lines,
                "simplifiedEnglish": ""
            }
        ],
        "structuralArc": None,
        "imageSet": [
            "library/krishna/charioteer-1.png",
            "library/krishna/flute-sunset.png",
            "library/scenes/kurukshetra-battlefield.png"
        ],
        "theme": "saffron",

        # --- Reel flow (overridden by /daily-verse skill) ---
        "reelFlow": [
            {"type": "hook", "durationSeconds": 3},
            {"type": "sanskrit", "durationSeconds": 3},
            {"type": "english"},
            {"type": "dailyLife", "durationSeconds": 5},
            {"type": "applyToday", "durationSeconds": 4},
            {"type": "outro", "durationSeconds": 3},
        ],

        # --- Reference data ---
        "translations": translations,
        "commentaries": commentaries,
        "commentaryHighlight": None,

        # --- Raw API data for research ---
        "raw": {
            "slok": verse_data.get("slok", ""),
            "transliteration": verse_data.get("transliteration", ""),
            "speaker": speaker_sanskrit,
        },
    }

    # Default image set based on speaker — only include files that actually exist
    default_candidates = {
        "Sri Krishna": [
            "library/krishna/charioteer-1.png",
            "library/krishna/flute-sunset.png",
            "library/scenes/kurukshetra-battlefield.png",
        ],
        "Arjuna": [
            "library/arjuna/warrior-bow-1.png",
            "library/arjuna/conflicted-despair.png",
            "library/scenes/kurukshetra-battlefield.png",
        ],
        "Sanjaya": [
            "library/sanjaya/sanjaya-narrating-1.png",
            "library/sanjaya/sanjaya-narrating-2.png",
            "library/scenes/kurukshetra-battlefield.png",
        ],
        "Dhritarashtra": [
            "library/dhritarashtra/blind-king-1.png",
            "library/dhritarashtra/blind-king-2.png",
            "library/scenes/kurukshetra-battlefield.png",
        ],
    }
    candidates = default_candidates.get(speaker_english, default_candidates["Sri Krishna"])
    public_dir = PROJECT_ROOT / "remotion-template" / "public"
    validated = [img for img in candidates if (public_dir / img).exists()]
    if not validated:
        # Fallback: find any image in the library
        for folder in ["krishna", "arjuna", "scenes"]:
            folder_path = PROJECT_ROOT / "library" / folder
            if folder_path.exists():
                images = list(folder_path.glob("*.png")) + list(folder_path.glob("*.jpg"))
                if images:
                    validated.append(f"library/{folder}/{images[0].name}")
                    if len(validated) >= 3:
                        break
    props["imageSet"] = validated if validated else candidates

    return props


def main():
    parser = argparse.ArgumentParser(description="Fetch today's Bhagavad Gita verse")
    parser.add_argument("--chapter", type=int, help="Override: fetch specific chapter")
    parser.add_argument("--verse", type=int, help="Override: fetch specific verse")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be fetched without writing")
    args = parser.parse_args()

    # Load state
    tracker = load_tracker()
    chapters_meta = load_chapter_metadata()

    # Determine which verse to fetch
    should_advance = True
    if args.chapter and args.verse:
        ch, vs = args.chapter, args.verse
        should_advance = False
        print(f"[OVERRIDE] Fetching BG {ch}.{vs}")
    else:
        ch, vs, should_advance = get_next_verse(tracker, chapters_meta)
        print(f"[FETCH] Today's verse: BG {ch}.{vs}")

    if args.dry_run:
        print(f"  Would fetch: chapter {ch}, verse {vs}")
        print(f"  Chapter: {chapters_meta[str(ch)]['translation']}")
        return

    # Fetch verse data from GitHub
    print(f"  Fetching verse from GitHub...")
    verse_url = GITHUB_SLOK_URL.format(ch=ch, sl=vs)
    verse_data = fetch_json(verse_url)
    if not verse_data:
        print(f"  [ERROR] Could not fetch verse {ch}.{vs}", file=sys.stderr)
        sys.exit(1)

    # Get chapter metadata
    chapter_data = chapters_meta.get(str(ch), {})

    # Build enriched props
    props = build_props(verse_data, chapter_data, ch, vs)

    # Create today's output directory
    today_str = date.today().strftime("%Y-%m-%d")
    today_dir = OUTPUT_DIR / today_str
    today_dir.mkdir(parents=True, exist_ok=True)

    # Write output files
    with open(LATEST_JSON_PATH, "w") as f:
        json.dump(props, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"  Written: {LATEST_JSON_PATH}")

    daily_path = today_dir / "gita_verse.json"
    shutil.copy2(LATEST_JSON_PATH, daily_path)
    print(f"  Copied:  {daily_path}")

    # Advance tracker (only if this is a fresh sequential run)
    if should_advance:
        advance_tracker(tracker, chapters_meta)
        save_tracker(tracker)
        next_ch = tracker["current_chapter"]
        next_vs = tracker["current_verse"]
        print(f"  Tracker advanced: next verse is BG {next_ch}.{next_vs}")
    else:
        print(f"  Tracker not advanced (override or already ran today)")

    # Summary
    print(f"\n{'='*60}")
    print(f"  BG {ch}.{vs} — {chapter_data.get('translation', '')}")
    print(f"  Speaker: {props['speaker']}")
    print(f"  Yoga Path: {props['yogaPath']}")
    print(f"  Sanskrit: {props['sanskritLines'][0][:60]}...")
    translations = props["translations"]
    if translations:
        first_author = next(iter(translations))
        first_trans = translations[first_author]
        print(f"  {first_author}: {first_trans[:80]}...")
    print(f"  Commentaries available: {sum(len(v) for v in props['commentaries'].values())}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
