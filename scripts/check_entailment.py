#!/usr/bin/env python3
"""
Entailment check: does the variant's text say only what the SOURCE TEXT supports?

Why this exists: the previous integrity checks compared variants against a
45-word anchor written by the same model. This check judges claims against
the literal translation and the other verse translations with the anchor
WITHHELD (scriptural pass), then judges applicative claims against the locked
meaning and its boundary (applicative pass).

    ENTAILED / NEUTRAL / CONTRADICTED      for scriptural claims (what the verse/Krishna says)
    CONSISTENT / NEUTRAL / CONTRADICTS     for applicative claims (modern application)

Fail on: any CONTRADICTED / CONTRADICTS; any scriptural NEUTRAL; any sentence
that attributes a claim to Krishna/the verse without an ENTAILED scriptural claim.

Usage:
    python3 scripts/check_entailment.py --chapter 2 --verse 47 [--angle psychology]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fidelity import attribution_sentences, compose_apply_today  # noqa: E402
from llm import LLMError, call_claude_json, call_judge_json, role_model  # noqa: E402
from output_paths import angle_json, list_angles  # noqa: E402
from verse_context import load_base, resolve_verse  # noqa: E402

SCRIPTURAL_FIELDS = ["overallSummary", "takeaway", "captionExpansion"]   # may assert what the verse says
# Fields where an unattributed NEUTRAL scriptural claim is tolerated once (aphoristic takeaways)
NEUTRAL_TOLERANCE = {"takeaway": 1}


def entailment_hash() -> str:
    """Prompt-version hash for qualification (any change to this file re-opens the question)."""
    import hashlib
    return hashlib.sha256(Path(__file__).read_text().encode()).hexdigest()[:16]
APPLICATIVE_FIELDS = ["hookQuestion", "dailyLifeExample", "applyToday"]   # modern application only


def _translations_block(base: Dict[str, Any]) -> str:
    lit = base.get("literalTranslation") or {}
    lines = []
    if lit.get("text"):
        lines.append(f"[LITERAL] {lit.get('author')}: {lit['text']}")
    for t in (base.get("sources") or {}).get("verseTranslations", []):
        if t.get("key") == lit.get("sourceKey"):
            continue
        lines.append(f"[{t['key']}] {t['author']}: {t['text']}")
    if not lines:
        for author, text in (base.get("translations") or {}).items():
            lines.append(f"{author}: {text}")
    return "\n".join(lines) or "(no translations available)"


def extract_claims(field: str, text: str, base: Dict[str, Any]) -> List[Dict[str, Any]]:
    prompt = f"""ENTAILMENT CHECK
STEP: EXTRACT

Split the text below into atomic claims (one idea each). Tag each claim:
  "scriptural"  = asserts what the verse / Krishna / Arjuna / the Gita says or means
  "applicative" = a modern application, example, instruction, or observation about the viewer's life

Verse: {base.get('_id')} — speaker: {base.get('speaker')} ({base.get('verseMode', 'teaching')})
Field: {field}

TEXT:
{text}

Return ONLY valid JSON: {{"claims": [{{"text": "...", "kind": "scriptural"}}, ...]}}"""
    result = call_claude_json(prompt, model=role_model("extraction"))
    claims = result.get("claims", []) if isinstance(result, dict) else []
    out = []
    for c in claims:
        if isinstance(c, dict) and c.get("text"):
            out.append({"field": field, "text": str(c["text"]).strip(), "kind": _kind(c.get("kind"))})
    return out


def _kind(raw: Any) -> str:
    return "scriptural" if str(raw or "").lower().startswith("script") else "applicative"


def extract_claims_batch(texts: Dict[str, str], base: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """One extraction call for every field of a variant (PERFORMANCE-PLAN D2). Claims carry their field tag.
    GITA_ENTAILMENT_BATCH=0 restores one call per field."""
    fields_block = "\n".join(f"### {f}\n{t}" for f, t in texts.items())
    prompt = f"""ENTAILMENT CHECK
STEP: EXTRACT ALL FIELDS

Split the text of EACH field below into atomic claims (one idea each). Tag every claim with the field name
exactly as written after ### and with its kind:
  "scriptural"  = asserts what the verse / Krishna / Arjuna / the Gita says or means
  "applicative" = a modern application, example, instruction, or observation about the viewer's life
Never merge claims across fields. Keep the claim text as close to the original wording as possible.

Verse: {base.get('_id')} — speaker: {base.get('speaker')} ({base.get('verseMode', 'teaching')})

FIELDS:
{fields_block}

