#!/usr/bin/env python3
"""
Render QA — per angle (or all): deterministic asset checks + contact sheet + optional vision legibility check
+ the pre-post checks (caption, hashtags, hyphens, silence) that used to live in a separate manual step.

    python3 scripts/qa_render.py --chapter 2 --verse 47 [--angle psychology] [--strict] [--thumbnails] [--no-vision]

Contact sheet: 8 frames of the reel tiled 4x2 into {angle}/contact-sheet.jpg (ffmpeg). One vision call judges
text legibility / overlap / cut-off on that single image instead of someone watching the reel.

Per angle (output/{ch}/{vs}/{angle}/):
  gita-irl-final.mp4     exists, > 200 KB, h264, 1080x1920, duration within [12, 45] s (ffprobe if available)
  gita-story.png         exists, 1080x1920
  gita-story-teaser.png  exists, 1080x1920
  cover.png              exists, 1080x1080
  imageSet               every referenced image exists under remotion-template/public/
  certificate            qa-certificate.json still matches gita_verse.json (nothing edited after QA)

Writes output/{ch}/{vs}/render-qa.json. Exit 0 = all pass, 1 = issues (warnings only exit 1 with --strict).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fidelity import verify_certificate  # noqa: E402
import llm as _llm  # noqa: E402  (resolved at call time so the DAG bridge can route vision calls)
from llm import LLMError, role_model  # noqa: E402
from output_paths import verse_dir, list_angles  # noqa: E402
from verse_context import resolve_verse, update_state  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"

REEL = ("gita-irl-final.mp4", 1080, 1920)
STILLS = (("gita-story.png", 1080, 1920), ("gita-story-teaser.png", 1080, 1920), ("cover.png", 1080, 1080))
MIN_REEL_BYTES = 200 * 1024
DURATION_RANGE = (12.0, 45.0)


def _png_size(path: Path) -> Tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        # PNG header fallback: width/height at bytes 16..24
        try:
            with open(path, "rb") as f:
                head = f.read(24)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        except OSError:
            pass
    return None


def _probe(path: Path) -> Dict[str, Any]:
    if not shutil.which("ffprobe"):
        return {}
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=codec_name,width,height:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60).stdout
        d = json.loads(out or "{}")
        st = (d.get("streams") or [{}])[0]
        return {"codec": st.get("codec_name"), "width": st.get("width"), "height": st.get("height"),
                "duration": float((d.get("format") or {}).get("duration", 0) or 0)}
    except Exception:
        return {}


def contact_sheet(reel: Path, out: Path, frames: int = 8, cols: int = 4) -> bool:
    """Tile `frames` evenly spaced frames of the reel into one JPEG (needs ffmpeg)."""
    if not shutil.which("ffmpeg"):
        return False
    dur = (_probe(reel) or {}).get("duration") or 0
    if not dur:
        return False
    rows = (frames + cols - 1) // cols
    vf = f"fps={frames}/{dur:.3f},scale=360:-1,tile={cols}x{rows}"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(reel), "-vf", vf, "-frames:v", "1", "-q:v", "3", str(out)],
                       capture_output=True, timeout=180)
    return r.returncode == 0 and out.exists()


SHEET_TEMPLATE = """CONTACT SHEET REVIEW. This single image tiles {n} evenly spaced frames of a {dur:.0f}s vertical reel
(left to right, top to bottom). The reel shows text over background images.

Check every tile for:
  1. text cut off at the edges or overlapping other text
  2. text unreadable against the background (too little contrast)
  3. a frame that is black/white/blank or shows a broken image
  4. anything that looks like a rendering glitch (misplaced element, half-drawn transition)

