#!/usr/bin/env python3
"""
Present text variants with AI ratings in readable format.

This script loads text-variants.json and displays all variants sorted by rating,
allowing user to review and select favorites before rendering.

Usage:
    python3 scripts/present_variants.py
    python3 scripts/present_variants.py --date 2026-04-12
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any, Optional

from output_paths import verse_dir, current_verse, list_angles, legacy_date_dir, display_angle


def load_text_variants(date_str: str = None,
                       chapter: int = None, verse: int = None) -> Dict[str, Any]:
    """Load text variants from JSON file."""
    if chapter is not None and verse is not None:
        variants_file = verse_dir(chapter, verse) / "text-variants.json"
    elif date_str:
        variants_file = legacy_date_dir(date_str) / "text-variants.json"
    else:
        variants_file = legacy_date_dir(datetime.now().strftime("%Y-%m-%d")) / "text-variants.json"

    if not variants_file.exists():
        print(f"[ERROR] Variants file not found: {variants_file}")
        print("\nGenerate variants first with:")
        print(f"  python3 scripts/generate_text_variants.py")
        sys.exit(1)

    with open(variants_file) as f:
        return json.load(f)


def format_rating_bar(rating: float, max_rating: float = 10.0, width: int = 20) -> str:
    """Create a visual rating bar."""
    filled = int((rating / max_rating) * width)
    empty = width - filled
    return f"[{'█' * filled}{'░' * empty}] {rating:.1f}/10"


def present_variants_table(data: Dict[str, Any]):
    """Present top variants in table format."""
    variants = data["variants"]

    # Check if panel reviews exist
    has_panel = "panelReviews" in variants[0] if variants else False

    print("\n" + "="*80)
    print(f"TEXT VARIANTS FOR {data['verse']} — SELECT YOUR FAVORITES")
    print("="*80)
    print(f"Theme: {data['theme']} | Yoga Path: {data['yogaPath']} | Speaker: {data['speaker']}")
    print("="*80)

    if has_panel:
        print("\n## TOP RATED (COMBINED AI + PANEL)\n")
        print(f"{'ID':<6} {'Angle':<20} {'Hook Type':<22} {'Dur':<7} {'AI':<10} {'Panel':<10} {'Final':<10}")
        print("-" * 90)

        for v in variants[:3]:
            ai_rating = v.get("aiRating", {}).get("overall", 0)
            panel_rating = v.get("consensusRating", ai_rating)
            final_score = v.get("finalScore", ai_rating)
            duration = v.get("estimatedDuration", "?")
            hook_type = v.get("hookTypeLabel", v.get("hookType", ""))[:20]

            print(f"{v['id']:<6} {v['angle']:<20} {hook_type:<22} {duration:<7} "
                  f"{ai_rating:.1f}/10{'':<3} {panel_rating:.1f}/10{'':<3} {final_score:.1f}/10")
    else:
        print("\n## TOP RATED (AI RECOMMENDATION)\n")
        print(f"{'ID':<6} {'Angle':<20} {'Hook Type':<22} {'Duration':<10} {'Rating':<25}")
        print("-" * 90)

        for v in variants[:3]:
            rating_bar = format_rating_bar(v["aiRating"]["overall"])
            hook_type = v.get("hookTypeLabel", v.get("hookType", ""))[:20]
            print(f"{v['id']:<6} {v['angle']:<20} {hook_type:<22} {v['estimatedDuration']:<10} {rating_bar:<25}")

    print("\n" + "="*80)


def present_variants_full(data: Dict[str, Any]):
    """Present all variants with full details."""
    variants = data["variants"]

    # Check if panel reviews exist
    has_panel = "panelReviews" in variants[0] if variants else False

    print("\n## ALL VARIANTS (FULL LIST)\n")

    for i, v in enumerate(variants, 1):
        ai_rating = v["aiRating"]

        # Header with scores
        if has_panel:
            panel_rating = v.get("consensusRating", 0)
            final_score = v.get("finalScore", 0)
            header = f"{v['id']} — {v['angle']} (AI: {ai_rating['overall']}/10, Panel: {panel_rating}/10, Final: {final_score}/10, {v['estimatedDuration']})"
        else:
            header = f"{v['id']} — {v['angle']} (Rating: {ai_rating['overall']}/10, {v['estimatedDuration']})"

        print(f"### {header}")
        print("-" * 80)
        hook_type_display = v.get("hookTypeLabel", v.get("hookType", ""))
        print(f"**Hook:** \"{v['hookQuestion']}\"")
        if hook_type_display:
            print(f"**Hook Type:** {hook_type_display}")
        print()
        print(f"**Summary:** {v['overallSummary']}")
        print()
        print(f"**Takeaway:** {v['takeaway']}")
        print()
        print(f"**Daily Life:** {v['dailyLifeExample']}")
        print()
        if v.get('applyTodayContext') and v.get('applyTodayEmphasis'):
            print(f"**Apply Context:** {v['applyTodayContext']}")
            print(f"**Apply Emphasis:** {v['applyTodayEmphasis']}")
        else:
            print(f"**Apply:** {v['applyToday']}")
        print()
        structure = v.get('reelStructure', 'Punchy')
        # Show the main content slide and hint for override
        flow_types = [s.get("type") for s in v.get("reelFlow", [])]
        main_slide = "dailyLife" if "dailyLife" in flow_types else "english"
        alt_slide = "english" if main_slide == "dailyLife" else "dailyLife"
        flow_str = " -> ".join(flow_types)
        print(f"**Structure:** {structure} ({flow_str})  [override with :{alt_slide}]")
        print()
        print(f"**AI Rating Breakdown:** Hook {ai_rating['hookStrength']}, "
              f"Specificity {ai_rating['specificity']}, "
              f"Emotion {ai_rating['emotionalAngle']}, "
              f"Coherence {ai_rating['coherence']}, "
              f"Shareability {ai_rating['shareability']}")

        # Show panel reviews if available
        if has_panel and "panelReviews" in v:
            print()
            print("**PANEL REVIEWS:**")
            for review in v["panelReviews"]:
                reviewer_name = review.get("reviewer", "Unknown")
                overall = review.get("overall_rating", 0)
                reasoning = review.get("reasoning", "No reasoning provided")

                # Check/cross emoji based on rating
                emoji = "✓" if overall >= 7.0 else "⚠️ " if overall >= 5.0 else "✗"

                print(f"  {emoji} {reviewer_name:<30s} {overall}/10  \"{reasoning}\"")

            # Consensus
            consensus_notes = v.get("consensusNotes", "")
            if consensus_notes:
                print()
                print(f"**Consensus:** {consensus_notes}")

            # Red flags
            red_flags = v.get("redFlags", [])
            if red_flags:
                print()
                print(f"⚠️  **Red Flags:** {', '.join(red_flags)}")
            else:
                print()
                print("✓ **No red flags**")

            # Suggestions
            suggestions = v.get("topSuggestions", [])
            if suggestions:
                print()
                print("💡 **Suggestions:**")
                for sugg in suggestions:
                    print(f"  • {sugg}")
            else:
                print()
                print("💡 **Suggestions:** None. Ready as-is.")

        print()
        print("---")
        print()


def present_selection_guide():
    """Print selection guide."""
    print("="*80)
    print("## SELECTION GUIDE")
    print("="*80)
    print("""
