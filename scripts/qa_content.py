#!/usr/bin/env python3
"""
Content QA for Gita Daily verse JSONs — runs before image generation.

Reviews all text fields across all active versions/angles for quality,
constraints, and cross-version uniqueness. Catches bad word choices, vague
language, repetition, and formatting issues before they get baked into renders.

Supports two output layouts:
  Verse-based (new):  output/{chapter}/{verse}/{angle}/gita_verse.json
  Date-based (legacy): output/YYYY-MM-DD/gita_verse_v{N}.json

Usage:
    python scripts/qa_content.py                         # auto-detect layout
    python scripts/qa_content.py --chapter 2 --verse 47  # explicit verse
    python scripts/qa_content.py --date 2026-04-11       # legacy date layout
    python scripts/qa_content.py --strict                # treat warnings as errors
    python scripts/qa_content.py --side-by-side          # show all fields together
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from difflib import SequenceMatcher

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import verse_dir, current_verse, list_angles, legacy_date_dir

# ── Field constraints ──────────────────────────────────────────────────────
# PHILOSOPHY: Clarity and meaning always win over word count. These limits
# exist to catch extremes (too short = missing content, too long = wall of text).
# The max_words values are generous — exceeding them is a soft warning, not a
# hard block. Never compress text to hit a word target if it sacrifices the
# verse's teaching, significance, or guidance.
#
# (field_name, min_words, max_words, max_chars_or_None, description)
FIELD_LIMITS = {
    "hookQuestion":         (4, 18, 80,  "Hook text"),
    "overallSummary":       (30, 70, None, "English summary (hard ceiling: 80w)"),
    "takeaway":             (8, 30, None, "Takeaway / outro text"),
    "dailyLifeExample":     (25, 65, None, "Daily life example"),
    "applyToday":           (4, 14, 60,  "Apply today action"),
    "applyTodayContext":    (3, 20, None, "Apply today context/lead-in"),
    "applyTodayEmphasis":   (3, 14, None, "Apply today emphasis/key phrase"),
    # v6 short reel fields
    "hookShort":            (3, 12, 55,  "Short hook"),
    "punchline":            (25, 50, None, "Punchline"),
    "setup":                (10, 35, None, "Setup micro-scenario"),
}

# Fields that should be present in every version
REQUIRED_FIELDS = ["hookQuestion", "overallSummary", "takeaway", "dailyLifeExample", "applyToday"]

# Additional required fields for v6
V6_REQUIRED_FIELDS = ["punchline"]

# ── Patterns to flag ───────────────────────────────────────────────────────

# Hyphens and dashes (per user feedback: never use them)
HYPHEN_PATTERNS = [
    (r"—", "em dash"),
    (r"–", "en dash"),
    (r" - ", "spaced hyphen"),
]

# Compound words with hyphens that should be rewritten
HYPHENATED_COMPOUNDS = re.compile(r"\b\w+-\w+\b")

# Truly weak/filler words (not intentional intensifiers like "just", "actually")
# Only flag words that almost always signal vague writing
VAGUE_WORDS = [
    "things", "stuff", "somehow", "somewhat",
    "various", "certain", "basically", "quite", "perhaps", "maybe",
]

# Weak patterns: these catch filler usage of common words in context
FILLER_PATTERNS = [
    (r"\bsomething (?:like|about|in)\b", "vague 'something like/about'"),
    (r"\breally (?:important|good|bad|great|nice)\b", "filler 'really + adj'"),
    (r"\bvery (?:important|good|bad|special|unique)\b", "filler 'very + adj'"),
    (r"\bjust (?:a |the |another |some )\b", "dismissive 'just a/the'"),
]

# Scholarly/preachy framing that breaks the modern voice
SCHOLARLY_PATTERNS = [
    r"[Tt]his verse teaches",
    r"[Ii]n the Bhagavad Gita",
    r"[Tt]he Gita (?:says|tells|teaches)",
    r"[Aa]ccording to (?:Krishna|the Gita|scripture)",
    r"[Ll]et us (?:understand|learn|explore)",
    r"[Ww]e (?:should|must|need to) (?:understand|learn|remember)",
    r"[Ii]t is (?:important|essential|necessary) to",
]

# Weak hook patterns (yes/no questions give the brain closure too fast)
WEAK_HOOK_PATTERNS = [
    (r"^(?:Have you|Do you|Did you|Are you|Is it|Can you|Would you)\b",
     "Yes/no question hook. Statements outperform questions on Reels."),
    (r"^(?:Ever )\b",
     "Yes/no 'Ever...' hook. Consider reframing as a statement."),
]

# Passive voice patterns
PASSIVE_PATTERNS = re.compile(
    r"\b(?:is|are|was|were|been|being|be)\s+(?:\w+ed|shown|known|seen|told|given|made|done|found|left|kept)\b",
    re.IGNORECASE
)

# Passive CTA patterns — homework instead of action
PASSIVE_CTA_PATTERNS = [
    (r"^Notice\b", "Starts with 'Notice' — passive observation, not action"),
    (r"^Observe\b", "Starts with 'Observe' — passive observation, not action"),
    (r"^Reflect\b", "Starts with 'Reflect' — introspective homework, not action"),
    (r"^Be mindful\b", "Starts with 'Be mindful' — too vague to act on"),
    (r"^Pay attention\b", "Starts with 'Pay attention' — passive observation"),
    (r"^Consider\b", "Starts with 'Consider' — too passive for a CTA"),
    (r"^Think about\b", "Starts with 'Think about' — passive, not actionable"),
    (r"^Remember that\b", "Starts with 'Remember that' — passive, not actionable"),
]

# Explaining patterns — dailyLifeExample should SHOW, not explain
EXPLAINING_PATTERNS = [
    (r"^(?:This|It|The principle|The teaching|The lesson|The idea|The concept)\s+(?:is|means|shows|demonstrates|illustrates|tells|teaches)\b",
     "Opens with explanation rather than scene-setting"),
    (r"\b(?:represents|symbolizes|demonstrates|illustrates|exemplifies)\b",
     "Uses explanatory verb instead of showing action"),
]

# Unquotable takeaway patterns — preachy or academic framing
UNQUOTABLE_TAKEAWAY_PATTERNS = [
    (r"^We should\b", "'We should' — preachy, not quotable"),
    (r"^It is (?:important|essential|necessary)\b", "'It is important' — academic framing"),
    (r"^One must\b", "'One must' — formal, not quotable"),
    (r"^Always remember\b", "'Always remember' — passive instruction"),
    (r"^The key is\b", "'The key is' — explanatory, not punchy"),
]

# ── Helpers ────────────────────────────────────────────────────────────────

def _vtag(version) -> str:
    """Format a version key for display: int -> 'v3 ', str -> 'career-professional '.

    Includes trailing space so f-string concatenation reads naturally.
    """
    return f"v{version} " if isinstance(version, int) else f"{version} "


def word_count(text: str) -> int:
    return len(text.split()) if text else 0


def char_count(text: str) -> int:
    return len(text) if text else 0


def similarity(a: str, b: str) -> float:
    """Return 0-1 similarity ratio between two strings.

    Uses the higher of: SequenceMatcher (catches rephrasing) and
    word-bag overlap (catches semantic similarity even with different
    sentence structures).
    """
    if not a or not b:
        return 0.0
    seq_ratio = SequenceMatcher(None, a.lower(), b.lower()).ratio()
    bag_ratio = _word_bag_similarity(a, b)
    return max(seq_ratio, bag_ratio)


# Common stopwords to exclude from word-bag comparison
_STOPWORDS = frozenset(
    "a an the is are was were be been being have has had do does did "
    "will would shall should may might can could to of in for on with "
    "at by from as into through about up out and but or nor not so yet "
    "it its this that these those i you he she we they my your his her "
    "our their me him us them what which who whom".split()
)


def _word_bag_similarity(a: str, b: str) -> float:
    """Jaccard similarity on content words (stopwords removed)."""
    words_a = {w for w in re.findall(r"[a-z]+", a.lower()) if w not in _STOPWORDS and len(w) > 2}
    words_b = {w for w in re.findall(r"[a-z]+", b.lower()) if w not in _STOPWORDS and len(w) > 2}
    if not words_a or not words_b:
        return 0.0
    intersection = words_a & words_b
    union = words_a | words_b
    return len(intersection) / len(union)


def load_versions(today_dir: Path) -> dict:
    """Load all version JSONs. Returns {1: data, 2: data, ...}."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from version_utils import get_active_versions

    versions = {}
    active = get_active_versions(today_dir, fallback_max=13)

    for i in active:
        path = today_dir / f"gita_verse_v{i}.json"
        if path.exists():
            with open(path) as f:
                versions[i] = json.load(f)
    return versions


