"""
Image generation, per angle, through the proven single-tab path (generate_daily_images.py --sequential).

What is different from before is *around* the script, not inside the browser automation:
  * called once per angle (`--versions <angle>`) so the DAG can start rendering angle N while angle N+1's
    images are generated (PERFORMANCE-PLAN I2) — still exactly one image generating at any time
  * the script itself now tries direct HTTP providers first (image_providers.py: Gemini API, Cloudflare …,
    each with a daily cap), serves the stanza/speaker slide from the curated library (I1e), dedupes
    byte-identical prompts, and only launches Playwright if something is left for the web path
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = SCRIPTS_DIR.parent
PUBLIC_DIR = PROJECT_ROOT / "remotion-template" / "public"


def _image_refs(ctx, angle: str):
    data = json.loads((ctx.vdir / angle / "gita_verse.json").read_text())
    return (data.get("imageSet") or []) + (data.get("englishImages") or [])


async def generate_images_for_angle(ctx, angle: str, run_script) -> Dict[str, Any]:
    args = ["--sequential", "--chapter", str(ctx.chapter), "--verse", str(ctx.verse), "--versions", angle]
    if ctx.full_mode:
        args.append("--full-quality")
    await run_script(ctx, "generate_daily_images.py", *args, timeout=3 * 3600, log_name=f"generate_daily_images-{angle}")
    refs = _image_refs(ctx, angle)
    missing = [r for r in refs if not (PUBLIC_DIR / r).exists()]
    if refs and len(missing) == len(refs):
        raise RuntimeError(f"{angle}: no generated images found (see logs/generate_daily_images-{angle}.log)")
    return {"angle": angle, "images": len(refs), "missing": len(missing)}
