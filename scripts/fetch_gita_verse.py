#!/usr/bin/env python3
"""
Fetch today's Bhagavad Gita verse and produce enriched props JSON for Remotion.

Usage:
    python scripts/fetch_gita_verse.py                # fetch next sequential verse (advances tracker)
    python scripts/fetch_gita_verse.py --chapter 2 --verse 47  # fetch specific verse (no tracker change)
    python scripts/fetch_gita_verse.py --no-advance   # fetch next verse but leave tracker untouched (pipeline mode)
    python scripts/fetch_gita_verse.py --commit-tracker --chapter 2 --verse 47  # advance tracker past this unit
    python scripts/fetch_gita_verse.py --dry-run       # show what would be fetched without writing

Offline / tests: set GITA_DATASET_DIR to a directory containing
    slok/bhagavadgita_chapter_{ch}_slok_{sl}.json

Schema v2 (see DESIGN-FIDELITY-PHASE1.md): writes the base verse JSON to
    output/{chapter}/{verse}/gita_verse.json   (scripture layer, identity, sources)
    output/latest_gita_verse.json              (pointer copy)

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verse_context import (  # noqa: E402
    SCHEMA_VERSION,
    classify_speaker,
    save_base,
    source_hash,
    split_sanskrit,
    unit_for,
    unit_last_verse,
    update_state,
    verse_id,
)

# --- Paths ---
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
from output_paths import OUTPUT_DIR, LATEST_VERSE_FILE as LATEST_JSON_PATH  # noqa: E402
TRACKER_PATH = Path(os.environ.get("GITA_TRACKER_PATH", DATA_DIR / "verse-tracker.json"))
CHAPTER_META_PATH = DATA_DIR / "chapter-metadata.json"

# --- API URLs ---
GITHUB_SLOK_URL = (
    "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita"
    "/main/slok/bhagavadgita_chapter_{ch}_slok_{sl}.json"
)
GITHUB_CHAPTER_URL = (
    "https://raw.githubusercontent.com/vedicscriptures/bhagavad-gita"
    "/main/chapter/bhagavadgita_chapter_{ch}.json"
)

# --- Special date overrides come from scripts/data/special-dates.json (WP-A) ---
SPECIAL_DATES_PATH = DATA_DIR / "special-dates.json"


def special_date_override(today: date):
    """Return (chapter, verse, reason) for today, or None."""
    if not SPECIAL_DATES_PATH.exists():
        return None
    with open(SPECIAL_DATES_PATH) as f:
        data = json.load(f)
    entry = data.get("dates", {}).get(today.isoformat()) or data.get("recurring", {}).get(today.strftime("%m-%d"))
    if not entry:
        return None
    ch, vs = int(entry["verse"][2:].split(".")[0]), int(entry["verse"].split(".")[1])
    return ch, vs, entry.get("reason", "")


# --- Path tag per chapter (ṣaṭka: Karma 1–6, Bhakti 7–12, Jnana 13–18; Ch 6 keeps its own name) ---
# Display labels always use the chapter's real name (chapterNameEnglish). This tag only feeds
# hashtag sets and hook-type maps, which know "Karma Yoga" / "Bhakti Yoga" / "Jnana Yoga" / "Dhyana Yoga".
def yoga_path_for(ch: int) -> str:
    if ch == 1:
        return "Arjuna's Dilemma"
    if ch == 6:
        return "Dhyana Yoga"
    if ch <= 6:
        return "Karma Yoga"
    if ch <= 12:
        return "Bhakti Yoga"
    return "Jnana Yoga"


YOGA_PATHS = {ch: yoga_path_for(ch) for ch in range(1, 19)}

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
    """Fetch JSON from a URL with exponential backoff retry.

    If GITA_DATASET_DIR is set, the file is read from that local mirror instead
    (offline runs, tests, and air-gapped review).
    """
    local_root = os.environ.get("GITA_DATASET_DIR")
    if local_root:
        rel = url.split("/main/", 1)[1] if "/main/" in url else url.rsplit("/", 1)[-1]
        local = Path(local_root) / rel
        if local.exists():
            with open(local) as f:
                return json.load(f)
        if not os.environ.get("GITA_DATASET_QUIET"):
            print(f"  [WARN] Local dataset file missing: {local}", file=sys.stderr)
        return {}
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
    override = special_date_override(today)
    if override:
        override_ch, override_vs, reason = override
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


REGISTRY_PATH = DATA_DIR / "source-registry.json"


def load_registry() -> dict:
    with open(REGISTRY_PATH) as f:
        return json.load(f)


def _strip_verse_prefix(text: str) -> str:
    """Translators often prefix '2.47 ' or '।।2.47।।' to their text."""
    text = re.sub(r"^\s*(?:।।|\|\|)?\s*\d{1,2}\.\d{1,3}\s*(?:।।|\|\|)?\s*[-–:]?\s*", "", text or "")
    return text.strip()


def extract_sources(verse_data: dict) -> dict:
    """
    Organise every dataset entry by KIND using scripts/data/source-registry.json.

    verseTranslations   : 'et' of translator entries (what the verse says in English)
    bhashyaTranslations : 'et' of acharya entries (English rendering of their commentary)
    englishCommentaries : 'ec'
    sanskritCommentaries: 'sc'
    hindiTranslations   : 'ht'
    hindiCommentaries   : 'hc'
    """
    reg = load_registry()
    out = {
        "verseTranslations": [],
        "bhashyaTranslations": [],
        "englishCommentaries": [],
        "sanskritCommentaries": [],
        "hindiTranslations": [],
        "hindiCommentaries": [],
    }
    for key, val in verse_data.items():
        if not isinstance(val, dict) or "author" not in val:
            continue
        meta = reg.get(key, {"author": val["author"], "tradition": "unknown", "kind": "commentary"})
        entry_base = {"key": key, "author": meta.get("author", val["author"]), "tradition": meta.get("tradition", "unknown")}
        if val.get("et"):
            bucket = "bhashyaTranslations" if meta.get("kind") == "bhashya" else "verseTranslations"
            out[bucket].append({**entry_base, "text": _strip_verse_prefix(val["et"])})
        if val.get("ec"):
            out["englishCommentaries"].append({**entry_base, "text": val["ec"].strip()})
        if val.get("sc"):
            out["sanskritCommentaries"].append({**entry_base, "text": val["sc"].strip()})
        if val.get("ht"):
            out["hindiTranslations"].append({**entry_base, "text": _strip_verse_prefix(val["ht"])})
        if val.get("hc"):
            out["hindiCommentaries"].append({**entry_base, "text": val["hc"].strip()})
    return out


def select_literal_translation(sources: dict) -> dict:
    """Deterministic, credited, verbatim translation shown under the Devanagari."""
    reg = load_registry()
    priority = reg.get("literalTranslationPriority", ["gambir", "siva", "san", "adi", "purohit"])
    by_key = {t["key"]: t for t in sources.get("verseTranslations", [])}
    for key in priority:
        t = by_key.get(key)
        if t and t.get("text"):
            return {"text": t["text"], "author": t["author"], "sourceKey": key, "tradition": t["tradition"]}
    for t in sources.get("verseTranslations", []):
        if t.get("text"):
            return {"text": t["text"], "author": t["author"], "sourceKey": t["key"], "tradition": t["tradition"]}
    return {"text": "", "author": "", "sourceKey": "", "tradition": ""}


# ── Legacy views (kept so older scripts/Remotion props keep working) ──────────

def extract_translations(verse_data: dict) -> dict:
    """Legacy flat {author: text} of verse translations (no bhashyas mixed in)."""
    return {t["author"]: t["text"] for t in extract_sources(verse_data)["verseTranslations"]}


def extract_commentaries(verse_data: dict) -> dict:
    """Legacy nested view. bhashya 'et' now lives under english_commentaries with a marker."""
    src = extract_sources(verse_data)
    return {
        "english_translations": {t["author"]: t["text"] for t in src["verseTranslations"]},
        "english_commentaries": {
            **{t["author"]: t["text"] for t in src["englishCommentaries"]},
            **{f"{t['author']} (bhashya)": t["text"] for t in src["bhashyaTranslations"]},
        },
        "hindi_translations": {t["author"]: t["text"] for t in src["hindiTranslations"]},
        "hindi_commentaries": {t["author"]: t["text"] for t in src["hindiCommentaries"]},
        "sanskrit_commentaries": {t["author"]: t["text"] for t in src["sanskritCommentaries"]},
    }


def _pick_hindi_meaning(commentaries: dict) -> str:
    """Pick the best Hindi translation from available commentaries."""
    hindi = commentaries.get("hindi_translations", {})
    for author in ["Swami Tejomayananda", "Swami Ramsukhdas", "Sri Shankaracharya"]:
        if author in hindi:
            return _strip_verse_prefix(hindi[author])
    if hindi:
        return _strip_verse_prefix(next(iter(hindi.values())))
    return ""


def fetch_verse_raw(ch: int, vs: int) -> dict:
    return fetch_json(GITHUB_SLOK_URL.format(ch=ch, sl=vs))


def build_context(ch: int, vs: int, chapters_meta: dict, span: int = 2) -> dict:
    """Fetch ±span neighbouring verses (same chapter only) for interpretation context."""
    max_vs = int(chapters_meta.get(str(ch), {}).get("verses_count", 999))
    ctx = {"previous": [], "next": []}
    for offset in range(-span, span + 1):
        if offset == 0:
            continue
        n = vs + offset
        if n < 1 or n > max_vs:
            continue
        raw = fetch_verse_raw(ch, n)
        if not raw:
            continue
        _, lines = split_sanskrit(raw.get("slok", ""))
        lit = select_literal_translation(extract_sources(raw))
        item = {"id": verse_id(ch, n), "speaker": classify_speaker(raw.get("speaker", ""), verse_id(ch, n))["speaker"],
                "sanskritLines": lines, "literalTranslation": lit.get("text", "")}
        (ctx["previous"] if offset < 0 else ctx["next"]).append(item)
    return ctx


def build_props(verse_data: dict, chapter_data: dict, ch: int, vs: int,
                chapters_meta: dict = None, unit_raw: dict = None, with_context: bool = True) -> dict:
    """Build the schema-v2 base verse JSON (scripture layer + identity)."""
    today = date.today().isoformat()
    vid = verse_id(ch, vs)
    speaker_sanskrit = verse_data.get("speaker", "")
    spk = classify_speaker(speaker_sanskrit, vid)

    attribution, sanskrit_lines = split_sanskrit(verse_data.get("slok", ""))
    if not sanskrit_lines:
        sanskrit_lines = [ln.strip() for ln in verse_data.get("slok", "").split("\n") if ln.strip()]

    # Multi-verse unit: concatenate Sanskrit and literal translations of all members
    unit = unit_for(vid)
    unit_members = unit["unit"]
    unit_raw = unit_raw or {}
    unit_sanskrit = list(sanskrit_lines)
    unit_literal_parts = []
    sources = extract_sources(verse_data)
    literal = select_literal_translation(sources)
    if literal.get("text"):
        unit_literal_parts.append(literal["text"])
    for member in unit_members:
        if member == vid:
            continue
        raw = unit_raw.get(member)
        if not raw:
            continue
        _, m_lines = split_sanskrit(raw.get("slok", ""))
        unit_sanskrit.extend(m_lines)
        m_lit = select_literal_translation(extract_sources(raw))
        if m_lit.get("text"):
            unit_literal_parts.append(m_lit["text"])
    if len(unit_members) > 1:
        sanskrit_lines = unit_sanskrit
        literal = dict(literal)
        literal["text"] = " ".join(unit_literal_parts)
        # Pool the sources of every unit member: the bhashya on 6.35 belongs to the 6.33–35 unit
        for member in unit_members[1:]:
            raw = unit_raw.get(member)
            if not raw:
                continue
            m_src = extract_sources(raw)
            for kind, entries in m_src.items():
                existing = {e["key"]: e for e in sources[kind]}
                for e in entries:
                    if e["key"] in existing:
                        existing[e["key"]]["text"] = f"{existing[e['key']]['text']}\n[{member}] {e['text']}"
                    else:
                        sources[kind].append({**e, "text": f"[{member}] {e['text']}"})

    translations = extract_translations(verse_data)
    commentaries = extract_commentaries(verse_data)
    yoga_path = YOGA_PATHS.get(ch, "")

    props = {
        "schemaVersion": SCHEMA_VERSION,
        "_id": vid,
        "chapter": ch,
        "verse": vs,
        "verseRef": {
            "id": vid,
            "unit": unit_members,
            "unitLabel": unit["label"],
            "numberingScheme": "vedicscriptures-701",
            # Chapter 13 has 35 verses in this dataset (Arjuna's opening verse counted); Shankara,
            # Gambhirananda and Sivananda editions number 34. Display: dataset number + "(13.27 in some editions)".
            "altNumbering": ({"scheme": "34-verse editions", "label": f"13.{vs - 1}",
                              "display": f"13.{vs} (13.{vs - 1} in some editions)"} if ch == 13 and vs >= 2 else None),
        },
        "chapterName": chapter_data.get("name", ""),
        "chapterNameEnglish": chapter_data.get("translation", ""),
        "chapterMeaning": chapter_data.get("meaning_en", ""),
        "chapterSummary": chapter_data.get("summary_en", ""),
        "shatka": "Karma (1–6)" if ch <= 6 else "Bhakti (7–12)" if ch <= 12 else "Jnana (13–18)",
        "yogaPath": yoga_path,
        "speaker": spk["speaker"],
        "speakerSanskrit": speaker_sanskrit,
        "speakerRole": spk["speakerRole"],
        "verseMode": spk["verseMode"],
        "answeredIn": spk["answeredIn"],
        "date": today,
        "sanskritLines": sanskrit_lines,
        "attributionLine": attribution,
        "transliteration": verse_data.get("transliteration", ""),
        "hindiMeaning": _pick_hindi_meaning(commentaries),
        "literalTranslation": literal,
        "sources": sources,
        "context": build_context(ch, vs, chapters_meta or {}) if with_context else {"previous": [], "next": []},

        # --- Content fields, filled by generation ---
        "hookQuestion": "",
        "overallSummary": "",
        "takeaway": "",
        "dailyLifeExample": "",
        "applyToday": "",
        "applyTodayContext": "",
        "applyTodayEmphasis": "",
        "captionExpansion": "",
        "stanzas": [
            {"id": "s1", "label": "The Teaching", "sanskritLines": sanskrit_lines, "simplifiedEnglish": ""}
        ],
        "structuralArc": None,
        "imageSet": [],
        "theme": "saffron",
        "reelFlow": [
            {"type": "hook", "durationSeconds": 3},
            {"type": "english"},
            {"type": "applyToday", "durationSeconds": 4},
        ],

        # --- Legacy reference views ---
        "translations": translations,
        "commentaries": commentaries,
        "commentaryHighlight": None,
        "raw": {
            "slok": verse_data.get("slok", ""),
            "transliteration": verse_data.get("transliteration", ""),
            "speaker": speaker_sanskrit,
        },
        "lockedMeaning": {},
        "fidelity": {"state": "unlocked", "humanApproval": None},
    }
    props["sourceHash"] = source_hash(props)

    # Default image set based on speaker — only include files that actually exist
    default_candidates = {
        "Sri Krishna": [
            "library/krishna/krishna-arjuna-chariot-counsel-1.jpeg",
            "library/krishna/serene-teacher-battlefield-1.jpeg",
            "library/scenes/battlefield-1.jpeg",
        ],
        "Arjuna": [
            "library/arjuna/arjuna-contemplation-battlefield-1.jpeg",
            "library/arjuna/arjuna-warrior-resolved-1.jpeg",
            "library/scenes/battlefield-1.jpeg",
        ],
        "Sanjaya": ["library/scenes/battlefield-1.jpeg", "library/scenes/temple-1.jpeg"],
        "Dhritarashtra": ["library/scenes/battlefield-1.jpeg", "library/scenes/temple-1.jpeg"],
    }
    candidates = default_candidates.get(spk["speaker"], default_candidates["Sri Krishna"])
    public_dir = PROJECT_ROOT / "remotion-template" / "public"
    validated = [img for img in candidates if (public_dir / img).exists() or (PROJECT_ROOT / img).exists()]
    props["imageSet"] = validated if validated else candidates
    return props


def advance_tracker_past_unit(tracker: dict, chapters_meta: dict, ch: int, vs: int) -> None:
    """Record (ch, vs) in history and move the tracker to the first non-skipped verse after its unit."""
    today = date.today().isoformat()
    tracker["history"].append({"date": today, "chapter": ch, "verse": vs})
    tracker["history"] = tracker["history"][-30:]
    tracker["last_run"] = today
    last_ch, last_vs = unit_last_verse(verse_id(ch, vs))
    tracker["current_chapter"], tracker["current_verse"] = last_ch, last_vs
    _increment_verse(tracker, chapters_meta)
    while is_verse_skipped(tracker["current_chapter"], tracker["current_verse"]):
        _increment_verse(tracker, chapters_meta)


def main():
    parser = argparse.ArgumentParser(description="Fetch a Bhagavad Gita verse into the schema-v2 base JSON")
    parser.add_argument("--chapter", type=int, help="Override: fetch specific chapter")
    parser.add_argument("--verse", type=int, help="Override: fetch specific verse")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be fetched without writing")
    parser.add_argument("--no-advance", action="store_true",
                        help="Do not touch the tracker (pipeline mode; commit later with --commit-tracker)")
    parser.add_argument("--commit-tracker", action="store_true",
                        help="Only advance the tracker past the given --chapter/--verse unit, then exit")
    parser.add_argument("--no-context", action="store_true", help="Skip fetching ±2 context verses")
    args = parser.parse_args()

    tracker = load_tracker()
    chapters_meta = load_chapter_metadata()

    if args.commit_tracker:
        if not (args.chapter and args.verse):
            print("[ERROR] --commit-tracker requires --chapter and --verse", file=sys.stderr)
            sys.exit(2)
        advance_tracker_past_unit(tracker, chapters_meta, args.chapter, args.verse)
        save_tracker(tracker)
        print(f"  Tracker committed: next verse is BG {tracker['current_chapter']}.{tracker['current_verse']}")
        return

    should_advance = True
    if args.chapter and args.verse:
        ch, vs = args.chapter, args.verse
        should_advance = False
        print(f"[OVERRIDE] Fetching BG {ch}.{vs}")
    else:
        ch, vs, should_advance = get_next_verse(tracker, chapters_meta)
        print(f"[FETCH] Today's verse: BG {ch}.{vs}")
    if args.no_advance:
        should_advance = False

    # Units: always work on the first verse of the unit
    unit = unit_for(verse_id(ch, vs))
    if unit["unit"][0] != verse_id(ch, vs):
        first = unit["unit"][0]
        print(f"  [UNIT] BG {ch}.{vs} belongs to unit {unit['label']}; using {first} as the unit head")
        ch, vs = int(first[2:].split(".")[0]), int(first.split(".")[1])

    if args.dry_run:
        print(f"  Would fetch: chapter {ch}, verse {vs} (unit {unit['label']})")
        print(f"  Chapter: {chapters_meta[str(ch)]['translation']}")
        return

    print(f"  Fetching verse...")
    verse_data = fetch_verse_raw(ch, vs)
    if not verse_data:
        print(f"  [ERROR] Could not fetch verse {ch}.{vs}", file=sys.stderr)
        sys.exit(1)
    unit_raw = {}
    for member in unit["unit"][1:]:
        m_ch, m_vs = int(member[2:].split(".")[0]), int(member.split(".")[1])
        raw = fetch_verse_raw(m_ch, m_vs)
        if not raw:
            print(f"  [ERROR] Could not fetch unit member {member}", file=sys.stderr)
            sys.exit(1)
        unit_raw[member] = raw

    chapter_data = chapters_meta.get(str(ch), {})
    props = build_props(verse_data, chapter_data, ch, vs, chapters_meta, unit_raw, with_context=not args.no_context)
    sd = special_date_override(date.today())
    if sd and (sd[0], sd[1]) == (ch, vs) and not (args.chapter and args.verse):
        props["specialDate"] = {"date": date.today().isoformat(), "reason": sd[2]}

    # Write base JSON (schema v2) + pointer copy
    base_path = save_base(ch, vs, props)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(LATEST_JSON_PATH, "w") as f:
        json.dump(props, f, ensure_ascii=False, indent=2)
        f.write("\n")
    update_state(ch, vs, "fetch", "ok", sourceHash=props["sourceHash"])
    print(f"  Written: {base_path}")
    print(f"  Pointer: {LATEST_JSON_PATH}")

    if should_advance:
        advance_tracker_past_unit(tracker, chapters_meta, ch, vs)
        save_tracker(tracker)
        print(f"  Tracker advanced: next verse is BG {tracker['current_chapter']}.{tracker['current_verse']}")
    else:
        print(f"  Tracker not advanced (override, --no-advance, or already ran today)")

    print(f"\n{'='*60}")
    print(f"  {props['_id']} ({props['verseRef']['unitLabel']}) — {chapter_data.get('translation', '')}")
    print(f"  Speaker: {props['speaker']} ({props['speakerRole']}, mode={props['verseMode']})")
    print(f"  Literal: {props['literalTranslation']['author']}: {props['literalTranslation']['text'][:80]}...")
    print(f"  Sanskrit: {props['sanskritLines'][0][:60] if props['sanskritLines'] else ''}...")
    src = props["sources"]
    print(f"  Sources: {len(src['verseTranslations'])} translations, {len(src['bhashyaTranslations'])} bhashyas, "
          f"{len(src['englishCommentaries'])} English commentaries, {len(src['sanskritCommentaries'])} Sanskrit commentaries")
    print(f"{'='*60}")
    # Machine-readable last line for the orchestrator
    print(json.dumps({"verseRef": props["_id"], "chapter": ch, "verse": vs, "sourceHash": props["sourceHash"]}))


if __name__ == "__main__":
    main()