def load_angles(chapter: int, verse: int) -> dict:
    """Load angle JSONs from output/{chapter}/{verse}/{angle}/gita_verse.json.

    Returns {angle_slug: data, ...} keyed by angle directory name.
    """
    angles = {}
    for slug in list_angles(chapter, verse):
        path = verse_dir(chapter, verse) / slug / "gita_verse.json"
        if path.exists():
            with open(path) as f:
                angles[slug] = json.load(f)
    return angles


# ── Check functions ────────────────────────────────────────────────────────

def check_field_limits(version: int, data: dict) -> tuple:
    """Check word counts, char limits, and field presence."""
    issues = []
    warnings = []

    required = REQUIRED_FIELDS + (V6_REQUIRED_FIELDS if version == 6 else [])
    for field in required:
        val = data.get(field)
        if not val or not val.strip():
            issues.append(f"{_vtag(version)}{field}: MISSING or empty")

    for field, (min_w, max_w, max_c, label) in FIELD_LIMITS.items():
        val = data.get(field)
        if not val:
            continue

        wc = word_count(val)
        cc = char_count(val)

        if wc < min_w:
            issues.append(f"{_vtag(version)}{label}: too short ({wc} words, min {min_w})")
        elif wc > max_w:
            # Soft warning only — clarity and meaning always beat word count.
            # Only flag if significantly over, and never as an issue.
            warnings.append(f"{_vtag(version)}{label}: {wc} words (guideline {max_w}). Fine if meaning requires it.")

        # Hard ceiling for overallSummary — this directly controls reel duration.
        # 80 words at 2.5 wps = ~32s on screen. Beyond this, the reel gets too long.
        if field == "overallSummary" and wc > 80:
            issues.append(
                f"{_vtag(version)}{label}: {wc} words exceeds hard ceiling (80). "
                f"English slide would be ~{wc / 2.5:.0f}s. Move extra content to captionExpansion."
            )

        if max_c and cc > max_c:
            issues.append(f"{_vtag(version)}{label}: too long ({cc} chars, max {max_c})")

    # Check applyToday starts with a verb
    apply = data.get("applyToday", "")
    if apply and apply[0].islower():
        warnings.append(f"{_vtag(version)}applyToday: should start with capital verb ('{apply[:30]}...')")

    # Check applyTodayEmphasis starts with capital letter
    emphasis = data.get("applyTodayEmphasis", "")
    if emphasis and emphasis[0].islower():
        warnings.append(f"{_vtag(version)}applyTodayEmphasis: should start with capital letter ('{emphasis[:30]}...')")

    # Check stanza simplifiedEnglish
    # Min exists because too few words means the verse teaching is likely incomplete.
    # Max is generous — a longer explanation that fully conveys the verse's meaning
    # is better than a shorter one that sacrifices clarity.
    for stanza in data.get("stanzas", []):
        se = stanza.get("simplifiedEnglish", "")
        wc = word_count(se)
        sid = stanza.get("id", "?")
        if wc < 20:
            issues.append(f"{_vtag(version)}stanza {sid} simplifiedEnglish: too short ({wc} words)")
        elif wc > 85:
            warnings.append(f"{_vtag(version)}stanza {sid} simplifiedEnglish: {wc} words. Review for wall-of-text, but keep all words needed for clarity.")

    return issues, warnings


