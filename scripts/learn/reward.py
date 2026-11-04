#!/usr/bin/env python3
"""
Reward: one number per post, account-detrended (HLD §4.4).

    rate(m)    = m / reach                       m ∈ {shares, saved}   (follows when the API exposes it)
    watch_thru = avg_watch_time / durationSec
    z(x)       = (log1p(x) − median_prev) / MAD_prev     over the previous ≤28 posts (by posted_at)
    reward     = 0.40·z(shares) + 0.25·z(saved) + 0.25·z(watch) + 0.10·z(follows)

Why a rolling baseline: a 3x view spike in festival week is not a tone win; what we want is "better
than this account was doing just before". With < MIN_BASELINE earlier posts the z-score falls back
to a plain centred value against whatever history exists (and `baseline_n` records how thin it was,
so the analyst can discount early rewards).

admissible = certified (always true for posted reels) ∧ repairRounds ≤ 1 ∧ trust share < 0.2
Weights come from the Playbook (owner-set, never learner-written).
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

HORIZON = "72h"
MIN_BASELINE = 5
BASELINE_WINDOW = 28
TRUST_LABELS = ("wrong_meaning", "disrespect", "sectarian")
TRUST_MAX_SHARE = 0.2


def _z(x: Optional[float], history: List[float]) -> float:
    if x is None:
        return 0.0
    lx = math.log1p(max(x, 0.0))
    hist = [math.log1p(max(h, 0.0)) for h in history if h is not None]
    if len(hist) < 2:
        return 0.0 if not hist else max(-3.0, min(3.0, lx - hist[0]))
    med = statistics.median(hist)
    mad = statistics.median([abs(h - med) for h in hist])
    # Floor the MAD RELATIVE to the median: per-reach rates live around 0.005-0.05, so an absolute floor
    # (the first draft used 0.05) would have flattened every z-score to ~0 and nothing would ever learn.
    mad = max(mad, 0.1 * abs(med), 1e-6)
    return max(-3.0, min(3.0, (lx - med) / (1.4826 * mad)))


def _trust_share(con, media_id: str) -> float:
    rows = con.execute("SELECT label, COUNT(*) FROM comments WHERE media_id = ? GROUP BY label", [media_id]).fetchall()
    total = sum(n for _, n in rows)
    if total == 0:
        return 0.0
    bad = sum(n for lbl, n in rows if lbl in TRUST_LABELS)
    return bad / total


def compute_rewards(con, weights: Dict[str, float], horizon: str = HORIZON) -> List[Dict[str, Any]]:
    """Compute (and return) the reward row for every post that has a snapshot at `horizon`. Pure
    read on the warehouse; the caller persists rows via warehouse.writers.record_post_reward."""
    rows = con.execute(f"""
        SELECT p.media_id, p.posted_at, pm.manifest, s.shares, s.saved, s.reach, s.avg_watch_time, s.views
        FROM posts p
        JOIN post_manifests pm ON pm.media_id = p.media_id
        JOIN metric_snapshots s ON s.media_id = p.media_id AND s.horizon = ?
        ORDER BY p.posted_at
    """, [horizon]).fetchall()
    out: List[Dict[str, Any]] = []
    hist_shares: List[float] = []
    hist_saved: List[float] = []
    hist_watch: List[float] = []
    for media_id, posted_at, manifest_json, shares, saved, reach, avg_watch, views in rows:
        manifest = json.loads(manifest_json) if isinstance(manifest_json, str) else (manifest_json or {})
        choices = manifest.get("choices", {})
        qa = manifest.get("qa", {})
        reach = reach or 0
        r_shares = (shares or 0) / reach if reach else None
        r_saved = (saved or 0) / reach if reach else None
        dur = float(choices.get("durationSec") or 0) or None
        watch = (avg_watch / dur) if (avg_watch is not None and dur) else None

        base_n = len(hist_shares)
        z_sh = _z(r_shares, hist_shares[-BASELINE_WINDOW:])
        z_sv = _z(r_saved, hist_saved[-BASELINE_WINDOW:])
        z_w = _z(watch, hist_watch[-BASELINE_WINDOW:])
        z_f = 0.0  # follows per reach: not exposed per media by the API as far as we know (HLD §3.1)
        reward = (weights.get("shares", 0.4) * z_sh + weights.get("saved", 0.25) * z_sv
                  + weights.get("watch", 0.25) * z_w + weights.get("follows", 0.1) * z_f)
        trust = _trust_share(con, media_id)
        admissible = int(qa.get("repairRounds") or 0) <= 1 and trust < TRUST_MAX_SHARE
        out.append({
            "media_id": media_id, "horizon": horizon, "reward": round(reward, 4), "admissible": admissible,
            "z_shares": round(z_sh, 4), "z_saved": round(z_sv, 4), "z_watch": round(z_w, 4), "z_follows": 0.0,
            "baseline_n": base_n,
            "features": {"tone": choices.get("tone"), "hook_family": choices.get("hookFamily"),
                         "cta_intent": (choices.get("cta") or {}).get("intent"), "visual_style": choices.get("visualStyle"),
                         "slot": manifest.get("slot"), "angle": choices.get("angle"), "verse_mode": manifest.get("verseMode"),
                         "verse": manifest.get("verse"), "hook_text": choices.get("hookText"), "pair_id": manifest.get("pairId")},
        })
        if r_shares is not None:
            hist_shares.append(r_shares)
        if r_saved is not None:
            hist_saved.append(r_saved)
        if watch is not None:
            hist_watch.append(watch)
    return out
