import json
import subprocess
import sys
from pathlib import Path

import pytest

import classify_hook_type as cht
import classify_reel_structure as crs
import narration as nar

run = pytest.run_script


def test_famous_verse_detection_is_spelling_agnostic():
    assert cht.is_famous("BG2.47") and cht.is_famous("BG 2.47")
    assert crs.is_famous_verse("BG2.47") and crs.is_famous_verse("BG 18.66")
    assert not cht.is_famous("BG2.46")


def test_statistical_anchor_disabled_and_tension_nullable():
    vd = {"_id": "BG2.47", "yogaPath": "Karma Yoga", "theme": "saffron", "lockedMeaning": {"tension": None}}
    picks = {cht.classify_hook_type(vd, "Career/Professional", i) for i in range(8)}
    assert "statistical_anchor" not in picks and picks
    assert "before the first nuclear test" not in json.dumps(cht.HOOK_TYPES)


def test_hook_types_follow_speaker_mode_not_theme_colour():
    assert not any(k in cht.VERSE_TYPE_MAP for k in ("saffron", "gold", "blue", "teal", "purple"))
    q = {"_id": "BG6.33", "yogaPath": "Dhyana Yoga", "verseMode": "question", "lockedMeaning": {"tension": None}}
    assert cht.classify_hook_type(q, "Self-Awareness", 0) in cht.VERSE_TYPE_MAP["mode:question"]


def test_tone_constraints_present_and_reversal_bounded():
    import generate_text_variants as gtv
    assert "never rewrites the verse" in gtv.STRATEGY_PROMPTS["mirror"]["tone_instruction"]
    assert "never the verse" in gtv.STRATEGY_PROMPTS["reversal"]["tone_instruction"]
    assert "No neuroscience" in gtv.STRATEGY_PROMPTS["therapist"]["tone_instruction"]
    assert "ARJUNA'S QUESTION" in gtv.MODE_FRAMING["question"]
    src = Path("scripts/select_daily_strategy.py").read_text()
    assert "reversal suspended" in src and "locked_conservative" in src


def test_narration_script_and_first_person_rule():
    props = {"chapter": 2, "verse": 47, "speaker": "Sri Krishna", "hookQuestion": "You refreshed the inbox.",
             "literalTranslation": {"text": "Your right is for action alone. I am the Self.", "author": "Swami Gambirananda"},
             "overallSummary": "Krishna tells Arjuna his claim is on the action.", "applyTodayContext": "Next time,", "applyTodayEmphasis": "Close the tab."}
    s = nar.build_narration_script(props)
    assert "Sri Krishna speaking, in Swami Gambirananda's translation" in s["text"]
    assert nar.validate_narration_script(s["parts"]) == []          # "I" inside the translation is fine
    props["overallSummary"] = "I am Krishna and I tell you to relax."
    s = nar.build_narration_script(props)
    assert any("first-person" in p for p in nar.validate_narration_script(s["parts"]))
    with pytest.raises(ValueError):
        nar.build_narration_script({"overallSummary": "x"})


def test_transcript_check_catches_the_soul_dies_artifact_and_verbatim_scripture():
    script = "Never was there a time when I did not exist, nor you, nor these kings. The Self is eternal; the body dies, the Self does not."
    ok, msg, wer = nar.transcript_check(script, "I was never like that, when I was not, nor you, nor this kingdom. The soul is eternal, the body dies, the soul dies.")
    assert not ok
    ok, msg, wer = nar.transcript_check(script, script.replace("kings", "kings,"))
    assert ok and wer == 0.0
    # the translation segment must be verbatim (<= 2% WER) even when the whole script is within 10%
    translation = "Your right is for action alone, never for the results. Do not become the agent of the results of action."
    script = "You refreshed the inbox four times for a reply that decides nothing.\n\nBhagavad Gita, 2.47. Sri Krishna speaking:\n\n" + translation + "\n\nKrishna tells Arjuna his claim is on the action. Close the tab. Start the next task."
    drifted = script.replace("never for the results", "mostly for the results")
    ok, msg, _ = nar.transcript_check(script, drifted, translation)
    assert not ok and "translation segment" in msg
    assert nar.transcript_check(script, script.replace("Close the tab", "Close that tab"), translation)[0]


def test_persona_tts_entrypoints_are_retired():
    for name in ("generate_krishna_tts.py", "generate_krishna_tts_web.py", "generate_krishna_tts_aistudio.py",
                 "expert_panel_review.py", "field_level_review.py", "expert_panel_images.py"):
        res = subprocess.run([sys.executable, str(Path("scripts") / name)], capture_output=True, text=True)
        assert res.returncode == 2 and "RETIRED" in res.stdout


def test_generate_narration_requires_certificate_and_builds_script(env):
    pytest.run_to_certified(env, select="psychology")
    adir = Path(env["_OUT"]) / "2" / "47" / "psychology"
    res = run("generate_narration.py", "--angle-dir", adir, "--dry-run", env=env)
    assert res.returncode == 0 and "Swami Gambirananda's translation" in res.stdout
    (adir / "qa-certificate.json").unlink()
    res = run("generate_narration.py", "--angle-dir", adir, "--dry-run", env=env)
    assert res.returncode == 1 and "CERT FAIL" in res.stdout


def test_caption_puts_credited_literal_before_paraphrase(env):
    pytest.run_to_certified(env, select="psychology")
    out = run("generate_instagram_caption.py", "--chapter", 2, "--verse", 47, "--angle", "psychology", env=env, check=True).stdout
    cap = out.split("CAPTION (copy-paste ready):")[1].split("----------------------------------------")[1]
    i_lit = cap.index("translation by Swami Gambirananda")
    i_words = cap.index("In today's words:")
    i_sum = cap.index("Krishna tells Arjuna")
    assert cap.index("karmaṇyevādhikāraste") < i_lit < i_words < i_sum
