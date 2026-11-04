#!/usr/bin/env python3
"""
Publish one angle to Instagram (HLD §4.1). Replaces scripts/upload_instagram_reel.py, which looked
for the reel and caption in the old output/YYYY-MM-DD/ layout (ARCHITECTURE audit A2) and has been
left in place, unmodified, for manual/legacy use only.

Two entry points:
  publish_angle(...)   called by the `publish` DAG node. Verifies the certificate and every gate
                        (scripts/guard.py), builds the manifest, and either posts immediately
                        (`now=True`) or enqueues it for scripts/ops/publish_slot_tick.py. NEVER
                        posts something that failed a check — it holds the slot instead
                        (HLD principle 5 / §7 publishing breaker).
  execute_queued(...)   called by the slot tick at the scheduled time. Does the actual upload.

The caption is read from the angle JSON's `instagram.caption` (written by
generate_instagram_caption.py --json) — not parsed from instagram-captions.md. That field is
structured and already certified as part of the angle JSON; parsing markdown was fragile (A2).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import guard  # noqa: E402
from fidelity import verify_certificate  # noqa: E402
from ig_credentials import load_credentials  # noqa: E402,F401  (re-exported for backward compat)
from output_paths import OUTPUT_DIR, angle_dir, angle_json, normalize_angle  # noqa: E402
from publish import graph_api  # noqa: E402
from publish.manifest import ManifestError, build_manifest, manifest_path, write_manifest  # noqa: E402


def _record_manifest_best_effort(manifest: Dict[str, Any]) -> None:
    """Warehouse telemetry is advisory: if duckdb isn't installed or the file is briefly locked,
    publishing must still succeed (and the manifest on disk is the source of truth either way —
    a missed warehouse write can be backfilled from post-manifest.json)."""
    try:
        from warehouse.writers import record_post, record_post_manifest
        record_post_manifest(manifest)
        if manifest.get("mediaId"):
            record_post(manifest)
    except Exception as e:  # noqa: BLE001 — see docstring
        import logging
        logging.getLogger("publish").warning("warehouse write skipped: %s", e)

QUEUE_FILE = OUTPUT_DIR / "publish-queue.json"
MAX_ATTEMPTS = 5   # transient failures retried by the slot tick before the slot is held


class PublishHeld(RuntimeError):
    """Raised (and caught by the DAG node) when a post could not be made and the slot was held.
    This is a normal, expected outcome — not a bug — whenever a gate or guard says no."""


def _caption_for(chapter: int, verse: int, angle: str) -> str:
    data = json.loads(angle_json(chapter, verse, angle).read_text())
    instagram = data.get("instagram") or {}
    caption = instagram.get("caption")
    if not caption:
        raise ManifestError(
            f"no instagram.caption on {angle}/gita_verse.json — run generate_instagram_caption.py --json first"
        )
    return caption


def _load_queue() -> List[Dict[str, Any]]:
    if not QUEUE_FILE.exists():
        return []
    try:
        return json.loads(QUEUE_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return []


def _save_queue(items: List[Dict[str, Any]]) -> None:
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = QUEUE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(QUEUE_FILE)


def _hold(chapter: int, verse: int, angle: str, reasons: List[str]) -> Path:
    path = angle_dir(chapter, verse, angle) / "publish-hold.json"
    path.write_text(json.dumps({"at": datetime.now().isoformat(), "reasons": reasons}, indent=2) + "\n")
    guard.audit("publish_hold", {"chapter": chapter, "verse": verse, "angle": normalize_angle(angle), "reasons": reasons})
    return path


def preflight(chapter: int, verse: int, angle: str) -> List[str]:
    """Every reason publishing must NOT proceed. Empty list = clear to post."""
    reasons: List[str] = []
    if guard.kill_switch():
        reasons.append("kill switch is on")
    ok, gate_reasons = guard.gates_ready()
    if not ok:
        reasons.extend(gate_reasons)
    cert_ok, cert_msg = verify_certificate(angle_dir(chapter, verse, angle))
    if not cert_ok:
        reasons.append(f"certificate: {cert_msg}")
    video = angle_dir(chapter, verse, angle) / "gita-irl-final.mp4"
    if not video.exists():
        reasons.append(f"missing rendered video: {video}")
    # Render QA (asset checks + contact sheet + pre-post caption checks) is ADVISORY for the production run —
    # but "fail closed on publishing" means we do not POST something it flagged. Relax only deliberately.
    if os.environ.get("GITA_PUBLISH_REQUIRE_RENDER_QA", "1") == "1":
        rq = angle_dir(chapter, verse, angle).parent / "render-qa.json"
        if rq.exists():
            try:
                rep = json.loads(rq.read_text())
                mine = next((r for r in rep.get("angles", []) if r.get("angle") == normalize_angle(angle)), None)
                if mine is not None and not mine.get("pass"):
                    reasons.append("render QA failed: " + "; ".join(mine.get("issues", []))[:200])
            except (json.JSONDecodeError, OSError) as e:
                reasons.append(f"render QA report unreadable: {e}")
    return reasons


def publish_angle(chapter: int, verse: int, angle: str, *, slot: str, now: bool = False,
                  pair_id: Optional[str] = None, pair_order: Optional[int] = None,
                  playbook_version: Optional[str] = None, playbook_hash: Optional[str] = None,
                  experiments: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Build the manifest, run preflight, then either publish now or enqueue. Always returns the
    manifest dict (with mediaId still null if held/queued). Raises PublishHeld if preflight fails —
    the manifest is still written, with postedAt null, so the attempt is never lost."""
    manifest = build_manifest(chapter, verse, angle, slot=slot, pair_id=pair_id, pair_order=pair_order,
                              playbook_version=playbook_version, playbook_hash=playbook_hash,
                              experiments=experiments)
    reasons = preflight(chapter, verse, angle)
    if reasons:
        write_manifest(chapter, verse, angle, manifest)
        _record_manifest_best_effort(manifest)
        _hold(chapter, verse, angle, reasons)
        raise PublishHeld("; ".join(reasons))

    write_manifest(chapter, verse, angle, manifest)
    _record_manifest_best_effort(manifest)
    if now:
        return execute_queued({"chapter": chapter, "verse": verse, "angle": normalize_angle(angle), "slot": slot})

    queue = _load_queue()
    queue.append({"chapter": chapter, "verse": verse, "angle": normalize_angle(angle), "slot": slot,
                 "queuedAt": datetime.now().isoformat(), "status": "queued"})
    _save_queue(queue)
    return manifest


