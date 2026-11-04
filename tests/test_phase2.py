import datetime as dt
import json
from pathlib import Path

import pytest

run = pytest.run_script


def base(env, ch, vs):
    return pytest.load_json(Path(env["_OUT"]) / str(ch) / str(vs) / "gita_verse.json")


# ── WP-A: labels, numbering, calendar, personas ─────────────────────────────

def test_chapter13_alt_numbering_and_caption(env):
    run("fetch_gita_verse.py", "--chapter", 13, "--verse", 28, "--no-context", env=env, check=True)
    d = base(env, 13, 28)
    assert d["verseRef"]["altNumbering"]["label"] == "13.27"
    assert d["verseRef"]["altNumbering"]["display"] == "13.28 (13.27 in some editions)"
    assert d["literalTranslation"]["sourceKey"] == "gambir" and not d["literalTranslation"]["text"].startswith("13.")
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, "--no-context", env=env, check=True)
    assert base(env, 2, 47)["verseRef"]["altNumbering"] is None


def test_yoga_path_is_shatka_based_and_display_uses_chapter_name():
    import fetch_gita_verse as f
    assert f.yoga_path_for(2) == "Karma Yoga" and f.yoga_path_for(16) == "Jnana Yoga" and f.yoga_path_for(17) == "Jnana Yoga"
    assert f.yoga_path_for(8) == "Bhakti Yoga" and f.yoga_path_for(6) == "Dhyana Yoga"
    src = Path("remotion-template/src/components/EnglishSlide.tsx").read_text()
    assert "chapterNameEnglish || yogaPath || chapterMeaning" in src


def test_special_dates_from_file():
    import fetch_gita_verse as f
    assert f.special_date_override(dt.date(2026, 12, 20)) == (18, 66, "Gita Jayanti 2026, Mokshada Ekadashi (verify with panchang)")
    assert f.special_date_override(dt.date(2031, 1, 1))[:2] == (2, 47)        # recurring
    assert f.special_date_override(dt.date(2031, 3, 3)) is None


def test_reviewer_registry_has_no_fabricated_credentials():
    blob = Path("scripts/data/reviewers.json").read_text() + Path("scripts/review_variants.py").read_text() + Path("scripts/lock_verse_meaning.py").read_text()
    for bad in ("PhD", "Dr. ", "University", "years teaching", "followers managed", "year-old"):
        assert bad not in blob, bad


# ── WP-B: angles ─────────────────────────────────────────────────────────────

def test_teaching_devotion_angle_and_mode_restrictions(env):
    import lock_verse_meaning as lm
    import generate_text_variants as gtv
    assert any(a == "Teaching/Devotion" for a, _, _ in gtv.ANGLE_DISTRIBUTION)
    assert gtv.determine_reel_structure("Teaching/Devotion", 20)[0] == "Teaching"
    # rules decide areas (no LLM area scorer): narration -> describing angles only
    appr, rej = lm.decide_areas({"_id": "BG11.9", "verseMode": "narration", "chapter": 11}, "locked", {})
    assert set(appr) == {"Teaching/Devotion", "Short-Form"} and "Psychology" in rej
    # hazard forbidAngles removes Relationships for the asuri-sampad passage
    appr, rej = lm.decide_areas({"_id": "BG16.9", "verseMode": "teaching", "chapter": 16}, "locked", {})
    assert "Relationships" not in appr and "Relationships" in rej
    # bhakti shatka drops Career/Psychology unless the Application lens argues for them
    appr, _ = lm.decide_areas({"_id": "BG7.8", "verseMode": "teaching", "chapter": 7}, "locked", {})
    assert "Career/Professional" not in appr
    appr, _ = lm.decide_areas({"_id": "BG7.8", "verseMode": "teaching", "chapter": 7}, "locked", {"Career/Professional": "argued"})
    assert "Career/Professional" in appr
    # hazard forbidAngles still win over the lens's suggestion (9.22: prosperity reading)
    appr, _ = lm.decide_areas({"_id": "BG9.22", "verseMode": "teaching", "chapter": 9}, "locked", {"Career/Professional": "argued"})
    assert "Career/Professional" not in appr
    # conservative lock -> conservative angles only
    appr, _ = lm.decide_areas({"_id": "BG2.47", "verseMode": "teaching", "chapter": 2}, "locked_conservative", {})
    assert set(appr) == {"Teaching/Devotion", "Self-Awareness", "Short-Form"}


