import json
from pathlib import Path

import pytest

import fidelity as fd


def judged(scores=None, rt_accepted=None, rt_refuted=None, screen="pass", failed=False):
    v = {"hookQuestion": "h", "overallSummary": "s", "takeaway": "t", "dailyLifeExample": "d",
         "applyTodayContext": "c", "applyTodayEmphasis": "e", "captionExpansion": "x", "angle": "Psychology"}
    v["screen"] = {"status": screen, "textHash": fd.text_fields_hash(v)}
    v["judgements"] = {
        "fidelity": {"scores": scores if scores is not None else {"meaning_adherence": 4, "doctrinal_accuracy": 4, "context_fit": 3, "seeker_trust": 4},
                     "failed": failed, "driving": {}, "reasoning": ""},
        "redTeam": {"hits": (rt_accepted or []) + (rt_refuted or []), "accepted": rt_accepted or [], "refuted": rt_refuted or [], "failed": False},
        "textHash": fd.text_fields_hash(v), "judgeQualified": True}
    return v


def test_judge_gate_passes_faithful_and_vetoes_distorted():
    v = judged()
    g = fd.judge_gate(v)
    assert g["gatePassed"] and not g["vetoed"] and fd.is_selectable(v)
    v = judged(scores={"meaning_adherence": 1, "doctrinal_accuracy": 4, "context_fit": 3, "seeker_trust": 4})
    g = fd.judge_gate(v)
    assert g["vetoed"] and "judge_meaning_adherence_1<3" in g["vetoReasons"]


def test_judge_gate_hazard_thresholds_are_stricter():
    v = judged(scores={"meaning_adherence": 3, "doctrinal_accuracy": 3, "context_fit": 2, "seeker_trust": 3})
    assert fd.judge_gate(v, hazard=False)["gatePassed"]
    assert not fd.judge_gate(v, hazard=True)["gatePassed"]


def test_judge_gate_fails_closed_on_missing_or_failed_signals():
    v = judged(failed=True)
    assert "fidelity_judge_failed" in fd.judge_gate(v)["vetoReasons"]
    v = judged()
    del v["judgements"]["redTeam"]
    assert "red_team_missing" in fd.judge_gate(v)["vetoReasons"]
    v = judged(scores={"meaning_adherence": 4})        # missing criteria
    assert any(r.startswith("judge_missing_") for r in fd.judge_gate(v)["vetoReasons"])
    v = judged(screen="repair")
    assert "screen_not_passed" in fd.judge_gate(v)["vetoReasons"]


def test_red_team_accepted_hit_vetoes_and_refuted_hits_mark_contested():
    v = judged(rt_accepted=[{"misreading": "results are everything", "quote": "x"}])
    g = fd.judge_gate(v)
    assert g["vetoed"] and any(r.startswith("red_team_hit_accepted") for r in g["vetoReasons"])
    v = judged(rt_refuted=[{"misreading": "a"}, {"misreading": "b"}])
    g = fd.judge_gate(v)
    assert g["gatePassed"] and g["contested"]


def test_text_edit_after_review_is_detected():
    v = judged()
    v["overallSummary"] = "edited"
    g = fd.judge_gate(v)
    assert "text_changed_after_screen" in g["vetoReasons"]


def test_unqualified_judge_allows_only_conservative_angles():
    v = judged()
    v["judgements"]["judgeQualified"] = False
    fd.judge_gate(v)
    assert not fd.is_selectable(v)                       # Psychology is not a conservative angle
    v["angle"] = "Teaching/Devotion"
    assert fd.is_selectable(v)


def test_compute_gate_requires_screen_lint_and_entailment():
    v = judged()
    v["fidelity"] = {}
    g = fd.compute_gate(v)
    assert {"entailment_not_run", "lint_not_run"} <= set(g["vetoReasons"])
    v["fidelity"] = {"entailment": {"pass": True}, "lint": {"pass": True}}
    assert fd.compute_gate(v)["gatePassed"]


