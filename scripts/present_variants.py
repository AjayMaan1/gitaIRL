#!/usr/bin/env python3
"""
Present text variants for selection.

v2: gate, then rank. Variants are shown in two groups:
  ELIGIBLE  — passed the expert panel fidelity gate; ranked by engagement-side reviewers
  BLOCKED   — vetoed by the Meaning Guardian / Vedantic Scholar, or not yet reviewed
Blocked variants cannot be selected for rendering.

Usage:
    python3 scripts/present_variants.py --chapter 2 --verse 47 [--markdown] [--no-full]
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

from output_paths import verse_dir, current_verse, list_angles, legacy_date_dir, display_angle  # noqa: E402
from fidelity import is_vetoed, is_selectable  # noqa: E402


def load_text_variants(date_str: str = None, chapter: int = None, verse: int = None) -> Dict[str, Any]:
    if chapter is not None and verse is not None:
        variants_file = verse_dir(chapter, verse) / "text-variants.json"
    elif date_str:
        variants_file = legacy_date_dir(date_str) / "text-variants.json"
    else:
        variants_file = legacy_date_dir(datetime.now().strftime("%Y-%m-%d")) / "text-variants.json"
    if not variants_file.exists():
        print(f"[ERROR] Variants file not found: {variants_file}")
        print("\nGenerate variants first with:\n  python3 scripts/generate_text_variants.py")
        sys.exit(1)
    with open(variants_file) as f:
        return json.load(f)


def status_of(v: Dict[str, Any]) -> str:
    fid = v.get("fidelity") or {}
    if fid.get("panelStage") != "done":
        return "UNREVIEWED"
    return "BLOCKED" if is_vetoed(v) else "ELIGIBLE"


def rank_of(v: Dict[str, Any]) -> float:
    rs = (v.get("scores") or {}).get("rankScore")
    return float(rs) if rs is not None else -1.0


def split(variants: List[Dict[str, Any]]):
    eligible = sorted([v for v in variants if status_of(v) == "ELIGIBLE"], key=rank_of, reverse=True)
    blocked = [v for v in variants if status_of(v) != "ELIGIBLE"]
    return eligible, blocked


def present_variants_table(data: Dict[str, Any]):
    variants = data["variants"]
    eligible, blocked = split(variants)
    print("\n" + "=" * 80)
    print(f"TEXT VARIANTS FOR {data['verse']} — SELECT FROM THE ELIGIBLE LIST")
    print("=" * 80)
    print(f"Theme: {data.get('theme')} | Speaker: {data.get('speaker')} | Mode: {data.get('verseMode', 'teaching')}")
    print("=" * 80)
    print("\n## ELIGIBLE (passed screen + Fidelity Judge + Red Team; ranked pairwise by audience personas)\n")
    print(f"{'ID':<22} {'Angle':<20} {'Hook Type':<22} {'Dur':<7} {'Judge':<8} {'Rank':<8}")
    print("-" * 90)
    for v in eligible:
        hook_type = v.get("hookTypeLabel", v.get("hookType", ""))[:20]
        panel = v.get("consensusRating", 0) or 0
        rs = (v.get("scores") or {}).get("rankScore")
        fj = ((v.get("judgements") or {}).get("fidelity") or {}).get("scores") or {}
        judge = "/".join(str(fj.get(c, "-")) for c in ("meaning_adherence", "doctrinal_accuracy", "context_fit", "seeker_trust"))
        print(f"{v['id']:<22} {v['angle']:<20} {hook_type:<22} {v.get('estimatedDuration', '?'):<7} "
              f"{judge:<8} {('%.1f/10' % rs) if rs is not None else 'n/a'}")
    if not eligible:
        print("  (none)")
    if blocked:
        print("\n## BLOCKED (cannot be selected)\n")
        for v in blocked:
            fid = v.get("fidelity") or {}
            reasons = fid.get("vetoReasons") or (["review not run"] if fid.get("panelStage") != "done" else [])
            print(f"  {v['id']:<22} {v['angle']:<20} {status_of(v):<11} {', '.join(reasons)}")
    print("\n" + "=" * 80)


def present_variants_full(data: Dict[str, Any]):
    eligible, blocked = split(data["variants"])
    print("\n## ALL VARIANTS (FULL LIST)\n")
    for v in eligible + blocked:
        st = status_of(v)
        rs = (v.get("scores") or {}).get("rankScore")
        print(f"### {v['id']} — {v['angle']} [{st}] (Rank: {rs if rs is not None else 'n/a'}, {v.get('estimatedDuration', '?')}, screen: {(v.get('screen') or {}).get('status', '-')})")
        print("-" * 80)
        print(f"**Hook:** \"{v['hookQuestion']}\"  ({v.get('hookTypeLabel', v.get('hookType', ''))})")
        print(f"**Summary:** {v['overallSummary']}")
        print(f"**Takeaway:** {v['takeaway']}")
        print(f"**Daily Life:** {v['dailyLifeExample']}")
        print(f"**Apply Context:** {v.get('applyTodayContext', '')}")
        print(f"**Apply Emphasis:** {v.get('applyTodayEmphasis', v.get('applyToday', ''))}")
        if v.get("captionExpansion"):
            print(f"**Caption Expansion:** {v['captionExpansion']}")
        flow_types = [s.get("type") for s in v.get("reelFlow", [])]
        main_slide = "dailyLife" if "dailyLife" in flow_types else "english"
        alt_slide = "english" if main_slide == "dailyLife" else "dailyLife"
        print(f"**Structure:** {v.get('reelStructure', 'Punchy')} ({' -> '.join(flow_types)})  [override with :{alt_slide}]")
        jd = v.get("judgements") or {}
        if jd:
            fj = jd.get("fidelity") or {}
            print(f"**FIDELITY JUDGE (0-4):** {fj.get('scores')}  \"{fj.get('reasoning', '')}\"")
            rt = jd.get("redTeam") or {}
            if rt.get("hits"):
                print(f"**RED TEAM:** {len(rt.get('accepted', []))} accepted, {len(rt.get('refuted', []))} refuted")
                for h in rt.get("accepted", []):
                    print(f"  ⛔ {h.get('misreading', '')} — \"{h.get('quote', '')}\"")
            else:
                print("**RED TEAM:** no hits")
            fid = v.get("fidelity") or {}
            if fid.get("vetoReasons"):
                print(f"⛔ **Fidelity gate:** {', '.join(fid['vetoReasons'])}")
            st = (v.get("scores") or {}).get("strengths") or {}
            if st:
                print(f"**AUDIENCE (pairwise BT):** " + ", ".join(f"{k} {val}" for k, val in st.items()))
        print("\n---\n")


def present_selection_guide():
    print("=" * 80)
    print("## SELECTION GUIDE")
    print("=" * 80)
    print("""
