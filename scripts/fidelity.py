#!/usr/bin/env python3
"""
Fidelity gate: the single module every stage imports to decide
"may this content move forward?"

Principles (see DESIGN-FIDELITY-PHASE1.md):
  * fail closed: a missing/errored/unparseable fidelity signal is a block
  * gate, then rank: fidelity is pass/fail; engagement ranks only what passed
  * certify what renders: exact on-screen text is hashed after QA

Mode:
  FIDELITY_MODE=enforce (default)  -> gates block
  FIDELITY_MODE=shadow             -> gates compute and log but do not block
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from verse_context import (
    compose_apply_today,
    lock_hash as _lock_hash,
    source_hash as _source_hash,
    stable_hash,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "scripts" / "data"
SCHEMA_DIR = PROJECT_ROOT / "scripts" / "schemas"

# ── Thresholds ───────────────────────────────────────────────────────────────

GUARDIAN_VETO_BELOW = 6          # meaning_adherence < 6 -> veto
SCHOLAR_VETO_BELOW = 6           # doctrinal_accuracy < 6 -> veto
INTEGRITY_FAIL_BELOW = 5         # speaker_voice / gita_dependent / seeker_trust < 5 -> fail
INTEGRITY_WARN_BELOW = 7
EVIDENCE_MATCH_RATIO = 0.85
MIN_VERIFIED_EXPERTS_TO_LOCK = 3

FIDELITY_REVIEWERS = ("fidelity_judge", "red_team", "entailment", "philologist")   # gate roles (v3)

# Fields whose exact text reaches the viewer (reel, story, cover, caption).
RENDERED_FIELDS = [
    "hookQuestion", "overallSummary", "takeaway", "dailyLifeExample",
    "applyTodayContext", "applyTodayEmphasis", "captionExpansion",
    "punchline", "setup", "hookShort",
    "sanskritLines", "literalTranslation.text", "literalTranslation.author", "verseRef.unitLabel",
]

VIEWER_TEXT_FIELDS = [
    "hookQuestion", "overallSummary", "takeaway", "dailyLifeExample",
    "applyTodayContext", "applyTodayEmphasis", "applyToday", "captionExpansion",
    "punchline", "setup", "hookShort",
]

COMMENTATOR_NAMES = [
    "Shankara", "Shankaracharya", "Sankara", "Ramanuja", "Ramanujacharya", "Madhva", "Madhvacharya",
    "Abhinavagupta", "Prabhupada", "Bhaktivedanta", "Sivananda", "Gambhirananda", "Gambirananda",
    "Chinmayananda", "Tilak", "Vivekananda", "Gandhi", "Aurobindo", "Ramsukhdas", "Tejomayananda",
    "Madhusudana", "Sridhara", "Vallabha", "Purohit", "Easwaran", "Radhakrishnan",
]


class FidelityError(RuntimeError):
    """Raised when a fidelity precondition is not met. Never catch-and-continue."""


# ── Mode ─────────────────────────────────────────────────────────────────────

def mode() -> str:
    m = os.environ.get("FIDELITY_MODE", "enforce").strip().lower()
    return "shadow" if m == "shadow" else "enforce"


def enforcing() -> bool:
    return mode() == "enforce"


def block(msg: str) -> None:
    """Raise in enforce mode, print in shadow mode."""
    if enforcing():
        raise FidelityError(msg)
    print(f"  [FIDELITY shadow] would block: {msg}")


# ── Lock precondition ────────────────────────────────────────────────────────

def lock_status(base: Dict[str, Any]) -> str:
    lm = base.get("lockedMeaning") or {}
    if not lm:
        return "missing"
    st = lm.get("status")
    if st:
        return st
    return "locked" if lm.get("locked") else "needs_review"


LOCKED_STATUSES = ("locked", "locked_conservative", "approved_manual")


def is_locked(base: Dict[str, Any]) -> bool:
    return lock_status(base) in LOCKED_STATUSES


def require_locked(base: Dict[str, Any], where: str = "") -> Dict[str, Any]:
    """Return lockedMeaning or block. Every content/QA stage calls this first."""
    st = lock_status(base)
    if st in LOCKED_STATUSES:
        return base["lockedMeaning"]
    block(
        f"{where or 'stage'}: lockedMeaning status is '{st}' for {base.get('_id')}. "
        f"Run lock_verse_meaning.py (or --approve for manual review) before continuing."
    )
    return base.get("lockedMeaning") or {}


def lock_hash(base_or_lock: Dict[str, Any]) -> str:
    lm = base_or_lock.get("lockedMeaning", base_or_lock)
    return _lock_hash(lm)


def source_hash(base: Dict[str, Any]) -> str:
    return _source_hash(base)


# ── Review schema validation ─────────────────────────────────────────────────

def _load_schema(name: str) -> Dict[str, Any]:
    with open(SCHEMA_DIR / name) as f:
        return json.load(f)


def validate_review(review: Dict[str, Any], expert: Dict[str, Any]) -> List[str]:
    """
    Validate one panel review against the JSON schema AND the expert's criteria.
    Returns a list of problems (empty = valid).
    """
    problems: List[str] = []
    try:
        import jsonschema  # type: ignore
        validator = jsonschema.Draft202012Validator(_load_schema("review.schema.json"))
        for err in sorted(validator.iter_errors(review), key=lambda e: e.path):
            problems.append(f"schema: {'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}")
    except ImportError:  # minimal fallback
        for key in ("reviewer", "ratings", "overall_rating", "flags"):
            if key not in review:
                problems.append(f"schema: missing {key}")
    if review.get("reviewer") != expert["name"]:
        problems.append(f"reviewer mismatch: {review.get('reviewer')!r} != {expert['name']!r}")
    expected = set(expert["criteria"].keys())
    got = set((review.get("ratings") or {}).keys())
    missing = expected - got
    if missing:
        problems.append(f"ratings missing criteria: {sorted(missing)}")
    allowed_flags = set(expert.get("flags_to_watch", [])) | {"hook_type_mismatch"}
    bad_flags = [f for f in review.get("flags", []) if f not in allowed_flags]
    if bad_flags:
        problems.append(f"unknown flags: {bad_flags}")
    return problems


# ── Gate (Review Chain v3: screen + Fidelity Judge + Red Team) ───────────────

def _thresholds(hazard: bool) -> Dict[str, int]:
    try:
        from reviewers import thresholds
        return thresholds("fidelity_judge", hazard=hazard)
    except Exception:  # noqa: BLE001
        base = {"meaning_adherence": 3, "doctrinal_accuracy": 3, "context_fit": 2, "seeker_trust": 3}
        if hazard:
            base.update({"meaning_adherence": 4, "doctrinal_accuracy": 4, "context_fit": 3})
        return base


def judge_gate(variant: Dict[str, Any], hazard: bool = False) -> Dict[str, Any]:
    """
    Decide selectability from screen + judgements. Fail closed: a missing or failed judge/red-team
    result is a veto. Writes variant['fidelity'] and returns it.
    """
    fid: Dict[str, Any] = dict(variant.get("fidelity") or {})
    reasons: List[str] = []
    screen = variant.get("screen") or {}
    if screen.get("status") != "pass":
        reasons.append("screen_not_passed")
    if screen.get("textHash") and screen.get("textHash") != text_fields_hash(variant):
        reasons.append("text_changed_after_screen")
    jd = (variant.get("judgements") or {})
    fj = jd.get("fidelity")
    if not fj:
        reasons.append("fidelity_judge_missing")
    elif fj.get("failed"):
        reasons.append("fidelity_judge_failed")
    else:
        th = _thresholds(hazard)
        for crit, minimum in th.items():
            val = fj.get("scores", {}).get(crit)
            if val is None:
                reasons.append(f"judge_missing_{crit}")
            elif val < minimum:
                reasons.append(f"judge_{crit}_{val}<{minimum}")
    rt = jd.get("redTeam")
    if not rt:
        reasons.append("red_team_missing")
    elif rt.get("failed"):
        reasons.append("red_team_failed")
    elif rt.get("accepted"):
        reasons.append("red_team_hit_accepted:" + "; ".join(h.get("misreading", "")[:60] for h in rt["accepted"][:2]))
    try:
        from reviewers import role
        contested_n = int(role("red_team").get("rules", {}).get("refutedHitsForContested", 2))
    except Exception:  # noqa: BLE001
        contested_n = 2
    fid["contested"] = bool(rt and len(rt.get("refuted", [])) >= contested_n)
    fid["judgeQualified"] = bool(jd.get("judgeQualified", True))
    fid["vetoReasons"] = reasons
    fid["vetoed"] = bool(reasons)
    fid["gatePassed"] = not reasons
    fid["panelStage"] = "done"
    fid["guardian"] = fj.get("scores") if fj else None
    variant["fidelity"] = fid
    return fid


def compute_gate(variant: Dict[str, Any], hazard: bool = False) -> Dict[str, Any]:
    """Full gate used by qa_content: judge_gate + lint + entailment recorded at screen time."""
    fid = judge_gate(variant, hazard=hazard)
    reasons = list(fid["vetoReasons"])
    ent = fid.get("entailment")
    if ent is None:
        reasons.append("entailment_not_run")
    elif not ent.get("pass"):
        reasons.append("entailment_contradiction")
    lint = fid.get("lint")
    if lint is None:
        reasons.append("lint_not_run")
    elif not lint.get("pass"):
        reasons.append("lint_fail")
    fid["vetoReasons"] = reasons
    fid["vetoed"] = bool(reasons)
    fid["gatePassed"] = not reasons
    variant["fidelity"] = fid
    return fid


def panel_gate_only(variant: Dict[str, Any]) -> Dict[str, Any]:
    """Backward-compatible name: v3 has no panel; the judge gate is the panel."""
    return judge_gate(variant)


def is_vetoed(variant: Dict[str, Any]) -> bool:
    fid = variant.get("fidelity") or {}
    return bool(fid.get("vetoed"))


def is_selectable(variant: Dict[str, Any]) -> bool:
    """Selectable = reviewed, not vetoed, and (judge qualified OR angle is a conservative angle)."""
    fid = variant.get("fidelity") or {}
    if fid.get("panelStage") != "done":
        return not enforcing()
    if is_vetoed(variant):
        return False
    if fid.get("judgeQualified", True):
        return True
    try:
        from reviewers import conservative_angles
        return variant.get("angle") in conservative_angles()
    except Exception:  # noqa: BLE001
        return False


# ── Evidence verification (lock) ─────────────────────────────────────────────

def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9\u0900-\u097f ]+", " ", text.lower())   # Latin + Devanagari
    return re.sub(r"\s+", " ", text).strip()


def quote_matches(quote: str, source_text: str, ratio: float = EVIDENCE_MATCH_RATIO) -> bool:
    """True if `quote` appears (fuzzily) inside `source_text`."""
    q, s = _norm(quote), _norm(source_text)
    if not q or not s:
        return False
    if q in s:
        return True
    if len(q) < 12:
        return False
    # Sliding window fuzzy match
    win = len(q)
    step = max(1, win // 4)
    best = 0.0
    for i in range(0, max(1, len(s) - win + 1), step):
        r = SequenceMatcher(None, q, s[i:i + win + 10]).ratio()
        if r > best:
            best = r
            if best >= ratio:
                return True
    return best >= ratio


# ── Lint: glossary, drift, provenance, facts, attribution ────────────────────

def _load_data(name: str) -> Dict[str, Any]:
    p = DATA_DIR / name
    if not p.exists():
        return {}
    with open(p) as f:
        return json.load(f)


def lint_text(field: str, text: str, ctx: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """
    Deterministic checks on one viewer-facing field.
    ctx may contain: sources (for commentator provenance), entailed_sentences (for 'Krishna says').
    Returns (issues, warnings).
    """
    issues: List[str] = []
    warnings: List[str] = []
    if not text:
        return issues, warnings
    low = text.lower()

    drift = _load_data("drift-phrases.json")
    for ph in drift.get("hard", []):
        if re.search(r"\b" + re.escape(ph.lower()) + r"\b", low):
            issues.append(f"{field}: drift phrase '{ph}'")
    for ph in drift.get("soft", []):
        if re.search(r"\b" + re.escape(ph.lower()) + r"\b", low):
            warnings.append(f"{field}: soft drift phrase '{ph}'")

    gl = _load_data("glossary.json").get("terms", {})
    lit_tradition = str(ctx.get("literalTradition") or "").lower()
    for term, spec in gl.items():
        for bad in spec.get("disallowed", []):
            if re.search(r"\b" + re.escape(bad.lower()) + r"\b", low):
                issues.append(f"{field}: disallowed rendering '{bad}' (glossary: {term})")
        # Tradition-specific renderings are allowed only when the literal translation shares that tradition
        # or the text names the tradition itself.
        for tradition, phrases in (spec.get("renderings") or {}).items():
            if tradition.lower() in lit_tradition or tradition.lower() in low:
                continue
            for ph in phrases:
                if ph.lower() in spec.get("allowed", []) or any(ph.lower() == a.lower() for a in spec.get("allowed", [])):
                    continue
                if re.search(r"\b" + re.escape(ph.lower()) + r"\b", low):
                    warnings.append(f"{field}: '{ph}' is a {tradition} rendering of {term}; literal translation is {lit_tradition or 'untagged'}")
        # Sanskrit term inline requires a gloss in the same sentence
        dev = spec.get("devanagari", "")
        if dev and dev in text:
            for sent in re.split(r"(?<=[.!?])\s+", text):
                if dev in sent and not re.search(r"\(|,|:|—| means | is ", sent):
                    warnings.append(f"{field}: Devanagari term {dev} appears without an inline gloss")

    # Commentator provenance: a name requires a quote that exists in the fetched sources
    sources = ctx.get("sources") or {}
    all_source_text = " ".join(_iter_source_texts(sources))
    for name in COMMENTATOR_NAMES:
        if re.search(r"\b" + re.escape(name) + r"\b", text):
            quotes = re.findall(r"[\"“”']([^\"“”']{15,})[\"“”']", text)
            if not quotes or not any(quote_matches(q, all_source_text) for q in quotes):
                issues.append(f"{field}: cites {name} without a quote that matches the fetched commentary")

    return issues, warnings


def _iter_source_texts(sources: Dict[str, Any]) -> Iterable[str]:
    if not isinstance(sources, dict):
        return []
    out: List[str] = []
    for v in sources.values():
        if isinstance(v, list):
            for item in v:
                if isinstance(item, dict) and item.get("text"):
                    out.append(str(item["text"]))
        elif isinstance(v, dict):
            for t in v.values():
                if isinstance(t, str):
                    out.append(t)
                elif isinstance(t, dict):
                    out.extend(str(x) for x in t.values() if isinstance(x, str))
    return out


_SCRIPTURE_ATTRIBUTION_RE = re.compile(
    r"\b(Krishna|Krsna|Kṛṣṇa|the Gita|this verse|the verse|Bhagavan|the Lord)\s+(says|said|teaches|taught|tells|told|commands|declares|reveals|insists)\b",
    re.IGNORECASE,
)


def attribution_sentences(text: str) -> List[str]:
    """Sentences that explicitly attribute a claim to Krishna / the verse."""
    sents = re.split(r"(?<=[.!?])\s+", text or "")
    return [s for s in sents if _SCRIPTURE_ATTRIBUTION_RE.search(s)]


# Common English words that may legitimately start a hook sentence in Title case.
# A capitalised word NOT in this set and NOT whitelisted is treated as a proper noun (needs a sourced fact).
_COMMON_CAPITALISED = set("""
you your yours yourself the that this these those there here next when whenever what whatever why how stop start
if every most nobody everyone everybody somebody someone anyone anything something everything nothing none it its
they them their we our us i me my a an in on at for to of by with from into onto over under about after before
during until while since because but and or so yet then than as do does did done are is was were be been being have
has had can could would should will shall may might must say says said tell tells told ask asks asked keep keeps kept
let lets make makes made take takes took taken give gives gave go goes went gone come comes came look looks looked
watch listen read write think thinks thought feel feels felt know knows knew want wants wanted need needs needed love
loved hate hated like liked try tries tried call called text texted send sent delete deleted hold held drop dropped
release breathe wait waited stay stayed leave left sit sat stand stood walk walked run ran sleep slept eat ate cry
cried smile smiled laugh laughed remember forget notice imagine picture pretend admit confess honestly truth real fake
half whole small big quiet loud dark light cold hot late early still even just only all some one two three four five
six seven eight nine ten first last today tonight tomorrow yesterday morning night afternoon evening maybe sometimes
never always not no yes ever often rarely again already almost another any both each either enough few less more much
many other same such very too own new old good bad better best worse worst right wrong true false long short high low
open close closed put puts shut lock unlock check checked checking scroll scrolled scrolling refresh refreshed
refreshing type typed typing reply replied replying wait waiting sitting lying standing walking running sleeping
eating crying smiling laughing reading writing working trying getting going doing being having saying telling asking
three am pm tuesday monday wednesday thursday friday saturday sunday inbox phone laptop screen chest hands mind heart
plot twist spoiler reminder confession unpopular opinion hot take nobody everyone somewhere somehow someday dear hey
psa fact truth lesson rule step day week month year life work home office gym kitchen bed car bus train
""".split())


def lint_hook_facts(hook: str) -> List[str]:
    """Digits / non-whitelisted proper nouns in a hook must map to a whitelisted fact."""
    issues: List[str] = []
    if not hook:
        return issues
    wl = _load_data("hook-fact-whitelist.json")
    facts = [f["text"].lower() for f in wl.get("facts", [])]
    for f in _load_data("facts.json").get("facts", []):
        if f.get("verified"):
            facts.extend(p.lower() for p in f.get("allowedPhrasings", []))
    low = hook.lower()
    if re.search(r"\d", hook):
        # Times of day like "3 AM" / "2:00" are lived-moment detail, not statistics
        stripped = re.sub(r"\b\d{1,2}(:\d{2})?\s*(am|pm)\b", "", low)
        stripped = re.sub(r"\b\d{1,2}(:\d{2})\b", "", stripped)
        if re.search(r"\d", stripped) and not any(f in low for f in facts):
            issues.append("hookQuestion: contains a number that is not a whitelisted, sourced fact")
    allowed = set(n.lower() for n in wl.get("allowedProperNouns", []))
    watch = set(n.lower() for n in wl.get("watchNames", []))
    fact_match = lambda lw: any(lw in f for f in facts)  # noqa: E731
    # (a) frequently cited names: flagged anywhere
    for w in re.findall(r"\b[A-Z][a-z]{2,}\b", hook):
        if w.lower() in watch and not fact_match(w.lower()):
            issues.append(f"hookQuestion: named figure/brand '{w}' is not a whitelisted, sourced fact")
    # (b) capitalised words that are NOT at a sentence start are proper nouns
    for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b", hook):
        w = m.group(1)
        lw = w.lower()
        if m.start() == 0 or lw in allowed or lw in _COMMON_CAPITALISED or lw in watch:
            continue
        # skip if preceded by sentence punctuation (regex lookbehind handles single space; handle double)
        before = hook[:m.start()].rstrip()
        if not before or before[-1] in ".!?":
            continue
        if not fact_match(lw):
            issues.append(f"hookQuestion: proper noun '{w}' is not a whitelisted fact")
    return list(dict.fromkeys(issues))


# ── Certificate ──────────────────────────────────────────────────────────────

def _get_path(data: Dict[str, Any], dotted: str) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


TEXT_FIELDS = ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyTodayContext",
               "applyTodayEmphasis", "captionExpansion", "punchline", "setup", "hookShort"]


def text_fields_hash(data: Dict[str, Any]) -> str:
    """Hash of the variant's TEXT fields only (same value on the variant and on its angle JSON)."""
    return stable_hash({f: data.get(f) for f in TEXT_FIELDS})


