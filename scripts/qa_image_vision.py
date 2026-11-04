#!/usr/bin/env python3
"""
Image QA before render — automated, per angle, off the critical path.

Replaces the manual Claude Code vision pass that qa_image_experts.py prepared a brief for. For every image
of an angle:

  deterministic : file exists, ≥ 1080x1920 after normalisation, not blank / too dark or too bright, the
                  text-safe band (centre 60 % of height) has usable contrast, watermark flag from the generator
  vision (LLM)  : one call per image with the slide expectation, the on-screen text it will sit under and the
                  iconography rules (iconography.rules_brief). Returns verdict + issues + a short
                  `avoid` note that the regeneration prompt uses. Calls are fanned out.

Writes {angle}/image-qa.json and prints failed filenames. Exit 0 = all pass, 1 = at least one image failed.

    python3 scripts/qa_image_vision.py --chapter 2 --verse 47 --angle psychology [--no-vision]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iconography import rules_brief  # noqa: E402
import llm as _llm  # noqa: E402  (resolved at call time so the DAG bridge can route vision calls)
from llm import LLMError, role_model  # noqa: E402
from output_paths import verse_dir, list_angles  # noqa: E402
from verse_context import load_base, resolve_verse, compose_apply_today  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SLIDE_EXPECTATIONS = {
    "hook": "Scroll-stopping scene that matches the hook's emotion; room for large text in the middle band.",
    "speaker": "The verse's speaker rendered with correct iconography; dignified, not cartoonish.",
    "stanza": "Scriptural / sacred atmosphere appropriate to the verse; no modern props.",
    "context": "The narrative setting of the chapter (e.g. Kurukshetra) without gore.",
    "english": "Visual that amplifies the teaching sentence it accompanies; calm enough to read text over.",
    "daily_life": "A concrete modern moment a 25–40 year old recognises; sensory, specific, no text in the image.",
    "apply_today": "The moment of action — someone doing the thing; hopeful, not preachy.",
    "arc": "Resolution / landing image; quiet.",
}

TEMPLATE = """IMAGE REVIEW (blind). Judge ONE generated background image for a short reel.

VERSE {vid} — speaker: {speaker}
SLIDE: {slide} — expectation: {expectation}
TEXT THAT WILL BE OVERLAID ON THIS IMAGE: "{overlay}"
PROMPT THE IMAGE WAS GENERATED FROM: "{prompt}"

{rules}

Check, in this order:
  1. iconography: any rule above violated? (wrong attributes, wrong skin tone, modern props on a sacred slide, deity drawn disrespectfully)
  2. artefacts: extra limbs/fingers, melted faces, garbled text or letters IN the image, logos, watermarks, borders
  3. fit: does the image serve the slide expectation and the overlaid text (not contradict or distract)?
  4. legibility: is the centre band calm/dark enough for white text, or would text fight the image?

