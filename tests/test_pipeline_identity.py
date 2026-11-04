import json
from pathlib import Path

import pytest

run = pytest.run_script


def test_orchestrator_establishes_identity_from_fetch_and_certifies(env):
    res = run("daily_pipeline.py", "--auto", "--stop-after", "content-qa", env=env, timeout=900)
    out = res.stdout
    assert "Verse identity locked for this run: BG2.47" in out
    assert "Content QA passed, certificates written" in out, out[-3000:]
    assert "Stopped after step 'content-qa'" in out
    state = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "pipeline-state.json")
    for step in ("fetch", "lock", "generate", "screen", "review", "select", "content_qa"):
        assert step in state["steps"], step
    assert "field_review" not in state["steps"]              # cut in v3
    t = json.loads(Path(env["GITA_TRACKER_PATH"]).read_text())
    assert (t["current_chapter"], t["current_verse"]) == (2, 47)     # committed only at summary
    assert list((Path(env["_OUT"]) / "2" / "47").glob("*/qa-certificate.json"))
    assert not (Path(env["_OUT"]) / "2" / "47" / "verse-research.md").exists()   # research not in the daily path


def test_orchestrator_resolves_expert_conflict_without_human(env):
    env["STUB_UNVERIFIED_EXPERTS"] = "The Pravachana,The Devotee"
    env["STUB_REGROUND_FIXES"] = "0"
    res = run("daily_pipeline.py", "--auto", "--stop-after", "content-qa", env=env, timeout=900)
    assert res.returncode == 0, res.stdout[-3000:]
    lm = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "gita_verse.json")["lockedMeaning"]
    assert lm["status"] == "locked_conservative"
    angles = sorted(p.parent.name for p in (Path(env["_OUT"]) / "2" / "47").glob("*/qa-certificate.json"))
    assert angles and set(angles) <= {"teaching-devotion", "self-awareness", "short-form"}


def test_force_does_not_bypass_fidelity_gate(env):
    env["STUB_JUDGE"] = "veto"
    res = run("daily_pipeline.py", "--auto", "--force", "--stop-after", "content-qa", env=env, timeout=900)
    assert res.returncode != 0
    assert "No variants selected" in res.stdout
    assert not list((Path(env["_OUT"]) / "2" / "47").glob("*/qa-certificate.json"))


def test_repair_loop_regenerates_judge_blocked_variants_with_feedback(env):
    env["STUB_JUDGE"] = "veto_unless_repaired"
    res = run("daily_pipeline.py", "--auto", "--stop-after", "content-qa", env=env, timeout=900)
    assert "Repair round 1" in res.stdout and "Regenerate" in res.stdout
    tv = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")["variants"]
    assert all(v.get("repairRound", 0) >= 1 and not v["fidelity"]["vetoed"] for v in tv)
    fb = Path(env["_OUT"]) / "2" / "47" / "repair-feedback-panel-r1.json"
    assert fb.exists() and "judge meaning_adherence scored 1/4" in fb.read_text()
    assert res.returncode == 0, res.stdout[-2000:]
