#!/usr/bin/env python3
"""
Drains output/publish-queue.json: posts every entry whose slot time has arrived (HLD §4.1, §9.3).

Run every 5 minutes from cron/systemd (ops/systemd/gitairl-publish-slot.timer). Idempotent: an
entry is removed from the queue the moment it is posted OR held; held entries are never retried
silently (they are in {angle}/publish-hold.json and the guard audit log — fix it and re-queue by
hand, or let the next daily run replace it).

    python3 scripts/ops/publish_slot_tick.py
    python3 scripts/ops/publish_slot_tick.py --dry-run     # show what's due, touch nothing
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _is_due(entry, now: datetime) -> bool:
    queued_at = entry.get("queuedAt", "")
    day = queued_at[:10] if queued_at else date.today().isoformat()
    hh, mm = (entry.get("slot") or "00:00").split(":")
    scheduled = datetime.combine(date.fromisoformat(day), dtime(int(hh), int(mm)))
    return now >= scheduled


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    now = datetime.now()

    if args.dry_run:
        from publish.instagram import _load_queue  # noqa: E402 (private helper, read-only use)
        due = [e for e in _load_queue() if e.get("status") == "queued" and _is_due(e, now)]
        print(f"[publish_slot_tick] DRY RUN: {len(due)} entry(ies) due now")
        for e in due:
            print(f"  BG {e['chapter']}.{e['verse']} / {e['angle']} @ {e['slot']}")
        return 0

    from publish.instagram import drain_due_queue  # noqa: E402
    done = drain_due_queue(lambda e: _is_due(e, now))
    for d in done:
        tag = "POSTED" if d["status"] == "posted" else "HELD"
        extra = d.get("mediaId") or d.get("reason", "")
        print(f"[publish_slot_tick] {tag} BG {d['chapter']}.{d['verse']}/{d['angle']} @ {d['slot']}: {extra}")
    if not done:
        print("[publish_slot_tick] nothing due")
    return 0


if __name__ == "__main__":
    sys.exit(main())
