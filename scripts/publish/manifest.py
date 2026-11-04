#!/usr/bin/env python3
"""
Post Manifest builder (HLD §5.1).

build_manifest(chapter, verse, angle, ...) reads everything the pipeline already wrote for one
angle — text-variants.json, the angle's gita_verse.json, qa-certificate.json, render-qa.json —
and assembles ONE record that is the join key for everything downstream: Instagram media id,
every creative choice, every QA signal. A manifest is built (and written) whether or not the post
eventually succeeds, so a held post still leaves a trace.

This module does not talk to any network; scripts/publish/instagram.py does.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from output_paths import angle_dir, angle_json, normalize_angle, verse_dir  # noqa: E402
from verse_context import stable_hash  # noqa: E402
from classify_hook_type import is_famous  # noqa: E402
from lock_verse_meaning import hazard_entry  # noqa: E402

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"

# Coarse hook-type groupings for the learner (HLD L1 "hook_family" factor). Deliberately coarser
# than the 12 structural hook types so the arm set stays small enough to learn from ~2 posts/day
# (HLD §5). Revisit with real data in Phase 1; this is a starting taxonomy, not a fixed one.
HOOK_FAMILY = {
    "open_question": "question", "cliffhanger": "question",
    "pattern_interrupt": "pattern", "counterintuitive": "pattern", "what_if_reframe": "pattern",
    "micro_scenario": "scenario", "emotional_timestamp": "scenario", "confession": "scenario",
    "nobody_talks": "authority", "statistical_anchor": "authority", "direct_address": "authority",
    "paradox": "paradox",
}


class ManifestError(RuntimeError):
    pass


def _load(path: Path, default=None) -> Any:
    if not path.exists():
        return default
    with open(path) as f:
        return json.load(f)


def _rank_percentile(variants: List[Dict[str, Any]], variant_id: str) -> Optional[float]:
    """Fixes B6 (ARCHITECTURE audit): rankScore is rescaled per verse (best=10), so it cannot be
    compared across posts. rankPct is this variant's position among ELIGIBLE variants of the SAME
    verse, 0..1, 1.0 = best. Comparable across verses because it's a rank, not a score."""
    elig = [v for v in variants if not (v.get("fidelity") or {}).get("vetoed")]
    scored = [(v["id"], (v.get("scores") or {}).get("rankScore")) for v in elig]
    scored = [(vid, s) for vid, s in scored if s is not None]
    if not scored:
        return None
    scored.sort(key=lambda x: x[1])
    ids = [vid for vid, _ in scored]
    if variant_id not in ids:
        return None
    if len(ids) == 1:
        return 1.0
    idx = ids.index(variant_id)
    return round(idx / (len(ids) - 1), 4)


def _image_providers(angle_data: Dict[str, Any]) -> Dict[str, str]:
    """Best-effort: {slide -> provider} from the .provider-ledger the image actor writes, filtered
    to this angle's files. Never required; manifest validation does not depend on it."""
    providers: Dict[str, str] = {}
    ledger = angle_data.get("_imageProviders")  # optional, written by flow/images.py if present
    if isinstance(ledger, dict):
        providers.update(ledger)
    return providers