Return ONLY valid JSON: {{"claims": [{{"field": "overallSummary", "text": "...", "kind": "scriptural"}}, ...]}}"""
    result = call_claude_json(prompt, model=role_model("extraction"))
    out: Dict[str, List[Dict[str, Any]]] = {f: [] for f in texts}
    for c in (result.get("claims", []) if isinstance(result, dict) else []):
        if isinstance(c, dict) and c.get("text") and c.get("field") in out:
            out[c["field"]].append({"field": c["field"], "text": str(c["text"]).strip(), "kind": _kind(c.get("kind"))})
    # a field the model returned nothing for is re-extracted on its own (fail safe, never fail silent)
    for f, t in texts.items():
        if not out[f]:
            out[f] = extract_claims(f, t, base)
    return out


def _field_hash(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:12]


def _batch_enabled() -> bool:
    return os.environ.get("GITA_ENTAILMENT_BATCH", "1").strip() != "0"


def judge_scriptural(claims: List[Dict[str, Any]], base: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not claims:
        return []
    prompt = f"""ENTAILMENT CHECK
STEP: JUDGE SCRIPTURAL

You are judging whether each claim about what this verse says is supported by the TRANSLATIONS below.
Judge ONLY against the translations. Do not use outside knowledge, commentary, or your own reading of the Gita.

Verse: {base.get('_id')} — speaker: {base.get('speaker')} ({base.get('verseMode', 'teaching')})
{"Note: the speaker is NOT Krishna. A claim that presents this verse as Krishna's teaching is CONTRADICTED." if base.get('speakerRole') != 'teacher' else ""}

TRANSLATIONS:
{_translations_block(base)}

CLAIMS:
{json.dumps([{"index": i, "text": c["text"]} for i, c in enumerate(claims)], ensure_ascii=False)}

Labels:
  ENTAILED     = a translation says this (paraphrase is fine; quote the phrase)
  NEUTRAL      = the translations neither say nor deny this
  CONTRADICTED = a translation says the opposite, or the claim inverts/narrows the meaning (e.g. "results are everything")

Return ONLY valid JSON: {{"judgements": [{{"index": 0, "label": "ENTAILED", "evidence": "quoted phrase or empty"}}, ...]}}"""
    result = call_judge_json(prompt)
    judg = result.get("judgements", []) if isinstance(result, dict) else []
    by_idx = {j.get("index"): j for j in judg if isinstance(j, dict)}
    out = []
    for i, c in enumerate(claims):
        j = by_idx.get(i, {})
        label = str(j.get("label", "NEUTRAL")).upper()
        if label not in ("ENTAILED", "NEUTRAL", "CONTRADICTED"):
            label = "NEUTRAL"
        out.append({**c, "label": label, "evidence": str(j.get("evidence", ""))})
    return out


def judge_applicative(claims: List[Dict[str, Any]], locked: Dict[str, Any], base: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not claims:
        return []
    prompt = f"""ENTAILMENT CHECK
STEP: JUDGE APPLICATIVE

Judge whether each modern-application claim is consistent with the locked meaning of the verse.

Verse: {base.get('_id')}
ANCHOR MEANING: {locked.get('anchorMeaning', '')}
UNIVERSAL PRINCIPLE: {locked.get('universalPrinciple', '')}
MEANING BOUNDARY (what it does NOT mean): {locked.get('meaningBoundary', '')}

CLAIMS:
{json.dumps([{"index": i, "text": c["text"]} for i, c in enumerate(claims)], ensure_ascii=False)}

Labels:
  CONSISTENT  = enacts or illustrates the principle without violating the boundary
  NEUTRAL     = unrelated colour/detail that neither supports nor violates
  CONTRADICTS = enacts the opposite, or falls inside the boundary's "does NOT mean"

