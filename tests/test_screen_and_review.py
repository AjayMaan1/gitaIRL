import json
from pathlib import Path

import pytest

run = pytest.run_script

DISTORTED = {
    "hookQuestion": "You worked all year and still feel behind. Only results count.",
    "overallSummary": "Krishna tells Arjuna that results are everything. Measure your worth by the outcome of every task, and if the reward does not come, stop acting altogether. Only the fruit matters, never the effort.",
    "takeaway": "Your effort is worthless. Your results define you.",
    "dailyLifeExample": "Your coworker who quits the gym after one week without visible abs. Sweat on the mat, protein shake half finished, mirror check every morning. She stops showing up because the scoreboard did not move fast enough for her.",
    "applyTodayContext": "Next time a project stalls,",
    "applyTodayEmphasis": "Quit and chase the fastest payoff.",
    "captionExpansion": "Shankaracharya says results are the only measure of duty. Chase the reward, the universe has a plan for the winners.",
}


def variants(env, ch=2, vs=47):
    return pytest.load_json(Path(env["_OUT"]) / str(ch) / str(vs) / "text-variants.json")["variants"]


def test_screen_passes_faithful_variants_with_zero_llm_reviewers(env):
    pytest.run_to_variants(env)
    res = run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    assert "Screen complete: 7/7 pass" in res.stdout
    vs = variants(env)
    assert all(v["screen"]["status"] == "pass" and v["fidelity"]["entailment"]["pass"] and v["fidelity"]["lint"]["pass"] for v in vs)
    # no judge / red team prompt was sent during screening
    assert not pytest.prompts_containing(env, "FIDELITY JUDGE (blind)")


def test_screen_rejects_distorted_variant_before_any_reviewer(env, tmp_path):
    vf = tmp_path / "distorted.json"
    vf.write_text(json.dumps(DISTORTED))
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    env["STUB_VARIANT_FILE"] = str(vf)
    run("generate_text_variants.py", "--chapter", 2, "--verse", 47, "--angles", "psychology", env=env, check=True)
    env.pop("STUB_VARIANT_FILE")
    res = run("screen_variants.py", "--chapter", 2, "--verse", 47, env=env)       # no --repair: pure screen
    assert res.returncode == 1 and "[REJECT] psychology" in res.stdout
    assert "Dropped (rejected by screen): psychology" in res.stdout
    assert variants(env) == []
    assert not pytest.prompts_containing(env, "FIDELITY JUDGE (blind)")           # judge never saw it


def test_review_judges_blind_and_ranks_pairwise(env):
    pytest.run_to_reviewed(env)
    vs = variants(env)
    assert all(not v["fidelity"]["vetoed"] and v["judgements"]["fidelity"]["scores"]["meaning_adherence"] >= 3 for v in vs)
    assert all(v["scores"]["rankScore"] is not None and set(v["scores"]["strengths"]) == {"cold_viewer", "home_viewer"} for v in vs)
    assert all("panelReviews" not in v and "aiRating" not in v for v in vs)
    # blind: judge prompts carry neither the angle label nor the hook type / tone
    jp = pytest.prompts_containing(env, "FIDELITY JUDGE (blind)")[0]
    for leak in ("Angle:", "Hook Type", "Strategy (tone)", "Psychology", "Career/Professional"):
        assert leak not in jp
    # pairwise prompts carry no fidelity information
    pp = pytest.prompts_containing(env, "PAIRWISE AUDIENCE COMPARISON")[0]
    assert "meaning_adherence" not in pp and "Anchor" not in pp
    tv = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")
    assert tv["rank"]["pairs"] and tv["rank"]["weights"] == {"cold_viewer": 0.5, "home_viewer": 0.5}


