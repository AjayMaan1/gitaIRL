#!/usr/bin/env python3
"""
Lock Verse Meaning — Review Chain v3 (evidence-weighted, Sanskrit-checked, no human gate)

    PHILOLOGIST gate   Devanagari + Shankara's word glosses -> pada-artha; chooses the literal translation
    LENSES (vote)      Scholar (Advaita bhashya), Devotee (Vishishtadvaita bhashya),
                       Pravachana (Hindi commentaries: Chinmaya / Gita Press),
                       Contested (Madhva/Jayatirtha + Prabhupada) only on contested verses
                       each statement weight = tier x min(1, verified quotes / 2); self-reported confidence removed
    RE-GROUND          unverified statements retried once with the peers' verified quotes
    AGREEMENT judge    blind clustering of statements (no lens names); weighted score of the majority cluster
    SYNTHESIZER        consensus mode (majority cluster) | conservative mode (literal + verified quotes)
    ANCHOR ENTAILMENT  every anchor must be ENTAILED by the translations (0 contradicted, 0 neutral)
    APPLICATION lens   advisory only: tension (nullable) + suggested angles; RULES decide approved areas
    LITERAL FALLBACK   deterministic lock restating the credited literal translation (always available)

status: locked | locked_conservative | approved_manual (optional override, never required)

Usage:
    python3 scripts/lock_verse_meaning.py --chapter 2 --verse 47
    python3 scripts/lock_verse_meaning.py --chapter 2 --verse 47 --approve --by "Name" [--anchor-file edited.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_entailment import extract_claims, judge_scriptural  # noqa: E402
from fidelity import quote_matches  # noqa: E402
from llm import LLMError, call_claude_json, call_judge_json  # noqa: E402
from output_paths import LATEST_VERSE_FILE, base_json  # noqa: E402
from reviewers import (  # noqa: E402
    conservative_angles, is_contested, is_qualified, prompt_hash, registry, role, tier_weight,
)
from verse_context import load_base, lock_hash, parse_verse_id, resolve_verse, save_base, update_state  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = PROJECT_ROOT / "scripts" / "data" / "source-registry.json"
SCHEMA_PATH = PROJECT_ROOT / "scripts" / "schemas" / "locked-meaning.schema.json"
HAZARD_PATH = PROJECT_ROOT / "scripts" / "data" / "hazard-verses.json"

ALL_LIFE_AREAS = ["Career/Professional", "Relationships", "Self-Awareness", "Modern Life", "Psychology", "Teaching/Devotion", "Short-Form"]
CONSERVATIVE_AREAS = conservative_angles()

LENS_DEFS = {
    "scholar": {"name": "The Scholar", "tradition": "Advaita Vedanta (Shankaracharya)", "school": "Advaita",
                "focus": "You read through Adi Shankaracharya's Advaita lens with Shankara's own bhashya in front of you. Ground every claim in it."},
    "devotee": {"name": "The Devotee", "tradition": "Vishishtadvaita (Ramanujacharya)", "school": "Vishishtadvaita",
                "focus": "You read through Ramanujacharya's lens with Ramanuja's own bhashya in front of you. Ground every claim in it."},
    "pravachana": {"name": "The Pravachana", "tradition": "Living teaching tradition (Chinmaya Mission, Gita Press)", "school": "Pravachana",
                   "focus": "You read the HINDI commentaries of Swami Chinmayananda, Swami Ramsukhdas and Swami Tejomayananda: how this verse is actually taught in India. Quote them verbatim (Hindi is fine) and render the point in plain English."},
    "contested": {"name": "The Contested Lens", "tradition": "Dvaita / Gaudiya (Madhva, Jayatirtha, Prabhupada)", "school": "Dvaita",
                  "focus": "You read Madhva's and Jayatirtha's Sanskrit commentary and Prabhupada's English. This verse is one where the schools diverge: state the Dvaita/Gaudiya reading and quote it. If you cannot quote the sources verbatim, abstain."},
}

MODE_GUIDANCE = {
    "teaching": "Spoken by Krishna as teaching. State what it teaches.",
    "question": "Spoken by ARJUNA as a question or doubt. Do NOT turn it into a teaching; state what Arjuna asks and, if the answer verse is provided, what Krishna answers.",
    "praise": "Arjuna's praise or description. Describe what is seen or praised; do not invent a command.",
    "narration": "Narration by Sanjaya/Dhritarashtra. Describe the scene and its significance; do not invent a teaching.",
    "resolution": "Arjuna's resolution after the teaching. Describe the shift it marks.",
    "lament": "Arjuna's lament. Describe the state of mind it voices as the precondition for the teaching; never present it as Krishna's view.",
}


def load_source_registry() -> Dict[str, Any]:
    with open(REGISTRY_PATH) as f:
        return json.load(f)


# ── Source routing ───────────────────────────────────────────────────────────

def routed_sources(base: Dict[str, Any], lens: str) -> List[Dict[str, Any]]:
    spec = role(lens).get("sources", {})
    src = base.get("sources", {})
    by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for kind in ("bhashyaTranslations", "verseTranslations", "englishCommentaries", "hindiCommentaries", "hindiTranslations", "sanskritCommentaries"):
        for t in src.get(kind, []):
            by_key[(kind, t["key"])] = {**t, "kind": kind}
    out: List[Dict[str, Any]] = []
    for key in spec.get("bhashya", []):
        for kind in ("bhashyaTranslations", "sanskritCommentaries"):
            if (kind, key) in by_key:
                out.append(by_key[(kind, key)])
    for key in spec.get("hindi", []):
        for kind in ("hindiCommentaries", "hindiTranslations"):
            if (kind, key) in by_key:
                out.append(by_key[(kind, key)])
    for key in spec.get("verse", []):
        if ("verseTranslations", key) in by_key:
            out.append(by_key[("verseTranslations", key)])
    for key in spec.get("commentary", []):
        if ("englishCommentaries", key) in by_key:
            out.append(by_key[("englishCommentaries", key)])
    lit = base.get("literalTranslation") or {}
    if lit.get("text") and not any(s["kind"] == "verseTranslations" and s["key"] == lit.get("sourceKey") for s in out):
        out.insert(0, {"key": lit.get("sourceKey", "literal"), "author": lit.get("author", ""), "tradition": lit.get("tradition", ""),
                       "text": lit["text"], "kind": "verseTranslations"})
    if not out:
        out = [{**t, "kind": "verseTranslations"} for t in src.get("verseTranslations", [])]
    return out


def has_primary_sources(base: Dict[str, Any], lens: str) -> bool:
    """A lens may vote only if at least one of ITS OWN sources (bhashya/hindi) exists for this verse."""
    spec = role(lens).get("sources", {})
    src = base.get("sources", {})
    keys = {t["key"] for kind in ("bhashyaTranslations", "sanskritCommentaries", "hindiCommentaries", "hindiTranslations") for t in src.get(kind, [])}
    own = set(spec.get("bhashya", [])) | set(spec.get("hindi", []))
    return bool(own & keys) if own else True


def build_verse_context(base: Dict[str, Any], sources: List[Dict[str, Any]]) -> str:
    vid = base.get("_id")
    ctx = base.get("context") or {}
    lit = base.get("literalTranslation") or {}

    def ctx_block(items: List[Dict[str, Any]]) -> str:
        return "\n".join(f"  {c['id']} ({c.get('speaker', '')}): {c.get('literalTranslation', '')}" for c in items) or "  (none)"

    src_block = "\n\n".join(f"[{s['key']}] {s['author']} ({s['tradition']}; {s['kind']}):\n{s['text']}" for s in sources)
    answered = base.get("answeredIn")
    answered_block = ""
    if answered:
        nxt = {c["id"]: c for c in ctx.get("next", [])}
        if answered in nxt:
            answered_block = f"\nANSWER VERSE {answered}: {nxt[answered].get('literalTranslation', '')}\n"
        elif answered in (base.get("verseRef") or {}).get("unit", []):
            answered_block = f"\n(The answer, {answered}, is part of this unit and included above.)\n"
    return f"""Verse: {vid} (unit {(base.get('verseRef') or {}).get('unitLabel', '')})
