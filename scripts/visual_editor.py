#!/usr/bin/env python3
"""
VISUAL EDITOR (Review Chain v3) — one call per prompt set, replacing the 3-persona image prompt panel.

Reads image-prompts.json for the verse (all angles), sends the WHOLE set with the on-screen text and the
iconography rules, and applies: per-prompt rewrites (only where needed), ruleViolations (always force a
rewrite), and a continuity note. Iconography on prompts is otherwise code (iconography.py NEGATIVE blocks);
the real image gate is qa_image_experts.py on rendered pixels.

    python3 scripts/visual_editor.py --chapter 2 --verse 47 [--fix]
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iconography import rules_brief  # noqa: E402
from llm import LLMError, call_claude_json  # noqa: E402
from output_paths import verse_dir, list_angles  # noqa: E402
from verse_context import load_base, resolve_verse  # noqa: E402

TEMPLATE = """VISUAL EDITOR. You edit the image prompts for ONE short reel so that every image tells the story of this
verse, the set feels like frames of one film, and nothing violates the iconography rules.

VERSE {vid}: {literal}
ON-SCREEN TEXT — hook: "{hook}" | summary: "{summary}" | daily life: "{daily}" | apply: "{apply}"

{rules}

PROMPTS (index: slide role — text):
{prompts}

For each prompt: keep it (rewrite null) if it already serves the text and breaks no rule; otherwise give a full
rewritten prompt of similar length that keeps the slide role. List every iconography rule violation you saw.

Return ONLY valid JSON:
{{"continuityNote": "one line", "edits": [{{"index": 0, "ruleViolations": [], "rewrite": null}}]}}"""


def edit_file(pfile: Path, base: dict, angle_data: dict, fix: bool) -> dict:
    prompts = json.loads(pfile.read_text())
    lit = base.get("literalTranslation") or {}
    listing = "\n".join(f"{i}: {p.get('slide', '?')} / {p.get('role', '')} — {p.get('prompt', '')[:700]}" for i, p in enumerate(prompts))
    prompt = TEMPLATE.format(vid=base.get("_id"), literal=lit.get("text", ""), hook=angle_data.get("hookQuestion", ""),
                             summary=angle_data.get("overallSummary", ""), daily=angle_data.get("dailyLifeExample", ""),
                             apply=angle_data.get("applyToday", ""), rules=rules_brief(base.get("speaker", "Sri Krishna"), int(base.get("chapter", 0))),
                             prompts=listing)
    try:
        res = call_claude_json(prompt, timeout=180)
        edits = res.get("edits", []) if isinstance(res, dict) else []
    except LLMError as e:
        return {"file": str(pfile), "error": str(e), "rewrites": 0, "violations": 0}
    rewrites = violations = 0
    for e in edits:
        if not isinstance(e, dict) or not isinstance(e.get("index"), int) or not 0 <= e["index"] < len(prompts):
            continue
        p = prompts[e["index"]]
        rv = [str(x) for x in (e.get("ruleViolations") or []) if x]
        p["_ruleViolations"] = rv
        violations += len(rv)
        if e.get("rewrite") and (fix or rv):
            p["_original_prompt"] = p.get("prompt")
            p["prompt"] = str(e["rewrite"])
            p["_rewritten_by_visual_editor"] = True
            rewrites += 1
    pfile.write_text(json.dumps(prompts, indent=2, ensure_ascii=False) + "\n")
    return {"file": str(pfile), "continuityNote": (res.get("continuityNote", "") if isinstance(res, dict) else ""),
            "rewrites": rewrites, "violations": violations}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--fix", action="store_true", help="Apply rewrites (rule violations are always rewritten)")
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    base = load_base(ch, vs)
    vdir = verse_dir(ch, vs)
    results = []
    for a in list_angles(ch, vs):
        pfile = vdir / f"image-prompts-{a}.json"          # written by generate_image_prompts.py
        if not pfile.exists():
            pfile = vdir / a / "image-prompts.json"
        if not pfile.exists():
            pfile = vdir / "image-prompts.json"
        if not pfile.exists():
            continue
        angle_data = json.loads((vdir / a / "gita_verse.json").read_text())
        r = edit_file(pfile, base, angle_data, args.fix)
        results.append({"angle": a, **r})
        print(f"  {a}: rewrites={r.get('rewrites')} violations={r.get('violations')} {r.get('error', '')}")
    (vdir / "visual-editor-review.json").write_text(json.dumps({"at": datetime.now().isoformat(), "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