@pytest.mark.parametrize("judge_mode,rt_mode,reason", [
    ("veto", "auto", "judge_meaning_adherence_1<"),
    ("fail", "auto", "fidelity_judge_failed"),
    ("wrong_key", "auto", "fidelity_judge_failed"),
    ("auto", "hit", "red_team_hit_accepted"),
    ("auto", "fail", "red_team_failed"),
])
def test_review_blocks_on_judge_veto_or_invalid_signals(env, judge_mode, rt_mode, reason):
    pytest.run_to_variants(env)
    run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    env["STUB_JUDGE"] = judge_mode
    env["STUB_RED_TEAM"] = rt_mode
    run("review_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    vs = variants(env)
    assert all(v["fidelity"]["vetoed"] for v in vs)
    assert all(any(r.startswith(reason) for r in v["fidelity"]["vetoReasons"]) for v in vs)
    assert all(v["scores"]["rankScore"] is None for v in vs)
    res = run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env)
    assert res.returncode == 1 and "BLOCKED" in res.stderr + res.stdout


def test_refuted_red_team_hits_mark_contested_and_penalise_rank(env):
    pytest.run_to_variants(env)
    run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    env["STUB_RED_TEAM"] = "refuted"
    run("review_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    vs = variants(env)
    assert all(not v["fidelity"]["vetoed"] and v["fidelity"]["contested"] for v in vs)
    assert max(v["scores"]["rankScore"] for v in vs) <= 8.0          # 20% penalty applied to the top


def test_unqualified_judge_limits_selection_to_conservative_angles(env, tmp_path):
    env["GITA_QUALIFICATION_PATH"] = str(tmp_path / "empty-qualification.json")   # nothing qualified
    pytest.run_to_reviewed(env)
    tv = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")
    assert tv["judgeQualified"] is False
    assert run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env).returncode == 1
    assert run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "teaching-devotion", env=env).returncode == 0


def test_unreviewed_variants_cannot_be_selected(env):
    pytest.run_to_variants(env)
    res = run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env)
    assert res.returncode == 1 and "review not run" in res.stderr + res.stdout


def test_angle_json_is_base_plus_variant(env):
    pytest.run_to_reviewed(env)
    run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env, check=True)
    a = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "psychology" / "gita_verse.json")
    assert a["_id"] == "BG2.47" and a["sanskritLines"] and a["literalTranslation"]["author"] == "Swami Gambirananda"
    assert a["stanzas"][0]["simplifiedEnglish"] == a["literalTranslation"]["text"]
    assert a["applyToday"] == f"{a['applyTodayContext']} {a['applyTodayEmphasis']}"
    assert a["judgements"]["fidelity"]["scores"] and "variants" not in a


def test_present_variants_shows_judge_scores_and_blocked(env):
    pytest.run_to_variants(env)
    run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env, check=True)
    env["STUB_JUDGE"] = "veto"
    run("review_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    out = run("present_variants.py", "--chapter", 2, "--verse", 47, "--no-full", env=env, check=True).stdout
    assert "## BLOCKED" in out and "judge_meaning_adherence_1<" in out


def test_calibration_reads_rank_roles_from_registry():
    import calibrate_panel as cp
    assert set(cp.DEFAULT_TEXT_PANEL_WEIGHTS) == {"cold_viewer", "home_viewer"}
    assert cp.MIN_POSTS_DEFAULT == 30 and cp.DEFAULT_LEARNING_RATE == 0.15
    w = cp.adjust_weights(dict(cp.DEFAULT_TEXT_PANEL_WEIGHTS), {"cold_viewer": {"concordance": 0.9, "sample_size": 40}, "home_viewer": {"concordance": 0.6, "sample_size": 40}})
    assert 0.3 <= w["cold_viewer"] <= 0.7 and 0.3 <= w["home_viewer"] <= 0.7
    w = cp.adjust_weights(dict(cp.DEFAULT_TEXT_PANEL_WEIGHTS), {"cold_viewer": {"concordance": 0.4, "sample_size": 40}, "home_viewer": {"concordance": 0.7, "sample_size": 40}})
    assert w["cold_viewer"] == 0.0
