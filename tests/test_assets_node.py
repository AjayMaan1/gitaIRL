"""The per-angle assets pipeline (images → image QA → targeted regeneration → render → render QA) with the
image generator and the renderer replaced by fakes. Exercises ordering, the single-generation lock, QA repair."""
import asyncio
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


def _textured(seed: int = 1) -> Image.Image:
    """A plausible 'photo': noise with a gradient — passes the deterministic checks (size, detail, luminance)."""
    noise = Image.effect_noise((1080, 1920), 60).convert("RGB")
    grad = Image.linear_gradient("L").resize((1080, 1920)).convert("RGB")
    return Image.blend(noise, grad, 0.5)


def _fake_images(vdir: Path, angle: str):
    prompts = json.loads((vdir / f"image-prompts-{angle}.json").read_text())
    (vdir / "images").mkdir(exist_ok=True)
    refs = []
    for p in prompts:
        _textured().save(vdir / "images" / p["filename"])
        refs.append(f"library/generated/{p['filename']}")
    gv = json.loads((vdir / angle / "gita_verse.json").read_text())
    gv["imageSet"] = refs
    (vdir / angle / "gita_verse.json").write_text(json.dumps(gv))


def test_assets_pipeline_orders_angles_and_repairs_rejected_images(env, monkeypatch, tmp_path):
    import os
    run = pytest.run_script
    pytest.run_to_certified(env, select="psychology,short-form")
    run("generate_image_prompts.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    vdir = Path(env["_OUT"]) / "2" / "47"
    for a in ("psychology", "short-form"):
        _fake_images(vdir, a)
    for k, v in env.items():
        if not k.startswith("_"):
            monkeypatch.setenv(k, v)
    monkeypatch.setenv("STUB_IMAGE_QA", "pass")

    import importlib
    import output_paths
    importlib.reload(output_paths)                       # pick up GITA_OUTPUT_DIR of this test
    import flow.pipeline as P
    import flow.images as I
    import flow.render as R
    importlib.reload(I); importlib.reload(R); importlib.reload(P)

    events = []
    gen_calls = []

    async def fake_images(ctx, angle, run_script):
        events.append(("images", angle))
        await asyncio.sleep(0.05)
        return {"angle": angle, "images": 6, "missing": 0}

    async def fake_render(ctx, angle):
        events.append(("render", angle))
        await asyncio.sleep(0.05)
        return {"angle": angle, "ok": True, "mode": "fake", "qa": {"pass": True}}

    async def fake_script(ctx, name, *args, **kw):
        if name == "generate_daily_images.py":
            args = list(map(str, args))
            gen_calls.append(args)
            angle = args[args.index("--versions") + 1]
            events.append(("regen", angle))
            for f in args[args.index("--only") + 1].split(","):        # "regenerate": replace with a good image
                _textured().save(vdir / "images" / f)
        return ""

    monkeypatch.setattr(I, "generate_images_for_angle", fake_images)
    monkeypatch.setattr(R, "render_angle", fake_render)
    monkeypatch.setattr(P, "_script", fake_script)

    # one short-form image is nearly black → deterministic image QA rejects it → targeted regeneration → pass
    Image.new("RGB", (1080, 1920), (2, 2, 2)).save(vdir / "images" / "short-form-hook-2-47.png")

    ctx = P.RunContext(2, 47, P.make_llm(), auto=True)
    # selection order: put psychology first
    tv = json.loads(ctx.tv_path.read_text())
    tv["selection"] = {"chosen": ["psychology", "short-form"]}
    ctx.tv_path.write_text(json.dumps(tv))

    async def go():
        loop = asyncio.get_running_loop()
        from flow.llm import install_sync_bridge
        install_sync_bridge(ctx.llm, loop)
        return await P.flow.nodes["assets"].fn(ctx)

    res = asyncio.run(go())
    assert res["order"] == "psychology,short-form"
    assert res["rendered"] == 2 and res["render_qa_pass"] == 2
    # images are strictly sequential and in order; the regen happened once for short-form with --only
    img_events = [e for e in events if e[0] == "images"]
    assert img_events == [("images", "psychology"), ("images", "short-form")]
    assert [e for e in events if e[0] == "regen"] == [("regen", "short-form")]
    assert gen_calls and "--only" in gen_calls[0] and gen_calls[0][gen_calls[0].index("--only") + 1] == "short-form-hook-2-47.png"
    assert res["image_qa_rejected"] == 0                     # rejected → regenerated → passed
    # psychology's render started before short-form's images finished (pipelining)
    assert events.index(("render", "psychology")) < events.index(("images", "short-form")) + 2
    assert (vdir / "short-form" / "image-qa.json").exists()