Speaker: {base.get('speaker')} — role: {base.get('speakerRole')} — mode: {base.get('verseMode')}
Chapter: {base.get('chapterNameEnglish')} ({base.get('chapterMeaning')})

Sanskrit:
{chr(10).join(base.get('sanskritLines', []))}

Transliteration: {base.get('transliteration', '')}

LITERAL TRANSLATION ({lit.get('author', '')}): {lit.get('text', '')}
{answered_block}
PRECEDING VERSES:
{ctx_block(ctx.get('previous', []))}

FOLLOWING VERSES:
{ctx_block(ctx.get('next', []))}

SOURCES ROUTED TO YOU (quote from these; every key is usable as a sourceKey):
{src_block if src_block else "(no sources available)"}"""


# ── Philologist gate ─────────────────────────────────────────────────────────

PHILOLOGY_TEMPLATE = """PHILOLOGY CHECK (blind). You are a Sanskrit philologist. Produce the pada-artha (word by word meaning) of the
shloka below from the Devanagari and the transliteration, using Shankara's Sanskrit gloss when given. Then judge
each candidate English translation: does it render the words of the verse (not a commentary, not a paraphrase)?

Sanskrit:
{sanskrit}
Transliteration: {translit}
Shankara's Sanskrit gloss (may be empty):
{sc}

CANDIDATE TRANSLATIONS:
{candidates}

Rules: a translation FAILS if it adds a clause the verse does not contain, drops a clause, inverts a negation,
or renders a key term by a word with a clearly different meaning. Freedom of word order and idiom is fine.