def execute_queued(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Do the actual network publish for one queue entry. Called by the slot tick, or directly by
    publish_angle(now=True). Re-runs preflight (state may have changed since enqueue — e.g. a kill
    switch flipped on): holding late is always safe; posting late is not."""
    chapter, verse, angle = entry["chapter"], entry["verse"], entry["angle"]
    reasons = preflight(chapter, verse, angle)
    if reasons:
        _hold(chapter, verse, angle, reasons)
        raise PublishHeld("; ".join(reasons))

    creds = load_credentials()
    backend = graph_api.get_backend(creds)
    ig_id = (creds or {}).get("instagram_account_id", "stub-account")
    caption = _caption_for(chapter, verse, angle)
    video = angle_dir(chapter, verse, angle) / "gita-irl-final.mp4"

    result = graph_api.publish_reel(backend, ig_id, video, caption)

    mpath = manifest_path(chapter, verse, angle)
    manifest = json.loads(mpath.read_text())
    manifest["mediaId"] = result["mediaId"]
    manifest["permalink"] = result["permalink"]
    manifest["postedAt"] = datetime.now().isoformat()
    write_manifest(chapter, verse, angle, manifest)
    _record_manifest_best_effort(manifest)
    guard.audit("published", {"chapter": chapter, "verse": verse, "angle": angle, "mediaId": result["mediaId"]})
    return manifest


def drain_due_queue(is_due) -> List[Dict[str, Any]]:
    """is_due(entry) -> bool. Used by scripts/ops/publish_slot_tick.py. Posts every due, still-queued
    entry; leaves everything else untouched. Held entries are removed from the queue (they are
    recorded in publish-hold.json and the audit log; they do not retry silently forever)."""
    queue = _load_queue()
    remaining, done = [], []
    for entry in queue:
        if entry.get("status") != "queued" or not is_due(entry):
            remaining.append(entry)
            continue
        try:
            manifest = execute_queued(entry)
            done.append({**entry, "status": "posted", "mediaId": manifest.get("mediaId")})
        except PublishHeld as e:
            done.append({**entry, "status": "held", "reason": str(e)})
        except Exception as e:  # noqa: BLE001 — transient API/network failure: retry next tick, up to MAX_ATTEMPTS
            attempts = int(entry.get("attempts", 0)) + 1
            if attempts >= MAX_ATTEMPTS:
                _hold(entry["chapter"], entry["verse"], entry["angle"], [f"gave up after {attempts} attempts: {e}"])
                done.append({**entry, "status": "held", "reason": f"{attempts} failed attempts: {e}"})
            else:
                remaining.append({**entry, "attempts": attempts, "lastError": str(e)[:300]})
    _save_queue(remaining)
    return done
