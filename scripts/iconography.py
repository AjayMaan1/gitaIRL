#!/usr/bin/env python3
"""
Iconography as code (Phase 2, WP-C / G11).

Loads scripts/data/iconography-rules.json and exposes:
  speaker_must(speaker, chapter)      -> positive attributes to put in the prompt
  negative_block(speaker, chapter)    -> "ICONOGRAPHY (NEGATIVE): ..." text appended to EVERY prompt
  is_forbidden_library_path(path, ch) -> True for post-Gita events and out-of-chapter Vishvarupa images
  rules_brief(speaker, chapter)       -> compact rule text for image reviewers (they must report ruleViolations)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

RULES_PATH = Path(__file__).resolve().parent / "data" / "iconography-rules.json"
_CACHE: Dict = {}


def rules() -> Dict:
    if not _CACHE:
        with open(RULES_PATH) as f:
            _CACHE.update(json.load(f))
    return _CACHE


def _char_key(speaker: str, chapter: int) -> str:
    if speaker == "Sri Krishna" and chapter == 11:
        return "Sri Krishna (Vishvarupa)"
    return speaker if speaker in rules().get("characters", {}) else "Sri Krishna"


def speaker_must(speaker: str, chapter: int) -> List[str]:
    return list(rules()["characters"].get(_char_key(speaker, chapter), {}).get("must", []))


def speaker_must_not(speaker: str, chapter: int) -> List[str]:
    r = rules()
    out = list(r["characters"].get(_char_key(speaker, chapter), {}).get("mustNot", []))
    if speaker == "Sri Krishna" and chapter != 11:
        out.append("Vishvarupa / cosmic multi-armed form (Chapter 11 only)")
    return out


def negative_block(speaker: str, chapter: int) -> str:
    r = rules()
    items = speaker_must_not(speaker, chapter) + r["fusion"]["mustNot"] + [f"scene of: {e}" for e in r["timeline"]["forbiddenEvents"]]
    return ("ICONOGRAPHY (NEGATIVE, never depict): " + "; ".join(items) + ". "
            f"Timeline: {r['timeline']['gitaMoment']}.")


def is_forbidden_library_path(path: str, chapter: int) -> bool:
    p = str(path).replace("\\", "/")
    idx = p.find("library/")
    rel = p[idx:] if idx >= 0 else p
    for prefix, tag in rules().get("libraryTags", {}).items():
        if rel.startswith(prefix):
            if tag == "post-gita":
                return True
            if tag == "vishvarupa" and chapter != 11:
                return True
    return False


def rules_brief(speaker: str, chapter: int) -> str:
    r = rules()
    must = "; ".join(speaker_must(speaker, chapter)) or "(none)"
    must_not = "; ".join(speaker_must_not(speaker, chapter)) or "(none)"
    return (f"ICONOGRAPHY RULES for {speaker} (chapter {chapter}):\n"
            f"  MUST: {must}\n"
            f"  MUST NOT: {must_not}\n"
            f"  NO FUSION: {'; '.join(r['fusion']['mustNot'])}\n"
            f"  TIMELINE: {r['timeline']['gitaMoment']}. Never: {'; '.join(r['timeline']['forbiddenEvents'][:6])}...\n"
            f"  Report every violation in \"ruleViolations\" (empty list if none). A violation is a rewrite/fail, not a score.")