def _experiments_from_arms(arms: Dict[str, Any], data: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for factor, rec in arms.items():
        if not isinstance(rec, dict) or not rec.get("arm"):
            continue
        arm = rec["arm"]
        # tone is assigned per variant; record the arm THIS variant actually used
        if factor == "tone" and data.get("hookStrategy"):
            arm = data["hookStrategy"]
        out.append({"id": f"arm:{factor}", "factor": factor, "arm": str(arm), "propensity": float(rec.get("propensity", 1.0))})
    return out


def build_manifest(chapter: int, verse: int, angle: str, *, slot: str, pair_id: Optional[str] = None,
                   pair_order: Optional[int] = None, playbook_version: Optional[str] = None,
                   playbook_hash: Optional[str] = None, experiments: Optional[List[Dict[str, Any]]] = None,
                   platform: str = "instagram") -> Dict[str, Any]:
    slug = normalize_angle(angle)
    adir = angle_dir(chapter, verse, slug)
    ajson_path = angle_json(chapter, verse, slug)
    if not ajson_path.exists():
        raise ManifestError(f"{ajson_path} does not exist — qa_content/select must run before publish")
    data = _load(ajson_path)

    cert = _load(adir / "qa-certificate.json")
    if not cert:
        raise ManifestError(f"{adir}/qa-certificate.json missing — certify before publish")

    vdir = verse_dir(chapter, verse)
    tv = _load(vdir / "text-variants.json", default={})
    variants = tv.get("variants", [])
    variant = next((v for v in variants if v["id"] == slug or normalize_angle(v.get("angle", "")) == slug), {})

    render_qa = _load(adir.parent / "render-qa.json", default={"angles": []})
    angle_render = next((r for r in render_qa.get("angles", []) if r.get("angle") == slug), {})

    hook = data.get("hookQuestion", "") or data.get("hookShort", "")
    hook_type = data.get("hookType", "")
    instagram = data.get("instagram") or {}
    image_qa = _load(adir / "image-qa.json", default={"images": []})
    image_qa_rejected = sum(1 for im in image_qa.get("images", []) if im.get("verdict") != "pass")

    fid = variant.get("fidelity") or {}
    judge = ((variant.get("judgements") or {}).get("fidelity") or {}).get("scores", {})
    red_team = (variant.get("judgements") or {}).get("redTeam") or {}
    angle_fit = variant.get("angleFit") or {}

    manifest = {
        "schema": "post-manifest/1",
        "mediaId": None, "permalink": None, "platform": platform, "postedAt": None,
        "slot": slot, "pairId": pair_id, "pairOrder": pair_order,
        "verse": data.get("_id"), "chapter": chapter,
        # FIX: neither "famous" nor "hazard" is ever written onto the angle JSON — they're decided
        # on the fly by classify_hook_type.is_famous() and lock_verse_meaning.hazard_entry() from
        # data that IS on the angle JSON (_id, and the hazard-verses.json catalogue). Reading a
        # nonexistent "famous"/"_hazard" field silently manifested as always-False.
        "famous": is_famous(data.get("_id", "")),
        "hazard": bool(hazard_entry(data.get("_id", "")))
                 or (data.get("lockedMeaning") or {}).get("status") == "locked_conservative",
        "verseMode": data.get("verseMode", "teaching"),
        "lockStatus": (data.get("lockedMeaning") or {}).get("status", "unknown"),
        "variantId": slug,
        "textHash": cert.get("renderedFieldsHash", ""),
        "certificateHash": stable_hash(cert),
        "playbookVersion": playbook_version or data.get("playbookVersion"),
        "playbookHash": playbook_hash or data.get("playbookHash"),
        # L1 arm assignments recorded by select_daily_strategy (with propensities) become the post's
        # experiments, so the weekly facts can estimate effects with inverse-propensity weighting.
        "experiments": (experiments or []) + _experiments_from_arms(data.get("armAssignments") or {}, data),
        "choices": {
            "angle": data.get("angle", angle),
            "hookText": hook,
            "tone": data.get("hookStrategy", ""),
            "hookType": hook_type,
            "hookFamily": HOOK_FAMILY.get(hook_type),
            "hookChars": len(hook),
            "hookWords": len(hook.split()) if hook else 0,
            "structure": data.get("reelStructure", ""),
            "reelFlow": [s.get("type") for s in (data.get("reelFlow") or [])],
            "durationSec": float(str(data.get("estimatedDuration", "0")).rstrip("s") or 0),
            "visualStyle": data.get("_visualStyle"),
            "krishnaTradition": data.get("_krishnaTradition"),
            "imageProviders": _image_providers(data),
            "audio": data.get("_audioArm", "none"),
            "cta": {"intent": instagram.get("ctaIntent"), "text": instagram.get("cta", "")},
            "hashtagSet": instagram.get("hashtagSet"),
            "pinnedCommentType": instagram.get("pinnedCommentType"),
            "coverSource": "cover.png",
        },
        "qa": {
            "repairRounds": variant.get("repairRound", 0),
            "judgeScores": judge,
            "redTeamRefuted": len(red_team.get("refuted", [])),
            "imageQaRejected": image_qa_rejected,
            "verseFit": angle_fit.get("verseFit"),
            "rankPct": _rank_percentile(variants, slug),
        },
    }
    return manifest


def validate_manifest(manifest: Dict[str, Any]) -> None:
    try:
        import jsonschema
    except ImportError:
        return
    with open(SCHEMAS_DIR / "post-manifest.schema.json") as f:
        schema = json.load(f)
    jsonschema.validate(manifest, schema)


def manifest_path(chapter: int, verse: int, angle: str) -> Path:
    return angle_dir(chapter, verse, angle) / "post-manifest.json"


def write_manifest(chapter: int, verse: int, angle: str, manifest: Dict[str, Any]) -> Path:
    validate_manifest(manifest)
    path = manifest_path(chapter, verse, angle)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)
    return path