Return ONLY valid JSON:
{{"padaArtha": [{{"pada": "कर्मणि", "meaning": "in action"}}],
  "verdicts": {{"<sourceKey>": {{"verdict": "pass|fail", "divergences": ["..."]}}}}}}"""


def philology_gate(base: Dict[str, Any]) -> Dict[str, Any]:
    """Choose the literal translation that renders the Sanskrit. Fail closed -> 'unavailable' (conservative lock)."""
    reg = load_source_registry()
    priority = reg.get("literalTranslationPriority", ["gambir", "siva"])
    trans = {t["key"]: t for t in (base.get("sources") or {}).get("verseTranslations", [])}
    ordered = [k for k in priority if k in trans] + [k for k in trans if k not in priority]
    if not ordered:
        return {"verdict": "unavailable", "reason": "no translations", "checkedTranslator": None, "padaArtha": [], "divergences": []}
    sc = next((t["text"] for t in (base.get("sources") or {}).get("sanskritCommentaries", []) if t["key"] == "sankar"), "")
    prompt = PHILOLOGY_TEMPLATE.format(
        sanskrit="\n".join(base.get("sanskritLines", [])), translit=base.get("transliteration", ""), sc=sc[:2500] or "(none)",
        candidates="\n".join(f"[{k}] {trans[k]['author']}: {trans[k]['text']}" for k in ordered),
    )
    try:
        res = call_judge_json(prompt)
        verdicts = res.get("verdicts", {}) if isinstance(res, dict) else {}
        pada = res.get("padaArtha", []) if isinstance(res, dict) else []
    except Exception as e:  # LLMError / parse
        return {"verdict": "unavailable", "reason": str(e), "checkedTranslator": None, "padaArtha": [], "divergences": []}
    for k in ordered:
        v = verdicts.get(k, {})
        if str(v.get("verdict", "")).lower() == "pass":
            return {"verdict": "pass", "checkedTranslator": k, "padaArtha": pada, "divergences": [],
                    "rejected": {kk: verdicts.get(kk, {}).get("divergences", []) for kk in ordered if kk != k and str(verdicts.get(kk, {}).get("verdict", "")).lower() == "fail"}}
    return {"verdict": "unresolved", "checkedTranslator": ordered[0], "padaArtha": pada,
            "divergences": verdicts.get(ordered[0], {}).get("divergences", []), "rejected": {k: verdicts.get(k, {}).get("divergences", []) for k in ordered}}


def apply_philology(base: Dict[str, Any], ph: Dict[str, Any]) -> None:
    """Switch literalTranslation to the translator the Philologist passed; record the check."""
    lit = dict(base.get("literalTranslation") or {})
    chosen = ph.get("checkedTranslator")
    if ph.get("verdict") == "pass" and chosen and chosen != lit.get("sourceKey"):
        t = next(t for t in base["sources"]["verseTranslations"] if t["key"] == chosen)
        unit = (base.get("verseRef") or {}).get("unit", [])
        if len(unit) <= 1:      # multi-verse units keep their concatenated literal (built at fetch)
            lit = {"text": t["text"], "author": t["author"], "sourceKey": chosen, "tradition": t["tradition"]}
            print(f"    [PHILOLOGY] literal translation switched to {t['author']}")
    lit["philology"] = {"verdict": ph.get("verdict"), "checkedTranslator": chosen, "padaArtha": ph.get("padaArtha", [])[:40],
                        "divergences": ph.get("divergences", []), "rejected": ph.get("rejected", {})}
    base["literalTranslation"] = lit


# ── Lens statements ──────────────────────────────────────────────────────────

EXPERT_TEMPLATE = """You are {name}, interpreting Bhagavad Gita verses through the {tradition} tradition.

{focus}

SPEAKER MODE: {mode_guidance}
{contested_note}
{verse_context}

Provide your interpretation:
1. **meaning_statement** (2-3 sentences): What does this verse say, through your lens?
2. **key_concept** (1 phrase)
3. **not_this** (1-2 sentences): the most common misreading.
4. **evidence** (1-3 items): verbatim quotes (10-40 words) copied EXACTLY from the sources above with their sourceKey.

RULES: quote only from the sources provided; never from memory. Sanskrit terms with English inline. No hyphens or dashes.
If your tradition's sources do not speak to this verse, say so and quote what they DO say.

Return ONLY valid JSON:
{{"expert": "{name}", "tradition": "{tradition}", "meaning_statement": "...", "key_concept": "...", "not_this": "...",
  "evidence": [{{"sourceKey": "sankar", "quote": "..."}}]}}"""

REGROUND_TEMPLATE = """REGROUNDING ROUND. You are {name} ({tradition}).

Your previous interpretation was rejected because its evidence quotes did NOT appear in the sources.
Other experts quoted these verified passages:
{quotes}

SPEAKER MODE: {mode_guidance}

{verse_context}

Rewrite your interpretation so that EVERY claim rests on a verbatim quote copied from the sources above.

