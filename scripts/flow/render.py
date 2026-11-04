"""
Rendering, per angle, as fast as Remotion allows without touching output quality.

Per angle (`render_angle`, called by the `assets` node while the next angle's images generate):
  1. minimal public dir   output/{ch}/{vs}/{angle}/.public/ — ONLY this angle's images (right-sized to the
                          render canvas, PERF R3) + the grain tile. Bundling copies public/, so a 560 MB
                          library under remotion-template/public would otherwise be copied every time (R2).
  2. node API renderer    remotion-template/scripts/render-angle.mjs: one bundle (webpack cache warm),
                          one browser for the reel + 3 stills (R1); --concurrency/--crf/--x264-preset/
                          --jpeg-quality from env (R6).
     fallback             the CLI (`npx remotion bundle --public-dir …` then render/still) if the node script
                          cannot run (e.g. @remotion/bundler not installed); GITA_RENDER_LEGACY=1 = shell script.
  3. render QA            qa_render.py --angle right away (R7): asset checks, contact sheet (+ vision), pre-post.
  4. skip                 when outputs are newer than gita_verse.json and the images (resume).

Env: GITA_RENDER_SLOTS (default 2), GITA_REMOTION_CONCURRENCY (default cores), GITA_RENDER_CRF (20),
     GITA_X264_PRESET (fast), GITA_JPEG_QUALITY (85), GITA_RENDER_MAX_SIDE (2304: longest side of render copies),
     GITA_RENDER_MODE=node|cli (default node, auto-fallback), GITA_RENDER_LEGACY=1.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

log = logging.getLogger("flow.render")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
REMOTION_DIR = PROJECT_ROOT / "remotion-template"
PUBLIC_DIR = REMOTION_DIR / "public"
NODE_SCRIPT = REMOTION_DIR / "scripts" / "render-angle.mjs"

STILLS = (("InstagramStory", "gita-story.png"), ("InstagramStoryTeaser", "gita-story-teaser.png"),
          ("GitaVerseCover", "cover.png"))
REEL = "gita-irl-final.mp4"

_SLOTS: asyncio.Semaphore | None = None


def _slots() -> asyncio.Semaphore:
    global _SLOTS
    if _SLOTS is None:
        _SLOTS = asyncio.Semaphore(int(os.environ.get("GITA_RENDER_SLOTS", "2")))
    return _SLOTS


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


async def _run(cmd: List[str], cwd: Path, log_path: Path, timeout: float = 1800) -> Tuple[int, str]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = await asyncio.create_subprocess_exec(*cmd, cwd=cwd, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.STDOUT)
    except FileNotFoundError as e:
        log_path.write_text(f"{cmd[0]}: not found ({e})\n")
        return 127, f"{cmd[0]}: not found"
    try:
        out_b, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        log_path.write_text(f"timeout after {timeout}s\n")
        return 124, ""
    out = out_b.decode(errors="replace")
    log_path.write_text(out)
    return proc.returncode or 0, out


# ── 1. minimal, right-sized public dir ──────────────────────────────────────────────────────────────────

def _image_refs(adir: Path) -> List[str]:
    try:
        data = json.loads((adir / "gita_verse.json").read_text())
    except (OSError, json.JSONDecodeError):
        return []
    return list(dict.fromkeys((data.get("imageSet") or []) + (data.get("englishImages") or [])))


def _render_copy(src: Path, dst: Path, max_side: int) -> None:
    """Copy an image for rendering, downscaled so its longest side ≤ max_side (Ken Burns needs ≤ ~1.2× canvas)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
        with Image.open(src) as im:
            w, h = im.size
            if max(w, h) <= max_side:
                shutil.copy2(src, dst)
                return
            scale = max_side / max(w, h)
            im = im.convert("RGB").resize((round(w * scale), round(h * scale)), Image.LANCZOS)
            im.save(dst, "PNG" if dst.suffix.lower() == ".png" else "JPEG", optimize=True)
    except ImportError:
        shutil.copy2(src, dst)