def check_hyphens(version: int, data: dict) -> tuple:
    """Check for hyphens and dashes in all text fields."""
    issues = []
    warnings = []

    text_fields = [
        "hookQuestion", "overallSummary", "takeaway", "dailyLifeExample",
        "applyToday", "hookShort", "punchline", "setup",
    ]

    for field in text_fields:
        val = data.get(field, "")
        if not val:
            continue

        # Hard dashes
        for pattern, name in HYPHEN_PATTERNS:
            if re.search(pattern, val):
                issues.append(f"{_vtag(version)}{field}: contains {name}")

        # Hyphenated compounds
        compounds = HYPHENATED_COMPOUNDS.findall(val)
        if compounds:
            # Filter out common acceptable ones
            flagged = [c for c in compounds if c.lower() not in ("re-render",)]
            if flagged:
                warnings.append(f"{_vtag(version)}{field}: hyphenated words {flagged}")

    # Also check stanza text
    for stanza in data.get("stanzas", []):
        se = stanza.get("simplifiedEnglish", "")
        for pattern, name in HYPHEN_PATTERNS:
            if re.search(pattern, se):
                issues.append(f"{_vtag(version)}stanza {stanza.get('id','?')}: contains {name}")

    # Check caption and cta
    caption = data.get("instagram", {}).get("caption", "")
    for pattern, name in HYPHEN_PATTERNS:
        if re.search(pattern, caption):
            issues.append(f"{_vtag(version)}caption: contains {name}")
    cta = data.get("instagram", {}).get("cta", "")
    for pattern, name in HYPHEN_PATTERNS:
        if re.search(pattern, cta):
            issues.append(f"{_vtag(version)}cta: contains {name}")

    return issues, warnings


def check_content_quality(version: int, data: dict) -> tuple:
    """Flag vague language, scholarly framing, weak hooks, passive voice."""
    issues = []
    warnings = []

    text_fields = {
        "hookQuestion": data.get("hookQuestion", ""),
        "overallSummary": data.get("overallSummary", ""),
        "takeaway": data.get("takeaway", ""),
        "dailyLifeExample": data.get("dailyLifeExample", ""),
        "applyToday": data.get("applyToday", ""),
        "punchline": data.get("punchline", ""),
        "setup": data.get("setup", ""),
    }

    # Vague words (truly weak fillers)
    for field, val in text_fields.items():
        if not val:
            continue
        found = [w for w in VAGUE_WORDS if re.search(rf"\b{w}\b", val, re.IGNORECASE)]
        if found:
            warnings.append(f"{_vtag(version)}{field}: vague words {found}")

    # Filler patterns (context-aware: catches "really important" but not "really about them")
    for field, val in text_fields.items():
        if not val:
            continue
        for pattern, desc in FILLER_PATTERNS:
            if re.search(pattern, val, re.IGNORECASE):
                warnings.append(f"{_vtag(version)}{field}: {desc}")

    # Scholarly/preachy framing
    for field, val in text_fields.items():
        if not val:
            continue
        for pattern in SCHOLARLY_PATTERNS:
            if re.search(pattern, val):
                issues.append(f"{_vtag(version)}{field}: scholarly framing detected ('{pattern}')")

    # Weak hook patterns
    hook = data.get("hookQuestion", "")
    for pattern, reason in WEAK_HOOK_PATTERNS:
        if re.search(pattern, hook):
            warnings.append(f"{_vtag(version)}hookQuestion: {reason}")

    # Passive voice in key fields (hook, takeaway, applyToday)
    for field in ["hookQuestion", "takeaway", "applyToday"]:
        val = text_fields.get(field, "")
        if val and PASSIVE_PATTERNS.search(val):
            warnings.append(f"{_vtag(version)}{field}: passive voice detected, consider active rewrite")

    return issues, warnings


def check_reel_flow_coherence(version: int, data: dict) -> tuple:
    """Verify reelFlow slides match available content fields."""
    issues = []
    warnings = []

    flow = data.get("reelFlow", [])
    if not flow:
        issues.append(f"{_vtag(version)}reelFlow is missing or empty")
        return issues, warnings

    field_map = {
        "hook": "hookQuestion",
        "english": "overallSummary",
        "dailyLife": "dailyLifeExample",
        "applyToday": "applyToday",
        "commentary": "commentaryHighlight",
        "punchline": "punchline",
        "setup": "setup",
    }

    for slide in flow:
        stype = slide.get("type")
        req_field = field_map.get(stype)
        if req_field:
            val = data.get(req_field)
            if stype == "commentary":
                val = data.get("commentaryHighlight", {})
                if isinstance(val, dict):
                    val = val.get("text")
            if not val:
                issues.append(f"{_vtag(version)}reelFlow has '{stype}' slide but {req_field} is missing")

    return issues, warnings