Return ONLY valid JSON:
{{"expert": "{name}", "tradition": "{tradition}", "meaning_statement": "...", "key_concept": "...", "not_this": "...",
  "evidence": [{{"sourceKey": "...", "quote": "..."}}]}}"""


def verify_evidence(stmt: Dict[str, Any], sources: List[Dict[str, Any]], lens: str) -> Dict[str, Any]:
    by_key: Dict[str, str] = {}
    for s in sources:                       # a key may carry several texts (et + sc, ht + hc)
        by_key[s["key"]] = (by_key.get(s["key"], "") + " " + s["text"]).strip()
    all_text = " ".join(s["text"] for s in sources)
    evidence = stmt.get("evidence") or []
    if isinstance(evidence, dict):
        evidence = [evidence]
    cleaned, verified_n = [], 0
    for ev in evidence:
        if not isinstance(ev, dict):
            continue
        quote = str(ev.get("quote", "")).strip()
        key = str(ev.get("sourceKey", "")).strip()
        # exact normalised substring for short quotes; fuzzy >= 0.90 for long ones (Part D)
        ratio = 0.90 if len(quote.split()) >= 15 else 1.0
        ok = bool(quote) and (quote_matches(quote, by_key.get(key, ""), ratio) or quote_matches(quote, all_text, ratio))
        cleaned.append({"sourceKey": key, "quote": quote, "verified": ok})
        verified_n += int(ok)
    stmt["evidence"] = cleaned
    stmt["evidenceVerified"] = verified_n > 0
    stmt["verifiedQuotes"] = verified_n
    stmt["lens"] = lens
    stmt["school"] = LENS_DEFS[lens]["school"]
    stmt["tier"] = role(lens).get("tier", "translation")
    q_full = int(registry()["lock"].get("quotesForFullWeight", 2))
    stmt["weight"] = round(tier_weight(lens) * min(1.0, verified_n / q_full), 3)
    stmt["sourcesSeen"] = list(dict.fromkeys(s["key"] for s in sources))
    stmt.pop("confidence", None)       # self-reported confidence is not a signal
    return stmt


def _failed_statement(lens: str, sources: List[Dict[str, Any]], err: str) -> Dict[str, Any]:
    d = LENS_DEFS[lens]
    return verify_evidence({"expert": d["name"], "tradition": d["tradition"], "meaning_statement": f"(failed: {err})",
                            "key_concept": "(failed)", "not_this": "(failed)", "evidence": []}, sources, lens)


async def lens_statement(lens: str, base: Dict[str, Any], contested: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    d = LENS_DEFS[lens]
    sources = routed_sources(base, lens)
    note = f"\nCONTESTED VERSE: the schools diverge here ({contested['divergence']}). State YOUR school's reading plainly.\n" if contested else ""
    prompt = EXPERT_TEMPLATE.format(name=d["name"], tradition=d["tradition"], focus=d["focus"],
                                    mode_guidance=MODE_GUIDANCE.get(base.get("verseMode", "teaching")),
                                    contested_note=note, verse_context=build_verse_context(base, sources))
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(None, call_claude_json, prompt)
        if not isinstance(res, dict):
            raise LLMError("non-object JSON")
        for k in ("meaning_statement", "key_concept", "not_this"):
            res[k] = str(res.get(k, ""))
        res["expert"], res["tradition"] = d["name"], d["tradition"]
        return verify_evidence(res, sources, lens)
    except Exception as e:
        print(f"    [WARNING] {d['name']} failed: {e}")
        return _failed_statement(lens, sources, str(e))


async def reground(lens: str, base: Dict[str, Any], verified_quotes: List[str]) -> Dict[str, Any]:
    d = LENS_DEFS[lens]
    sources = routed_sources(base, lens)
    prompt = REGROUND_TEMPLATE.format(name=d["name"], tradition=d["tradition"],
                                      quotes="\n".join(f'  - "{q}"' for q in verified_quotes[:6]) or "  (none)",
                                      mode_guidance=MODE_GUIDANCE.get(base.get("verseMode", "teaching")),
                                      verse_context=build_verse_context(base, sources))
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(None, call_claude_json, prompt)
        if not isinstance(res, dict):
            raise LLMError("non-object JSON")
        for k in ("meaning_statement", "key_concept", "not_this"):
            res[k] = str(res.get(k, ""))
        res["expert"], res["tradition"] = d["name"], d["tradition"]
        out = verify_evidence(res, sources, lens)
        out["regrounded"] = True
        return out
    except Exception as e:
        return _failed_statement(lens, sources, f"regrounding: {e}")


# ── Agreement judge (blind) ──────────────────────────────────────────────────

AGREEMENT_TEMPLATE = """AGREEMENT CHECK (blind). Below are numbered statements about what one verse means. You do not know who wrote them.
Cluster them: statements point to the SAME fundamental claim if a reader would say they teach the same thing,
even in different words. Different emphasis is not disagreement; a different claim is.

LITERAL TRANSLATION: {literal}

STATEMENTS:
{statements}

Return ONLY valid JSON: {{"clusters": [{{"claim": "one sentence", "members": [1, 2]}}, ...]}}"""


async def agreement_judge(statements: List[Dict[str, Any]], base: Dict[str, Any]) -> Dict[str, Any]:
    """Returns {'clusters': [...], 'majority': {members, weight, schools, claim}, 'weightedScore': float}."""
    usable = [s for s in statements if s.get("evidenceVerified") and s.get("weight", 0) > 0]
    if not usable:
        return {"clusters": [], "majority": None, "weightedScore": 0.0}
    numbered = "\n".join(f"  S{i + 1}: {s['meaning_statement']}" for i, s in enumerate(usable))
    prompt = AGREEMENT_TEMPLATE.format(literal=(base.get("literalTranslation") or {}).get("text", ""), statements=numbered)
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(None, call_judge_json, prompt)
        clusters = res.get("clusters", []) if isinstance(res, dict) else []
    except Exception as e:
        print(f"    [WARN] agreement judge failed: {e}")
        clusters = []
    if not clusters:   # fail closed: every statement is its own cluster
        clusters = [{"claim": s["meaning_statement"][:120], "members": [i + 1]} for i, s in enumerate(usable)]
    best = None
    for c in clusters:
        members = [m for m in c.get("members", []) if isinstance(m, int) and 1 <= m <= len(usable)]
        w = round(sum(usable[m - 1]["weight"] for m in members), 3)
        schools = sorted({usable[m - 1]["school"] for m in members})
        entry = {"claim": c.get("claim", ""), "members": [usable[m - 1]["lens"] for m in members], "weight": w, "schools": schools}
        c["weight"], c["lenses"], c["schools"] = w, entry["members"], schools
        if best is None or w > best["weight"]:
            best = entry
    for s in statements:
        s["cluster"] = next((i for i, c in enumerate(clusters) if s.get("lens") in c.get("lenses", [])), None)
    return {"clusters": clusters, "majority": best, "weightedScore": best["weight"] if best else 0.0}


# ── Synthesizer (consensus | conservative) ───────────────────────────────────

SYNTH_TEMPLATE = """You are the synthesizer of a Bhagavad Gita verse's locked meaning. MODE: {mode}.

