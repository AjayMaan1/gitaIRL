#!/usr/bin/env python3
"""
Preview renderer (PIL + ffmpeg) — for CI, the sandbox, and quick previews when Remotion is not installed.

    GITA_RENDER_MODE=ffmpeg python3 scripts/daily_pipeline.py ...
    python3 scripts/render_ffmpeg.py --chapter 2 --verse 47 --angle psychology

It follows the same reelFlow, slide durations and reading speed as the Remotion template (config.ts:
hook 3 s, english = words / 3.5 wps + pauses + 1 s, applyToday 4 s, crossfade 10 frames) and produces the same
four files per angle (gita-irl-final.mp4 1080x1920 h264 30 fps muted, gita-story.png, gita-story-teaser.png,
cover.png). It does NOT reproduce the template's look (Ken Burns, grain, transitions, karaoke captions).
It writes {angle}/render-mode.json = {"mode": "ffmpeg-preview"} and render QA flags the reel as a preview so
it cannot be mistaken for a production render.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import verse_dir  # noqa: E402
from verse_context import compose_apply_today, resolve_verse  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"
W, H, FPS = 1080, 1920, 30
WPS = 3.5
FONT_CANDIDATES = ["/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                   "/System/Library/Fonts/Supplemental/Georgia Bold.ttf", "C:/Windows/Fonts/georgiab.ttf"]


def _font(size: int):
    from PIL import ImageFont
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def _text_duration(text: str) -> float:
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]
    total = 0.0
    for i, s in enumerate(sentences):
        total += len(s.split()) / WPS
        if i < len(sentences) - 1:
            total += 0.8 if s.strip().endswith("?") else 0.5
    return total + 1.0


def slide_plan(data: Dict[str, Any]) -> List[Tuple[str, float, str]]:
    """[(slide type, seconds, text)] from reelFlow (same rules as GitaVerseDaily.tsx)."""
    flow = data.get("reelFlow") or [{"type": "hook", "durationSeconds": 3}, {"type": "english"}, {"type": "applyToday", "durationSeconds": 4}]
    plan = []
    for s in flow:
        t = s.get("type")
        if t == "hook":
            text, dur = data.get("hookQuestion") or data.get("hookShort", ""), s.get("durationSeconds", 3)
        elif t == "english":
            text = data.get("overallSummary", "")
            dur = s.get("durationSeconds") or _text_duration(text)
        elif t == "dailyLife":
            text = data.get("dailyLifeExample", "")
            dur = s.get("durationSeconds") or _text_duration(text)
        elif t == "applyToday":
            text, dur = compose_apply_today(data), s.get("durationSeconds", 4)
        elif t == "punchline":
            text = data.get("punchline", "") or data.get("takeaway", "")
            dur = s.get("durationSeconds") or _text_duration(text)
        else:
            text, dur = data.get("takeaway", ""), s.get("durationSeconds", 4)
        plan.append((t, float(dur), text))
    return plan


def _image_for(slide: str, data: Dict[str, Any], idx: int, vdir: Path) -> Path | None:
    refs = data.get("imageSet") or []
    pick = None
    for r in refs:
        n = Path(r).name
        if (slide == "hook" and "hook" in n) or (slide == "dailyLife" and "daily-life" in n) or \
           (slide == "applyToday" and "apply-today" in n) or (slide == "english" and ("english" in n or "stanza" in n)):
            pick = r
            break
    if pick is None and refs:
        pick = refs[min(idx, len(refs) - 1)]
    if pick is None:
        return None
    for c in (vdir / "images" / Path(pick).name, PUBLIC_DIR / pick):
        if c.exists():
            return c
    return None


def compose_slide(img: Path | None, text: str, kicker: str, out: Path, size=(W, H), big: bool = False) -> None:
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
    w, h = size
    if img:
        with Image.open(img) as im:
            im = im.convert("RGB")
            scale = max(w / im.width, h / im.height)
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
            left, top = (im.width - w) // 2, (im.height - h) // 2
            bg = im.crop((left, top, left + w, top + h))
    else:
        bg = Image.new("RGB", (w, h), (24, 18, 30))
    bg = ImageEnhance.Brightness(bg).enhance(0.55).filter(ImageFilter.GaussianBlur(1.2))
    d = ImageDraw.Draw(bg, "RGBA")
    d.rectangle([0, int(h * 0.28), w, int(h * 0.76)], fill=(0, 0, 0, 90))
    size_px = 64 if big else 52
    font = _font(size_px)
    lines = textwrap.wrap(text or "", width=26 if big else 30)[:10]
    y = int(h * 0.5) - (len(lines) * (size_px + 14)) // 2
    if kicker:
        kf = _font(30)
        d.text((w // 2, y - 70), kicker.upper(), font=kf, fill=(255, 200, 120, 255), anchor="mm")
    for ln in lines:
        d.text((w // 2 + 3, y + 3), ln, font=font, fill=(0, 0, 0, 180), anchor="mm")
        d.text((w // 2, y), ln, font=font, fill=(255, 250, 240, 255), anchor="mm")
        y += size_px + 14
    bg.save(out, "PNG")


def render_angle(ch: int, vs: int, angle: str) -> Dict[str, Any]:
    vdir = verse_dir(ch, vs)
    adir = vdir / angle
    data = json.loads((adir / "gita_verse.json").read_text())
    plan = slide_plan(data)
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found")
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        inputs: List[str] = []
        filters: List[str] = []
        for i, (slide, dur, text) in enumerate(plan):
            png = tdir / f"slide-{i}.png"
            compose_slide(_image_for(slide, data, i, vdir), text, slide, png, big=(slide == "hook"))
            inputs += ["-loop", "1", "-t", f"{dur:.2f}", "-framerate", str(FPS), "-i", str(png)]
            filters.append(f"[{i}:v]format=yuv420p,setsar=1,fade=t=in:st=0:d=0.33,fade=t=out:st={max(0.0, dur - 0.33):.2f}:d=0.33[v{i}]")
        concat = "".join(f"[v{i}]" for i in range(len(plan))) + f"concat=n={len(plan)}:v=1:a=0[out]"
        reel = adir / "gita-irl-final.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters + [concat]), "-map", "[out]",
               "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "22", "-r", str(FPS), "-pix_fmt", "yuv420p", "-an", str(reel)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {r.stderr[-600:]}")
    # stills
    hook_img = _image_for("hook", data, 0, vdir)
    daily_img = _image_for("dailyLife", data, 2, vdir) or hook_img
    compose_slide(daily_img, data.get("dailyLifeExample", "") or data.get("overallSummary", ""), "story", adir / "gita-story.png")
    compose_slide(hook_img, data.get("hookQuestion", ""), "teaser", adir / "gita-story-teaser.png", big=True)
    compose_slide(hook_img, data.get("_id", f"BG {ch}.{vs}") + "\n" + (data.get("takeaway", "")[:80]), "", adir / "cover.png",
                  size=(1080, 1080), big=True)
    (adir / "render-mode.json").write_text(json.dumps({"mode": "ffmpeg-preview", "slides": [(s, round(d, 2)) for s, d, _ in plan]}) + "\n")
    return {"angle": angle, "ok": True, "mode": "ffmpeg-preview", "seconds": round(sum(d for _, d, _ in plan), 1), "slides": len(plan)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--angle", type=str, required=True)
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    print(json.dumps(render_angle(ch, vs, args.angle)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