def check_cross_version_uniqueness(versions: dict) -> tuple:
    """Check that hooks, takeaways, and examples are sufficiently different across versions."""
    issues = []
    warnings = []

    # Compare hooks
    hooks = {v: d.get("hookQuestion", "") for v, d in versions.items()}
    for v1 in hooks:
        for v2 in hooks:
            if v1 >= v2:
                continue
            sim = similarity(hooks[v1], hooks[v2])
            if sim > 0.55:
                issues.append(
                    f"{_vtag(v1)}and {_vtag(v2)} hooks too similar ({sim:.0%}): "
                    f"'{hooks[v1][:50]}...' vs '{hooks[v2][:50]}...'"
                )
            elif sim > 0.40:
                warnings.append(
                    f"{_vtag(v1)}and {_vtag(v2)} hooks somewhat similar ({sim:.0%})"
                )

    # Compare takeaways
    takeaways = {v: d.get("takeaway", "") for v, d in versions.items()}
    for v1 in takeaways:
        for v2 in takeaways:
            if v1 >= v2:
                continue
            sim = similarity(takeaways[v1], takeaways[v2])
            if sim > 0.95:
                issues.append(f"{_vtag(v1)}and {_vtag(v2)} takeaways are identical")
            elif sim > 0.65:
                warnings.append(
                    f"{_vtag(v1)}and {_vtag(v2)} takeaways similar ({sim:.0%})"
                )

    # Compare dailyLifeExample
    examples = {v: d.get("dailyLifeExample", "") for v, d in versions.items()}
    for v1 in examples:
        for v2 in examples:
            if v1 >= v2:
                continue
            sim = similarity(examples[v1], examples[v2])
            if sim > 0.95:
                issues.append(f"{_vtag(v1)}and {_vtag(v2)} dailyLifeExamples are identical")
            elif sim > 0.60:
                warnings.append(
                    f"{_vtag(v1)}and {_vtag(v2)} dailyLifeExamples similar ({sim:.0%})"
                )

    # Compare overallSummary
    summaries = {v: d.get("overallSummary", "") for v, d in versions.items()}
    for v1 in summaries:
        for v2 in summaries:
            if v1 >= v2:
                continue
            sim = similarity(summaries[v1], summaries[v2])
            if sim > 0.95:
                issues.append(f"{_vtag(v1)}and {_vtag(v2)} overallSummary are identical")
            elif sim > 0.70:
                warnings.append(
                    f"{_vtag(v1)}and {_vtag(v2)} overallSummary similar ({sim:.0%})"
                )

    # v6 hookQuestion should use hookShort (since the hook slide renders hookQuestion)
    if 6 in versions:
        v6 = versions[6]
        hook_short = v6.get("hookShort", "")
        hook_q = v6.get("hookQuestion", "")
        if hook_short and hook_q and hook_short != hook_q:
            issues.append(
                f"v6 hookQuestion differs from hookShort. "
                f"The hook slide renders hookQuestion, so set it to hookShort: '{hook_short}'"
            )

    # Check that dailyLifeExamples cover different domains
    domain_keywords = {
        "work": ["coworker", "boss", "office", "meeting", "deadline", "promotion", "work", "career", "manager", "job", "colleague", "startup", "appraisal", "placement", "interview"],
        "relationship": ["partner", "relationship", "dating", "love", "marriage", "wedding", "spouse", "arranged marriage"],
        "family": ["parent", "mother", "father", "child", "son", "daughter", "family", "sibling", "mummy", "papa", "uncle", "aunty", "cousin"],
        "self": ["yourself", "you've", "you're", "your own", "mirror", "alone"],
        "social": ["friend", "social media", "instagram", "follower", "dinner", "party", "roommate", "flatmate"],
        "academic": ["exam", "result", "marks", "topper", "rank", "college", "semester", "competitive", "preparation"],
        "daily_indian": ["auto", "rickshaw", "chai", "train", "commute", "landlord", "rent", "traffic"],
    }

    version_domains = {}
    for v, ex in examples.items():
        if not ex:
            continue
        ex_lower = ex.lower()
        matched = []
        for domain, keywords in domain_keywords.items():
            if any(kw in ex_lower for kw in keywords):
                matched.append(domain)
        version_domains[v] = matched or ["unknown"]

    # Flag if 3+ versions share the same primary domain
    from collections import Counter
    all_domains = []
    for domains in version_domains.values():
        all_domains.extend(domains)
    domain_counts = Counter(all_domains)
    for domain, count in domain_counts.items():
        if count >= 3 and domain != "self":
            warnings.append(
                f"dailyLifeExample: {count} versions use '{domain}' domain. Consider diversifying."
            )

    return issues, warnings


def check_within_version_repetition(version: int, data: dict) -> tuple:
    """Check that different slides within the same version don't say the same thing."""
    issues = []
    warnings = []

    # Core fields that map to different slides
    slide_content = {
        "hook": data.get("hookQuestion", ""),
        "english": data.get("overallSummary", ""),
        "takeaway": data.get("takeaway", ""),
        "dailyLife": data.get("dailyLifeExample", ""),
        "applyToday": data.get("applyToday", ""),
    }

    # Check hook vs overallSummary (should be different angles)
    sim = similarity(slide_content["hook"], slide_content["english"])
    if sim > 0.55:
        warnings.append(
            f"{_vtag(version)}hook and overallSummary overlap ({sim:.0%}). "
            f"Hook should provoke, summary should explain."
        )

    # Check takeaway vs hook
    sim = similarity(slide_content["hook"], slide_content["takeaway"])
    if sim > 0.50:
        warnings.append(
            f"{_vtag(version)}hook and takeaway overlap ({sim:.0%}). "
            f"Takeaway should add a new layer, not restate the hook."
        )

    # Check overallSummary vs dailyLifeExample
    sim = similarity(slide_content["english"], slide_content["dailyLife"])
    if sim > 0.45:
        warnings.append(
            f"{_vtag(version)}overallSummary and dailyLifeExample overlap ({sim:.0%}). "
            f"Example should be a concrete scenario, not a restatement."
        )

    return issues, warnings


