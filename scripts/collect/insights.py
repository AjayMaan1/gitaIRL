#!/usr/bin/env python3
"""
collect_insights: pull Graph API media insights at fixed horizons after posting (HLD §4.2, §9.3).

Horizons are fixed offsets from `posted_at`, not wall-clock schedule slots — "72h" always means
72 hours after THIS post went up, so posts are comparable regardless of when they were made
(fixes the "log it 48h later" ad-hoc timing the old pre_post_check.py asked a human to do by hand).

Run every 5 minutes from cron/systemd (scripts/ops/ *.timer); each tick is a no-op sweep if nothing
is due. Idempotent: re-running after a partial failure just retries the still-missing horizons.

    python3 scripts/collect/insights.py --sweep
    python3 scripts/collect/insights.py --media-id 123 --horizon 72h     # manual backfill
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ig_credentials import load_credentials  # noqa: E402
from publish import graph_api  # noqa: E402
from warehouse.db import connect  # noqa: E402
from warehouse.writers import record_metric_snapshot  # noqa: E402

HORIZONS = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "72h": timedelta(hours=72),
           "7d": timedelta(days=7), "28d": timedelta(days=28)}

METRICS = ["views", "reach", "shares", "saved", "likes", "comments", "total_interactions",
          "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]  # VERIFY names against your pinned API version


def _due_media(con, force: bool = False) -> List[Dict[str, Any]]:
    """force=True ignores the clock and treats every missing horizon as due. Sandbox / backfill only —
    in production the horizon IS the measurement, so never force on a live account."""
    rows = con.execute("SELECT media_id, posted_at FROM posts WHERE posted_at IS NOT NULL").fetchall()
    have = {(r[0], r[1]) for r in con.execute("SELECT media_id, horizon FROM metric_snapshots").fetchall()}
    now = datetime.now()
    due = []
    for media_id, posted_at in rows:
        if posted_at is None:
            continue
        posted = posted_at if isinstance(posted_at, datetime) else datetime.fromisoformat(str(posted_at))
        for h, delta in HORIZONS.items():
            if (media_id, h) in have:
                continue
            if force or now >= posted + delta:
                due.append({"media_id": media_id, "horizon": h})
    return due


def _fetch_and_record(backend, media_id: str, horizon: str) -> Dict[str, Any]:
    raw = backend.insights(media_id, METRICS)
    values = {row["name"]: (row.get("values") or [{}])[0].get("value") for row in raw.get("data", [])}
    record_metric_snapshot(media_id, horizon, values, raw=raw)
    return values


def sweep(force: bool = False) -> Dict[str, Any]:
    creds = load_credentials()
    backend = graph_api.get_backend(creds)
    with connect() as con:
        due = _due_media(con, force=force)
    done = []
    for item in due:
        try:
            values = _fetch_and_record(backend, item["media_id"], item["horizon"])
            done.append({**item, "ok": True, "views": values.get("views")})
        except graph_api.RateLimited as e:
            print(f"[collect_insights] rate limited, stopping sweep early: {e}", file=sys.stderr)
            break
        except Exception as e:  # noqa: BLE001 — one bad media id must not stop the whole sweep
            done.append({**item, "ok": False, "error": str(e)})
    return {"checked": len(due), "done": done}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", action="store_true")
    ap.add_argument("--media-id")
    ap.add_argument("--horizon", choices=list(HORIZONS))
    ap.add_argument("--force", action="store_true", help="SANDBOX/BACKFILL ONLY: collect every missing horizon now, ignoring the clock")
    args = ap.parse_args()
    if args.media_id and args.horizon:
        creds = load_credentials()
        backend = graph_api.get_backend(creds)
        values = _fetch_and_record(backend, args.media_id, args.horizon)
        print(f"[collect_insights] {args.media_id}@{args.horizon}: {values}")
        return 0
    result = sweep(force=args.force)
    ok = sum(1 for d in result["done"] if d["ok"])
    print(f"[collect_insights] checked={result['checked']} recorded={ok} failed={result['checked'] - ok}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
