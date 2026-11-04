#!/usr/bin/env python3
"""Thin, typed writer functions over warehouse.connect(). Every collector and the publish node go
through these rather than writing raw SQL, so the schema has exactly one set of call sites."""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from warehouse.db import connect, upsert  # noqa: E402


def record_post_manifest(manifest: Dict[str, Any]) -> None:
    """Called right after a manifest is written to disk — posted, queued, or held. If mediaId is
    still null (queued/held), only post_manifests gets a row; `posts` (which needs a media id as its
    key) is written later by record_post() once execute_queued() fills it in."""
    with connect() as con:
        upsert(con, "post_manifests", {
            "media_id": manifest.get("mediaId") or f"pending:{manifest['verse']}:{manifest['variantId']}",
            "chapter": manifest["chapter"], "verse": int(manifest["verse"].split(".")[-1]) if "." in str(manifest["verse"]) else None,
            "variant_id": manifest["variantId"], "manifest": manifest,
            "certificate_hash": manifest.get("certificateHash"), "text_hash": manifest.get("textHash"),
            "updated_at": datetime.now(),
        }, ["media_id"])


def record_post(manifest: Dict[str, Any], run_id: Optional[str] = None) -> None:
    """Called once a manifest has a real mediaId (execute_queued succeeded)."""
    if not manifest.get("mediaId"):
        return
    with connect() as con:
        upsert(con, "posts", {
            "media_id": manifest["mediaId"], "platform": manifest.get("platform", "instagram"),
            "verse_id": manifest["verse"], "chapter": manifest["chapter"], "variant_id": manifest["variantId"],
            "run_id": run_id, "posted_at": manifest.get("postedAt"), "slot": manifest.get("slot"),
            "permalink": manifest.get("permalink"), "pair_id": manifest.get("pairId"), "pair_order": manifest.get("pairOrder"),
        }, ["media_id"])
        # the manifest row's key changes from "pending:..." to the real media id
        upsert(con, "post_manifests", {
            "media_id": manifest["mediaId"], "chapter": manifest["chapter"],
            "verse": int(manifest["verse"].split(".")[-1]) if "." in str(manifest["verse"]) else None,
            "variant_id": manifest["variantId"], "manifest": manifest,
            "certificate_hash": manifest.get("certificateHash"), "text_hash": manifest.get("textHash"),
            "updated_at": datetime.now(),
        }, ["media_id"])
        con.execute("DELETE FROM post_manifests WHERE media_id LIKE 'pending:%' AND json_extract_string(manifest, '$.variantId') = ? AND json_extract_string(manifest, '$.verse') = ?",
                    [manifest["variantId"], manifest["verse"]])
        for exp in manifest.get("experiments", []):
            upsert(con, "experiment_assignments", {"media_id": manifest["mediaId"], "exp_id": exp["id"], "arm": exp["arm"], "propensity": exp["propensity"]}, ["media_id", "exp_id"])
    _maybe_close_pair(manifest)


def _maybe_close_pair(manifest: Dict[str, Any]) -> None:
    pair_id = manifest.get("pairId")
    if not pair_id:
        return
    with connect() as con:
        rows = con.execute("SELECT media_id, pair_order FROM posts WHERE pair_id = ? ORDER BY pair_order", [pair_id]).fetchall()
        if len(rows) < 2:
            return
        (a, _), (b, _) = rows[0], rows[1]
        upsert(con, "pairs", {"pair_id": pair_id, "verse_id": manifest["verse"], "media_a": a, "media_b": b,
                              "winner": None, "reward_delta": None, "computed_at": None}, ["pair_id"])


def record_metric_snapshot(media_id: str, horizon: str, values: Dict[str, Any], raw: Optional[Dict[str, Any]] = None) -> None:
    with connect() as con:
        upsert(con, "metric_snapshots", {
            "media_id": media_id, "horizon": horizon, "collected_at": datetime.now(),
            "views": values.get("views"), "reach": values.get("reach"), "shares": values.get("shares"),
            "saved": values.get("saved"), "likes": values.get("likes"), "comments": values.get("comments"),
            "total_interactions": values.get("total_interactions"), "avg_watch_time": values.get("ig_reels_avg_watch_time"),
            "total_watch_time": values.get("ig_reels_video_view_total_time"), "raw": raw or values,
        }, ["media_id", "horizon"])


def record_comment(media_id: str, comment_id: str, text: str, label: Optional[str], ts: Optional[str]) -> None:
    with connect() as con:
        upsert(con, "comments", {"comment_id": comment_id, "media_id": media_id, "text": text, "label": label,
                                 "ts": ts, "collected_at": datetime.now()}, ["comment_id"])


def record_qa_events(run_id: str, events: List[Dict[str, Any]]) -> None:
    with connect() as con:
        for seq, ev in enumerate(events):
            upsert(con, "qa_events", {
                "run_id": run_id, "variant_id": ev.get("variantId", ""), "stage": ev.get("stage", ""),
                "outcome": ev.get("outcome", ""), "criterion": ev.get("criterion"), "quote": ev.get("quote"),
                "features": ev.get("features", {}), "seq": seq,
            }, ["run_id", "variant_id", "stage", "seq"])


def record_run(run_id: str, verse_id: str, chapter: int, verse: int, node_timings: Dict[str, Any],
              llm_by_role: Dict[str, Any], playbook_version: Optional[str] = None) -> None:
    with connect() as con:
        upsert(con, "runs", {"run_id": run_id, "verse_id": verse_id, "chapter": chapter, "verse": verse,
                             "started_at": datetime.now(), "node_timings": node_timings, "llm_by_role": llm_by_role,
                             "playbook_version": playbook_version}, ["run_id"])


def record_account_daily(day: str, followers: Optional[int], reach: Optional[int], raw: Dict[str, Any]) -> None:
    with connect() as con:
        upsert(con, "account_daily", {"date": day, "followers": followers, "reach": reach, "raw": raw}, ["date"])


def record_peer_post(peer_media_id: str, username: str, caption: str, media_type: str, like_count: int,
                     comments_count: int, ts: Optional[str], outlier: bool, extracted_patterns: Optional[Dict[str, Any]] = None) -> None:
    with connect() as con:
        upsert(con, "peer_posts", {"peer_media_id": peer_media_id, "username": username, "caption": caption,
                                   "media_type": media_type, "like_count": like_count, "comments_count": comments_count,
                                   "ts": ts, "outlier": outlier, "extracted_patterns": extracted_patterns or {},
                                   "collected_at": datetime.now()}, ["peer_media_id"])


def record_playbook_version(version: str, hash_: str, state: str, parent: Optional[str],
                            diff: Dict[str, Any], evidence: Optional[str]) -> None:
    with connect() as con:
        upsert(con, "playbook_versions", {"version": version, "hash": hash_, "state": state, "parent_version": parent,
                                          "diff": diff, "evidence_ref": evidence, "promoted_at": datetime.now()}, ["version"])


def record_post_reward(row: Dict[str, Any]) -> None:
    with connect() as con:
        upsert(con, "post_rewards", {**row, "computed_at": datetime.now()}, ["media_id"])


def record_arm_admissibility(factor: str, arm: str, verse_mode: str, uses: int, failures: int, admissibility: float) -> None:
    with connect() as con:
        upsert(con, "arm_admissibility", {"factor": factor, "arm": arm, "verse_mode": verse_mode, "uses": uses,
                                          "failures": failures, "admissibility": admissibility, "computed_at": datetime.now()},
               ["factor", "arm", "verse_mode"])