Return ONLY valid JSON: {{"verdict": "pass" | "fail", "issues": ["tile 3: ..."], "note": "one line"}}"""


def vision_sheet_review(sheet: Path, dur: float, n: int = 8) -> Dict[str, Any]:
    try:
        res = _llm.call_claude_vision_json(SHEET_TEMPLATE.format(n=n, dur=dur), [str(sheet)], model=role_model("render_qa"))
        verdict = str(res.get("verdict", "")).lower() if isinstance(res, dict) else ""
        if verdict not in ("pass", "fail"):
            raise LLMError("no verdict")
        return {"verdict": verdict, "issues": [str(x) for x in (res.get("issues") or [])], "note": str(res.get("note", ""))}
    except Exception as e:  # noqa: BLE001
        return {"verdict": "error", "issues": [f"vision review error: {e}"[:200]], "note": ""}


def _thumbnail(path: Path, out: Path) -> bool:
    if not shutil.which("ffmpeg"):
        return False
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1", "-i", str(path), "-frames:v", "1", str(out)],
                       capture_output=True, timeout=120)
    return r.returncode == 0


def check_angle(adir: Path, thumbnails: bool, vision: bool = True) -> Dict[str, Any]:
    issues: List[str] = []
    warnings: List[str] = []
    sheet_info: Dict[str, Any] = {}

    ok, why = verify_certificate(adir)
    if not ok:
        issues.append(f"certificate: {why}")

    reel = adir / REEL[0]
    if not reel.exists():
        issues.append(f"{REEL[0]} missing")
    else:
        if reel.stat().st_size < MIN_REEL_BYTES:
            issues.append(f"{REEL[0]} is only {reel.stat().st_size // 1024} KB")
        info = _probe(reel)
        if info:
            if (info.get("width"), info.get("height")) != (REEL[1], REEL[2]):
                issues.append(f"{REEL[0]} is {info.get('width')}x{info.get('height')}, expected {REEL[1]}x{REEL[2]}")
            if info.get("codec") and info["codec"] != "h264":
                warnings.append(f"{REEL[0]} codec {info['codec']} (expected h264)")
            dur = info.get("duration") or 0
            if not DURATION_RANGE[0] <= dur <= DURATION_RANGE[1]:
                (issues if dur < 5 or dur > 90 else warnings).append(f"{REEL[0]} duration {dur:.1f}s outside {DURATION_RANGE}")
        else:
            warnings.append("ffprobe unavailable: codec/duration not checked")
        if thumbnails and _thumbnail(reel, adir / "thumbnail.jpg"):
            pass
        sheet = adir / "contact-sheet.jpg"
        if contact_sheet(reel, sheet):
            sheet_info = {"path": str(sheet)}
            if vision:
                sheet_info["review"] = vision_sheet_review(sheet, (info or {}).get("duration") or 25.0)
                if sheet_info["review"]["verdict"] == "fail":
                    issues += [f"contact sheet: {x}" for x in sheet_info["review"]["issues"]]
                elif sheet_info["review"]["verdict"] == "error":
                    warnings += sheet_info["review"]["issues"]
        else:
            warnings.append("contact sheet not produced (ffmpeg missing?)")

    for name, w, h in STILLS:
        p = adir / name
        if not p.exists():
            issues.append(f"{name} missing")
            continue
        size = _png_size(p)
        if size and size != (w, h):
            issues.append(f"{name} is {size[0]}x{size[1]}, expected {w}x{h}")

    try:
        data = json.loads((adir / "gita_verse.json").read_text())
        for rel in (data.get("imageSet") or []) + (data.get("englishImages") or []):
            if not (PUBLIC_DIR / rel).exists():
                issues.append(f"imageSet references missing {rel}")
        if not data.get("imageSet"):
            warnings.append("imageSet empty")
    except (OSError, json.JSONDecodeError) as e:
        issues.append(f"gita_verse.json unreadable: {e}")

    rm = adir / "render-mode.json"
    if rm.exists():
        try:
            if json.loads(rm.read_text()).get("mode") == "ffmpeg-preview":
                warnings.append("PREVIEW RENDER (ffmpeg fallback, not the Remotion template) — do not post")
        except json.JSONDecodeError:
            pass

    # pre-post checks (caption, hashtags, hyphens, hook consistency, silence) — formerly a separate manual step
    try:
        from pre_post_check import run_all_checks_verse
        passes, fails, warns = run_all_checks_verse(adir)
        issues += [f"pre-post: {x}" for x in fails]
        warnings += [f"pre-post: {x}" for x in warns]
    except Exception as e:  # noqa: BLE001
        warnings.append(f"pre-post checks unavailable: {e}")

    return {"angle": adir.name, "pass": not issues, "issues": issues, "warnings": warnings, "contactSheet": sheet_info}


def run_angle_qa(ch: int, vs: int, angle: str, thumbnails: bool = False, vision: bool = True) -> Dict[str, Any]:
    """Check one angle and merge its entry into output/{ch}/{vs}/render-qa.json (importable; used by the DAG)."""
    vdir = verse_dir(ch, vs)
    result = check_angle(vdir / angle, thumbnails, vision)
    rpath = vdir / "render-qa.json"
    report = {"verse": f"BG{ch}.{vs}", "angles": []}
    if rpath.exists():
        try:
            report = json.loads(rpath.read_text())
        except json.JSONDecodeError:
            pass
    report["angles"] = [r for r in report.get("angles", []) if r.get("angle") != angle] + [result]
    tmp = rpath.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2) + "\n")
    tmp.replace(rpath)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Render QA")
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--strict", action="store_true", help="warnings count as failures")
    ap.add_argument("--thumbnails", action="store_true", help="extract a thumbnail.jpg per reel (needs ffmpeg)")
    ap.add_argument("--fix", action="store_true", help="(accepted for compatibility; nothing is auto-fixed)")
    ap.add_argument("--angle", type=str, help="check one angle only (per-angle QA right after its render)")
    ap.add_argument("--no-vision", action="store_true", help="skip the contact-sheet vision review")
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    vdir = verse_dir(ch, vs)
    angles = [args.angle] if args.angle else list_angles(ch, vs)
    if not angles:
        print(f"[render-qa] no angle directories under {vdir}")
        return 1
    vision = not args.no_vision and os.environ.get("GITA_RENDER_VISION_QA", "1") != "0"
    results = [check_angle(vdir / a, args.thumbnails, vision) for a in angles]
    # merge into the verse-level report (per-angle runs update their own entry)
    rpath = vdir / "render-qa.json"
    report = {"verse": f"BG{ch}.{vs}", "angles": []}
    if rpath.exists():
        try:
            report = json.loads(rpath.read_text())
        except json.JSONDecodeError:
            pass
    others = [r for r in report.get("angles", []) if r.get("angle") not in angles]
    report["angles"] = others + results
    rpath.write_text(json.dumps(report, indent=2) + "\n")
    bad = 0
    for r in results:
        status = "PASS" if r["pass"] else "FAIL"
        if args.strict and r["warnings"]:
            status = "FAIL"
        bad += status == "FAIL"
        print(f"  [{status}] {r['angle']}")
        for i in r["issues"]:
            print(f"      [X] {i}")
        for w in r["warnings"]:
            print(f"      [!] {w}")
    update_state(ch, vs, "render_qa", "ok" if not bad else "fail", failed=bad, total=len(results))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
