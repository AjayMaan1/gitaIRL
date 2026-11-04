"""scripts/warehouse — migrations + writer round trips (HLD §5.2). Requires duckdb; skipped if absent
so the rest of the suite still runs on a machine that hasn't installed it yet."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

duckdb = pytest.importorskip("duckdb")
from warehouse import db  # noqa: E402
from warehouse import writers  # noqa: E402


@pytest.fixture
def warehouse(tmp_path, monkeypatch):
    path = tmp_path / "wh.duckdb"
    monkeypatch.setattr(db, "WAREHOUSE_PATH", path)
    monkeypatch.setattr(db, "LOCK_PATH", path.with_suffix(".lock"))
    return path


def _manifest(media_id=None, variant="self-awareness", pair_id="2.47@d", pair_order=1):
    return {
        "schema": "post-manifest/1", "mediaId": media_id, "permalink": None, "platform": "instagram",
        "postedAt": "2026-11-02T06:00:00" if media_id else None, "slot": "06:00",
        "pairId": pair_id, "pairOrder": pair_order, "verse": "BG2.47", "chapter": 2,
        "famous": True, "hazard": True, "verseMode": "teaching", "lockStatus": "locked",
        "variantId": variant, "textHash": "h1", "certificateHash": "c1",
        "playbookVersion": None, "playbookHash": None, "experiments": [],
        "choices": {"angle": "Self-Awareness", "tone": "mirror", "hookType": "open_question",
                   "structure": "Teaching", "durationSec": 20.0},
        "qa": {"repairRounds": 0, "judgeScores": {}, "redTeamRefuted": 0, "imageQaRejected": 0,
              "verseFit": 4, "rankPct": 0.5},
    }


def test_migrate_is_idempotent(warehouse):
    # connect() applies pending migrations on open; a fresh file should pick up exactly one migration.
    with db.connect() as con:
        applied1 = db.apply_migrations(con)  # already applied by connect() -> nothing pending here
        tables = {r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='main'").fetchall()}
    with db.connect() as con:
        applied2 = db.apply_migrations(con)
    assert applied1 == [] and applied2 == []  # idempotent: connect() already applied it once
    assert {"posts", "post_manifests", "metric_snapshots", "qa_events", "pairs"} <= tables
    assert warehouse.exists()


def test_record_post_manifest_before_media_id(warehouse):
    writers.record_post_manifest(_manifest(media_id=None))
    with db.connect() as con:
        rows = con.execute("SELECT media_id, variant_id FROM post_manifests").fetchall()
    assert rows[0][0].startswith("pending:")
    assert rows[0][1] == "self-awareness"


def test_record_post_then_pair_closes_when_both_sides_land(warehouse):
    writers.record_post(_manifest(media_id="m1", variant="self-awareness", pair_order=1))
    with db.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM pairs").fetchone()[0] == 0  # only one side so far
    writers.record_post(_manifest(media_id="m2", variant="teaching-devotion", pair_order=2))
    with db.connect() as con:
        pair = con.execute("SELECT media_a, media_b FROM pairs WHERE pair_id = '2.47@d'").fetchone()
    assert pair == ("m1", "m2")


def test_record_post_removes_pending_placeholder_row(warehouse):
    m = _manifest(media_id=None)
    writers.record_post_manifest(m)
    m["mediaId"] = "m9"
    writers.record_post(m)
    with db.connect() as con:
        rows = con.execute("SELECT media_id FROM post_manifests").fetchall()
    assert rows == [("m9",)]  # the "pending:..." row is gone, not duplicated


def test_metric_snapshot_and_view(warehouse):
    writers.record_post(_manifest(media_id="m1", pair_order=1))
    writers.record_metric_snapshot("m1", "24h", {"views": 100, "reach": 80, "shares": 2, "saved": 3,
                                                  "likes": 10, "comments": 1})
    writers.record_metric_snapshot("m1", "72h", {"views": 500, "reach": 400, "shares": 9, "saved": 12,
                                                  "likes": 40, "comments": 4})
    with db.connect() as con:
        row = con.execute("SELECT views_24h, views_72h FROM v_post_outcomes WHERE media_id = 'm1'").fetchone()
    assert row == (100, 500)


def test_qa_events_round_trip(warehouse):
    writers.record_run("run1", "BG2.47", 2, 47, {"lock": 1.2}, {"writer": 7})
    writers.record_qa_events("run1", [
        {"variantId": "self-awareness", "stage": "judge", "outcome": "score", "criterion": "meaning_adherence",
         "quote": "...", "features": {"angle": "Self-Awareness", "tone": "mirror"}},
        {"variantId": "self-awareness", "stage": "red_team", "outcome": "accepted_hit", "criterion": "m1",
         "quote": "...", "features": {"angle": "Self-Awareness"}},
    ])
    with db.connect() as con:
        n = con.execute("SELECT COUNT(*) FROM qa_events WHERE run_id = 'run1'").fetchone()[0]
        rates = con.execute("SELECT stage, outcome, n FROM v_qa_rates WHERE angle = 'Self-Awareness' ORDER BY stage").fetchall()
    assert n == 2
    assert ("judge", "score", 1) in rates
    assert ("red_team", "accepted_hit", 1) in rates
