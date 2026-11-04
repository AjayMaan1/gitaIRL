"""Phase 1 learners: playbook store, L1 arms (posteriors, admissibility, Thompson choice, hard bounds),
L3 guidance mining, L4 exemplars, reward. Pure / tmp-file only; no LLM, no network."""
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import guard  # noqa: E402
import playbook as pbmod  # noqa: E402
from learn import arms as L1  # noqa: E402
from learn import qa_guidance, exemplars, reward  # noqa: E402


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(pbmod, "PLAYBOOK_DIR", tmp_path / "pb")
    monkeypatch.setattr(pbmod, "PLAYBOOK_PATH", tmp_path / "pb" / "current.json")
    monkeypatch.setattr(qa_guidance, "GOLDEN_CANDIDATES", tmp_path / "pb" / "golden-candidates.json")
    monkeypatch.setattr(guard, "GUARD_DIR", tmp_path / "guard")
    monkeypatch.setattr(guard, "KILL_FILE", tmp_path / "guard" / "KILL")
    monkeypatch.setattr(guard, "AUDIT_LOG", tmp_path / "guard" / "audit-log.jsonl")
    monkeypatch.delenv("GITA_KILL", raising=False)
    return tmp_path


# ── playbook ─────────────────────────────────────────────────────────────────

def test_playbook_default_passes_guard_and_roundtrips(isolated):
    pb = pbmod.default_playbook()
    guard.check_playbook(pb)
    saved = pbmod.save(pb, reason="t")
    assert saved["version"].startswith("pb-") and saved["hash"]
    again = pbmod.load()
    assert again["hash"] == saved["hash"] and again["parent"] is None
    v2 = pbmod.save(again, reason="t2")
    assert v2["parent"] == saved["version"] and v2["version"] != saved["version"]
    assert len(list((isolated / "pb" / "versions").glob("*.json"))) == 2


def test_playbook_save_refuses_immutable_keys_and_kill_switch(isolated):
    pb = pbmod.default_playbook()
    pb["gates"] = {"fidelity_judge": {}}
    with pytest.raises(guard.GuardViolation):
        pbmod.save(pb, reason="bad")
    pb = pbmod.default_playbook()
    guard.set_kill(True, "t")
    with pytest.raises(guard.GuardViolation, match="kill switch"):
        pbmod.save(pb, reason="frozen")
    guard.set_kill(False)


# ── L1 ───────────────────────────────────────────────────────────────────────

def test_posterior_update_moves_toward_reward_and_is_bounded():
    pb = pbmod.default_playbook()
    rows = [{"media_id": "m1", "reward": 5.0, "admissible": True, "features": {"tone": "mirror"}}]
    L1.update_posteriors(pb, rows)
    post = pb["arms"]["tone"]["mirror"]
    assert 0 < post["mu"] <= pbmod.MAX_STEP            # bounded Class-0 step
    assert post["n"] == 1 and post["var"] < 1.0


def test_posterior_ignores_inadmissible_and_already_seen():
    pb = pbmod.default_playbook()
    rows = [{"media_id": "m1", "reward": 1.0, "admissible": False, "features": {"tone": "mirror"}},
            {"media_id": "m2", "reward": 1.0, "admissible": True, "features": {"tone": "mirror"}}]
    consumed = L1.update_posteriors(pb, rows, already_seen={"m2"})
    assert consumed == [] and pb["arms"]["tone"]["mirror"]["n"] == 0


def test_choose_respects_exclude_and_suspension():
    pb = pbmod.default_playbook()
    pb["arms"]["tone"]["reversal"]["mu"] = 5.0            # best raw mean by far
    pb["arms"]["tone"]["therapist"]["admissibility"]["teaching"] = 0.0   # suspended
    rng = random.Random(1)
    picks = {L1.choose(pb, "tone", "teaching", rng, exclude=("reversal",))[0] for _ in range(30)}
    assert picks == {"mirror"}                             # reversal excluded (hard bound), therapist suspended


def test_choose_prefers_higher_posterior_with_propensity():
    pb = pbmod.default_playbook()
    pb["arms"]["tone"]["therapist"].update({"mu": 1.5, "var": 0.05})
    pb["arms"]["tone"]["mirror"].update({"mu": 0.0, "var": 0.05})
    pb["arms"]["tone"]["reversal"].update({"mu": 0.0, "var": 0.05})
    arm, prop = L1.choose(pb, "tone", "teaching", random.Random(3))
    assert arm == "therapist" and prop > 0.95


def test_assign_per_variant_guarantees_contrast():
    pb = pbmod.default_playbook()
    pb["arms"]["tone"]["therapist"].update({"mu": 3.0, "var": 0.01})
    draws = L1.assign_per_variant(pb, "tone", 7, "teaching", random.Random(0))
    assert len(draws) == 7 and len({a for a, _ in draws}) >= 2