# ── Hook type validation ──────────────────────────────────────────────────

# Structural patterns that each hook type should exhibit.
# Each entry is (hook_type, list_of_regex_patterns_any_must_match, description).
# If none of the patterns match the hook text, a warning is raised.
HOOK_TYPE_VALIDATORS = {
    "paradox": {
        "patterns": [
            r"\b(?:but|yet|then|and yet|still|however)\b",  # turn word
            r"[.!?]\s+(?:But|Yet|Then|And|Still)",           # sentence-level turn
            r"\.\s+[A-Z].*\.\s*$",                          # two declarative sentences (implicit tension)
        ],
        "description": "Paradox hooks need two ideas in tension (look for 'but', 'yet', 'and yet', or two contrasting sentences).",
    },
    "pattern_interrupt": {
        "patterns": [
            r"^[A-Z][^?]*[.!]\s*$",  # declarative statement ending in period/exclamation
        ],
        "description": "Pattern interrupt hooks should be bold declarative statements, not questions.",
    },
    "confession": {
        "patterns": [
            r"\bI\b",  # first person
        ],
        "description": "Confession hooks must use first-person 'I'.",
    },
    "micro_scenario": {
        "patterns": [
            r"\b(?:you|your|you're|you've)\b",  # second person
            r"\d+\s*(?:AM|PM|am|pm|a\.m\.|p\.m\.)",  # time reference
            r"^[A-Z][^.?!]*\.\s+[A-Z]",  # multiple short sentences (scene-painting)
        ],
        "description": "Micro-scenario hooks should paint a vivid scene using 'you' or present-tense imagery.",
    },
    "open_question": {
        "patterns": [
            r"^(?:What|When|Why|How|Where|Which)\b.*\?$",  # open question
        ],
        "description": "Open question hooks must start with what/when/why/how and end with '?'.",
    },
    "direct_address": {
        "patterns": [
            r"(?:This is for|If you've|For anyone|For everyone|If you ever)\b",
        ],
        "description": "Direct address hooks need 'this is for', 'if you've ever', or similar targeting.",
    },
    "counterintuitive": {
        "patterns": [
            r"^[A-Z][^?]*[.!]\s*$",  # declarative (not a question)
        ],
        "description": "Counterintuitive hooks should be declarative advice that sounds wrong.",
    },
    "cliffhanger": {
        "patterns": [
            r"\.\.\.\s*$",  # ends with ellipsis
            r"[^.!?]\s*$",  # ends without punctuation (incomplete thought)
        ],
        "description": "Cliffhanger hooks should end with '...' or an incomplete thought.",
    },
    "nobody_talks": {
        "patterns": [
            r"\b(?:nobody|no one|everyone|most people|almost nobody)\b",
        ],
        "description": "Nobody-talks hooks need 'nobody', 'everyone', 'most people', or similar framing.",
    },
    "statistical_anchor": {
        "patterns": [
            r"\d",  # contains a number
        ],
        "description": "Statistical anchor hooks must contain a specific number, date, or count.",
    },
    "emotional_timestamp": {
        "patterns": [
            r"\b(?:moment|point|time|stopped|started|first time|last time)\b",
            r"\b(?:feeling|ache|quiet|deep|inside)\b",
        ],
        "description": "Emotional timestamp hooks should name a specific inner moment or unarticulated feeling.",
    },
    "what_if_reframe": {
        "patterns": [
            r"^What if\b",
        ],
        "description": "What-if reframe hooks must start with 'What if'.",
    },
}


def check_hook_type_match(version: int, data: dict) -> tuple:
    """Validate that the generated hook matches its assigned hookType structure."""
    issues = []
    warnings = []

    hook_type = data.get("hookType", "")
    hook_text = data.get("hookQuestion", "")

    if not hook_type or not hook_text:
        return issues, warnings

    validator = HOOK_TYPE_VALIDATORS.get(hook_type)
    if not validator:
        return issues, warnings

    # Check if any of the structural patterns match
    matched = any(
        re.search(pattern, hook_text, re.IGNORECASE)
        for pattern in validator["patterns"]
    )

    if not matched:
        hook_label = data.get("hookTypeLabel", hook_type)
        warnings.append(
            f"{_vtag(version)}hookType mismatch: assigned '{hook_label}' but hook "
            f"doesn't match expected structure. {validator['description']} "
            f"Hook: \"{hook_text[:60]}...\""
        )

    return issues, warnings


# ── Grounding checks (passive CTA, concrete examples, quotable takeaways) ──


def check_passive_cta(version, data: dict) -> tuple:
    """Check that applyToday uses active, concrete actions, not passive observation."""
    issues = []
    warnings = []

    for field_name in ("applyToday", "applyTodayEmphasis"):
        text = data.get(field_name, "")
        if not text:
            continue
        for pattern, reason in PASSIVE_CTA_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                issues.append(
                    f"{_vtag(version)}passive CTA in {field_name}: {reason}. "
                    f"Text: \"{text[:60]}...\""
                )
                break  # one match per field is enough

    return issues, warnings


def check_daily_life_concreteness(version, data: dict) -> tuple:
    """Check that dailyLifeExample shows a scene rather than explains the principle."""
    issues = []
    warnings = []

    text = data.get("dailyLifeExample", "")
    if not text:
        return issues, warnings

    for pattern, reason in EXPLAINING_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            warnings.append(
                f"{_vtag(version)}dailyLifeExample explains rather than shows: {reason}. "
                f"Text: \"{text[:60]}...\""
            )
            break  # one match is enough

    return issues, warnings


