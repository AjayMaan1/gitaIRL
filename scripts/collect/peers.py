#!/usr/bin/env python3
"""
collect_peers: public metadata for the peer watchlist, via Business Discovery and Hashtag Search
ONLY (HLD §4.2, §4.5, non-goal: no scraping). No-ops gracefully while scripts/data/peer-accounts.json
is empty (decision 6 in the HLD is pending).

Outlier flag: a peer post is an "outlier" if its (likes+comments) is > 3x that account's own
rolling median over its last 20 posts — comparable in spirit to the account-baseline normalisation
used for our own reward (HLD §4.4), but peer accounts only ever expose likes/comments via the
Graph API, not reach/views/shares, so the outlier bar is necessarily cruder for peers than for us.

Pattern extraction (hook form, length, topic, CTA, format) is a cheap LLM role operating on
CAPTIONS AND METADATA ONLY — never on copying wording. Feeds L4/analyst hypotheses in Phase 1+;
this module only collects and flags.

    python3 scripts/collect/peers.py --sweep
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ig_credentials import load_credentials  # noqa: E402
from llm import call_judge_json  # noqa: E402
from publish import graph_api  # noqa: E402
from warehouse.db import connect  # noqa: E402
from warehouse.writers import record_peer_post  # noqa: E402

WATCHLIST_PATH = Path(os.environ.get("GITA_PEER_WATCHLIST", Path(__file__).resolve().parent.parent / "data" / "peer-accounts.json"))
MAX_HASHTAGS_PER_WEEK = 30  # Graph API cap — do not raise without checking your quota

PATTERN_TEMPLATE = """Look at this Instagram Reel caption (spirituality/self-help niche). Extract structured
metadata only — never rewrite or quote more than 6 words of it verbatim.

CAPTION: {caption}

Return ONLY valid JSON:
{{"hookForm": "question|statement|scenario|stat|other", "hookWords": 8, "topic": "one or two words",
  "ctaType": "save|share|comment|none", "mentionsVerse": true}}"""


def _load_watchlist() -> Dict[str, Any]:
    if not WATCHLIST_PATH.exists():
        return {"accounts": [], "hashtags": []}
    return json.loads(WATCHLIST_PATH.read_text())


def _account_baseline(con, username: str) -> float:
    rows = con.execute(
        "SELECT like_count + comments_count FROM peer_posts WHERE username = ? ORDER BY ts DESC LIMIT 20",
        [username]).fetchall()
    vals = [r[0] for r in rows if r[0] is not None]
    return statistics.median(vals) if vals else 0.0


def _patterns_rule_based(caption: str) -> Dict[str, Any]:
    """Deterministic baseline (no LLM): good enough for outlier pattern counts, and what the offline
    harness exercises. The LLM version refines it when available."""
    first = re.split(r"[\n.!?]", caption.strip(), 1)[0] if caption else ""
    low = caption.lower()
    hook_form = "question" if "?" in (caption.split("\n", 1)[0] if caption else "") else ("stat" if re.search(r"\b\d{2,}%?\b", first) else "statement")
    cta = "save" if "save" in low else ("share" if ("share" in low or "send this" in low or "tag " in low) else ("comment" if "comment" in low else "none"))
    return {"hookForm": hook_form, "hookWords": len(first.split()), "topic": None, "ctaType": cta,
            "mentionsVerse": bool(re.search(r"\b(bg|gita)\s*\d+[.:]\d+", low)), "method": "rules"}


def extract_patterns(caption: str) -> Dict[str, Any]:
    base = _patterns_rule_based(caption)
    try:
        res = call_judge_json(PATTERN_TEMPLATE.format(caption=caption[:800]))
        if isinstance(res, dict) and res.get("hookForm"):
            return {**base, **res, "method": "llm"}
    except Exception:  # noqa: BLE001 — advisory only
        pass
    return base


def collect_account_posts(backend, username: str, ig_id: str = "me") -> int:
    try:
        resp = backend.business_discovery(
            ig_id, username,
            "media.limit(20){id,caption,media_type,like_count,comments_count,timestamp}"
        )
    except Exception as e:  # noqa: BLE001
        print(f"[collect_peers] {username}: {e}", file=sys.stderr)
        return 0
    media = (((resp.get("business_discovery") or {}).get("media") or {}).get("data")) or []
    n = 0
    with connect() as con:
        hist_rows = con.execute(
            "SELECT like_count + comments_count FROM peer_posts WHERE username = ? ORDER BY ts DESC LIMIT 20", [username]).fetchall()
    history = [r[0] for r in hist_rows if r[0] is not None]
    batch = [(m.get("like_count", 0) or 0) + (m.get("comments_count", 0) or 0) for m in media]
    for i, m in enumerate(media):
        likes, comments = m.get("like_count", 0) or 0, m.get("comments_count", 0) or 0
        # baseline = this account's median over history + the rest of this batch (excluding the post itself),
        # so the very first sweep can already flag an outlier instead of waiting a day for "history"
        others = history + [b for j, b in enumerate(batch) if j != i]
        baseline = statistics.median(others) if others else 0.0
        outlier = baseline > 0 and (likes + comments) > 3 * baseline
        patterns = extract_patterns(m.get("caption", "")) if outlier else {}
        record_peer_post(m["id"], username, m.get("caption", ""), m.get("media_type", ""),
                         likes, comments, m.get("timestamp"), outlier, patterns)
        n += 1
    return n


def sweep() -> Dict[str, Any]:
    watchlist = _load_watchlist()
    accounts = watchlist.get("accounts", [])
    if not accounts:
        return {"accounts": 0, "posts": 0, "note": "peer-accounts.json watchlist is empty (HLD decision 6 pending)"}
    creds = load_credentials()
    backend = graph_api.get_backend(creds)
    ig_id = (creds or {}).get("instagram_account_id", "stub-account")
    total = 0
    for acc in accounts:
        total += collect_account_posts(backend, acc["username"], ig_id)
    hashtags = watchlist.get("hashtags", [])[:MAX_HASHTAGS_PER_WEEK]
    for tag in hashtags:
        try:
            hid = backend.hashtag_search(ig_id, tag)
            if hid:
                backend.hashtag_top_media(hid, ig_id, "id,caption,like_count,comments_count,timestamp")
        except Exception as e:  # noqa: BLE001
            print(f"[collect_peers] #{tag}: {e}", file=sys.stderr)
    return {"accounts": len(accounts), "posts": total}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweep", action="store_true")
    ap.parse_args()
    result = sweep()
    print(f"[collect_peers] {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