def test_admissibility_soft_below_min_uses_hard_above(tmp_path, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    from warehouse import db
    monkeypatch.setattr(db, "WAREHOUSE_PATH", tmp_path / "w.duckdb")
    monkeypatch.setattr(db, "LOCK_PATH", tmp_path / "w.lock")
    from warehouse.writers import record_qa_events
    # 7 vetoed mirror drafts in one run → soft penalty only (uses < MIN_USES_TO_SUSPEND)
    record_qa_events("r1", [{"variantId": f"v{i}", "stage": "judge", "outcome": "veto", "criterion": "meaning_adherence",
                             "quote": "x", "features": {"tone": "mirror", "verseMode": "teaching", "score": 1}} for i in range(7)])
    pb = pbmod.default_playbook()
    with db.connect() as con:
        rows = L1.update_admissibility(pb, con)
    adm = pb["arms"]["tone"]["mirror"]["admissibility"]["teaching"]
    assert 0 < adm <= 0.05 and rows[0]["uses"] == 7
    # 12 uses, 6 failures → 50% > 30% with enough evidence → suspended
    record_qa_events("r2", [{"variantId": f"w{i}", "stage": "judge", "outcome": "score", "criterion": "meaning_adherence",
                             "quote": "x", "features": {"tone": "mirror", "verseMode": "teaching", "score": 4}} for i in range(5)])
    with db.connect() as con:
        L1.update_admissibility(pb, con)
    assert pb["arms"]["tone"]["mirror"]["admissibility"]["teaching"] == 0.0


# ── L3 ───────────────────────────────────────────────────────────────────────

def test_guidance_mining_groups_recurring_failures(tmp_path, monkeypatch, isolated):
    duckdb = pytest.importorskip("duckdb")
    from warehouse import db
    monkeypatch.setattr(db, "WAREHOUSE_PATH", tmp_path / "w.duckdb")
    monkeypatch.setattr(db, "LOCK_PATH", tmp_path / "w.lock")
    from warehouse.writers import record_qa_events
    ev = [{"variantId": f"v{i}", "stage": "judge", "outcome": "veto", "criterion": "meaning_adherence",
           "quote": "Krishna says results are everything.", "features": {"tone": "therapist", "angle": "Psychology"}} for i in range(3)]
    ev.append({"variantId": "v9", "stage": "red_team", "outcome": "accepted_hit", "criterion": "quit when rewards stall",
               "quote": "quit and chase", "features": {"tone": "reversal"}})
    ev.append({"variantId": "v9", "stage": "judge", "outcome": "score", "criterion": "seeker_trust", "quote": "fine",
               "features": {"score": 4}})   # a pass → must NOT become guidance
    record_qa_events("run-a", ev)
    with db.connect() as con:
        bullets, candidates, stats = qa_guidance.mine(con)
    assert len(bullets) == 1                                # the red-team one-off is below MIN_COUNT
    assert "meaning_adherence" in bullets[0] and "therapist tone" in bullets[0] and "results are everything" in bullets[0]
    assert {c["source"] for c in candidates} == {"judge", "red_team"}
    path = qa_guidance.write_golden_candidates(candidates)
    data = json.loads(path.read_text())
    assert all(c["status"] == "pending_second_opinion" for c in data["candidates"])   # never auto-admitted
    block = qa_guidance.guidance_block({"generation": {"writerGuidance": bullets}})
    assert block.startswith("**RECENT FAILURE PATTERNS")


# ── L4 ───────────────────────────────────────────────────────────────────────

def test_exemplar_retrieval_same_angle_other_verse():
    pb = pbmod.default_playbook()
    pb["generation"]["exemplarBank"] = [
        {"angle": "Self-Awareness", "verse": "BG2.47", "hookText": "A", "reward": 1.0},
        {"angle": "Self-Awareness", "verse": "BG6.34", "hookText": "B", "reward": 0.5},
        {"angle": "Relationships", "verse": "BG6.34", "hookText": "C", "reward": 2.0},
    ]
    got = exemplars.retrieve(pb, "Self-Awareness", "BG2.47")
    assert [e["hookText"] for e in got] == ["B"]            # same angle, not the verse being written
    block = exemplars.exemplar_block(pb, "Self-Awareness", "BG2.47")
    assert "NEVER reuse wording" in block and '"B"' in block
    assert exemplars.exemplar_block(pb, "Psychology", "BG1.1") == ""


# ── reward ───────────────────────────────────────────────────────────────────

def test_reward_z_is_relative_to_history_and_clamped():
    assert reward._z(None, [1, 2]) == 0.0
    assert reward._z(0.05, []) == 0.0
    hist = [0.01] * 10
    assert reward._z(0.05, hist) == 3.0                    # way above baseline → clamped at +3
    assert reward._z(0.01, hist) == 0.0                    # at baseline
