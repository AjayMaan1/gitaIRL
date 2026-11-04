"""How the learners' outputs enter the existing seams (HLD §4.4): per-variant tone in the writer prompt,
guidance + exemplar blocks, CTA-intent arm in captions, arm assignments → manifest experiments.
LLM calls are monkeypatched; no network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import generate_text_variants as gtv  # noqa: E402
import generate_instagram_caption as gic  # noqa: E402
import playbook as pbmod  # noqa: E402

LOCK = {"locked": True, "status": "locked", "anchorMeaning": "a", "universalPrinciple": "p", "meaningBoundary": "b",
        "approved_areas": ["Self-Awareness"], "tension": None}
VARIANT = {"hookQuestion": "You finished the thing.", "overallSummary": "s", "takeaway": "t", "dailyLifeExample": "d",
           "applyTodayContext": "Next time,", "applyTodayEmphasis": "Close the tab.", "captionExpansion": "c"}


@pytest.fixture
def capture(monkeypatch):
    seen = {}

    def fake(prompt, **kw):
        seen["prompt"] = prompt
        return dict(VARIANT)
    monkeypatch.setattr(gtv, "call_claude_json", fake)
    monkeypatch.setattr(gtv, "require_locked", lambda vd, who: LOCK)
    gtv._PLAYBOOK_CACHE.clear()
    return seen


def _verse(**extra):
    return {"_id": "BG2.47", "chapter": 2, "verse": 47, "speaker": "Sri Krishna", "verseMode": "teaching",
            "sanskritLines": ["x"], "literalTranslation": {"text": "lit", "author": "A", "tradition": "T", "sourceKey": "k"},
            "sources": {"verseTranslations": []}, "lockedMeaning": LOCK, **extra}


def test_tone_is_taken_from_tone_assignments_by_slot(capture):
    v = _verse(toneAssignments=["mirror", "therapist", "reversal"], activeStrategy="mirror")
    out = gtv.create_variant(v, "Self-Awareness", "recognition", 0, slot_index=1)
    assert "Tonal Strategy: THERAPIST" in capture["prompt"] and out["hookStrategy"] == "therapist"
    out = gtv.create_variant(v, "Self-Awareness", "recognition", 0, slot_index=4)   # wraps: 4 % 3 = 1
    assert out["hookStrategy"] == "therapist"


def test_tone_falls_back_to_active_strategy_without_assignments(capture):
    out = gtv.create_variant(_verse(activeStrategy="reversal"), "Self-Awareness", "r", 0, slot_index=5)
    assert out["hookStrategy"] == "reversal" and "Tonal Strategy: REVERSAL" in capture["prompt"]


def test_learning_blocks_enter_the_writer_prompt(capture, monkeypatch):
    pb = pbmod.default_playbook()
    pb["generation"]["writerGuidance"] = ["Judge scored meaning_adherence below 3 on 7 drafts (therapist tone)"]
    pb["generation"]["exemplarBank"] = [{"angle": "Self-Awareness", "verse": "BG6.34", "hookText": "You apologised first. Again.", "reward": 1.0}]
    monkeypatch.setattr(pbmod, "load", lambda: pb)
    gtv.create_variant(_verse(), "Self-Awareness", "r", 0)
    p = capture["prompt"]
    assert "RECENT FAILURE PATTERNS ON THIS ACCOUNT" in p and "meaning_adherence below 3" in p
    assert "STYLE REFERENCES" in p and "You apologised first. Again." in p
    assert "NEVER reuse wording" in p
    # the locked meaning and glossary are still there — learning blocks are additive, never a replacement
    assert "LOCKED MEANING (DO NOT CONTRADICT)" in p


def test_learning_blocks_absent_when_nothing_learned(capture, monkeypatch):
    monkeypatch.setattr(pbmod, "load", lambda: pbmod.default_playbook())
    gtv.create_variant(_verse(), "Self-Awareness", "r", 0)
    assert "RECENT FAILURE PATTERNS" not in capture["prompt"] and "STYLE REFERENCES" not in capture["prompt"]


def test_learning_blocks_can_be_disabled(capture, monkeypatch):
    pb = pbmod.default_playbook()
    pb["generation"]["writerGuidance"] = ["x"]
    monkeypatch.setattr(pbmod, "load", lambda: pb)
    monkeypatch.setenv("GITA_DISABLE_LEARNING_BLOCKS", "1")
    gtv.create_variant(_verse(), "Self-Awareness", "r", 0)
    assert "RECENT FAILURE PATTERNS" not in capture["prompt"]


def test_caption_uses_cta_intent_arm():
    base = {"chapter": 2, "verse": 47, "hookQuestion": "h", "overallSummary": "s", "applyToday": "a", "yogaPath": "Karma Yoga",
            "theme": "saffron", "activeStrategy": "mirror", "reelStructure": "Teaching"}
    default = gic.generate_caption(dict(base), 1, 20261102)
    assert default["ctaIntent"] == "share"                      # rule: mirror → share
    armed = gic.generate_caption({**base, "armAssignments": {"cta_intent": {"arm": "comment", "propensity": 0.4}}}, 1, 20261102)
    assert armed["ctaIntent"] == "comment" and armed["cta"] in gic.CTAS_COMMENT


def test_manifest_experiments_from_arm_assignments():
    from publish.manifest import _experiments_from_arms
    arms = {"tone": {"arm": "mirror", "propensity": 0.5, "perVariant": ["mirror", "therapist"]},
            "hook_family": {"arm": "question", "propensity": 0.3}, "cta_intent": {"arm": "share", "propensity": 0.34}}
    exps = _experiments_from_arms(arms, {"hookStrategy": "therapist"})
    by = {e["factor"]: e for e in exps}
    assert by["tone"]["arm"] == "therapist"                   # the tone THIS variant actually used, not the day's first draw
    assert by["hook_family"]["arm"] == "question" and by["cta_intent"]["propensity"] == 0.34
    assert all(e["id"].startswith("arm:") for e in exps)
