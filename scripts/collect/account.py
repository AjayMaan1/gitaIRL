#!/usr/bin/env python3
"""
collect_account: daily account-level snapshot (followers, reach) used to de-trend post-level
rewards (HLD §4.4 — reward is normalised against a rolling baseline, which needs this series).

    python3 scripts/collect/account.py
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ig_credentials import load_credentials  # noqa: E402
from publish import graph_api  # noqa: E402
from warehouse.writers import record_account_daily  # noqa: E402

METRICS = ["follower_count", "reach"]  # VERIFY names/availability against your pinned API version


def collect(day: str = None) -> Dict[str, Any]:
    day = day or date.today().isoformat()
    creds = load_credentials()
    backend = graph_api.get_backend(creds)
    ig_id = (creds or {}).get("instagram_account_id", "stub-account")
    raw = backend.account_insights(ig_id, METRICS)
    values = {row["name"]: (row.get("values") or [{}])[0].get("value") for row in raw.get("data", [])}
    record_account_daily(day, values.get("follower_count"), values.get("reach"), raw)
    return {"date": day, **values}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    args = ap.parse_args()
    result = collect(args.date)
    print(f"[collect_account] {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