Which versions do you want to render? Recommend selecting 2-4 variants.

Consider:
- Pick at least one from top 3 AI-rated variants
- Include diverse angles (e.g., Professional + Self-Awareness + Short-Form)
- Always include a Short-Form variant (v12 or similar) for secondary post

Example selections:
- "Render v1, v5, v9, v12" (Professional, Self-Awareness, Psychology, Short-Form)
- "Just v3, v7, v12" (Relationship, Modern Life, Short-Form)
- "All top 4: v1, v2, v3, v4"

After selecting, generate images and render:
  python3 scripts/generate_daily_images.py --versions v1,v5,v9,v12
  bash scripts/render_all_versions.sh --versions v1,v5,v9,v12
""")
    print("="*80)


def save_markdown_review(data: Dict[str, Any], output_dir: Path):
    """Save variants review as markdown file."""
    variants = data["variants"]
    has_panel = "panelReviews" in variants[0] if variants else False

    md_content = f"""# Text Variants for {data['verse']} — Select Your Favorites

**Theme:** {data['theme']}
**Yoga Path:** {data['yogaPath']}
**Speaker:** {data['speaker']}

---

"""

    if has_panel:
        md_content += """## Top Rated (Combined AI + Panel)

| ID | Angle | Hook Type | Hook | AI | Panel | Final | Duration |
|----|-------|-----------|------|----|-------|-------|----------|
"""
        for v in variants[:3]:
            hook_preview = v['hookQuestion'][:50] + "..." if len(v['hookQuestion']) > 50 else v['hookQuestion']
            ai = v.get("aiRating", {}).get("overall", 0)
            panel = v.get("consensusRating", ai)
            final = v.get("finalScore", ai)
            ht = v.get("hookTypeLabel", v.get("hookType", ""))
            md_content += f"| **{v['id']}** | {v['angle']} | {ht} | \"{hook_preview}\" | {ai:.1f}/10 | {panel:.1f}/10 | {final:.1f}/10 | {v['estimatedDuration']} |\n"
    else:
        md_content += """## Top Rated (AI Recommendation)

