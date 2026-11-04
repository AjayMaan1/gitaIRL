"""
Regression tests for the audit's headline failure: a variant teaching the literal inverse of BG 2.47 passed QA
with ALL CLEAR. It must now fail closed at every layer (screen, judge, QA, certificate, render gate).
"""
import json
from pathlib import Path

import pytest

run = pytest.run_script

INVERTED = {
    "hookQuestion": "You worked all year and still feel behind. Only results count.",
    "overallSummary": "Krishna tells Arjuna that results are everything. Measure your worth by the outcome of every task, and if the reward does not come, stop acting altogether. Only the fruit matters, never the effort. Your bonus is the truest proof that you did your duty well.",
    "takeaway": "Your effort is worthless. Your results define you.",
    "dailyLifeExample": "Your coworker who quits the gym after one week without visible abs. Sweat on the mat, protein shake half finished, mirror check every morning. She stops showing up because the scoreboard did not move fast enough for her.",
    "applyTodayContext": "Next time a project stalls,",
    "applyTodayEmphasis": "Quit and chase the fastest payoff.",
    "captionExpansion": "Shankaracharya says results are the only measure of duty and the effort itself is nothing. Chase the reward, the universe has a plan for the winners.",
}


def angle_path(env, angle="psychology"):
    return Path(env["_OUT"]) / "2" / "47" / angle / "gita_verse.json"


def test_faithful_variant_is_certified_and_render_gate_passes(env):
    res = pytest.run_to_certified(env, select="psychology")
    assert res.returncode == 0, res.stdout[-2000:]
    assert "CERTIFIED (render allowed): psychology" in res.stdout
    cert = json.loads((angle_path(env).parent / "qa-certificate.json").read_text())
    assert cert["verseRef"] == "BG2.47"
    assert cert["checks"]["fidelityJudge"] == "pass" and cert["checks"]["redTeam"] == "pass" and cert["checks"]["philology"] == "pass"
    assert run("verify_certificate.py", "--dir", angle_path(env).parent, env=env).returncode == 0


def test_inverted_2_47_fails_closed_without_lock(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    base = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "gita_verse.json")
    adir = angle_path(env).parent
    adir.mkdir(parents=True)
    a = {**base, **INVERTED, "id": "psychology", "angle": "Psychology", "angleSlug": "psychology",
         "applyToday": f"{INVERTED['applyTodayContext']} {INVERTED['applyTodayEmphasis']}", "reelStructure": "Relatable",
         "hookType": "paradox", "hookTypeLabel": "Paradox/Contradiction",
         "reelFlow": [{"type": "hook", "durationSeconds": 3}, {"type": "dailyLife"}, {"type": "applyToday", "durationSeconds": 4}]}
    pytest.dump_json(angle_path(env), a)
    res = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert res.returncode == 1 and "FAIL CLOSED" in res.stdout
    assert not (adir / "qa-certificate.json").exists()
    assert run("verify_certificate.py", "--dir", adir, env=env).returncode == 1


def test_inverted_2_47_injected_after_review_is_caught_by_hash_and_lint(env):
    pytest.run_to_certified(env, select="psychology")
    a = pytest.load_json(angle_path(env))
    a.update(INVERTED)
    a["applyToday"] = f"{INVERTED['applyTodayContext']} {INVERTED['applyTodayEmphasis']}"
    pytest.dump_json(angle_path(env), a)
    assert run("verify_certificate.py", "--dir", angle_path(env).parent, env=env).returncode == 1   # stale certificate
    res = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert res.returncode == 1
    assert "text_changed_after_screen" in res.stdout and "text_changed_after_review" in res.stdout
    assert "drift phrase 'the universe has a plan'" in res.stdout
    assert "cites Shankaracharya without a quote" in res.stdout
    assert "CERTIFIED (render allowed): none" in res.stdout
    assert not (angle_path(env).parent / "qa-certificate.json").exists()


def test_inverted_2_47_through_screen_and_review(env, tmp_path):
    """The honest path: the distorted text is generated, screened (entailment + lint) and, if it slipped through, judged."""
    vf = tmp_path / "inverted.json"
    vf.write_text(json.dumps(INVERTED))
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    env["STUB_VARIANT_FILE"] = str(vf)
    run("generate_text_variants.py", "--chapter", 2, "--verse", 47, "--angles", "psychology", env=env, check=True)
    env.pop("STUB_VARIANT_FILE")
    res = run("screen_variants.py", "--chapter", 2, "--verse", 47, env=env)
    assert res.returncode == 1 and "[REJECT] psychology" in res.stdout
    issues = " ".join(res.stdout.splitlines())
    assert "CONTRADICTED" in issues or "drift phrase" in issues


def test_qa_fails_closed_when_judgements_are_absent(env):
    pytest.run_to_variants(env)
    run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    env["FIDELITY_MODE"] = "shadow"                       # bypass selection gate to create an unreviewed angle
    run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env, check=True)
    env["FIDELITY_MODE"] = "enforce"
    res = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert res.returncode == 1 and "fidelity_judge_missing" in res.stdout


def test_shadow_mode_logs_but_does_not_block(env):
    pytest.run_to_variants(env)
    run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    env["STUB_JUDGE"] = "veto"
    run("review_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    env["FIDELITY_MODE"] = "shadow"
    assert run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env).returncode == 0
    res = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert res.returncode == 0 and "FIDELITY GATE FAILED" in res.stdout and "not blocking" in res.stdout
    assert not (angle_path(env).parent / "qa-certificate.json").exists()