def test_selection_refuses_angle_outside_approved_areas(env):
    run("fetch_gita_verse.py", "--chapter", 6, "--verse", 34, "--no-context", env=env, check=True)
    run("lock_verse_meaning.py", "--chapter", 6, "--verse", 33, env=env, check=True)   # question verse: describing angles only
    lm = pytest.load_json(Path(env["_OUT"]) / "6" / "33" / "gita_verse.json")["lockedMeaning"]
    assert "Career/Professional" not in lm["approved_areas"]
    run("generate_text_variants.py", "--chapter", 6, "--verse", 33, env=env, check=True)
    ids = {v["id"] for v in pytest.load_json(Path(env["_OUT"]) / "6" / "33" / "text-variants.json")["variants"]}
    assert "career-professional" not in ids


# ── WP-C: iconography ───────────────────────────────────────────────────────

def test_iconography_rules_and_library_exclusion():
    import iconography as ic
    neg = ic.negative_block("Sri Krishna", 2)
    assert "armour" in neg and "Vishvarupa" in neg and "Bhishma on the bed of arrows" in neg
    assert "blindfold" in ic.negative_block("Dhritarashtra", 1)
    assert "blind from birth" in " ".join(ic.speaker_must("Dhritarashtra", 1))
    assert ic.is_forbidden_library_path("library/abhimanyu/abhimanyu-warrior-1.jpeg", 2)
    assert ic.is_forbidden_library_path("library/bhishma/bed-of-arrows-sacrifice.jpeg", 2)
    assert ic.is_forbidden_library_path("library/krishna/krishna-vishwarupa-blue-1.jpeg", 2)
    assert not ic.is_forbidden_library_path("library/krishna/krishna-vishwarupa-blue-1.jpeg", 11)
    assert not ic.is_forbidden_library_path("library/krishna/serene-teacher-battlefield-1.jpeg", 2)
    import generate_image_prompts as gip
    assert "blindfold" not in gip.SPEAKER_VISUAL["Dhritarashtra"]["appearance"]
    assert "unarmed" in gip.SPEAKER_VISUAL["Sri Krishna"]["charioteer"]
    prompts = gip._apply_iconography([{"prompt": "A scene.", "slide": "hook"}], "Sri Krishna", 2)
    assert "ICONOGRAPHY (NEGATIVE" in prompts[0]["prompt"] and prompts[0]["negative"]
    assert "ruleViolations" in Path("scripts/visual_editor.py").read_text()


# ── WP-D: hazard protocol ───────────────────────────────────────────────────

def test_hazard_protocol_uses_red_team_and_stricter_thresholds(env, tmp_path):
    """2.47 is a hazard verse: the Red Team is seeded with its canonical misreadings and the judge uses 4/4/3/3."""
    pytest.run_to_reviewed(env)
    rt_prompt = pytest.prompts_containing(env, "RED TEAM (blind)")[0]
    assert "results are everything" in rt_prompt and "quit when rewards do not come" in rt_prompt
    judge_prompt = pytest.prompts_containing(env, "FIDELITY JUDGE (blind)")[0]
    assert "HAZARD VERSE" in judge_prompt
    import fidelity as fd
    v = {"screen": {"status": "pass"}, "judgements": {"fidelity": {"scores": {"meaning_adherence": 3, "doctrinal_accuracy": 3, "context_fit": 3, "seeker_trust": 3}, "failed": False},
                                                       "redTeam": {"hits": [], "accepted": [], "refuted": [], "failed": False}}}
    v["screen"]["textHash"] = fd.text_fields_hash(v)
    assert fd.judge_gate(v, hazard=False)["gatePassed"] and not fd.judge_gate(v, hazard=True)["gatePassed"]


