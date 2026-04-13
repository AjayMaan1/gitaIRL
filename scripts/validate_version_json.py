#!/usr/bin/env python3
"""
Structural validation for Gita Daily version JSONs.

Checks field presence, types, and array lengths BEFORE any processing
scripts run. Catches malformed output from /daily-verse early so
qa_content.py and downstream scripts don't crash on bad data.

Usage:
    python3 scripts/validate_version_json.py                # today's versions
    python3 scripts/validate_version_json.py --date 2026-04-11
    python3 scripts/validate_version_json.py --file output/latest_gita_verse.json
    python3 scripts/validate_version_json.py --strict       # treat warnings as errors
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

# ── Schema definition ─────────────────────────────────────────────────────

# (field, type, required, description)
FIELD_SCHEMA = [
    ("_id",                  str,   True,  "Verse ID (e.g. BG2.47)"),
    ("chapter",              int,   True,  "Chapter number"),
    ("verse",                int,   True,  "Verse number"),
    ("date",                 str,   True,  "ISO date string"),
    ("sanskritLines",        list,  True,  "Sanskrit verse lines"),
    ("translations",         dict,  True,  "Translator -> text map"),
    ("theme",                str,   True,  "Color theme key"),
    ("reelFlow",             list,  True,  "Slide sequence for the reel"),
    ("stanzas",              list,  True,  "Stanza breakdowns"),
    ("overallSummary",       str,   True,  "English summary of the verse"),
    ("hookQuestion",         str,   True,  "Hook text for the reel"),
    ("takeaway",             str,   True,  "Takeaway / outro text"),
    ("dailyLifeExample",     str,   True,  "Daily life story"),
    ("applyToday",           str,   True,  "One-line action step"),
    ("applyTodayContext",    str,   False, "Apply today context/lead-in"),
    ("applyTodayEmphasis",   str,   False, "Apply today emphasis/key phrase"),
    ("commentaryHighlight",  dict,  True,  "Commentary with author + text"),
    ("imageSet",             list,  True,  "Image paths for each slide"),
    ("chapterName",          str,   False, "Sanskrit chapter name"),
    ("chapterNameEnglish",   str,   False, "English chapter name"),
    ("chapterMeaning",       str,   False, "Chapter meaning"),
    ("yogaPath",             str,   False, "Yoga path classification"),
    ("speaker",              str,   False, "Verse speaker"),
    ("transliteration",      str,   False, "IAST transliteration"),
    ("reelStructure",        str,   False, "Reel structure type"),
    ("activeStrategy",       str,   False, "Active hook strategy"),
    ("hookVariations",       list,  False, "Hook variation objects"),
    ("punchline",            str,   False, "Punchline text (v6)"),
    ("setup",                str,   False, "Setup scenario (v6)"),
    ("hookShort",            str,   False, "Short hook (v6)"),
]

# Stanza required sub-fields
STANZA_FIELDS = ["id", "label", "sanskritLines", "simplifiedEnglish"]

# Valid reelFlow slide types
VALID_SLIDE_TYPES = {
    "hook", "sanskrit", "english", "dailyLife", "applyToday",
    "commentary", "outro", "punchline", "setup", "verseStamp",
}

# Commentary required sub-fields
COMMENTARY_FIELDS = ["author", "text"]

# Hook variation required sub-fields
HOOK_VAR_FIELDS = ["strategy"]


# ── Validation ────────────────────────────────────────────────────────────

def validate(data: dict, label: str = "") -> tuple[list[str], list[str]]:
    """Validate a single version JSON. Returns (errors, warnings)."""
    errors = []
    warnings = []
    prefix = f"{label} " if label else ""

    # Field presence and types
    for field, expected_type, required, desc in FIELD_SCHEMA:
        val = data.get(field)
        if val is None:
            if required:
                errors.append(f"{prefix}{field}: MISSING ({desc})")
            continue
        if not isinstance(val, expected_type):
            errors.append(
                f"{prefix}{field}: expected {expected_type.__name__}, "
                f"got {type(val).__name__}"
            )

    # Non-empty string fields
    for field in ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyToday"]:
        val = data.get(field)
        if isinstance(val, str) and not val.strip():
            errors.append(f"{prefix}{field}: present but empty")

    # sanskritLines: at least 1 entry
    sl = data.get("sanskritLines")
    if isinstance(sl, list):
        if len(sl) == 0:
            errors.append(f"{prefix}sanskritLines: empty array")
        elif not all(isinstance(s, str) for s in sl):
            errors.append(f"{prefix}sanskritLines: contains non-string entries")

    # translations: at least 1 entry
    tr = data.get("translations")
    if isinstance(tr, dict) and len(tr) == 0:
        errors.append(f"{prefix}translations: empty dict")

    # stanzas: validate sub-fields
    stanzas = data.get("stanzas")
    if isinstance(stanzas, list):
        if len(stanzas) == 0:
            errors.append(f"{prefix}stanzas: empty array")
        for i, stanza in enumerate(stanzas):
            if not isinstance(stanza, dict):
                errors.append(f"{prefix}stanzas[{i}]: not an object")
                continue
            for sf in STANZA_FIELDS:
                if sf not in stanza:
                    errors.append(f"{prefix}stanzas[{i}].{sf}: missing")

    # reelFlow: validate entries
    flow = data.get("reelFlow")
    if isinstance(flow, list):
        if len(flow) == 0:
            errors.append(f"{prefix}reelFlow: empty array")
        for i, slide in enumerate(flow):
            if not isinstance(slide, dict):
                errors.append(f"{prefix}reelFlow[{i}]: not an object")
                continue
            stype = slide.get("type")
            if not stype:
                errors.append(f"{prefix}reelFlow[{i}]: missing 'type'")
            elif stype not in VALID_SLIDE_TYPES:
                warnings.append(f"{prefix}reelFlow[{i}]: unknown type '{stype}'")

    # imageSet: at least as many images as reelFlow slides
    images = data.get("imageSet")
    if isinstance(images, list) and isinstance(flow, list):
        if len(images) < len(flow):
            warnings.append(
                f"{prefix}imageSet: {len(images)} images for {len(flow)} slides "
                f"(some slides will reuse the last image)"
            )
        if len(images) == 0:
            errors.append(f"{prefix}imageSet: empty array")

    # commentaryHighlight: sub-fields
    ch = data.get("commentaryHighlight")
    if isinstance(ch, dict):
        for cf in COMMENTARY_FIELDS:
            if cf not in ch or not ch[cf]:
                errors.append(f"{prefix}commentaryHighlight.{cf}: missing")

    # hookVariations: validate if present
    hvs = data.get("hookVariations")
    if isinstance(hvs, list):
        for i, hv in enumerate(hvs):
            if not isinstance(hv, dict):
                continue
            for hf in HOOK_VAR_FIELDS:
                if hf not in hv:
                    warnings.append(f"{prefix}hookVariations[{i}].{hf}: missing")

    # chapter/verse range sanity
    ch_num = data.get("chapter")
    v_num = data.get("verse")
    if isinstance(ch_num, int) and (ch_num < 1 or ch_num > 18):
        errors.append(f"{prefix}chapter: {ch_num} is outside 1-18")
    if isinstance(v_num, int) and (v_num < 1 or v_num > 78):
        errors.append(f"{prefix}verse: {v_num} is outside 1-78")

    return errors, warnings


def validate_file(path: Path, strict: bool = False) -> bool:
    """Validate a single JSON file. Returns True if valid."""
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        print(f"  [X] {path.name}: invalid JSON: {e}")
        return False

    errors, warnings = validate(data, path.stem)

    if not errors and not warnings:
        print(f"  [OK] {path.name}")
        return True

    for e in errors:
        print(f"  [X] {e}")
    for w in warnings:
        print(f"  [!] {w}")

    if errors or (strict and warnings):
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description="Validate Gita Daily version JSON structure")
    parser.add_argument("--date", help="Date folder (YYYY-MM-DD), default: today")
    parser.add_argument("--file", help="Validate a single JSON file")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    args = parser.parse_args()

    if args.file:
        path = Path(args.file)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        if not path.exists():
            print(f"[ERROR] File not found: {path}")
            sys.exit(1)
        print(f"[VALIDATE] {path.name}")
        ok = validate_file(path, args.strict)
        sys.exit(0 if ok else 1)

    # Try new angle-based layout first
    from output_paths import current_verse, verse_dir, list_angles
    cv = current_verse()
    version_files = []

    if cv:
        ch, vs = cv
        vdir = verse_dir(ch, vs)
        # Collect per-angle gita_verse.json files
        for angle in list_angles(ch, vs):
            gv = vdir / angle / "gita_verse.json"
            if gv.exists():
                version_files.append(gv)

    if version_files:
        label = f"BG {ch}.{vs}"
    else:
        # Legacy fallback: date-based layout
        date_str = args.date or date.today().strftime("%Y-%m-%d")
        today_dir = OUTPUT_DIR / date_str
        if today_dir.exists():
            version_files = sorted(today_dir.glob("gita_verse_v*.json"))
        label = date_str

    if not version_files:
        print(f"[ERROR] No version JSONs found")
        sys.exit(1)

    print(f"[VALIDATE] {label} — {len(version_files)} version(s)")
    print("=" * 55)

    all_ok = True
    for vf in version_files:
        if not validate_file(vf, args.strict):
            all_ok = False

    # Also validate latest_gita_verse.json if it exists
    latest = OUTPUT_DIR / "latest_gita_verse.json"
    if latest.exists():
        if not validate_file(latest, args.strict):
            all_ok = False

    print("=" * 55)
    if all_ok:
        print(f"  ALL VALID — {len(version_files)} version(s) passed")
    else:
        print(f"  VALIDATION FAILED")
    print("=" * 55)

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