def check_takeaway_quotability(version, data: dict) -> tuple:
    """Check that takeaway is quotable/distilled, not a restatement or preachy framing."""
    issues = []
    warnings = []

    takeaway = data.get("takeaway", "")
    if not takeaway:
        return issues, warnings

    # Check for unquotable patterns
    for pattern, reason in UNQUOTABLE_TAKEAWAY_PATTERNS:
        if re.search(pattern, takeaway, re.IGNORECASE):
            warnings.append(
                f"{_vtag(version)}takeaway uses unquotable framing: {reason}. "
                f"Text: \"{takeaway[:60]}...\""
            )
            break

    # Check for restatement of summary
    summary = data.get("overallSummary", "")
    if summary and takeaway:
        sim = similarity(takeaway, summary)
        if sim > 0.50:
            warnings.append(
                f"{_vtag(version)}takeaway appears to restate the summary "
                f"(similarity {sim:.0%}). Distill into sharper, quotable phrasing."
            )

    return issues, warnings


# ── Semantic checks (13-15) ────────────────────────────────────────────────

def check_applytoday_fidelity(version, data: dict, verse_data: dict) -> tuple:
    """Check 13: Does applyToday contradict or reframe the anchor meaning?

    Sends applyToday + anchor to Claude. Hard fail if contradicts.
    """
    import subprocess

    locked = verse_data.get("lockedMeaning", {})
    if not locked.get("locked"):
        return [], []

    apply = data.get("applyToday", "")
    if not apply:
        return [], []

    vlabel = version if isinstance(version, str) else f"v{version}"
    anchor = locked.get("anchorMeaning", "")

    prompt = f"""Does this applyToday text contradict or reframe the anchor meaning?

ANCHOR MEANING: {anchor}
APPLY TODAY: "{apply}"

Answer with ONLY valid JSON:
{{
  "contradicts": false,
  "reason": ""
}}

Set contradicts=true ONLY if the applyToday actively contradicts the anchor,
not merely if it is loosely related. A creative application of the same principle is fine."""

    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            return [], [f"{vlabel}: applyToday fidelity check failed (claude error)"]

        text = result.stdout.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()

        scores = json.loads(text)
        if scores.get("contradicts"):
            reason = scores.get("reason", "contradicts anchor meaning")
            return [f"{vlabel}: applyToday contradicts anchor meaning: {reason}"], []
        return [], []

    except (json.JSONDecodeError, subprocess.TimeoutExpired):
        return [], [f"{vlabel}: applyToday fidelity check parse error"]


def check_hook_faithfulness(version, data: dict, verse_data: dict) -> tuple:
    """Check 14: Does the hook surface the verse's own tension, or invent a foreign one?

    Only runs if lockedMeaning.tension exists.
    """
    import subprocess

    locked = verse_data.get("lockedMeaning", {})
    tension = locked.get("tension", "")
    if not tension or not locked.get("locked"):
        return [], []

    hook = data.get("hookQuestion", "")
    if not hook:
        return [], []

    vlabel = version if isinstance(version, str) else f"v{version}"

    prompt = f"""Does this hook surface the verse's own tension, or does it introduce a completely foreign framing?

VERSE TENSION: {tension}
HOOK: "{hook}"

Answer with ONLY valid JSON:
{{
  "faithful": true,
  "reason": ""
}}

Set faithful=false ONLY if the hook's central claim actively contradicts the verse's tension
or introduces a framing that has nothing to do with it. A creative reframing of the same
tension for a specific audience is faithful."""

    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            return [], [f"{vlabel}: hook faithfulness check failed (claude error)"]

        text = result.stdout.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()

        scores = json.loads(text)
        if not scores.get("faithful", True):
            reason = scores.get("reason", "hook contradicts verse tension")
            return [f"{vlabel}: hook unfaithful to verse tension: {reason}"], []
        return [], []

    except (json.JSONDecodeError, subprocess.TimeoutExpired):
        return [], [f"{vlabel}: hook faithfulness check parse error"]


def check_area_approved(version, data: dict, verse_data: dict) -> tuple:
    """Check 15: Is the variant's angle in the approved_areas list?

    Hard gate. If the area was rejected during meaning lock, this variant
    should never have been generated. Log as pipeline error.
    """
    locked = verse_data.get("lockedMeaning", {})
    approved = locked.get("approved_areas", [])
    if not approved or not locked.get("locked"):
        return [], []

    # Map angle slug back to area name for comparison
    angle = data.get("angle", "")
    if not angle:
        return [], []

    vlabel = version if isinstance(version, str) else f"v{version}"

    if angle not in approved:
        return [
            f"{vlabel}: angle '{angle}' not in approved_areas {approved} "
            f"(pipeline error: this variant should not have been generated)"
        ], []

    return [], []


# ── Display ────────────────────────────────────────────────────────────────

def print_side_by_side(versions: dict):
    """Print all hooks, takeaways, examples, and applyToday side by side."""
    fields = [
        ("HOOKS", "hookQuestion"),
        ("OVERALL SUMMARIES", "overallSummary"),
        ("TAKEAWAYS", "takeaway"),
        ("DAILY LIFE EXAMPLES", "dailyLifeExample"),
        ("APPLY TODAY", "applyToday"),
    ]

    # Add v6 fields if present
    if 6 in versions:
        fields.extend([
            ("HOOK SHORT (v6)", "hookShort"),
            ("PUNCHLINE (v6)", "punchline"),
            ("SETUP (v6)", "setup"),
        ])

    for section_name, field in fields:
        print(f"\n  {section_name}:")
        print(f"  {'─' * 70}")
        for v in sorted(versions.keys()):
            val = versions[v].get(field, "")
            if not val:
                continue
            wc = word_count(val)
            cc = char_count(val)
            # Wrap long text
            if len(val) > 80:
                lines = []
                words = val.split()
                current = ""
                for w in words:
                    if len(current) + len(w) + 1 > 76:
                        lines.append(current)
                        current = w
                    else:
                        current = f"{current} {w}" if current else w
                if current:
                    lines.append(current)
                vlabel = v if isinstance(v, str) else f"v{v}"
                print(f"    {vlabel} ({wc}w, {cc}c):")
                for line in lines:
                    print(f"      {line}")
            else:
                vlabel = v if isinstance(v, str) else f"v{v}"
                print(f"    {vlabel} ({wc}w, {cc}c): {val}")


