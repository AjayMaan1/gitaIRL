#!/usr/bin/env python3
"""
Migrate existing output/{ch}/{vs}/gita_verse.json (and angle JSONs) to schema v2.

Adds: schemaVersion, verseRef, speakerRole/verseMode/answeredIn, sources (from legacy
translations/commentaries), literalTranslation, sourceHash. Marks any pre-existing
lockedMeaning as status "legacy" (no verified evidence) — such verses must be re-locked
before anything is republished. Never touches rendered text.

    python3 scripts/migrate_schema_v2.py            # all verses under output/
    python3 scripts/migrate_schema_v2.py --chapter 2 --verse 47
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import OUTPUT_DIR, verse_dir, list_angles  # noqa: E402
from verse_context import SCHEMA_VERSION, classify_speaker, source_hash, unit_for, verse_id  # noqa: E402

REG = json.load(open(Path(__file__).resolve().parent / "data" / "source-registry.json"))
AUTHOR_TO_KEY = {v["author"]: k for k, v in REG.items() if isinstance(v, dict) and "author" in v}


def sources_from_legacy(data: dict) -> dict:
    src = {"verseTranslations": [], "bhashyaTranslations": [], "englishCommentaries": [],
           "sanskritCommentaries": [], "hindiTranslations": [], "hindiCommentaries": []}
    for author, text in (data.get("translations") or {}).items():
        key = AUTHOR_TO_KEY.get(author, author.lower().replace(" ", "_"))
        meta = REG.get(key, {})
        bucket = "bhashyaTranslations" if meta.get("kind") == "bhashya" else "verseTranslations"
        src[bucket].append({"key": key, "author": author, "tradition": meta.get("tradition", "unknown"), "text": text})
    comm = data.get("commentaries") or {}
    for author, text in (comm.get("english_commentaries") or {}).items():
        key = AUTHOR_TO_KEY.get(author.replace(" (bhashya)", ""), author.lower().replace(" ", "_"))
        src["englishCommentaries"].append({"key": key, "author": author, "tradition": REG.get(key, {}).get("tradition", "unknown"), "text": text})
    for author, text in (comm.get("sanskrit_commentaries") or {}).items():
        key = AUTHOR_TO_KEY.get(author, author)
        src["sanskritCommentaries"].append({"key": key, "author": author, "tradition": REG.get(key, {}).get("tradition", "unknown"), "text": text})
    for author, text in (comm.get("hindi_translations") or {}).items():
        src["hindiTranslations"].append({"key": AUTHOR_TO_KEY.get(author, author), "author": author, "tradition": "", "text": text})
    return src


def migrate(data: dict) -> dict:
    if data.get("schemaVersion", 1) >= SCHEMA_VERSION:
        return data
    ch, vs = int(data["chapter"]), int(data["verse"])
    vid = verse_id(ch, vs)
    data["_id"] = vid
    data["schemaVersion"] = SCHEMA_VERSION
    u = unit_for(vid)
    data["verseRef"] = {"id": vid, "unit": u["unit"], "unitLabel": u["label"], "numberingScheme": "vedicscriptures-701"}
    spk = classify_speaker(data.get("speakerSanskrit", "") or data.get("speaker", ""), vid)
    data.setdefault("speakerRole", spk["speakerRole"])
    data.setdefault("verseMode", spk["verseMode"])
    data.setdefault("answeredIn", spk["answeredIn"])
    if not data.get("sources"):
        data["sources"] = sources_from_legacy(data)
    if not data.get("literalTranslation"):
        by_key = {t["key"]: t for t in data["sources"]["verseTranslations"]}
        lit = None
        for k in REG.get("literalTranslationPriority", []):
            if k in by_key:
                lit = by_key[k]
                break
        if lit is None and data["sources"]["verseTranslations"]:
            lit = data["sources"]["verseTranslations"][0]
        data["literalTranslation"] = ({"text": lit["text"], "author": lit["author"], "sourceKey": lit["key"], "tradition": lit["tradition"]}
                                      if lit else {"text": "", "author": "", "sourceKey": "", "tradition": ""})
    data["sourceHash"] = source_hash(data)
    lm = data.get("lockedMeaning")
    if lm and lm.get("anchorMeaning"):
        lm["status"] = "legacy"
        lm["locked"] = False
        lm.setdefault("version", 1)
        data["fidelity"] = {"state": "legacy", "humanApproval": None}
    else:
        data["fidelity"] = {"state": "unlocked", "humanApproval": None}
    return data


def migrate_file(path: Path) -> bool:
    data = json.loads(path.read_text())
    if "chapter" not in data or "verse" not in data:
        return False
    before = json.dumps(data, sort_keys=True)
    data = migrate(data)
    if json.dumps(data, sort_keys=True) != before:
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        return True
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    args = ap.parse_args()
    targets = []
    if args.chapter and args.verse:
        targets.append(verse_dir(args.chapter, args.verse))
    else:
        for chd in sorted(OUTPUT_DIR.glob("[0-9]*")):
            for vd in sorted(chd.glob("[0-9]*")):
                targets.append(vd)
    changed = 0
    for vd in targets:
        base = vd / "gita_verse.json"
        if base.exists() and migrate_file(base):
            changed += 1
            print(f"  migrated {base}")
        for a in list_angles(int(vd.parent.name), int(vd.name)):
            aj = vd / a / "gita_verse.json"
            if migrate_file(aj):
                changed += 1
                print(f"  migrated {aj}")
    print(f"Done. {changed} file(s) migrated to schema v{SCHEMA_VERSION}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