def rendered_fields_hash(data: Dict[str, Any]) -> str:
    payload = {f: _get_path(data, f) for f in RENDERED_FIELDS}
    return stable_hash(payload)


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=PROJECT_ROOT, timeout=5).stdout.strip() or "nogit"
    except Exception:
        return "nogit"


def write_certificate(angle_dir: Path, data: Dict[str, Any], checks: Dict[str, str], by: str = "qa_content.py") -> Path:
    cert = {
        "verseRef": data.get("_id") or (data.get("verseRef") or {}).get("id"),
        "angle": data.get("angleSlug") or angle_dir.name,
        "sourceHash": data.get("sourceHash") or source_hash(data),
        "lockHash": lock_hash(data) if data.get("lockedMeaning") else "",
        "renderedFieldsHash": rendered_fields_hash(data),
        "fields": list(RENDERED_FIELDS),
        "checks": checks,
        "fidelityMode": mode(),
        "certifiedAt": datetime.now().isoformat(),
        "certifiedBy": f"{by}@{git_sha()}",
    }
    path = angle_dir / "qa-certificate.json"
    with open(path, "w") as f:
        json.dump(cert, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return path


def verify_certificate(angle_dir: Path) -> Tuple[bool, str]:
    """Return (ok, message). ok=False when the certificate is missing, invalid, or stale."""
    cert_path = angle_dir / "qa-certificate.json"
    json_path = angle_dir / "gita_verse.json"
    if not json_path.exists():
        return False, f"missing {json_path}"
    if not cert_path.exists():
        return False, f"missing certificate {cert_path} (run qa_content.py)"
    with open(cert_path) as f:
        cert = json.load(f)
    with open(json_path) as f:
        data = json.load(f)
    try:
        import jsonschema  # type: ignore
        jsonschema.validate(cert, _load_schema("certificate.schema.json"))
    except ImportError:
        pass
    except Exception as e:  # jsonschema.ValidationError
        return False, f"certificate invalid: {e}"
    if any(v == "fail" for v in cert.get("checks", {}).values()):
        return False, f"certificate records failed checks: {[k for k, v in cert['checks'].items() if v == 'fail']}"
    got = rendered_fields_hash(data)
    if got != cert.get("renderedFieldsHash"):
        return False, "rendered text changed after certification (hash mismatch). Re-run qa_content.py."
    vid = data.get("_id") or (data.get("verseRef") or {}).get("id")
    if vid != cert.get("verseRef"):
        return False, f"certificate is for {cert.get('verseRef')}, JSON is {vid}"
    return True, "certificate valid"


# ── Score model ──────────────────────────────────────────────────────────────

def rank_score(variant: Dict[str, Any], weights: Dict[str, float] = None) -> Optional[float]:
    """v3: rank scores come from the pairwise Bradley-Terry fit in review_variants.py."""
    if is_vetoed(variant):
        return None
    return (variant.get("scores") or {}).get("rankScore")


__all__ = [
    "FidelityError", "mode", "enforcing", "block", "lock_status", "is_locked", "require_locked",
    "validate_review", "compute_gate", "judge_gate", "panel_gate_only", "is_vetoed", "is_selectable",
    "quote_matches", "lint_text", "lint_hook_facts", "attribution_sentences",
    "rendered_fields_hash", "text_fields_hash", "write_certificate", "verify_certificate", "rank_score",
    "compose_apply_today", "lock_hash", "source_hash", "RENDERED_FIELDS", "VIEWER_TEXT_FIELDS",
    "FIDELITY_REVIEWERS", "MIN_VERIFIED_EXPERTS_TO_LOCK",
]
