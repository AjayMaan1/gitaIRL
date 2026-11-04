"""
Per-run time breakdown.

Every run appends one record to output/run-history.jsonl:
    nodes (elapsed, status), phases (text / visual prep / images / render / qa), per-angle image + render
    seconds, per-image provider + seconds, LLM telemetry (calls, llm-seconds, per tag), wall total.

    python3 scripts/daily_pipeline.py --report          # last 10 runs, phase table + the latest run in detail
    python3 scripts/daily_pipeline.py --report 30
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

PHASES = {
    "text":        ["fetch", "preflight", "lock", "research", "strategy", "generate", "screen", "review", "select", "qa_content"],
    "visual prep": ["image_prompts", "visual_editor", "captions"],
    "assets":      ["assets"],
    "qa + commit": ["qa_render", "commit"],
}


def _history_path() -> Path:
    from output_paths import OUTPUT_DIR
    return OUTPUT_DIR / "run-history.jsonl"


def _image_timings(ctx) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for p in ctx.vdir.glob("**/.timings.jsonl"):
        for line in p.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return rows


def build_record(ctx, summary: Dict[str, Any], total: float, ok: bool) -> Dict[str, Any]:
    nodes = summary["nodes"]
    phases = {ph: round(sum(nodes.get(n, {}).get("elapsed", 0) for n in names), 1) for ph, names in PHASES.items()}
    assets = (ctx.vdir / "flow-manifest.json")
    timings: Dict[str, Any] = {}
    try:
        timings = json.loads(assets.read_text())["nodes"].get("assets", {}).get("result", {}).get("timings", {})
    except (OSError, json.JSONDecodeError, KeyError):
        pass
    imgs = _image_timings(ctx)
    by_prov: Dict[str, Dict[str, float]] = {}
    for r in imgs:
        d = by_prov.setdefault(r.get("provider", "?"), {"n": 0, "seconds": 0.0})
        d["n"] += 1
        d["seconds"] += float(r.get("seconds", 0))
    return {
        "at": datetime.now().isoformat(timespec="seconds"), "verse": f"BG{ctx.chapter}.{ctx.verse}", "ok": ok,
        "wall": round(total, 1), "phases": phases,
        "nodes": {k: {"s": v["elapsed"], "status": v["status"]} for k, v in nodes.items()},
        "angles": timings, "images": {"count": len(imgs), "by_provider": by_prov},
        "llm": summary.get("llm", {}),
    }


def append_history(record: Dict[str, Any]) -> None:
    p = _history_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_history(last: int = 10) -> List[Dict[str, Any]]:
    p = _history_path()
    if not p.exists():
        return []
    rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    return rows[-last:]


def _fmt(s: float) -> str:
    return f"{s:5.0f}s" if s < 90 else f"{s / 60:4.1f}m"


def print_report(last: int = 10) -> None:
    rows = load_history(last)
    if not rows:
        print("no runs recorded yet (output/run-history.jsonl)")
        return
    print(f"\nLast {len(rows)} run(s) — phase breakdown")
    print(f"{'when':17s} {'verse':9s} {'ok':3s} {'text':>7s} {'visual':>7s} {'assets':>7s} {'qa':>7s} {'TOTAL':>7s}  {'LLM calls':>9s} {'llm-s':>6s}")
    for r in rows:
        ph = r["phases"]
        llm = r.get("llm", {})
        print(f"{r['at'][:16]:17s} {r['verse']:9s} {'ok' if r['ok'] else 'FAIL':3s} {_fmt(ph.get('text', 0)):>7s} "
              f"{_fmt(ph.get('visual prep', 0)):>7s} {_fmt(ph.get('assets', 0)):>7s} {_fmt(ph.get('qa + commit', 0)):>7s} "
              f"{_fmt(r['wall']):>7s}  {llm.get('calls', 0):>9d} {llm.get('wall_seconds_in_llm', 0):>6.0f}")
    r = rows[-1]
    print(f"\nLatest run {r['verse']} @ {r['at']} — per node")
    for name, v in r["nodes"].items():
        if v["s"] > 0 or v["status"] != "skipped":
            bar = "#" * min(60, int(v["s"] / max(1.0, r["wall"] / 60)))
            print(f"  {name:14s} {v['status']:9s} {_fmt(v['s']):>7s}  {bar}")
    if r.get("angles"):
        print("\n  per angle (assets):")
        for a in sorted(set(r["angles"].get("images", {})) | set(r["angles"].get("render", {}))):
            print(f"    {a:22s} images {_fmt(r['angles'].get('images', {}).get(a, 0)):>7s}   render {_fmt(r['angles'].get('render', {}).get(a, 0)):>7s}")
    if r.get("images", {}).get("count"):
        print(f"\n  images: {r['images']['count']} generated")
        for prov, d in r["images"]["by_provider"].items():
            print(f"    {prov:12s} n={d['n']:<3d} avg {_fmt(d['seconds'] / max(1, d['n'])):>7s}  total {_fmt(d['seconds']):>7s}")
    if r.get("llm", {}).get("by_tag"):
        print(f"\n  LLM: {r['llm']['calls']} calls, {r['llm']['wall_seconds_in_llm']:.0f} llm-seconds, max in-flight {r['llm'].get('max_in_flight')}")
        for tag, n in r["llm"]["by_tag"].items():
            print(f"    {tag:12s} {n}")
    print()