SPEAKER MODE: {mode_guidance}
{contested_block}{previous_block}
LITERAL TRANSLATION ({author}): {literal}

{basis_title}
{basis}

Write:
1. **anchorMeaning** (40-50 words): the verse's core content in plain modern English, naming the speaker. Every claim must be supported by the literal translation.
2. **universalPrinciple** (10-15 words).
3. **meaningBoundary** (2-3 sentences): what this verse does NOT mean{boundary_extra}.
4. **tension** (1 sentence or null): a genuine paradox in the verse, or null. Never manufacture one.

RULES: no hyphens or dashes; Sanskrit terms only with English inline; no tradition-specific vocabulary
(e.g. "Krishna consciousness") unless it appears in the literal translation.
{conservative_rule}
Return ONLY valid JSON: {{"anchorMeaning": "...", "universalPrinciple": "...", "meaningBoundary": "...", "tension": null}}"""


def previous_anchor(base: Dict[str, Any]) -> str:
    """Anchor of the previous verse in this chapter, if it was locked in this output tree (prakarana)."""
    try:
        ch, vs = parse_verse_id(base["_id"])
        for back in (1, 2, 3):
            p = base_json(ch, vs - back)
            if p.exists():
                d = json.loads(p.read_text())
                lm = d.get("lockedMeaning") or {}
                if lm.get("anchorMeaning"):
                    return f"{d.get('_id')}: {lm['anchorMeaning']}"
    except Exception:  # noqa: BLE001
        pass
    return ""


async def synthesize(base: Dict[str, Any], mode: str, statements: List[Dict[str, Any]], agreement: Dict[str, Any],
                     contested: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    lit = base.get("literalTranslation") or {}
    if mode == "consensus":
        maj = agreement["majority"]
        members = [s for s in statements if s.get("lens") in (maj["members"] if maj else [])]
        basis = "\n".join(f"- {s['expert']}: {s['meaning_statement']} | not this: {s['not_this']}" for s in members)
        basis_title = "MAJORITY CLUSTER (write the anchor from these only):"
        conservative_rule = ""
    else:
        quotes = [ev["quote"] for s in statements for ev in s.get("evidence", []) if ev.get("verified")]
        basis = "\n".join(f'- "{q}"' for q in quotes[:8]) or "(no verified quotes)"
        basis_title = "VERIFIED SOURCE QUOTES (the only material you may use besides the literal translation):"
        conservative_rule = "CONSERVATIVE MODE: prefer the narrower claim; add nothing the literal translation does not state."
    contested_block = (f"\nCONTESTED VERSE: {contested['divergence']}. The anchor must be SCHOOL NEUTRAL: state only the reading all "
                       f"schools share; the boundary must name the divergence.\n" if contested else "")
    prev = previous_anchor(base)
    previous_block = f"\nPREVIOUS VERSE ANCHOR (context; do not contradict it): {prev}\n" if prev else ""
    prompt = SYNTH_TEMPLATE.format(mode=mode, mode_guidance=MODE_GUIDANCE.get(base.get("verseMode", "teaching")),
                                   contested_block=contested_block, previous_block=previous_block, author=lit.get("author", ""),
                                   literal=lit.get("text", ""), basis_title=basis_title, basis=basis,
                                   boundary_extra=" and, for a contested verse, where the schools diverge" if contested else "",
                                   conservative_rule=conservative_rule)
    loop = asyncio.get_event_loop()
    res = await loop.run_in_executor(None, call_claude_json, prompt)
    if not isinstance(res, dict) or not res.get("anchorMeaning"):
        raise LLMError("synthesizer returned no anchor")
    t = res.get("tension")
    return {"anchorMeaning": str(res.get("anchorMeaning", "")).strip(), "universalPrinciple": str(res.get("universalPrinciple", "")).strip(),
            "meaningBoundary": str(res.get("meaningBoundary", "")).strip(),
            "tension": None if t in (None, "", "null", "none", "None") else str(t).strip()}


async def anchor_entailed(anchor: str, base: Dict[str, Any]) -> Dict[str, Any]:
    """Every scriptural claim in the anchor must be ENTAILED by the translations (0 contradicted, 0 neutral)."""
    rules = registry()["lock"]["anchorEntailment"]
    try:
        claims = extract_claims("anchorMeaning", anchor, base)
        scriptural = [c for c in claims if c["kind"] == "scriptural"] or claims
        judged = judge_scriptural(scriptural, base)
        contradicted = sum(1 for c in judged if c["label"] == "CONTRADICTED")
        neutral = sum(1 for c in judged if c["label"] == "NEUTRAL")
        ok = contradicted <= rules["contradictedAllowed"] and neutral <= rules["neutralAllowed"] and bool(judged)
        return {"ok": ok, "contradicted": contradicted, "neutral": neutral, "total": len(judged)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def literal_fallback_lock(base: Dict[str, Any]) -> Dict[str, Any]:
    lit = base.get("literalTranslation") or {}
    text = (lit.get("text") or "").strip()
    verb = {"teaching": "teaches", "question": "asks", "praise": "describes", "narration": "narrates",
            "resolution": "declares", "lament": "laments"}.get(base.get("verseMode", "teaching"), "says")
    first = text.split(". ")[0].strip().rstrip(".")
    words = first.split()
    return {"anchorMeaning": f"{base.get('speaker', 'Sri Krishna')} {verb}, in {lit.get('author', 'the')}'s translation: \"{text}\"",
            "universalPrinciple": " ".join(words[:18]) + ("." if words else ""),
            "meaningBoundary": ("Only what the literal translation states is asserted. No application, generalisation or modern "
                                "parallel beyond the verse's own words is implied by this lock."),
            "tension": None}


# ── Application lens (advisory) + angle rules ────────────────────────────────

APPLICATION_TEMPLATE = """APPLICATION LENS (advisory, no vote). Given a locked verse meaning, propose where it applies.