| ID | Angle | Hook Type | Hook | Rating | Duration |
|----|-------|-----------|------|--------|----------|
"""
        for v in variants[:3]:
            hook_preview = v['hookQuestion'][:50] + "..." if len(v['hookQuestion']) > 50 else v['hookQuestion']
            ht = v.get("hookTypeLabel", v.get("hookType", ""))
            md_content += f"| **{v['id']}** | {v['angle']} | {ht} | \"{hook_preview}\" | {v['aiRating']['overall']}/10 | {v['estimatedDuration']} |\n"

    md_content += "\n---\n\n## All Variants (Full List)\n\n"

    for v in variants:
        rating = v["aiRating"]

        if has_panel:
            panel_r = v.get("consensusRating", 0)
            final_s = v.get("finalScore", 0)
            md_content += f"### {v['id']} — {v['angle']} (AI: {rating['overall']}/10, Panel: {panel_r:.1f}/10, Final: {final_s:.1f}/10, {v['estimatedDuration']})\n\n"
        else:
            md_content += f"### {v['id']} — {v['angle']} (Rating: {rating['overall']}/10, {v['estimatedDuration']})\n\n"

        ht_md = v.get("hookTypeLabel", v.get("hookType", ""))
        ht_line = f"\n**Hook Type:** {ht_md}" if ht_md else ""
        v_flow_types = [s.get("type") for s in v.get("reelFlow", [])]
        v_main = "dailyLife" if "dailyLife" in v_flow_types else "english"
        v_alt = "english" if v_main == "dailyLife" else "dailyLife"
        v_flow_str = " -> ".join(v_flow_types)
        md_content += f"""**Hook:** "{v['hookQuestion']}"{ht_line}
**Summary:** {v['overallSummary']}
**Takeaway:** {v['takeaway']}
**Daily Life:** {v['dailyLifeExample']}
**Apply Context:** {v.get('applyTodayContext', '')}
**Apply Emphasis:** {v.get('applyTodayEmphasis', v['applyToday'])}
**Structure:** {v.get('reelStructure', 'Punchy')} ({v_flow_str})  [override with :{v_alt}]
**Rating Breakdown:** Hook {rating['hookStrength']}, Specificity {rating['specificity']}, Emotion {rating['emotionalAngle']}, Coherence {rating['coherence']}, Shareability {rating['shareability']}
"""

        if has_panel and "panelReviews" in v:
            md_content += "\n**Panel Reviews:**\n\n"
            md_content += "| Reviewer | Rating | Reasoning |\n"
            md_content += "|----------|--------|-----------|\n"
            for review in v["panelReviews"]:
                name = review.get("reviewer", "Unknown")
                overall = review.get("overall_rating", 0)
                reasoning = review.get("reasoning", "No reasoning provided").replace("|", "/").replace("\n", " ")
                icon = "+" if overall >= 7.0 else "~" if overall >= 5.0 else "-"
                md_content += f"| {icon} {name} | {overall}/10 | {reasoning} |\n"

            consensus = v.get("consensusNotes", "")
            if consensus:
                md_content += f"\n**Consensus:** {consensus}\n"

            red_flags = v.get("redFlags", [])
            if red_flags:
                md_content += f"\n**Red Flags:** {', '.join(red_flags)}\n"
            else:
                md_content += "\n**Red Flags:** None\n"

            suggestions = v.get("topSuggestions", [])
            if suggestions:
                md_content += "\n**Suggestions:**\n"
                for sugg in suggestions:
                    md_content += f"- {sugg}\n"

        md_content += "\n---\n\n"

    md_content += """
## Selection Guide

Which versions do you want to render? Recommend selecting 2-4 variants.

**Consider:**
- Pick at least one from top 3 AI-rated variants
- Include diverse angles (e.g., Professional + Self-Awareness + Short-Form)
- Always include a Short-Form variant for secondary post

**Example selections:**
- "Render v1, v5, v9, v12" (Professional, Self-Awareness, Psychology, Short-Form)
- "Just v3, v7, v12" (Relationship, Modern Life, Short-Form)
- "All top 4: v1, v2, v3, v4"

**After selecting, generate images and render:**
```bash
python3 scripts/generate_daily_images.py --versions v1,v5,v9,v12
bash scripts/render_all_versions.sh --versions v1,v5,v9,v12
```
"""

    output_file = output_dir / "variants-review.md"
    with open(output_file, "w") as f:
        f.write(md_content)

    print(f"\n✓ Saved review to: {output_file}")
    return output_file


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Present text variants for review")
    parser.add_argument("--date", type=str, help="Date in YYYY-MM-DD format (default: today)")
    parser.add_argument("--chapter", type=int, help="Gita chapter number (new verse-based layout)")
    parser.add_argument("--verse", type=int, help="Gita verse number (new verse-based layout)")
    parser.add_argument("--markdown", action="store_true", help="Save as markdown file")
    parser.add_argument("--no-full", action="store_true", help="Show only summary table, not full details")
    args = parser.parse_args()

    # Resolve chapter/verse: explicit args > current_verse() > fall back to date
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

    # When using verse layout, show angle slugs alongside version IDs
    if use_verse_layout:
        angles = list_angles(ch, vs)
        if angles:
            print(f"\nAvailable angles: {', '.join(display_angle(a) for a in angles)}")

    # Present variants
    present_variants_table(data)

    if not args.no_full:
        present_variants_full(data)

    present_selection_guide()

    # Save markdown if requested
    if args.markdown:
        if use_verse_layout:
            output_dir = verse_dir(ch, vs)
        else:
            output_dir = Path(__file__).parent.parent / "output" / date_str
        save_markdown_review(data, output_dir)


if __name__ == "__main__":
    main()
