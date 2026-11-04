import json
from pathlib import Path

import pytest

run = pytest.run_script


def base(env, ch, vs):
    return pytest.load_json(Path(env["_OUT"]) / str(ch) / str(vs) / "gita_verse.json")


def test_fetch_writes_schema_v2_base_and_routes_sources(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 47, env=env, check=True)
    d = base(env, 2, 47)
    assert d["schemaVersion"] == 2 and d["_id"] == "BG2.47"
    assert d["verseRef"]["unitLabel"] == "2.47"
    # bhashyas are NOT mixed into verse translations
    assert [t["key"] for t in d["sources"]["bhashyaTranslations"]] == ["sankar", "raman", "abhinav"]
    assert "sankar" not in [t["key"] for t in d["sources"]["verseTranslations"]]
    assert "Sri Shankaracharya" not in d["translations"]            # legacy view is clean too
    # literal translation is deterministic (gambir first) and verse-number prefix stripped
    assert d["literalTranslation"]["sourceKey"] == "gambir"
    assert not d["literalTranslation"]["text"].startswith("2.47")
    assert d["sources"]["verseTranslations"][0]["text"].startswith("Thy right")
    # context ±2 (only 2.46 / 2.48 exist in the fixture mirror)
    assert [c["id"] for c in d["context"]["previous"]] == ["BG2.46"]
    assert [c["id"] for c in d["context"]["next"]] == ["BG2.48"]
    assert d["sourceHash"] and d["fidelity"]["state"] == "unlocked"
    # pointer + state
    assert pytest.load_json(Path(env["_OUT"]) / "latest_gita_verse.json")["_id"] == "BG2.47"
    assert pytest.load_json(Path(env["_OUT"]) / "2" / "47" / "pipeline-state.json")["steps"]["fetch"]["status"] == "ok"


def test_fetch_strips_attribution_line_and_keeps_it_separately(env):
    run("fetch_gita_verse.py", "--chapter", 2, "--verse", 11, "--no-context", env=env, check=True)
    d = base(env, 2, 11)
    assert d["attributionLine"] == "श्री भगवानुवाच"
    assert all("उवाच" not in ln for ln in d["sanskritLines"])
    assert len(d["sanskritLines"]) == 2 and d["sanskritLines"][-1].endswith("॥")


def test_fetch_unit_head_and_speaker_question_mode(env):
    res = run("fetch_gita_verse.py", "--chapter", 6, "--verse", 34, "--no-context", env=env, check=True)
    assert "unit 6.33–35" in res.stdout
    d = base(env, 6, 33)
    assert d["verseRef"]["unit"] == ["BG6.33", "BG6.34", "BG6.35"]
    assert d["speaker"] == "Arjuna" and d["verseMode"] == "question" and d["answeredIn"] == "BG6.35"
    assert len(d["sanskritLines"]) == 6           # three shlokas
    assert "practice" in d["literalTranslation"]["text"].lower()   # answer verse text included in the unit


def test_fetch_fails_closed_when_verse_missing(env):
    res = run("fetch_gita_verse.py", "--chapter", 17, "--verse", 3, "--no-context", env=env)
    assert res.returncode == 1
    assert not (Path(env["_OUT"]) / "17").exists()


def test_tracker_commit_advances_past_unit_and_skip_ranges(env):
    tracker = Path(env["GITA_TRACKER_PATH"])
    run("fetch_gita_verse.py", "--commit-tracker", "--chapter", 6, "--verse", 33, env=env, check=True)
    t = json.loads(tracker.read_text())
    assert (t["current_chapter"], t["current_verse"]) == (6, 36)
    assert t["history"][-1]["verse"] == 33
    # end of chapter 18 wraps to the first NON-SKIPPED verse (chapter 1 and 2.1-2.10 are narrative)
    run("fetch_gita_verse.py", "--commit-tracker", "--chapter", 18, "--verse", 78, env=env, check=True)
    t = json.loads(tracker.read_text())
    assert (t["current_chapter"], t["current_verse"]) == (2, 11)


def test_no_advance_leaves_tracker_untouched(env):
    tracker = Path(env["GITA_TRACKER_PATH"])
    before = tracker.read_text()
    run("fetch_gita_verse.py", "--no-advance", "--no-context", env=env, check=True)   # sequential: 2.47
    assert tracker.read_text() == before
    assert (Path(env["_OUT"]) / "2" / "47" / "gita_verse.json").exists()