ANCHOR: {anchor}
PRINCIPLE: {principle}
BOUNDARY: {boundary}
SPEAKER MODE: {mode}

1. tension: one sentence if the verse carries a genuine paradox, else null.
2. suggestedAngles: subset of {areas} where the anchor survives WITHOUT stretching, each with one line of reason.

Return ONLY valid JSON: {{"tension": null, "suggestedAngles": {{"Career/Professional": "reason"}}}}"""

MODE_ALLOWED_AREAS = {
    "question": ["Teaching/Devotion", "Self-Awareness", "Short-Form"],
    "praise": ["Teaching/Devotion", "Short-Form"],
    "narration": ["Teaching/Devotion", "Short-Form"],
    "lament": ["Teaching/Devotion", "Self-Awareness", "Short-Form"],
    "resolution": ["Teaching/Devotion", "Self-Awareness", "Short-Form"],
}
BHAKTI_DEFAULT_DROP = ["Career/Professional", "Psychology"]   # chapters 7-12 start without these unless argued for


def hazard_entry(vid: str) -> Optional[Dict[str, Any]]:
    from verse_context import unit_for
    if not HAZARD_PATH.exists():
        return None
    with open(HAZARD_PATH) as f:
        data = json.load(f)
    members = unit_for(vid)["unit"]
    for rng in data.get("ranges", []):
        lo, hi = parse_verse_id(rng["from"]), parse_verse_id(rng["to"])
        if any(lo <= parse_verse_id(m) <= hi for m in members):
            return rng
    return None


async def application_lens(locked: Dict[str, Any], base: Dict[str, Any]) -> Dict[str, Any]:
    prompt = APPLICATION_TEMPLATE.format(anchor=locked["anchorMeaning"], principle=locked["universalPrinciple"],
                                         boundary=locked["meaningBoundary"], mode=base.get("verseMode", "teaching"),
                                         areas=[a for a in ALL_LIFE_AREAS if a != "Short-Form"])
    loop = asyncio.get_event_loop()
    try:
        res = await loop.run_in_executor(None, call_claude_json, prompt)
        if not isinstance(res, dict):
            raise LLMError("non-object")
        t = res.get("tension")
        return {"tension": None if t in (None, "", "null", "none") else str(t), "suggestedAngles": res.get("suggestedAngles") or {}}
    except Exception as e:
        print(f"    [WARN] application lens failed: {e} (advisory only)")
        return {"tension": None, "suggestedAngles": {}}


def decide_areas(base: Dict[str, Any], status: str, suggested: Dict[str, str]) -> Tuple[List[str], List[str]]:
    """RULES decide approved angles: conservative status, speaker mode, hazard forbidAngles, bhakti-shatka defaults."""
    mode = base.get("verseMode", "teaching")
    ch = int(base.get("chapter", 0) or 0)
    if status == "locked_conservative":
        approved = CONSERVATIVE_AREAS[:]
    elif mode in MODE_ALLOWED_AREAS:
        approved = MODE_ALLOWED_AREAS[mode][:]
    else:
        approved = ALL_LIFE_AREAS[:]
        if 7 <= ch <= 12:
            approved = [a for a in approved if a not in BHAKTI_DEFAULT_DROP or a in suggested]
    hz = hazard_entry(base.get("_id", ""))
    if hz:
        approved = [a for a in approved if a not in hz.get("forbidAngles", [])]
    for must in ("Short-Form",) + (("Teaching/Devotion",) if mode != "teaching" else ()):
        if must not in approved:
            approved.append(must)
    rejected = [a for a in ALL_LIFE_AREAS if a not in approved]
    return approved, rejected


def apply_mode_and_hazard_restrictions(base: Dict[str, Any], approved: List[str], rejected: List[str]):
    """Compatibility helper (used by tests): apply mode + hazard rules to a given approved list."""
    a, r = decide_areas(base, "locked", {x: "given" for x in approved})
    a = [x for x in a if x in approved or x in ("Short-Form", "Teaching/Devotion")]
    r = [x for x in ALL_LIFE_AREAS if x not in a]
    return a, r


# ── Main panel ───────────────────────────────────────────────────────────────

PHILOLOGY_HASH = prompt_hash(PHILOLOGY_TEMPLATE)


async def run_meaning_panel(base: Dict[str, Any]) -> Dict[str, Any]:
    vid = base.get("_id", "unknown")
    mode = base.get("verseMode", "teaching")
    contested = is_contested(vid)
    print(f"\n  Locking meaning for {vid} (mode={mode}{', CONTESTED' if contested else ''})...")

    # 0. Philologist gate on the literal translation
    ph = philology_gate(base)
    apply_philology(base, ph)
    ph_qualified = is_qualified("philologist", PHILOLOGY_HASH)
    print(f"    Philologist: {ph['verdict']} (translator {ph.get('checkedTranslator')}; qualified={ph_qualified})")

    # 1. Lenses that may vote on this verse
    lenses = [l for l in ("scholar", "devotee", "pravachana") if has_primary_sources(base, l)]
    if contested and has_primary_sources(base, "contested"):
        lenses.append("contested")
    print(f"    Lenses voting: {', '.join(lenses)}")
    statements = list(await asyncio.gather(*[lens_statement(l, base, contested) for l in lenses]))

    # 2. Re-ground once
    rounds = 1
    unverified = [s for s in statements if not s.get("evidenceVerified")]
    verified_quotes = [ev["quote"] for s in statements for ev in s.get("evidence", []) if ev.get("verified")]
    if unverified and verified_quotes:
        rounds = 2
        print(f"    Round 2: re-grounding {len(unverified)} lens(es)...")
        regrounded = await asyncio.gather(*[reground(s["lens"], base, verified_quotes) for s in unverified])
        for old, new in zip(unverified, regrounded):
            statements[statements.index(old)] = new
    if contested:
        # abstain rule: the contested lens must quote or it is dropped
        statements = [s for s in statements if not (s.get("lens") == "contested" and not s.get("evidenceVerified"))]
    for s in statements:
        print(f"      [{'+' if s.get('evidenceVerified') else '-'}] {s['expert']}: w={s.get('weight')} quotes={s.get('verifiedQuotes')} ({','.join(s.get('sourcesSeen', []))})")

    # 3. Agreement (blind)
    agreement = await agreement_judge(statements, base)
    threshold = float(registry()["lock"]["consensusThreshold"])
    score = agreement["weightedScore"]
    schools_ok = True
    if contested:
        maj_schools = set((agreement.get("majority") or {}).get("schools", []))
        schools_ok = len(maj_schools - {"Pravachana"}) >= 2
    print(f"    Agreement: majority weight {score} (threshold {threshold}){'' if schools_ok else ' — contested verse needs two schools'}")

    locked: Dict[str, Any] = {
        "version": 2, "status": "locked_conservative", "locked": True, "verseRef": vid,
        "sourceHash": base.get("sourceHash", ""), "verseMode": mode, "answeredIn": base.get("answeredIn"),
        "anchorMeaning": "", "universalPrinciple": "", "meaningBoundary": "", "tension": None,
        "expertConsensus": f"{sum(1 for s in statements if s.get('evidenceVerified'))}/{len(statements) or 1}",
        "consensusNote": "", "expertStatements": statements, "agreement": agreement,
        "contested": contested, "philology": base["literalTranslation"].get("philology"),
        "approved_areas": [], "rejected_areas": [], "area_scores": {},
        "humanApproval": {"required": False, "by": None, "at": None, "note": None},
        "lockedAt": datetime.now().isoformat(),
    }
    resolution: Dict[str, Any] = {"rounds": rounds, "weightedScore": score, "steps": [], "philology": ph.get("verdict"),
                                  "philologistQualified": ph_qualified}

    app_result: Dict[str, Any] = {}

    async def try_mode(m: str) -> bool:
        try:
            synth = await synthesize(base, m, statements, agreement, contested)
        except Exception as e:
            resolution["steps"].append({"step": m, "error": str(e)})
            return False
        # The application lens only needs the synthesis, so it runs alongside the anchor-entailment check
        # (speculatively: discarded if the anchor is rejected). Saves one serial LLM round trip (PERF B1).
        candidate = {**locked, **synth, "status": "locked"}
        check, app = await asyncio.gather(anchor_entailed(synth["anchorMeaning"], base),
                                          application_lens(candidate, base), return_exceptions=True)
        if isinstance(check, Exception):
            check = {"ok": False, "error": str(check)}
        resolution["steps"].append({"step": m, "entailment": check})
        if check.get("ok") and synth["universalPrinciple"] and synth["meaningBoundary"]:
            locked.update(synth)
            if isinstance(app, dict):
                app_result.update(app)
            return True
        print(f"    {m} anchor not fully entailed by sources: {check}")
        return False

    # 4. Consensus mode only when agreement clears the bar, the philologist passed a translation, and schools agree
    if score >= threshold and schools_ok and ph.get("verdict") == "pass" and ph_qualified and await try_mode("consensus"):
        locked["status"] = "locked"
        resolution["method"] = "consensus"
        locked["consensusNote"] = f"Majority cluster ({', '.join((agreement.get('majority') or {}).get('members', []))}): {(agreement.get('majority') or {}).get('claim', '')}"
    elif statements and any(s.get("evidenceVerified") for s in statements) and await try_mode("conservative"):
        resolution["method"] = "adjudicated"
        locked["consensusNote"] = "Conservative reading synthesised from verified quotes and the literal translation."
    else:
        locked.update(literal_fallback_lock(base))
        resolution["method"] = "literal_fallback"
        locked["consensusNote"] = "Literal fallback: the lock restates the credited literal translation."
    locked["resolution"] = resolution
    print(f"    Meaning LOCKED ({locked['status']}, method={resolution['method']})")
    print(f"    Anchor: {locked['anchorMeaning'][:120]}...")

    # 5. Application lens (advisory) + rules decide angles
    if locked["status"] != "locked":
        app = {"tension": None, "suggestedAngles": {}}
    elif app_result:
        app = app_result                                   # computed alongside the anchor check above
    else:
        app = await application_lens(locked, base)
    if locked.get("tension") is None and app.get("tension"):
        locked["tension"] = app["tension"]
    locked["application"] = app
    locked["approved_areas"], locked["rejected_areas"] = decide_areas(base, locked["status"], app.get("suggestedAngles") or {})
    locked["area_scores"] = {"_method": "rules", "suggested": app.get("suggestedAngles") or {}}
    print(f"    Approved areas: {', '.join(locked['approved_areas'])}")
    return locked


# ── Persistence / CLI ────────────────────────────────────────────────────────

def validate_locked(locked: Dict[str, Any]) -> List[str]:
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return []
    with open(SCHEMA_PATH) as f:
        schema = json.load(f)
    v = jsonschema.Draft202012Validator(schema)
    return [f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in v.iter_errors(locked)]


def save_locked(chapter: int, verse: int, base: Dict[str, Any], locked: Dict[str, Any]) -> None:
    problems = validate_locked(locked)
    if problems:
        raise SystemExit(f"[ERROR] lockedMeaning failed schema validation: {problems}")
    base["lockedMeaning"] = locked
    base["fidelity"] = {**(base.get("fidelity") or {}), "state": locked["status"], "humanApproval": locked.get("humanApproval")}
    path = save_base(chapter, verse, base)
    if LATEST_VERSE_FILE.exists():
        with open(LATEST_VERSE_FILE) as f:
            latest = json.load(f)
        if latest.get("_id") == base.get("_id"):
            latest["lockedMeaning"] = locked
            latest["literalTranslation"] = base.get("literalTranslation")
            latest["fidelity"] = base["fidelity"]
            with open(LATEST_VERSE_FILE, "w") as f:
                json.dump(latest, f, indent=2, ensure_ascii=False)
    update_state(chapter, verse, "lock", locked["status"], lockHash=lock_hash(locked))
    print(f"    Saved to {path}")


def approve_manual(chapter: int, verse: int, by: str, note: Optional[str], anchor_file: Optional[str]) -> int:
    base = load_base(chapter, verse)
    locked = base.get("lockedMeaning") or {}
    if anchor_file:
        with open(anchor_file) as f:
            edits = json.load(f)
        for k in ("anchorMeaning", "universalPrinciple", "meaningBoundary", "tension", "approved_areas", "rejected_areas"):
            if k in edits:
                locked[k] = edits[k]
    if not all(locked.get(k) for k in ("anchorMeaning", "universalPrinciple", "meaningBoundary")):
        print("[ERROR] Cannot approve: anchor fields empty. Provide them with --anchor-file.", file=sys.stderr)
        return 2
    for k, v in (("version", 2), ("verseRef", base.get("_id")), ("sourceHash", base.get("sourceHash", "")),
                 ("verseMode", base.get("verseMode", "teaching")), ("expertStatements", []), ("expertConsensus", "0/4"), ("tension", None)):
        locked.setdefault(k, v)
    if not locked.get("approved_areas"):
        locked["approved_areas"], locked["rejected_areas"] = decide_areas(base, "locked", {})
    locked["status"], locked["locked"] = "approved_manual", True
    locked["humanApproval"] = {"required": False, "by": by, "at": datetime.now().isoformat(), "note": note}
    save_locked(chapter, verse, base, locked)
    print(f"  Meaning APPROVED manually by {by} for {base.get('_id')} (optional override)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Lock verse meaning (Review Chain v3)")
    parser.add_argument("--chapter", type=int)
    parser.add_argument("--verse", type=int)
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--by", type=str)
    parser.add_argument("--note", type=str, default=None)
    parser.add_argument("--anchor-file", type=str, default=None)
    args = parser.parse_args()
    chapter, verse = resolve_verse(args.chapter, args.verse)
    print(f"\n{'=' * 60}\n  MEANING LOCK: Bhagavad Gita {chapter}.{verse}\n{'=' * 60}")
    if args.approve:
        if not args.by:
            print("[ERROR] --approve requires --by <name>", file=sys.stderr)
            return 2
        return approve_manual(chapter, verse, args.by, args.note, args.anchor_file)
    base = load_base(chapter, verse)
    locked = asyncio.run(run_meaning_panel(base))
    save_locked(chapter, verse, base, locked)
    tag = "" if locked["status"] == "locked" else f" (conservative: {locked.get('resolution', {}).get('method')})"
    print(f"\n  Meaning LOCKED for BG {chapter}.{verse}{tag}\n{'=' * 60}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