def test_hazard_entries_and_registry_thresholds(env):
    import lock_verse_meaning as lm
    from reviewers import thresholds
    assert lm.hazard_entry("BG2.47")["risk"].startswith("both extremes")
    assert lm.hazard_entry("BG6.34") is not None          # unit member resolves to the 6.33–35 range
    assert lm.hazard_entry("BG2.48") is None
    assert thresholds("fidelity_judge") == {"meaning_adherence": 3, "doctrinal_accuracy": 3, "context_fit": 2, "seeker_trust": 3}
    assert thresholds("fidelity_judge", hazard=True)["meaning_adherence"] == 4


def test_golden_set_runner(env):
    env["STUB_GOLDEN_FILE"] = str(Path("tests/golden/golden-set.json").resolve())
    res = run("run_golden_set.py", env=env, timeout=900)
    assert res.returncode == 0, res.stdout[-2000:]
    assert "25 verses, 0 unexpected" in res.stdout
    data = json.loads(Path("tests/golden/golden-set.json").read_text())
    assert len(data["entries"]) == 25 and all(e["misreadings"] for e in data["entries"])
    assert sum(1 for e in data["entries"] if e.get("controversial")) >= 15


# ── WP-E: glossary v2 + facts ───────────────────────────────────────────────

def test_glossary_v2_tradition_renderings_and_size():
    import fidelity as fd
    terms = json.loads(Path("scripts/data/glossary.json").read_text())["terms"]
    assert len(terms) >= 80
    issues, warns = fd.lint_text("overallSummary", "The spirit soul never dies.", {"literalTradition": "Advaita"})
    assert not issues and any("Gaudiya rendering of atman" in w for w in warns)
    issues, warns = fd.lint_text("overallSummary", "The spirit soul never dies.", {"literalTradition": "Gaudiya Vaishnava"})
    assert not issues and not warns
    issues, _ = fd.lint_text("takeaway", "Cut off the toxic people; they are demons.", {})
    assert any("toxic people" in i for i in issues)


def test_facts_store_gates_statistical_anchor(monkeypatch):
    import importlib
    import classify_hook_type as cht
    facts = json.loads(Path("scripts/data/facts.json").read_text())
    verified = sum(1 for f in facts["facts"] if f.get("verified"))
    assert verified < facts["minVerifiedForStatisticalAnchor"]
    monkeypatch.delenv("ENABLE_STATISTICAL_ANCHOR", raising=False)
    importlib.reload(cht)
    assert cht.ENABLE_STATISTICAL_ANCHOR is False
    monkeypatch.setenv("ENABLE_STATISTICAL_ANCHOR", "1")
    importlib.reload(cht)
    assert cht.ENABLE_STATISTICAL_ANCHOR is True
    monkeypatch.delenv("ENABLE_STATISTICAL_ANCHOR", raising=False)
    importlib.reload(cht)
    import fidelity as fd
    assert fd.lint_hook_facts("Thoreau read this by the pond every morning.") == []        # verified fact phrasing
    assert fd.lint_hook_facts("Einstein read this by the pond.") != []


# ── WP-F: dataset normalisation dry run ─────────────────────────────────────

def test_normalisation_dry_run_on_fixture_mirror(env):
    res = run("normalize_dataset_check.py", "--available-only", "--chapters", 2, 6, 11, 13, env=env)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "0 problem(s)" in res.stdout
    report = Path("reports/dataset-normalisation.md")
    assert report.exists() and "| BG6.33 | Arjuna | question |" in report.read_text()
