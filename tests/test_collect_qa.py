"""scripts/collect/qa.py — flattening run artifacts into qa_events (HLD §4.2, fixes B10). Offline:
reads only files the pipeline writes; no LLM, no network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

duckdb = pytest.importorskip("duckdb")

import output_paths  # noqa: E402
from collect import qa as collect_qa  # noqa: E402
from warehouse import db  # noqa: E402


@pytest.fixture
def run_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    vdir = output_paths.verse_dir(2, 47)
    vdir.mkdir(parents=True)
    (vdir / "text-variants.json").write_text(json.dumps({"variants": [
        {"id": "self-awareness", "angle": "Self-Awareness", "hookStrategy": "mirror", "hookType": "open_question",
         "verseMode": "teaching", "repairRound": 1,
         "screen": {"status": "pass", "issues": ["lint: hyphen found"], "warnings": []},
         "judgements": {"fidelity": {"scores": {"meaning_adherence": 4, "doctrinal_accuracy": 3},
                                     "driving": {"meaning_adherence": "...", "doctrinal_accuracy": "..."}},
                        "redTeam": {"accepted": [{"misreading": "m1", "quote": "q1"}],
                                   "refuted": [{"misreading": "m2", "quote": "q2"}]}},
         "angleFit": {"verseFit": 4, "reason": "fits"}},
    ]}))
    (vdir / "qa-report.json").write_text(json.dumps({"angles": {
        "self-awareness": {"issues": [], "warnings": ["hookType mismatch"]},
    }}))
    (vdir / "render-qa.json").write_text(json.dumps({"angles": [{"angle": "self-awareness", "pass": True}]}))
    adir = vdir / "self-awareness"
    adir.mkdir()
    (adir / "image-qa.json").write_text(json.dumps({"images": [
        {"slide": "hook", "provider": "gemini_api", "verdict": "pass", "issues": []},
        {"slide": "english_1", "provider": "cloudflare", "verdict": "reject", "issues": ["text cut off"]},
    ]}))
    (vdir / "pipeline-state.json").write_text(json.dumps({"steps": {"tracker_commit": {"at": "2026-11-02T06:00:00"}}}))
    return vdir


@pytest.fixture
def warehouse(tmp_path, monkeypatch):
    path = tmp_path / "wh.duckdb"
    monkeypatch.setattr(db, "WAREHOUSE_PATH", path)
    monkeypatch.setattr(db, "LOCK_PATH", path.with_suffix(".lock"))
    return path


def test_events_cover_every_stage(run_tree):
    events = collect_qa.events_for_verse(2, 47)
    stages = {e["stage"] for e in events}
    assert {"lint", "judge", "red_team", "qa_content", "render_qa", "image_qa"} <= stages


def test_run_id_uses_commit_timestamp(run_tree):
    assert collect_qa._run_id(2, 47) == "2.47@2026-11-02T06:00:00"


def test_red_team_hits_both_recorded_with_outcomes(run_tree):
    events = collect_qa.events_for_verse(2, 47)
    rt = [e for e in events if e["stage"] == "red_team"]
    outcomes = {e["outcome"] for e in rt}
    assert outcomes == {"accepted_hit", "refuted_hit"}


def test_image_qa_rejection_is_captured_with_provider_and_slide(run_tree):
    events = collect_qa.events_for_verse(2, 47)
    rejected = [e for e in events if e["stage"] == "image_qa" and e["outcome"] == "reject"]
    assert len(rejected) == 1
    assert rejected[0]["features"]["provider"] == "cloudflare"
    assert rejected[0]["features"]["slide"] == "english_1"


def test_run_writes_to_warehouse(run_tree, warehouse):
    result = collect_qa.run(2, 47)
    assert result["events"] > 0
    with db.connect() as con:
        n = con.execute("SELECT COUNT(*) FROM qa_events WHERE run_id = ?", [result["runId"]]).fetchone()[0]
        run_row = con.execute("SELECT verse_id FROM runs WHERE run_id = ?", [result["runId"]]).fetchone()
    assert n == result["events"]
    assert run_row == ("BG2.47",)