def build_public_dir(ctx, angle: str) -> Path:
    adir = ctx.vdir / angle
    pub = adir / ".public"
    if pub.exists():
        shutil.rmtree(pub)
    pub.mkdir(parents=True)
    max_side = int(_env("GITA_RENDER_MAX_SIDE", "2304"))
    missing = []
    for rel in _image_refs(adir):
        # canonical output first, then the copy generate_daily_images leaves in remotion-template/public
        candidates = [ctx.vdir / "images" / Path(rel).name, adir / "images" / Path(rel).name, PUBLIC_DIR / rel]
        src = next((c for c in candidates if c.exists()), None)
        if src is None:
            missing.append(rel)
            continue
        _render_copy(src, pub / rel, max_side)
    # everything in remotion-template/public that is not an image library (fonts, overlays, grain tile)
    if PUBLIC_DIR.exists():
        for entry in PUBLIC_DIR.iterdir():
            if entry.name in ("library", "images") or entry.name.startswith("."):
                continue
            dst = pub / entry.name
            if entry.is_dir():
                shutil.copytree(entry, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(entry, dst)
    grain = pub / "grain-512.png"
    if not grain.exists():
        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        try:
            from make_grain_tile import make_grain_tile  # type: ignore
            make_grain_tile(grain)
        except Exception as e:  # noqa: BLE001
            log.warning("grain tile not generated: %s", e)
    if missing:
        log.warning("%s: %d image(s) referenced but not found: %s", angle, len(missing), ", ".join(missing[:4]))
    return pub


# ── 2. render ───────────────────────────────────────────────────────────────────────────────────────────

def _outputs_up_to_date(ctx, angle: str) -> bool:
    adir = ctx.vdir / angle
    outs = [adir / REEL] + [adir / f for _, f in STILLS]
    if not all(o.exists() for o in outs):
        return False
    newest_out = min(o.stat().st_mtime for o in outs)
    inputs = [adir / "gita_verse.json"]
    for rel in _image_refs(adir):
        for c in (PUBLIC_DIR / rel, ctx.vdir / "images" / Path(rel).name):
            if c.exists():
                inputs.append(c)
                break
    return all(i.exists() and i.stat().st_mtime <= newest_out for i in inputs)


async def _render_node(ctx, angle: str, pub: Path) -> Tuple[bool, Dict[str, Any], str]:
    adir = ctx.vdir / angle
    cmd = ["node", str(NODE_SCRIPT), "--props", str(adir / "gita_verse.json"), "--out-dir", str(adir),
           "--public-dir", str(pub), "--bundle-dir", str(REMOTION_DIR / "out" / f"bundle-{angle}"),
           "--concurrency", _env("GITA_REMOTION_CONCURRENCY", str(max(1, os.cpu_count() or 4))),
           "--crf", _env("GITA_RENDER_CRF", "20"), "--x264-preset", _env("GITA_X264_PRESET", "fast"),
           "--jpeg-quality", _env("GITA_JPEG_QUALITY", "85")]
    rc, out = await _run(cmd, REMOTION_DIR, ctx.vdir / "logs" / f"render-node-{angle}.log", timeout=3600)
    m = re.search(r"RENDER_TIMINGS (\{.*\})", out)
    timings = json.loads(m.group(1)) if m else {}
    unavailable = rc != 0 and ("Cannot find package" in out or "ERR_MODULE_NOT_FOUND" in out or "not found" in out[:400])
    return rc == 0, timings, "unavailable" if unavailable else ("" if rc == 0 else f"exit {rc}")


async def _render_cli(ctx, angle: str, pub: Path) -> Tuple[bool, List[str]]:
    adir = ctx.vdir / angle
    logs = ctx.vdir / "logs"
    bundle_dir = REMOTION_DIR / "out" / f"bundle-{angle}"
    rc, _ = await _run(["npx", "remotion", "bundle", "src/index.ts", f"--out-dir={bundle_dir}", f"--public-dir={pub}"],
                       REMOTION_DIR, logs / f"bundle-{angle}.log")
    if rc != 0:
        return False, ["bundle"]
    props = adir / "gita_verse.json"
    jobs = [(f"reel", ["npx", "remotion", "render", str(bundle_dir), "GitaVerseDaily", f"--props={props}", "--codec=h264",
                       "--muted", f"--concurrency={_env('GITA_REMOTION_CONCURRENCY', str(max(1, os.cpu_count() or 4)))}",
                       f"--crf={_env('GITA_RENDER_CRF', '20')}", f"--x264-preset={_env('GITA_X264_PRESET', 'fast')}",
                       f"--jpeg-quality={_env('GITA_JPEG_QUALITY', '85')}", f"--output={adir / REEL}"])]
    for comp, fname in STILLS:
        jobs.append((comp, ["npx", "remotion", "still", str(bundle_dir), comp, f"--props={props}", f"--output={adir / fname}"]))
    failed = []
    for name, cmd in jobs:
        rc, _ = await _run(cmd, REMOTION_DIR, logs / f"render-{name}-{angle}.log")
        if rc != 0:
            failed.append(name)
    return not failed, failed


async def _qa_angle(ctx, angle: str) -> Dict[str, Any]:
    """Render QA for one angle, in-process (its vision call goes through the bridged LLM client)."""
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
    from qa_render import run_angle_qa  # type: ignore
    try:
        res = await asyncio.to_thread(run_angle_qa, ctx.chapter, ctx.verse, angle,
                                      bool(getattr(ctx, "with_thumbnails", False)), bool(getattr(ctx, "vision_qa", True)))
    except Exception as e:  # noqa: BLE001
        log.warning("render QA %s failed to run: %s", angle, e)
        return {"pass": False, "error": str(e)}
    for i in res.get("issues", []):
        log.warning("render QA %-18s [X] %s", angle, i)
    return {"pass": bool(res.get("pass")), "issues": len(res.get("issues", [])), "warnings": len(res.get("warnings", []))}


async def render_angle(ctx, angle: str) -> Dict[str, Any]:
    """Never raises: returns {'angle', 'ok', ...}. Runs render QA for the angle right after the render."""
    from fidelity import verify_certificate  # type: ignore
    ok, why = verify_certificate(ctx.vdir / angle)
    if not ok:
        log.error("render %-22s certificate: %s", angle, why)
        return {"angle": angle, "ok": False, "error": f"certificate: {why}"}
    if _outputs_up_to_date(ctx, angle):
        log.info("render %-22s up to date, skipped", angle)
        qa = await _qa_angle(ctx, angle)
        return {"angle": angle, "ok": True, "skipped": True, "qa": qa}
    if os.environ.get("GITA_RENDER_LEGACY") == "1":
        rc, _ = await _run(["bash", str(PROJECT_ROOT / "scripts" / "render_all_versions.sh"), "--chapter", str(ctx.chapter),
                            "--verse", str(ctx.verse), "--angles", angle], PROJECT_ROOT,
                           ctx.vdir / "logs" / f"render-legacy-{angle}.log", timeout=3600)
        qa = await _qa_angle(ctx, angle) if rc == 0 else {}
        return {"angle": angle, "ok": rc == 0, "mode": "legacy", "qa": qa}
    async with _slots():
        mode = _env("GITA_RENDER_MODE", "node")
        if mode == "ffmpeg":
            # explicit preview renderer (no Remotion): same flow/durations, not the template's look
            sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
            from render_ffmpeg import render_angle as ffmpeg_render  # type: ignore
            try:
                res = await asyncio.to_thread(ffmpeg_render, ctx.chapter, ctx.verse, angle)
            except Exception as e:  # noqa: BLE001
                return {"angle": angle, "ok": False, "mode": "ffmpeg", "error": str(e)[-300:]}
            log.warning("render %-22s PREVIEW renderer (ffmpeg) — not the Remotion template", angle)
            qa = await _qa_angle(ctx, angle)
            return {"angle": angle, "ok": True, "mode": "ffmpeg-preview", "timings": {"reel": res.get("seconds")}, "qa": qa}
        pub = await asyncio.to_thread(build_public_dir, ctx, angle)
        timings: Dict[str, Any] = {}
        if mode == "node" and NODE_SCRIPT.exists():
            ok, timings, err = await _render_node(ctx, angle, pub)
            if not ok and err == "unavailable":
                log.warning("render %-22s node renderer unavailable (npm i -D @remotion/bundler @remotion/renderer); using CLI", angle)
                mode = "cli"
            elif not ok:
                return {"angle": angle, "ok": False, "mode": "node", "error": err}
        if mode != "node" or not NODE_SCRIPT.exists():
            ok, failed = await _render_cli(ctx, angle, pub)
            if not ok:
                return {"angle": angle, "ok": False, "mode": "cli", "failed": failed}
            mode = "cli"
        (log.info)("render %-22s done via %s %s", angle, mode, json.dumps(timings) if timings else "")
    qa = await _qa_angle(ctx, angle)                       # R7: QA this angle now, not after both
    return {"angle": angle, "ok": True, "mode": mode, "timings": timings, "qa": qa}