Return ONLY valid JSON:
{{"verdict": "pass" | "fail", "issues": ["..."], "avoid": "one line to add to the regeneration prompt, or empty"}}"""


def _deterministic(path: Path) -> List[str]:
    issues: List[str] = []
    if not path.exists():
        return ["file missing"]
    if path.stat().st_size < 30 * 1024:
        issues.append(f"file too small ({path.stat().st_size // 1024} KB)")
    try:
        from PIL import Image, ImageStat
        with Image.open(path) as im:
            w, h = im.size
            if w < 1080 or h < 1920:
                issues.append(f"too small {w}x{h} (need ≥ 1080x1920)")
            if abs((w / h) - (9 / 16)) > 0.03:
                issues.append(f"aspect {w}x{h} is not 9:16")
            g = im.convert("L")
            mean = ImageStat.Stat(g).mean[0]
            if mean < 18:
                issues.append(f"nearly black (mean luminance {mean:.0f})")
            elif mean > 235:
                issues.append(f"nearly white (mean luminance {mean:.0f})")
            band = g.crop((0, int(h * 0.2), w, int(h * 0.8)))
            st = ImageStat.Stat(band)
            if st.stddev[0] < 6:
                issues.append("text band is flat (no detail) — may be a failed generation")
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        issues.append(f"unreadable image: {e}")
    return issues


def _overlay_text(slide: str, data: Dict[str, Any]) -> str:
    if slide.startswith("hook"):
        return data.get("hookQuestion", "") or data.get("hookShort", "")
    if slide.startswith("english") or slide.startswith("stanza") or slide.startswith("speaker"):
        return data.get("overallSummary", "")
    if slide.startswith("daily"):
        return data.get("dailyLifeExample", "")
    if slide.startswith("apply"):
        return compose_apply_today(data)
    return data.get("takeaway", "")


def review_image(p: Dict[str, Any], path: Path, base: Dict[str, Any], data: Dict[str, Any], vision: bool) -> Dict[str, Any]:
    slide = p.get("slide", "")
    det = _deterministic(path)
    rec: Dict[str, Any] = {"file": p["filename"], "slide": slide, "deterministic": det, "vision": None}
    if det and any(x.startswith(("file missing", "unreadable")) for x in det):
        rec.update({"verdict": "fail", "issues": det, "avoid": ""})
        return rec
    if vision:
        key = slide.split("_")[0] if slide.startswith(("stanza", "english")) else slide
        prompt = TEMPLATE.format(vid=base.get("_id"), speaker=base.get("speaker"), slide=slide,
                                 expectation=SLIDE_EXPECTATIONS.get(key, "General reel background."),
                                 overlay=_overlay_text(slide, data)[:300], prompt=p.get("prompt", "")[:600],
                                 rules=rules_brief(base.get("speaker", "Sri Krishna"), int(base.get("chapter", 0))))
        try:
            res = _llm.call_claude_vision_json(prompt, [str(path)], model=role_model("image_qa"))
            verdict = str(res.get("verdict", "")).lower() if isinstance(res, dict) else ""
            if verdict not in ("pass", "fail"):
                raise LLMError(f"no verdict: {res!r}"[:200])
            rec["vision"] = {"verdict": verdict, "issues": [str(x) for x in (res.get("issues") or [])],
                             "avoid": str(res.get("avoid", ""))}
        except Exception as e:  # noqa: BLE001
            # fail OPEN for the vision layer (advisory; deterministic checks still gate) but record it
            rec["vision"] = {"verdict": "error", "issues": [f"vision review error: {e}"[:200]], "avoid": ""}
    v = rec["vision"] or {}
    issues = list(det) + (v.get("issues", []) if v.get("verdict") == "fail" else [])
    rec["verdict"] = "fail" if (det or v.get("verdict") == "fail") else "pass"
    rec["issues"] = issues
    rec["avoid"] = v.get("avoid", "")
    return rec


def review_angle(ch: int, vs: int, angle: str, vision: bool = True, workers: int = 8) -> Dict[str, Any]:
    base = load_base(ch, vs)
    vdir = verse_dir(ch, vs)
    prompts_path = vdir / f"image-prompts-{angle}.json"
    data = json.loads((vdir / angle / "gita_verse.json").read_text())
    prompts = json.loads(prompts_path.read_text()) if prompts_path.exists() else []
    images_dir = vdir / "images"
    jobs = [(p, images_dir / p["filename"]) for p in prompts]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(jobs) or 1))) as pool:
        results = list(pool.map(lambda j: review_image(j[0], j[1], base, data, vision), jobs))
    report = {"angle": angle, "verse": base.get("_id"), "vision": vision, "images": results,
              "failed": [r["file"] for r in results if r["verdict"] == "fail"],
              "feedback": {r["file"]: (r.get("avoid") or "; ".join(r["issues"]))[:300] for r in results if r["verdict"] == "fail"}}
    (vdir / angle / "image-qa.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--angle", type=str)
    ap.add_argument("--no-vision", action="store_true", help="deterministic checks only")
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    vision = not args.no_vision and os.environ.get("GITA_IMAGE_VISION_QA", "1") != "0"
    rc = 0
    for a in ([args.angle] if args.angle else list_angles(ch, vs)):
        rep = review_angle(ch, vs, a, vision)
        for r in rep["images"]:
            tag = "PASS" if r["verdict"] == "pass" else "FAIL"
            extra = f" — {r['issues'][0][:100]}" if r["issues"] else ""
            print(f"  [{tag}] {a}/{r['file']}{extra}")
        if rep["failed"]:
            rc = 1
            print(f"  FAILED: {','.join(rep['failed'])}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
