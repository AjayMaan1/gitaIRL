#!/usr/bin/env python3
"""
Narration without a persona.

Rules (DESIGN-FIDELITY-PHASE1.md, WP9):
  * narration is built ONLY from a certified angle JSON
  * allowed parts: hook (viewer's voice), credited literal translation (verbatim, introduced as
    "Translation by <author>:" or "<speaker> says, in <author>'s translation:"), the approved
    overallSummary (third person), the approved applyToday
  * first-person pronouns are permitted ONLY inside the verbatim translation quote
  * no Hinglish / Hindi paraphrase in Phase 1
  * the rendered audio is transcribed and diffed against the script (WER <= 0.10)
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from fidelity import compose_apply_today

FIRST_PERSON_RE = re.compile(r"\b(I|I'm|I've|I'd|I'll|me|my|mine|myself)\b")
MAX_WER = 0.10            # whole script
MAX_WER_TRANSLATION = 0.02   # the quoted scripture segment may not drift


def build_narration_script(props: Dict) -> Dict[str, str]:
    """Return {'parts': [...], 'text': str}. Raises ValueError if the JSON lacks a literal translation."""
    literal = props.get("literalTranslation") or {}
    if not literal.get("text"):
        raise ValueError("literalTranslation missing: narration requires the credited literal translation")
    speaker = props.get("speaker", "Sri Krishna")
    author = literal.get("author", "")
    unit_label = (props.get("verseRef") or {}).get("unitLabel") or f"{props.get('chapter')}.{props.get('verse')}"

    parts: List[Tuple[str, str]] = []
    hook = (props.get("hookQuestion") or "").strip()
    if hook:
        parts.append(("hook", hook))
    intro = f"Bhagavad Gita, {unit_label}. {speaker} speaking, in {author}'s translation:" if author else f"Bhagavad Gita, {unit_label}. {speaker} speaking:"
    parts.append(("intro", intro))
    parts.append(("translation", literal["text"].strip()))
    summary = (props.get("overallSummary") or "").strip()
    if summary:
        parts.append(("summary", summary))
    apply = compose_apply_today(props)
    if apply:
        parts.append(("apply", apply))
    text = "\n\n".join(p for _, p in parts)
    return {"parts": parts, "text": text}


def validate_narration_script(parts: List[Tuple[str, str]]) -> List[str]:
    """First person is allowed only in the verbatim translation (and the viewer-voice hook)."""
    problems = []
    for kind, text in parts:
        if kind in ("translation", "hook"):
            continue
        if FIRST_PERSON_RE.search(text):
            problems.append(f"{kind}: first-person pronoun outside the verbatim translation: \"{text[:80]}\"")
        if re.search(r"[\u0900-\u097F]", text):
            problems.append(f"{kind}: Devanagari/Hindi text in narration is not allowed in Phase 1")
    return problems


def _norm_words(text: str) -> List[str]:
    text = re.sub(r"[^a-z0-9' ]+", " ", text.lower())
    return [w for w in text.split() if w]


def word_error_rate(reference: str, hypothesis: str) -> float:
    """Classic WER via Levenshtein distance on normalised word sequences."""
    r, h = _norm_words(reference), _norm_words(hypothesis)
    if not r:
        return 0.0 if not h else 1.0
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            cost = 0 if r[i - 1] == h[j - 1] else 1
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + cost)
            prev = cur
    return d[len(h)] / len(r)


NEGATION_WORDS = {"not", "never", "no", "nor", "dies", "die", "death", "kill", "killed"}


def _best_window_wer(segment: str, transcript: str) -> float:
    """WER of the segment against the best-aligned window of the transcript (segment may sit anywhere)."""
    seg, tr = _norm_words(segment), _norm_words(transcript)
    if not seg:
        return 0.0
    n = len(seg)
    best = 1.0
    for start in range(0, max(1, len(tr) - n + 1)):
        for span in (n - 1, n, n + 1):
            window = " ".join(tr[start:start + max(1, span)])
            best = min(best, word_error_rate(segment, window))
    return best


def transcript_check(script: str, transcript: str, translation_segment: str = None) -> Tuple[bool, str, float]:
    """
    Return (ok, message, wer). Fails when: whole-script WER > 0.10; the quoted translation segment's WER > 0.02
    (scripture is verbatim); or a negation/death word appears on only one side.
    """
    wer = word_error_rate(script, transcript)
    s_words, t_words = set(_norm_words(script)), set(_norm_words(transcript))
    flipped = (s_words ^ t_words) & NEGATION_WORDS
    if wer > MAX_WER:
        return False, f"WER {wer:.2f} exceeds {MAX_WER:.2f}", wer
    if translation_segment:
        seg_wer = _best_window_wer(translation_segment, transcript)
        if seg_wer > MAX_WER_TRANSLATION:
            return False, f"translation segment WER {seg_wer:.2f} exceeds {MAX_WER_TRANSLATION:.2f} (scripture must be verbatim)", wer
    if flipped:
        return False, f"meaning-critical words differ between script and audio: {sorted(flipped)}", wer
    return True, f"WER {wer:.2f}", wer