# ── Integrity Checks (meaning-first framework) ───────────────────────────

def check_meaning_integrity(version, data: dict, verse_data: dict) -> tuple:
    """
    Run 3 integrity checks against the locked meaning:
    1. Krishna Voice Test: would Krishna say this?
    2. Gita-Dependent Test: does the point need the verse?
    3. Seeker Trust Test: would a sincere seeker feel misled?

    These are Claude calls, so they add ~10-15s per version.
    Returns (issues, warnings).
    """
    import subprocess

    locked = verse_data.get("lockedMeaning", {})
    if not locked.get("locked"):
        return [], []

    issues = []
    warnings = []
    vlabel = version if isinstance(version, str) else f"v{version}"

    hook = data.get("hookQuestion", "")
    summary = data.get("overallSummary", "")
    takeaway = data.get("takeaway", "")
    example = data.get("dailyLifeExample", "")
    apply = data.get("applyToday", "")

    prompt = f"""You are an integrity checker for Bhagavad Gita content. Evaluate this reel variant against 3 tests.

LOCKED MEANING:
  Anchor: {locked.get('anchorMeaning', '')}
  Principle: {locked.get('universalPrinciple', '')}
  Boundary: {locked.get('meaningBoundary', '')}

VARIANT:
  Hook: "{hook}"
  Summary: "{summary}"
  Takeaway: "{takeaway}"
  Daily Life: "{example}"
  Apply Today: "{apply}"

Score each test 1-10:

1. **krishna_voice**: If Krishna spoke this variant's teaching aloud, would it sound like him? Does it preserve the gravitas, compassion, and directness of the Gita's voice? (Low = feels like a self-help influencer, not Krishna)

2. **gita_dependent**: Does the point genuinely NEED this verse? If you removed all Gita references, would the content collapse, or would it stand alone as generic advice? (High = verse is foundational; Low = verse is decorative)

3. **seeker_trust**: Would a sincere spiritual seeker feel this accurately represents the teaching? Or would they sense a stretch, oversimplification, or distortion? (High = faithful; Low = feels like a reach)

Return ONLY valid JSON:
{{
  "krishna_voice": 8,
  "gita_dependent": 7,
  "seeker_trust": 9,
  "concern": "brief note if any score is below 6, otherwise empty string"
}}"""

    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            warnings.append(f"{vlabel}: integrity check failed (claude error)")
            return issues, warnings

        text = result.stdout.strip()
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()

        scores = json.loads(text)

        krishna = scores.get("krishna_voice", 10)
        gita_dep = scores.get("gita_dependent", 10)
        seeker = scores.get("seeker_trust", 10)
        concern = scores.get("concern", "")

        # Hard fail if any < 5
        if krishna < 5:
            issues.append(f"{vlabel}: INTEGRITY FAIL — Krishna voice ({krishna}/10): {concern}")
        elif krishna < 7:
            warnings.append(f"{vlabel}: Krishna voice borderline ({krishna}/10)")

        if gita_dep < 5:
            issues.append(f"{vlabel}: INTEGRITY FAIL — verse is decorative ({gita_dep}/10): {concern}")
        elif gita_dep < 7:
            warnings.append(f"{vlabel}: Gita dependence borderline ({gita_dep}/10)")

        if seeker < 5:
            issues.append(f"{vlabel}: INTEGRITY FAIL — seeker trust ({seeker}/10): {concern}")
        elif seeker < 7:
            warnings.append(f"{vlabel}: seeker trust borderline ({seeker}/10)")

    except (json.JSONDecodeError, subprocess.TimeoutExpired) as e:
        warnings.append(f"{vlabel}: integrity check parse error ({e})")

    return issues, warnings


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Content QA for Gita Daily verse JSONs")
    parser.add_argument("--date", help="Date to check (YYYY-MM-DD), default: today")
    parser.add_argument("--chapter", type=int, help="Chapter number (verse layout)")
    parser.add_argument("--verse", type=int, help="Verse number (verse layout)")
    parser.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    parser.add_argument("--side-by-side", action="store_true", help="Show all fields side by side for review")
    args = parser.parse_args()

    # ── Path resolution ──
    # Priority: explicit --chapter/--verse > auto-detect current_verse() > --date / today
    use_angles = False
    chapter, verse_num = args.chapter, args.verse

    if chapter is not None and verse_num is not None:
        # Explicit chapter/verse flags
        today_dir = verse_dir(chapter, verse_num)
        use_angles = True
    elif chapter is not None or verse_num is not None:
        print("[ERROR] --chapter and --verse must both be provided.")
        sys.exit(1)
    else:
        # Try auto-detect from current_verse()
        cv = current_verse()
        if cv is not None:
            chapter, verse_num = cv
            vdir = verse_dir(chapter, verse_num)
            if vdir.exists() and list_angles(chapter, verse_num):
                today_dir = vdir
                use_angles = True

        if not use_angles:
            # Fall back to date-based legacy layout
            date_str = args.date or date.today().strftime("%Y-%m-%d")
            today_dir = legacy_date_dir(date_str)

    if not today_dir.exists():
        print(f"[ERROR] {today_dir} does not exist.")
        sys.exit(1)

    # ── Load content ──
    if use_angles:
        angle_data = load_angles(chapter, verse_num)
        if not angle_data:
            print(f"[ERROR] No angle JSONs found in {today_dir}")
            sys.exit(1)
        # Map angle slugs into the same dict interface as versions
        # so all downstream QA checks work unchanged.
        versions = angle_data
        source_label = f"BG {chapter}.{verse_num} — {len(versions)} angles"
    else:
        versions = load_versions(today_dir)
        if not versions:
            print(f"[ERROR] No version JSONs found in {today_dir}")
            sys.exit(1)
        date_str = today_dir.name
        verse_ref = ""
        if versions:
            first = next(iter(versions.values()))
            verse_ref = f"BG {first.get('chapter', '?')}.{first.get('verse', '?')}"
        source_label = f"{verse_ref} — {date_str} — {len(versions)} versions"

    # Load verse data for integrity checks
    verse_data = {}
    if use_angles and chapter is not None and verse_num is not None:
        verse_file = verse_dir(chapter, verse_num) / "gita_verse.json"
        if verse_file.exists():
            with open(verse_file) as f:
                verse_data = json.load(f)
    elif not use_angles:
        latest = PROJECT_ROOT / "output" / "latest_gita_verse.json"
        if latest.exists():
            with open(latest) as f:
                verse_data = json.load(f)

    has_locked_meaning = verse_data.get("lockedMeaning", {}).get("locked", False)

    print(f"[CONTENT QA] {source_label}")
    if has_locked_meaning:
        print(f"  Locked meaning: {verse_data['lockedMeaning'].get('universalPrinciple', '(none)')}")
    print("=" * 65)

    all_issues = []
    all_warnings = []

    # ── Per-version/angle checks ──
    for v in sorted(versions.keys()):
        data = versions[v]
        label = v if isinstance(v, str) else f"v{v}"
        structure = data.get('reelStructure', '?')
        print(f"\n  {label} ({structure}):")

        # 1. Field limits
        issues, warnings = check_field_limits(v, data)
        all_issues.extend(issues)
        all_warnings.extend(warnings)

        # 2. Hyphens
        i, w = check_hyphens(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 3. Content quality
        i, w = check_content_quality(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 4. Reel flow coherence
        i, w = check_reel_flow_coherence(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 5. Within-version repetition
        i, w = check_within_version_repetition(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 6. Hook type structural match
        i, w = check_hook_type_match(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 6b. Grounding checks: passive CTA, concrete examples, quotable takeaways
        i, w = check_passive_cta(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        i, w = check_daily_life_concreteness(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        i, w = check_takeaway_quotability(v, data)
        all_issues.extend(i)
        all_warnings.extend(w)

        # 7. Meaning integrity checks (only if locked meaning exists)
        if has_locked_meaning:
            i, w = check_meaning_integrity(v, data, verse_data)
            all_issues.extend(i)
            all_warnings.extend(w)

        # 8. Semantic checks 13-15 (only if locked meaning exists)
        if has_locked_meaning:
            # Check 13: applyToday fidelity
            i, w = check_applytoday_fidelity(v, data, verse_data)
            all_issues.extend(i)
            all_warnings.extend(w)

            # Check 14: hook faithfulness to verse tension
            i, w = check_hook_faithfulness(v, data, verse_data)
            all_issues.extend(i)
            all_warnings.extend(w)

            # Check 15: area in approved_areas (hard gate)
            i, w = check_area_approved(v, data, verse_data)
            all_issues.extend(i)
            all_warnings.extend(w)

        # Print per-version/angle status
        prefix = f"v{v} " if isinstance(v, int) else f"{v} "
        v_issues = [x for x in all_issues if x.startswith(prefix)]
        v_warnings = [x for x in all_warnings if x.startswith(prefix)]
        if not v_issues and not v_warnings:
            print(f"    OK")
        else:
            for issue in v_issues:
                print(f"    [X] {issue.split(': ', 1)[-1] if ': ' in issue else issue}")
            for warning in v_warnings:
                print(f"    [!] {warning.split(': ', 1)[-1] if ': ' in warning else warning}")

    # ── Cross-version checks ──
    print(f"\n  CROSS-VERSION:")
    i, w = check_cross_version_uniqueness(versions)
    all_issues.extend(i)
    all_warnings.extend(w)
    if not i and not w:
        print(f"    OK — all versions sufficiently different")
    else:
        for issue in i:
            print(f"    [X] {issue}")
        for warning in w:
            print(f"    [!] {warning}")

    # ── Side-by-side display ──
    if args.side_by_side:
        print(f"\n{'=' * 65}")
        print(f"  SIDE-BY-SIDE REVIEW")
        print(f"{'=' * 65}")
        print_side_by_side(versions)

    # ── Summary ──
    print(f"\n{'=' * 65}")
    total_checks = len(versions) * 5 + 1  # 5 check types per version + cross-version
    if all_issues:
        print(f"  ISSUES ({len(all_issues)}):")
        for issue in all_issues:
            print(f"    [X] {issue}")
    if all_warnings:
        print(f"  WARNINGS ({len(all_warnings)}):")
        for w in all_warnings:
            print(f"    [!] {w}")

    if not all_issues and not all_warnings:
        print(f"  ALL CLEAR — {len(versions)} versions, {total_checks} checks passed")
    elif not all_issues:
        print(f"  PASSED with {len(all_warnings)} warnings")
    else:
        print(f"  {len(all_issues)} issues, {len(all_warnings)} warnings")
    print(f"{'=' * 65}")

    if all_issues or (args.strict and all_warnings):
        sys.exit(1)


if __name__ == "__main__":
    main()