Select 2-4 variants FROM THE ELIGIBLE LIST by ID (comma separated).
Blocked variants are refused by create_version_jsons.py; the repair loop regenerates them with judge feedback.
Add :dailyLife or :english to override the main content slide, e.g. psychology:dailyLife
""")


def save_markdown_review(data: Dict[str, Any], output_dir: Path) -> Path:
    eligible, blocked = split(data["variants"])
    md = [f"# Text Variants Review — {data['verse']}", "", f"Generated: {data.get('generatedAt', '')}", "",
          "## Eligible", "", "| ID | Angle | Judge (0-4) | Rank | Hook |", "|---|---|---|---|---|"]
    for v in eligible:
        rs = (v.get("scores") or {}).get("rankScore")
        md.append(f"| {v['id']} | {v['angle']} | {((v.get('judgements') or {}).get('fidelity') or {}).get('scores', '')} | {rs if rs is not None else 'n/a'} | {v['hookQuestion']} |")
    md += ["", "## Blocked", ""]
    for v in blocked:
        fid = v.get("fidelity") or {}
        md.append(f"- {v['id']} ({v['angle']}): {', '.join(fid.get('vetoReasons') or ['review not run'])}")
    md += ["", "## Full text", ""]
    for v in eligible + blocked:
        md += [f"### {v['id']} — {v['angle']} [{status_of(v)}]", "", f"**Hook:** {v['hookQuestion']}", "",
               f"**Summary:** {v['overallSummary']}", "", f"**Takeaway:** {v['takeaway']}", "",
               f"**Daily Life:** {v['dailyLifeExample']}", "",
               f"**Apply:** {v.get('applyTodayContext', '')} {v.get('applyTodayEmphasis', '')}", "",
               f"**Caption Expansion:** {v.get('captionExpansion', '')}", "", "---", ""]
    output_file = output_dir / "variants-review.md"
    output_file.write_text("\n".join(md))
    print(f"\n✓ Saved review to: {output_file}")
    return output_file


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Present text variants for review")
    parser.add_argument("--date", type=str)
    parser.add_argument("--chapter", type=int)
    parser.add_argument("--verse", type=int)
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--no-full", action="store_true")
    args = parser.parse_args()

    ch, vs = args.chapter, args.verse
    use_verse_layout = ch is not None and vs is not None
    if not use_verse_layout:
        cv = current_verse()
        if cv and args.date is None:
            ch, vs = cv
            use_verse_layout = True
    if use_verse_layout:
        data = load_text_variants(chapter=ch, verse=vs)
    else:
        date_str = args.date or datetime.now().strftime("%Y-%m-%d")
        data = load_text_variants(date_str=date_str)

    if use_verse_layout:
        angles = list_angles(ch, vs)
        if angles:
            print(f"\nAlready created angles: {', '.join(display_angle(a) for a in angles)}")

    present_variants_table(data)
    if not args.no_full:
        present_variants_full(data)
    present_selection_guide()
    if args.markdown:
        output_dir = verse_dir(ch, vs) if use_verse_layout else legacy_date_dir(date_str)
        save_markdown_review(data, output_dir)


if __name__ == "__main__":
    main()
