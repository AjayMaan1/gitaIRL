#!/usr/bin/env python3
"""
Create angle subdirectories with gita_verse.json from selected text variants.

Standalone wrapper around the create_version_jsons logic in daily_pipeline.py.

Usage:
    python3 scripts/create_version_jsons.py --select psychology,short-form
    python3 scripts/create_version_jsons.py --select career-professional,relationships,self-awareness
"""

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from output_paths import (
    normalize_angle,
    current_verse,
    verse_dir,
    ensure_angle_dir,
    text_variants_path,
)
from fidelity import is_selectable, is_vetoed, enforcing, compose_apply_today
from verse_context import load_base, IdentityError, update_state

GREEN = "\033[92m"
RED = "\033[91m"
RESET = "\033[0m"


def ok(msg):
    print(f"  {GREEN}\u2714{RESET}  {msg}")


def fail(msg):
    print(f"  {RED}\u2718{RESET}  {msg}", file=sys.stderr)


def create_version_jsons(chapter, verse, selected_ids):
    """Create angle subdirectories with gita_verse.json from selected variants.

    The angle JSON = BASE verse JSON (scripture layer, lock, identity) + the variant's content.
    Vetoed / un-reviewed variants are refused (fail closed).
    """
    vdir = verse_dir(chapter, verse)
    variants_file = text_variants_path(chapter, verse)
    try:
        base = load_base(chapter, verse)
    except IdentityError as e:
        fail(str(e))
        return False

    if not variants_file.exists():
        # Fallback: check legacy location
        variants_file = vdir / "text-variants.json"
        if not variants_file.exists():
            fail(f"text-variants.json not found in {vdir}")
            return False

    with open(variants_file) as f:
        data = json.load(f)

    variants = data.get("variants", [])
    variant_map = {v["id"]: v for v in variants}

    # Also map by normalized angle slug for fuzzy matching
    slug_map = {}
    for v in variants:
        slug = normalize_angle(v.get("angle", v["id"]))
        slug_map[slug] = v

    created = 0
    for variant_id in selected_ids:
        # Try exact match first, then slug match
        variant = variant_map.get(variant_id) or slug_map.get(normalize_angle(variant_id))
        if not variant:
            fail(f"Variant '{variant_id}' not found in text-variants.json")
            available = [v["id"] for v in variants]
            print(f"    Available: {', '.join(available)}", file=sys.stderr)
            return False

        if not is_selectable(variant):
            fid = variant.get("fidelity") or {}
            reasons = fid.get("vetoReasons") or (["judge not qualified: only conservative angles selectable"] if fid.get("judgeQualified") is False else ["review not run"])
            fail(f"Variant '{variant_id}' is BLOCKED by the fidelity gate ({', '.join(reasons)}). Refusing to create it.")
            if enforcing():
                return False
            print("    [FIDELITY shadow] continuing despite block")
        approved = (base.get("lockedMeaning") or {}).get("approved_areas") or []
        if approved and variant.get("angle") not in approved and variant.get("angle") != "Short-Form":
            fail(f"Variant '{variant_id}' angle '{variant.get('angle')}' is not in the lock's approved areas {approved}. Refusing.")
            if enforcing():
                return False

        angle_slug = normalize_angle(variant.get("angle", variant["id"]))
        adir = ensure_angle_dir(chapter, verse, angle_slug)

        # Build full version JSON: base (scripture + lock + identity) + variant content
        meta = {k: v for k, v in data.items() if k not in ("variants",)}
        version_json = {
            **base,
            **{k: v for k, v in meta.items() if k in ("theme", "generatedAt", "activeStrategy")},
            **variant,
            "_id": base["_id"],
            "chapter": base["chapter"],
            "verse": base["verse"],
            "verseRef": base.get("verseRef"),
            "sourceHash": base.get("sourceHash"),
            "literalTranslation": base.get("literalTranslation"),
            "angleSlug": angle_slug,
            "originalVariantId": variant["id"],
        }
        version_json["applyToday"] = compose_apply_today(version_json)
        version_json.pop("variants", None)
        # The stanza's "simplified English" IS the credited literal translation (never a paraphrase)
        lit_text = (base.get("literalTranslation") or {}).get("text", "")
        for st in version_json.get("stanzas") or []:
            if not st.get("simplifiedEnglish"):
                st["simplifiedEnglish"] = lit_text
        # A fresh angle JSON is never certified until qa_content.py runs
        stale_cert = adir / "qa-certificate.json"
        if stale_cert.exists():
            stale_cert.unlink()

        output_file = adir / "gita_verse.json"
        with open(output_file, "w") as f:
            json.dump(version_json, f, indent=2, ensure_ascii=False)

        ok(f"Created {angle_slug}/gita_verse.json")
        created += 1

    print(f"\n  Created {created} version JSON(s)")
    update_state(chapter, verse, "select", "ok", selected=selected_ids)
    return True


def main():
    parser = argparse.ArgumentParser(description="Create version JSONs from selected text variants")
    parser.add_argument("--select", required=True, help="Comma-separated variant IDs or angle names")
    parser.add_argument("--chapter", type=int, help="Chapter number (auto-detected if omitted)")
    parser.add_argument("--verse", type=int, help="Verse number (auto-detected if omitted)")
    args = parser.parse_args()

    # Resolve chapter/verse
    if args.chapter and args.verse:
        chapter, verse = args.chapter, args.verse
    else:
        cv = current_verse()
        if cv is None:
            fail("Cannot detect current verse. Pass --chapter and --verse, or ensure output/latest_gita_verse.json exists.")
            sys.exit(1)
        chapter, verse = cv

    selected_ids = [s.strip() for s in args.select.split(",") if s.strip()]
    if not selected_ids:
        fail("No variants specified in --select")
        sys.exit(1)

    print(f"Creating version JSONs for BG {chapter}.{verse}")
    print(f"  Selected: {', '.join(selected_ids)}")

    success = create_version_jsons(chapter, verse, selected_ids)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
