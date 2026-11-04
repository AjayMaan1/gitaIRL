#!/usr/bin/env python3
"""
Verse identity, speaker/unit awareness, and pipeline state.

Every stage of the pipeline must:
  1. resolve the verse it works on via `verse_id(ch, vs)` (canonical "BG2.47", no space),
  2. load the base JSON via `load_base(ch, vs)` (output/{ch}/{vs}/gita_verse.json),
  3. call `assert_identity(ch, vs, data)` before touching anything.

This module also owns:
  - speaker role / verse mode classification (teacher | questioner | narrator),
  - multi-verse unit lookup (scripts/data/verse-units.json),
  - pipeline-state.json read/write.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from output_paths import (  # noqa: F401  (re-exported for convenience)
    LATEST_VERSE_FILE,
    OUTPUT_DIR,
    base_json,
    verse_dir,
    ensure_verse_dir,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
UNITS_FILE = DATA_DIR / "verse-units.json"
SPEAKER_OVERRIDES_FILE = DATA_DIR / "speaker-overrides.json"

SCHEMA_VERSION = 2


class IdentityError(RuntimeError):
    """Raised when an artifact does not belong to the verse the stage is working on."""


# ── Verse IDs ────────────────────────────────────────────────────────────────

_ID_RE = re.compile(r"^\s*BG\s*(\d{1,2})\s*[.:]\s*(\d{1,3})\s*$", re.IGNORECASE)


def verse_id(chapter: int, verse: int) -> str:
    """Canonical verse id: 'BG2.47' (never 'BG 2.47')."""
    return f"BG{int(chapter)}.{int(verse)}"


def parse_verse_id(text: str) -> Tuple[int, int]:
    """Parse 'BG2.47', 'BG 2.47', 'bg2:47' -> (2, 47). Raises ValueError otherwise."""
    m = _ID_RE.match(text or "")
    if not m:
        raise ValueError(f"Not a verse id: {text!r}")
    return int(m.group(1)), int(m.group(2))


def normalize_verse_id(text: str) -> str:
    return verse_id(*parse_verse_id(text))


# ── Speaker role / verse mode ────────────────────────────────────────────────

SPEAKER_ROLE = {
    "Sri Krishna": "teacher",
    "Arjuna": "questioner",
    "Sanjaya": "narrator",
    "Dhritarashtra": "narrator",
}

DEFAULT_MODE_FOR_ROLE = {
    "teacher": "teaching",
    "questioner": "question",
    "narrator": "narration",
}


def speaker_english(speaker_sanskrit: str) -> str:
    """Map dataset speaker strings (several spellings) to English names."""
    s = (speaker_sanskrit or "").replace(" ", "")
    if "भगवान" in s:
        return "Sri Krishna"
    if "अर्जुन" in s:
        return "Arjuna"
    if "सञ्जय" in s or "संजय" in s:
        return "Sanjaya"
    if "धृतराष्ट्र" in s:
        return "Dhritarashtra"
    return speaker_sanskrit or "Sri Krishna"


def _load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with open(path) as f:
        return json.load(f)


def _in_range(vid: str, start: str, end: str) -> bool:
    c, v = parse_verse_id(vid)
    sc, sv = parse_verse_id(start)
    ec, ev = parse_verse_id(end)
    return (sc, sv) <= (c, v) <= (ec, ev)


def classify_speaker(speaker_sanskrit: str, vid: str) -> Dict[str, Any]:
    """Return {'speaker', 'speakerRole', 'verseMode', 'answeredIn'} for a verse."""
    eng = speaker_english(speaker_sanskrit)
    role = SPEAKER_ROLE.get(eng, "teacher")
    mode = DEFAULT_MODE_FOR_ROLE[role]
    overrides = _load_json(SPEAKER_OVERRIDES_FILE)
    for rng in overrides.get("ranges", []):
        if _in_range(vid, rng["from"], rng["to"]):
            mode = rng["mode"]
            break
    answered_in = overrides.get("answeredIn", {}).get(vid)
    if mode == "question" and answered_in is None:
        # A question we have no recorded answer for: still a question, flagged for review
        answered_in = None
    return {
        "speaker": eng,
        "speakerRole": role,
        "verseMode": mode,
        "answeredIn": answered_in,
    }


# ── Units ────────────────────────────────────────────────────────────────────

def load_units() -> List[Dict[str, Any]]:
    return _load_json(UNITS_FILE).get("units", [])


def unit_for(vid: str) -> Dict[str, Any]:
    """Return the unit dict containing vid, or a singleton unit."""
    vid = normalize_verse_id(vid)
    for u in load_units():
        if vid in [normalize_verse_id(x) for x in u["unit"]]:
            return {"unit": [normalize_verse_id(x) for x in u["unit"]], "label": u["label"], "reason": u.get("reason", "")}
    ch, vs = parse_verse_id(vid)
    return {"unit": [vid], "label": f"{ch}.{vs}", "reason": ""}


def unit_last_verse(vid: str) -> Tuple[int, int]:
    """(chapter, verse) of the last member of the unit containing vid."""
    u = unit_for(vid)
    return parse_verse_id(u["unit"][-1])


# ── Sanskrit line cleaning ───────────────────────────────────────────────────

_UVACA_RE = re.compile(r"(?:उवाच|ुवाच)\s*[|।॥]*\s*$")
_VERSE_SUFFIX_RE = re.compile(r"\s*(?:\|\||।।|॥)\s*[\d०-९]+\s*[-.–]\s*[\d०-९]+\s*(?:\|\||।।|॥)\s*$")


def split_sanskrit(slok: str) -> Tuple[Optional[str], List[str]]:
    """
    Split the dataset `slok` into (attributionLine, sanskritLines).

    - Removes the 'X उवाच' attribution line (any spelling/punctuation) and returns it separately.
    - Strips the trailing verse number marker (।।2.47।। / ||२-४७||).
    """
    raw = [ln.strip() for ln in (slok or "").split("\n") if ln.strip()]
    attribution = None
    lines: List[str] = []
    for ln in raw:
        if _UVACA_RE.search(ln) and len(ln) <= 40:
            attribution = ln
            continue
        cleaned = _VERSE_SUFFIX_RE.sub("॥", ln).strip()
        lines.append(cleaned)
    return attribution, [ln for ln in lines if ln]


# ── Hashing ──────────────────────────────────────────────────────────────────

def stable_hash(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def source_hash(data: Dict[str, Any]) -> str:
    """Hash of the scripture layer: Sanskrit + literal translation + sources."""
    return stable_hash({
        "sanskritLines": data.get("sanskritLines", []),
        "literalTranslation": data.get("literalTranslation", {}),
        "sources": data.get("sources", {}),
    })


def lock_hash(locked: Dict[str, Any]) -> str:
    return stable_hash({k: locked.get(k) for k in ("anchorMeaning", "universalPrinciple", "meaningBoundary", "tension", "verseMode")})


# ── Base JSON & identity ─────────────────────────────────────────────────────

def load_base(chapter: int, verse: int) -> Dict[str, Any]:
    """Load output/{ch}/{vs}/gita_verse.json and assert it is the right verse."""
    path = base_json(chapter, verse)
    if not path.exists():
        raise IdentityError(
            f"Base verse file missing: {path}. Run fetch_gita_verse.py --chapter {chapter} --verse {verse} first."
        )
    with open(path) as f:
        data = json.load(f)
    assert_identity(chapter, verse, data, str(path))
    return data


def save_base(chapter: int, verse: int, data: Dict[str, Any]) -> Path:
    assert_identity(chapter, verse, data, "save_base")
    ensure_verse_dir(chapter, verse)
    path = base_json(chapter, verse)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


def assert_identity(chapter: int, verse: int, data: Dict[str, Any], where: str = "") -> None:
    """Raise IdentityError if `data` does not describe verse (chapter, verse)."""
    expected = verse_id(chapter, verse)
    got_id = data.get("_id") or (data.get("verseRef") or {}).get("id")
    got_ch, got_vs = data.get("chapter"), data.get("verse")
    problems = []
    if got_id:
        try:
            if normalize_verse_id(got_id) != expected:
                problems.append(f"_id={got_id!r}")
        except ValueError:
            problems.append(f"_id unparseable: {got_id!r}")
    else:
        problems.append("_id missing")
    if got_ch is not None and got_vs is not None:
        try:
            if (int(got_ch), int(got_vs)) != (int(chapter), int(verse)):
                problems.append(f"chapter/verse={got_ch}/{got_vs}")
        except (TypeError, ValueError):
            problems.append(f"chapter/verse not numeric: {got_ch!r}/{got_vs!r}")
    if problems:
        raise IdentityError(f"Identity mismatch at {where or 'unknown'}: expected {expected}, found {', '.join(problems)}")


def current_verse_from_latest() -> Optional[Tuple[int, int]]:
    if not LATEST_VERSE_FILE.exists():
        return None
    try:
        with open(LATEST_VERSE_FILE) as f:
            d = json.load(f)
        return int(d["chapter"]), int(d["verse"])
    except (KeyError, ValueError, json.JSONDecodeError, TypeError):
        return None


def resolve_verse(chapter: Optional[int], verse: Optional[int]) -> Tuple[int, int]:
    """Explicit args win; otherwise latest_gita_verse.json; otherwise error."""
    if chapter is not None and verse is not None:
        return int(chapter), int(verse)
    cv = current_verse_from_latest()
    if cv is None:
        raise IdentityError("No --chapter/--verse given and output/latest_gita_verse.json is missing.")
    return cv


# ── Pipeline state ───────────────────────────────────────────────────────────

def state_path(chapter: int, verse: int) -> Path:
    return verse_dir(chapter, verse) / "pipeline-state.json"


def load_state(chapter: int, verse: int) -> Dict[str, Any]:
    p = state_path(chapter, verse)
    if not p.exists():
        return {"verseRef": verse_id(chapter, verse), "steps": {}, "trackerCommitted": False}
    with open(p) as f:
        return json.load(f)


def update_state(chapter: int, verse: int, step: str, status: str, **extra: Any) -> Dict[str, Any]:
    st = load_state(chapter, verse)
    if st.get("verseRef") != verse_id(chapter, verse):
        raise IdentityError(f"pipeline-state.json belongs to {st.get('verseRef')}, not {verse_id(chapter, verse)}")
    st.setdefault("steps", {})[step] = {"status": status, "at": datetime.now().isoformat(), **extra}
    for k, v in extra.items():
        if k in ("sourceHash", "lockHash"):
            st[k] = v
    ensure_verse_dir(chapter, verse)
    with open(state_path(chapter, verse), "w") as f:
        json.dump(st, f, indent=2)
        f.write("\n")
    return st


def compose_apply_today(data: Dict[str, Any]) -> str:
    """applyToday is DERIVED from context + emphasis whenever both exist."""
    ctx = (data.get("applyTodayContext") or "").strip()
    emp = (data.get("applyTodayEmphasis") or "").strip()
    if ctx and emp:
        return f"{ctx} {emp}"
    return (data.get("applyToday") or emp or ctx or "").strip()
