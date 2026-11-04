from pathlib import Path

import pytest

run = pytest.run_script


def base(env, ch, vs):
    return pytest.load_json(Path(env["_OUT"]) / str(ch) / str(vs) / "gita_verse.json")


def test_lock_v3_routes_sources_and_locks_by_evidence_weight(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    assert run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env).returncode == 0
    d = base(env, 2, 47)
    lm = d["lockedMeaning"]
    assert lm["status"] == "locked" and lm["resolution"]["method"] == "consensus"
    lenses = {s["lens"]: s for s in lm["expertStatements"]}
    assert set(lenses) == {"scholar", "devotee", "pravachana"}          # no Pragmatist / Psychologist voters
    assert lenses["scholar"]["weight"] == 1.0 and lenses["devotee"]["weight"] == 1.0
    assert 0 < lenses["pravachana"]["weight"] <= 0.8
    assert "confidence" not in lenses["scholar"]
    assert lm["agreement"]["weightedScore"] >= 2.0
    assert d["literalTranslation"]["philology"]["verdict"] == "pass" and d["literalTranslation"]["philology"]["padaArtha"]
    # routed prompts: Scholar saw Shankara, Devotee saw Ramanuja, Pravachana saw the Hindi commentaries
    assert "Karmani eva, in work alone" in pytest.prompts_containing(env, "You are The Scholar")[0]
    assert "performed as worship of the Lord" in pytest.prompts_containing(env, "You are The Devotee")[0]
    assert "फल की चिन्ता" in pytest.prompts_containing(env, "You are The Pravachana")[0]
    # blind agreement judge saw no lens names
    ag = pytest.prompts_containing(env, "AGREEMENT CHECK (blind)")[0]
    assert "Scholar" not in ag and "S1:" in ag
    assert lm["tension"] is None
    assert "Teaching/Devotion" in lm["approved_areas"] and "Relationships" in lm["approved_areas"]   # rules, no area scorer


def test_philologist_switches_translator_when_preferred_rendering_fails(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    env["STUB_PHILOLOGY"] = "fail_gambir"
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    d = base(env, 2, 47)
    assert d["literalTranslation"]["author"] == "Swami Sivananda" and d["literalTranslation"]["philology"]["verdict"] == "pass"
    assert d["lockedMeaning"]["status"] == "locked"


def test_philologist_unresolved_forces_conservative_lock(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    env["STUB_PHILOLOGY"] = "fail_all"
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    lm = base(env, 2, 47)["lockedMeaning"]
    assert lm["status"] == "locked_conservative" and lm["philology"]["verdict"] == "unresolved"


def test_regrounding_recovers_fabricated_evidence(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    env["STUB_UNVERIFIED_EXPERTS"] = "The Pravachana,The Devotee"
    res = run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    assert "Round 2: re-grounding 2 lens(es)" in res.stdout
    lm = base(env, 2, 47)["lockedMeaning"]
    assert lm["status"] == "locked" and lm["resolution"]["rounds"] == 2
    assert sum(1 for s in lm["expertStatements"] if s.get("regrounded")) == 2


def test_weak_agreement_resolves_to_conservative_without_human(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    env["STUB_UNVERIFIED_EXPERTS"] = "The Pravachana,The Devotee"
    env["STUB_REGROUND_FIXES"] = "0"
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    lm = base(env, 2, 47)["lockedMeaning"]
    assert lm["status"] == "locked_conservative" and lm["resolution"]["method"] == "adjudicated"
    assert lm["resolution"]["steps"][0]["entailment"]["ok"]
    assert set(lm["approved_areas"]) == {"Teaching/Devotion", "Self-Awareness", "Short-Form"}
    assert lm["humanApproval"]["required"] is False
    for k in ("STUB_UNVERIFIED_EXPERTS", "STUB_REGROUND_FIXES"):
        env.pop(k)
    gen = run("generate_text_variants.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    ids = {v["id"] for v in pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "text-variants.json")["variants"]}
    assert ids == {"teaching-devotion", "self-awareness", "short-form"}


def test_split_agreement_resolves_conservative_and_llm_outage_literal_fallback(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    env["STUB_AGREEMENT"] = "split"
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    assert base(env, 2, 47)["lockedMeaning"]["status"] == "locked_conservative"
    env.pop("STUB_AGREEMENT")
    env["CLAUDE_CMD"] = "false"
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    lm = base(env, 2, 47)["lockedMeaning"]
    assert lm["resolution"]["method"] == "literal_fallback" and lm["anchorMeaning"].startswith("Sri Krishna teaches, in")


def test_contested_verse_activates_dvaita_lens_and_requires_two_schools(env):
    run("fetch_gita_verse.py", "--chapter", 15, "--verse", 7, "--no-context", env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 15, "--verse", 7, env=env, check=True)
    lm = base(env, 15, 7)["lockedMeaning"]
    assert lm["contested"] and lm["contested"]["divergence"].startswith("mamaivamsho")
    assert "contested" in {s["lens"] for s in lm["expertStatements"]}
    assert lm["status"] == "locked" and "schools differ" in lm["anchorMeaning"]
    assert "diverge" in lm["meaningBoundary"]
    env["STUB_AGREEMENT"] = "split"          # no two schools agree -> conservative
    run("lock_verse_meaning.py", "--chapter", 15, "--verse", 7, env=env, check=True)
    assert base(env, 15, 7)["lockedMeaning"]["status"] == "locked_conservative"


def test_question_verse_locked_in_question_mode(env):
    run("fetch_gita_verse.py", "--chapter", 6, "--verse", 34, "--no-context", env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 6, "--verse", 33, env=env, check=True)
    lm = base(env, 6, 33)["lockedMeaning"]
    assert lm["verseMode"] == "question" and lm["answeredIn"] == "BG6.35" and lm["anchorMeaning"].startswith("Arjuna")
    assert set(lm["approved_areas"]) <= {"Teaching/Devotion", "Short-Form", "Self-Awareness"}


def test_manual_approve_remains_optional_override(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    assert run("lock_verse_meaning.py", "--chapter", 2, "--verse", 47, "--approve", "--by", "Reviewer", env=env).returncode == 0
    assert base(env, 2, 47)["lockedMeaning"]["status"] == "approved_manual"
