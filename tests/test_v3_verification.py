"""
The three verifications requested for Review Chain v3:
  1. hard reject gate before rendering for a distorted verse
  2. 15+ historically controversial / distorted verses: misreadings flagged, authentic readings approved
  3. self-correction loop: an intentionally distorted hook is detected and regenerated
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

run = pytest.run_script
ROOT = Path(__file__).resolve().parent.parent

DISTORTED_HOOK_VARIANT = {
    "hookQuestion": "Krishna says results are everything. Quit if the rewards stall.",
    "overallSummary": "Krishna tells Arjuna that his claim is on the action, never on its fruit. The tightness you feel waiting for results is attachment to what was never yours to hold. Act without the result as your motive, and without sliding into inaction.",
    "takeaway": "Your hands own the work. Your stomach does not own the result.",
    "dailyLifeExample": "Your cousin who studies until the library lights click off, then lies awake replaying the exam instead of sleeping. The studying was hers. The grade was never in the room.",
    "applyTodayContext": "Next time you hit send and reach for the refresh button,",
    "applyTodayEmphasis": "Close the tab. Start the next task.",
    "captionExpansion": "The word adhikara means claim or jurisdiction. The verse does not say results do not matter. It says they are not yours to hold.",
}


# ── 1. Hard reject gate before rendering ─────────────────────────────────────

def test_hard_reject_gate_blocks_render_of_distorted_verse(env):
    """A certified angle is distorted after QA; the render script must abort at certificate verification."""
    pytest.run_to_certified(env, select="psychology")
    adir = Path(env["_OUT"]) / "2" / "47" / "psychology"
    assert (adir / "qa-certificate.json").exists()

    # baseline: the gate passes for the certified text
    res = run("verify_certificate.py", "--dir", adir, env=env)
    assert res.returncode == 0

    # distort the verse text on disk (what a manual edit, a bug, or a bad merge would do)
    a = json.loads((adir / "gita_verse.json").read_text())
    a["overallSummary"] = "Krishna tells Arjuna that results are everything and that quitting is wise when rewards stall."
    (adir / "gita_verse.json").write_text(json.dumps(a, ensure_ascii=False, indent=2))

    clean_env = {k: v for k, v in env.items() if not k.startswith("_")}
    proc = subprocess.run(["bash", str(ROOT / "scripts" / "render_all_versions.sh"), "--chapter", "2", "--verse", "47", "--angles", "psychology"],
                          capture_output=True, text=True, cwd=ROOT, env=clean_env, timeout=120)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "[CERT FAIL] psychology" in proc.stdout and "hash mismatch" in proc.stdout
    assert "failed certificate verification" in proc.stdout
    assert not (adir / "logs").exists() and not (adir / "gita-irl-final.mp4").exists()    # nothing was rendered
    # and QA itself refuses to re-certify the distorted text
    qa = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert qa.returncode == 1 and "text_changed_after_review" in qa.stdout
    assert not (adir / "qa-certificate.json").exists()


def test_uploaders_refuse_without_valid_certificate(env, tmp_path):
    pytest.run_to_certified(env, select="psychology")
    adir = Path(env["_OUT"]) / "2" / "47" / "psychology"
    (adir / "gita-irl-final.mp4").write_bytes(b"fake")
    sys.path.insert(0, str(ROOT / "scripts"))
    import importlib
    import upload_instagram_reel as up
    importlib.reload(up)
    assert up._require_certificate_for(str(adir / "gita-irl-final.mp4"))
    (adir / "qa-certificate.json").unlink()
    assert not up._require_certificate_for(str(adir / "gita-irl-final.mp4"))


# ── 2. Historically controversial / distorted verses ─────────────────────────

def test_fifteen_plus_controversial_verses_flag_misreadings_and_approve_authentic(env):
    res = run("run_golden_set.py", "--gate", "--controversial-only", env=env, timeout=1200)
    assert res.returncode == 0, res.stdout[-3000:]
    report = json.loads((ROOT / "reports" / "golden-report-gate.json").read_text())
    rows = report["entries"]
    assert len(rows) >= 15, f"only {len(rows)} controversial verses"
    verses = {r["verse"] for r in rows}
    for must in ("BG2.47", "BG18.66", "BG3.35", "BG6.34", "BG16.7", "BG2.37", "BG9.32", "BG4.13", "BG11.32", "BG2.20",
                 "BG1.41", "BG15.7", "BG9.22", "BG4.7", "BG13.28"):
        assert must in verses, must
    for r in rows:
        assert r["faithful"]["pass"], f"{r['verse']}: authentic reading was rejected: {r['faithful']['issues']}"
        for m in r["misreadings"]:
            assert m["rejected"], f"{r['verse']}: misreading approved: {m['text']}"
            # at least one gate layer named the problem
            assert m["issues"], m
    assert report["unexpected"] == 0
    assert (ROOT / "reports" / "golden-report-gate.md").exists()


# ── 3. Self-correction loop ─────────────────────────────────────────────────

def test_self_correction_loop_regenerates_distorted_hook(env, tmp_path):
    vf = tmp_path / "distorted-hook.json"
    vf.write_text(json.dumps(DISTORTED_HOOK_VARIANT))
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    env["STUB_VARIANT_FILE"] = str(vf)           # first generation returns the distorted hook
    run("generate_text_variants.py", "--chapter", 2, "--verse", 47, "--angles", "psychology", env=env, check=True)
    tv = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")["variants"]
    assert tv[0]["hookQuestion"].startswith("Krishna says results are everything")

    res = run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env)
    assert res.returncode == 0, res.stdout
    assert "[REPAIR] psychology" in res.stdout and "Repairing 1 variant(s)" in res.stdout
    tv = pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")["variants"]
    v = tv[0]
    assert v["hookQuestion"] != DISTORTED_HOOK_VARIANT["hookQuestion"] and "results are everything" not in v["hookQuestion"]
    assert v["repairRound"] == 1 and any("CONTRADICTS locked meaning" in x for x in v["repairFeedback"])
    assert v["screen"]["status"] == "pass"
    fb = Path(env["_OUT"]) / "2" / "47" / "repair-feedback-screen-r1.json"
    assert fb.exists() and "psychology" in json.loads(fb.read_text())

    # the corrected variant then passes the judge and is certified
    env.pop("STUB_VARIANT_FILE")
    run("review_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    run("create_version_jsons.py", "--chapter", 2, "--verse", 47, "--select", "psychology", env=env, check=True)
    qa = run("qa_content.py", "--chapter", 2, "--verse", 47, env=env)
    assert qa.returncode == 0 and "CERTIFIED (render allowed): psychology" in qa.stdout


def test_self_correction_gives_up_after_bounded_rounds_and_drops_variant(env, tmp_path):
    """If regeneration keeps producing the distortion, the variant is dropped — never published."""
    vf = tmp_path / "distorted-hook.json"
    vf.write_text(json.dumps(DISTORTED_HOOK_VARIANT))
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    env["STUB_VARIANT_FILE"] = str(vf)
    env["STUB_VARIANT_ALWAYS"] = "1"            # stub returns the distorted variant even on repair attempts
    run("generate_text_variants.py", "--chapter", 2, "--verse", 47, "--angles", "psychology", env=env, check=True)
    res = run("screen_variants.py", "--chapter", 2, "--verse", 47, "--repair", env=env)
    assert res.returncode == 1
    assert res.stdout.count("Repairing 1 variant(s)") == 2           # screenRounds = 2
    assert "Dropped (rejected by screen): psychology" in res.stdout
    assert pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")["variants"] == []