Return ONLY valid JSON: {{"judgements": [{{"index": 0, "label": "CONSISTENT", "reason": ""}}, ...]}}"""
    result = call_claude_json(prompt)
    judg = result.get("judgements", []) if isinstance(result, dict) else []
    by_idx = {j.get("index"): j for j in judg if isinstance(j, dict)}
    out = []
    for i, c in enumerate(claims):
        j = by_idx.get(i, {})
        label = str(j.get("label", "NEUTRAL")).upper()
        if label not in ("CONSISTENT", "NEUTRAL", "CONTRADICTS"):
            label = "NEUTRAL"
        out.append({**c, "label": label, "reason": str(j.get("reason", ""))})
    return out


def run_entailment(variant: Dict[str, Any], base: Dict[str, Any],
                   claim_cache: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Return {'claims': [...], 'pass': bool, 'issues': [...], 'error': str|None, 'claimCache': {...}}.

    claim_cache: {field: {"hash": h, "claims": [...]}} from the previous screen of this variant. Fields whose
    text is unchanged are not re-extracted (PERFORMANCE-PLAN D3). The two judges run in parallel (D1)."""
    locked = base.get("lockedMeaning") or variant.get("lockedMeaning") or {}
    issues: List[str] = []
    all_claims: List[Dict[str, Any]] = []
    cache_out: Dict[str, Dict[str, Any]] = {}
    try:
        scriptural: List[Dict[str, Any]] = []
        applicative: List[Dict[str, Any]] = []
        texts = {f: variant.get(f, "") for f in SCRIPTURAL_FIELDS}
        texts.update({f: variant.get(f, "") for f in APPLICATIVE_FIELDS if f != "applyToday"})
        texts["applyToday"] = compose_apply_today(variant)
        texts = {f: str(t) for f, t in texts.items() if t and str(t).strip()}

        per_field: Dict[str, List[Dict[str, Any]]] = {}
        todo: Dict[str, str] = {}
        for field, text in texts.items():
            h = _field_hash(text)
            cached = (claim_cache or {}).get(field)
            if cached and cached.get("hash") == h and isinstance(cached.get("claims"), list):
                per_field[field] = [dict(c) for c in cached["claims"]]
            else:
                todo[field] = text
        if todo:
            if _batch_enabled():
                per_field.update(extract_claims_batch(todo, base))
            else:
                with ThreadPoolExecutor(max_workers=len(todo)) as pool:
                    for field, claims in zip(todo, pool.map(lambda ft: extract_claims(ft[0], ft[1], base), todo.items())):
                        per_field[field] = claims
        for field, claims in per_field.items():
            cache_out[field] = {"hash": _field_hash(texts[field]), "claims": [dict(c) for c in claims]}
            for c in claims:
                if field in APPLICATIVE_FIELDS:
                    c["kind"] = "applicative"
                (scriptural if c["kind"] == "scriptural" else applicative).append(c)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fs = pool.submit(judge_scriptural, scriptural, base)
            fa = pool.submit(judge_applicative, applicative, locked, base)
            scriptural, applicative = fs.result(), fa.result()
        all_claims = scriptural + applicative

        neutral_used: Dict[str, int] = {}
        for c in scriptural:
            if c["label"] == "CONTRADICTED":
                issues.append(f"{c['field']}: CONTRADICTED by source text: \"{c['text'][:90]}\"")
            elif c["label"] == "NEUTRAL":
                attributed = bool(attribution_sentences(c["text"]))
                allowance = NEUTRAL_TOLERANCE.get(c["field"], 0)
                if not attributed and neutral_used.get(c["field"], 0) < allowance:
                    neutral_used[c["field"]] = neutral_used.get(c["field"], 0) + 1
                    continue
                issues.append(f"{c['field']}: unsupported scriptural claim (NEUTRAL): \"{c['text'][:90]}\"")
        for c in applicative:
            if c["label"] == "CONTRADICTS":
                issues.append(f"{c['field']}: application CONTRADICTS locked meaning: \"{c['text'][:90]}\" {c.get('reason','')}".rstrip())

        # Attribution sentences must be backed by an ENTAILED scriptural claim in that field
        entailed_texts = [c["text"].lower() for c in scriptural if c["label"] == "ENTAILED"]
        for field in SCRIPTURAL_FIELDS:
            for sent in attribution_sentences(str(variant.get(field, ""))):
                sl = sent.lower()
                if not any(e[:40] in sl or sl[:40] in e for e in entailed_texts):
                    issues.append(f"{field}: attributes to Krishna/the verse without source support: \"{sent[:90]}\"")
        return {"claims": all_claims, "pass": not issues, "issues": issues, "error": None, "claimCache": cache_out}
    except (LLMError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
        # Fail closed: an unrun/errored check is a failure
        return {"claims": all_claims, "pass": False, "issues": issues + [f"entailment check error: {e}"], "error": str(e),
                "claimCache": {}}


def main() -> int:
    ap = argparse.ArgumentParser(description="Entailment check of variant text against source translations")
    ap.add_argument("--chapter", type=int)
    ap.add_argument("--verse", type=int)
    ap.add_argument("--angle", type=str)
    args = ap.parse_args()
    ch, vs = resolve_verse(args.chapter, args.verse)
    base = load_base(ch, vs)
    angles = [args.angle] if args.angle else list_angles(ch, vs)
    rc = 0
    for a in angles:
        with open(angle_json(ch, vs, a)) as f:
            data = json.load(f)
        res = run_entailment(data, base)
        print(f"[{a}] {'PASS' if res['pass'] else 'FAIL'}  claims={len(res['claims'])}")
        for i in res["issues"]:
            print(f"    [X] {i}")
        rc = rc or (0 if res["pass"] else 1)
    return rc


if __name__ == "__main__":
    sys.exit(main())
