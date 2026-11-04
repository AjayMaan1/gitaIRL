#!/usr/bin/env python3
"""
Dataset-wide normalisation dry run (Phase 2, WP-F / G13).

Walks every verse of the Bhagavad Gita (from GITA_DATASET_DIR mirror or GitHub) and checks:
  * split_sanskrit yields 2-3 lines (or 2-3 per unit member), no residual ।।n.m।। suffix
  * an attribution line is detected whenever the speaker changes from the previous verse
  * literalTranslation is non-empty (reports which translators are missing per chapter)
  * classify_speaker gives 'questioner' for known Arjuna verses and 'narrator' for Sanjaya/Dhritarashtra
  * every dataset key is covered by source-registry.json
  * Chapter 13: translator verse-number prefixes vs dataset numbering (34/35-verse offset)

    python3 scripts/normalize_dataset_check.py                 # all 701 verses
    python3 scripts/normalize_dataset_check.py --chapters 2 6   # subset
    python3 scripts/normalize_dataset_check.py --available-only # only verses present in the local mirror

Writes reports/dataset-normalisation.md. Exit 1 on residual suffixes, empty literals, or unknown keys.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_gita_verse import extract_sources, fetch_verse_raw, load_chapter_metadata, load_registry, select_literal_translation  # noqa: E402
from verse_context import classify_speaker, split_sanskrit, verse_id  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KNOWN_ARJUNA = ["BG2.4", "BG2.54", "BG3.1", "BG3.36", "BG4.4", "BG5.1", "BG6.33", "BG6.37", "BG8.1", "BG10.12",
                "BG11.1", "BG11.15", "BG11.36", "BG11.51", "BG12.1", "BG13.1", "BG14.21", "BG17.1", "BG18.1", "BG18.73"]
KNOWN_NARRATOR = ["BG1.1", "BG1.2", "BG1.24", "BG2.1", "BG2.9", "BG11.9", "BG11.35", "BG11.50", "BG18.74", "BG18.78"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapters", nargs="*", type=int)
    ap.add_argument("--available-only", action="store_true")
    args = ap.parse_args()
    if args.available_only:
        import os
        os.environ["GITA_DATASET_QUIET"] = "1"
    meta = load_chapter_metadata()
    reg = load_registry()
    chapters = args.chapters or list(range(1, 19))
    problems, warnings, rows = [], [], []
    missing_translators = {}
    unknown_keys = set()
    prev_speaker = None
    seen = 0
    for ch in chapters:
        n = int(meta[str(ch)]["verses_count"])
        for vs in range(1, n + 1):
            vid = verse_id(ch, vs)
            raw = fetch_verse_raw(ch, vs)
            if not raw:
                if not args.available_only:
                    problems.append(f"{vid}: could not fetch")
                prev_speaker = None
                continue
            seen += 1
            attribution, lines = split_sanskrit(raw.get("slok", ""))
            spk = classify_speaker(raw.get("speaker", ""), vid)
            if any(re.search(r"(?:।।|\|\||॥)\s*[\d०-९]+\s*[-.–]\s*[\d०-९]+", ln) for ln in lines):
                problems.append(f"{vid}: residual verse-number suffix in Sanskrit lines")
            if not 2 <= len(lines) <= 3:
                warnings.append(f"{vid}: {len(lines)} Sanskrit lines after cleaning")
            if prev_speaker is not None and spk["speaker"] != prev_speaker and not attribution:
                warnings.append(f"{vid}: speaker changed to {spk['speaker']} but no attribution line detected")
            prev_speaker = spk["speaker"]
            src = extract_sources(raw)
            lit = select_literal_translation(src)
            if not lit.get("text"):
                problems.append(f"{vid}: empty literal translation")
            present = {t["key"] for t in src["verseTranslations"]}
            for key in reg.get("literalTranslationPriority", [])[:2]:
                if key not in present:
                    missing_translators.setdefault(ch, {}).setdefault(key, 0)
                    missing_translators[ch][key] += 1
            for key, val in raw.items():
                if isinstance(val, dict) and "author" in val and key not in reg:
                    unknown_keys.add(key)
            if vid in KNOWN_ARJUNA and spk["speakerRole"] != "questioner":
                problems.append(f"{vid}: expected Arjuna (questioner), got {spk['speaker']} ({spk['speakerRole']})")
            if vid in KNOWN_NARRATOR and spk["speakerRole"] != "narrator":
                problems.append(f"{vid}: expected narrator, got {spk['speaker']} ({spk['speakerRole']})")
            if ch == 13:
                for t in src["verseTranslations"]:
                    m = re.match(r"^\s*13\.(\d+)", (raw.get(t["key"], {}) or {}).get("et", ""))
                    if m and int(m.group(1)) != vs:
                        warnings.append(f"{vid}: {t['author']} numbers this verse 13.{m.group(1)} (34-verse edition offset)")
                        break
            rows.append((vid, spk["speaker"], spk["verseMode"], len(lines), bool(attribution), lit.get("sourceKey", "")))
    for k in sorted(unknown_keys):
        problems.append(f"dataset key '{k}' missing from source-registry.json")

    (ROOT / "reports").mkdir(exist_ok=True)
    md = [f"# Dataset normalisation report", "", f"Verses checked: {seen}", f"Problems: {len(problems)}", f"Warnings: {len(warnings)}", ""]
    md += ["## Problems", ""] + [f"- {p}" for p in problems] + ["", "## Warnings", ""] + [f"- {w}" for w in warnings]
    md += ["", "## Missing preferred translators (gambir/siva) per chapter", ""] + [f"- Ch {c}: {d}" for c, d in sorted(missing_translators.items())]
    md += ["", "## Rows", "", "| verse | speaker | mode | lines | attribution | literal |", "|---|---|---|---|---|---|"]
    md += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} |" for r in rows]
    (ROOT / "reports" / "dataset-normalisation.md").write_text("\n".join(md) + "\n")
    print(f"Checked {seen} verses: {len(problems)} problem(s), {len(warnings)} warning(s). Report: reports/dataset-normalisation.md")
    for p in problems[:20]:
        print(f"  [X] {p}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
