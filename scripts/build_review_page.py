#!/usr/bin/env python3
"""
One page per run for the go/no-go: output/{ch}/{vs}/review.html

Per produced angle, side by side: Angle Fit score + reason, the reel (playable) and its contact sheet,
story / teaser / cover, the caption, image QA and render QA results. Open it in a browser; no server needed
(all paths are relative).

    python3 scripts/build_review_page.py --chapter 2 --verse 47
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import verse_dir, list_angles  # noqa: E402
from verse_context import resolve_verse  # noqa: E402

CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#111;color:#eee;margin:0;padding:20px}
h1{font-weight:600} .angle{display:grid;grid-template-columns:320px 1fr;gap:20px;border:1px solid #333;border-radius:12px;padding:16px;margin:18px 0;background:#181818}
video,img.sheet{width:100%;border-radius:8px;background:#000} .stills{display:flex;gap:10px;margin-top:10px}
.stills img{height:180px;border-radius:6px;background:#000} .ok{color:#6c6} .bad{color:#f66} .warn{color:#fc6}
pre{white-space:pre-wrap;background:#0d0d0d;padding:10px;border-radius:8px;font-size:13px;max-height:260px;overflow:auto}
.badge{display:inline-block;padding:2px 8px;border-radius:10px;background:#333;margin-right:6px;font-size:12px}
table{border-collapse:collapse;font-size:13px} td,th{padding:3px 8px;border-bottom:1px solid #2a2a2a;text-align:left}
"""


def _read(p: Path, default: Any) -> Any:
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def _li(items: List[str], cls: str) -> str:
    return "".join(f'<li class="{cls}">{html.escape(str(x))}</li>' for x in items)


def build(ch: int, vs: int) -> Path:
    vdir = verse_dir(ch, vs)
    base = _read(vdir / "gita_verse.json", {})
    tv = _read(vdir / "text-variants.json", {})
    sel = tv.get("selection") or {}
    ranking = {r["id"]: r for r in sel.get("ranking", [])}
    render_qa = {r.get("angle"): r for r in _read(vdir / "render-qa.json", {}).get("angles", [])}
    caps = _read(vdir / "instagram-captions.json", {}) if (vdir / "instagram-captions.json").exists() else {}
    lit = (base.get("literalTranslation") or {}).get("text", "")
    lm = base.get("lockedMeaning") or {}

    parts = [f"<!doctype html><meta charset='utf-8'><title>Review {base.get('_id', f'BG{ch}.{vs}')}</title><style>{CSS}</style>",
             f"<h1>{html.escape(base.get('_id', f'BG{ch}.{vs}'))} — review</h1>",
             f"<p><b>Literal:</b> {html.escape(lit)}<br><b>Anchor:</b> {html.escape(lm.get('anchorMeaning', ''))}</p>"]
    if ranking:
        parts.append("<table><tr><th>angle</th><th>fit</th><th>rank</th><th>chosen</th><th>reason</th></tr>")
        for r in sel.get("ranking", []):
            chosen = "✔" if r["id"] in (sel.get("chosen") or []) else ""
            parts.append(f"<tr><td>{html.escape(r['id'])}</td><td>{r.get('verseFit')}</td><td>{r.get('rankScore')}</td>"
                         f"<td>{chosen}</td><td>{html.escape(r.get('fitReason', ''))[:160]}</td></tr>")
        parts.append("</table>")

    for a in list_angles(ch, vs):
        adir = vdir / a
        data = _read(adir / "gita_verse.json", {})
        iq = _read(adir / "image-qa.json", {})
        rq = render_qa.get(a, {})
        fit = ranking.get(a) or next((r for r in ranking.values() if r.get("angle") and r["angle"].lower().replace("/", "-").replace(" ", "-") == a), {})
        status = "ok" if rq.get("pass", False) else ("warn" if not rq else "bad")
        parts.append(f"<div class='angle'><div>")
        parts.append(f"<h2>{html.escape(a)}</h2>"
                     f"<span class='badge'>fit {fit.get('verseFit', '?')}</span><span class='badge'>rank {fit.get('rankScore', '?')}</span>"
                     f"<span class='badge {status}'>render QA {'pass' if rq.get('pass') else ('n/a' if not rq else 'FAIL')}</span>")
        if (adir / "gita-irl-final.mp4").exists():
            parts.append(f"<video controls muted playsinline src='{a}/gita-irl-final.mp4'></video>")
        parts.append("<div class='stills'>" + "".join(
            f"<a href='{a}/{f}'><img src='{a}/{f}' title='{f}'></a>" for f in ("gita-story.png", "gita-story-teaser.png", "cover.png")
            if (adir / f).exists()) + "</div>")
        parts.append("</div><div>")
        parts.append(f"<p><b>Hook:</b> {html.escape(data.get('hookQuestion', ''))}<br><b>Summary:</b> {html.escape(data.get('overallSummary', ''))}"
                     f"<br><b>Apply:</b> {html.escape(data.get('applyToday', ''))}</p>")
        if (adir / "contact-sheet.jpg").exists():
            parts.append(f"<img class='sheet' src='{a}/contact-sheet.jpg' alt='contact sheet'>")
        rev = (rq.get("contactSheet") or {}).get("review") or {}
        if rev:
            parts.append(f"<p class='{'ok' if rev.get('verdict') == 'pass' else 'bad'}'>Contact sheet review: {html.escape(rev.get('verdict', ''))} {html.escape(rev.get('note', ''))}</p>")
        if rq:
            parts.append("<ul>" + _li(rq.get("issues", []), "bad") + _li(rq.get("warnings", []), "warn") + "</ul>")
        if iq:
            ok_n = sum(1 for r in iq.get("images", []) if r.get("verdict") == "pass")
            parts.append(f"<p>Image QA: {ok_n}/{len(iq.get('images', []))} passed"
                         + (f" — failed: {html.escape(', '.join(iq.get('failed', [])))}" if iq.get("failed") else "") + "</p>")
        cap = (caps.get(a) or {}).get("caption") if isinstance(caps, dict) else None
        cap = cap or data.get("instagramCaption") or (data.get("instagram") or {}).get("caption", "")
        if cap:
            parts.append(f"<details><summary>Caption</summary><pre>{html.escape(str(cap))}</pre></details>")
        parts.append("</div></div>")

    out = vdir / "review.html"
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    print(build(ch, vs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