def test_quote_matches_fuzzy_diacritics_and_devanagari():
    src = "Your right is for action alone, never for the results. Do not become the agent of the results of action."
    assert fd.quote_matches("your right is for action alone, never for the results", src)
    assert fd.quote_matches("Yóur right is for actión alone never for the results", src)
    assert not fd.quote_matches("the universe rewards those who manifest abundance through effortless flow", src)
    hi = "तुम्हारा अधिकार केवल कर्म करने में है, फल में कभी नहीं।"
    assert fd.quote_matches("अधिकार केवल कर्म करने में है", hi)


def test_lint_text_catches_drift_glossary_and_provenance():
    issues, warns = fd.lint_text("overallSummary", "Trust the universe and manifest your abundance mindset.", {})
    assert any("drift phrase" in i for i in issues)
    issues, _ = fd.lint_text("takeaway", "Karma is payback; your soul energy knows.", {})
    assert any("payback" in i for i in issues) and any("soul energy" in i for i in issues)
    sources = {"bhashyaTranslations": [{"key": "sankar", "author": "Sri Shankaracharya", "tradition": "Advaita",
                                        "text": "let there not be a hankering for the results of work under any condition"}]}
    issues, _ = fd.lint_text("captionExpansion", "Shankaracharya says results never matter at all.", {"sources": sources})
    assert any("cites Shankaracharya" in i for i in issues)
    issues, _ = fd.lint_text("captionExpansion", 'Shankaracharya glosses it: "let there not be a hankering for the results of work".', {"sources": sources})
    assert issues == []


def test_lint_hook_facts():
    assert fd.lint_hook_facts("You make 35,000 decisions a day. Only one matters.") != []
    assert fd.lint_hook_facts("Oppenheimer quoted this before the test.") == []
    assert fd.lint_hook_facts("Einstein kept this verse on his desk.") != []
    assert fd.lint_hook_facts("3 AM. You can't sleep. Your brain replays the meeting.") == []
    assert fd.lint_hook_facts("Tuesday, 9:40 PM. Dishes done, inbox clear, still checking for the ping.") == []


def test_certificate_roundtrip_and_tamper_detection(tmp_path):
    adir = tmp_path / "psychology"
    adir.mkdir()
    data = {"_id": "BG2.47", "chapter": 2, "verse": 47, "angleSlug": "psychology", "hookQuestion": "h", "overallSummary": "s",
            "takeaway": "t", "dailyLifeExample": "d", "applyTodayContext": "c", "applyTodayEmphasis": "e", "captionExpansion": "x",
            "sanskritLines": ["a", "b"], "literalTranslation": {"text": "lit", "author": "A"}, "verseRef": {"unitLabel": "2.47"},
            "lockedMeaning": {"anchorMeaning": "m", "universalPrinciple": "p", "meaningBoundary": "b", "tension": None, "verseMode": "teaching"},
            "sources": {}}
    (adir / "gita_verse.json").write_text(json.dumps(data))
    fd.write_certificate(adir, data, {"fidelityJudge": "pass", "entailment": "pass"})
    assert fd.verify_certificate(adir)[0]
    data["overallSummary"] = "edited after QA"
    (adir / "gita_verse.json").write_text(json.dumps(data))
    ok, msg = fd.verify_certificate(adir)
    assert not ok and "hash mismatch" in msg


def test_require_locked_accepts_conservative_and_fails_closed(monkeypatch):
    monkeypatch.setenv("FIDELITY_MODE", "enforce")
    with pytest.raises(fd.FidelityError):
        fd.require_locked({"_id": "BG2.47", "lockedMeaning": {}}, "test")
    assert fd.require_locked({"_id": "BG2.47", "lockedMeaning": {"status": "locked_conservative", "anchorMeaning": "x"}})["status"] == "locked_conservative"
    monkeypatch.setenv("FIDELITY_MODE", "shadow")
    fd.require_locked({"_id": "BG2.47", "lockedMeaning": {}}, "test")
