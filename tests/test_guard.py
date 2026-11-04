"""scripts/guard.py — kill switch, budgets, and Playbook immutability (HLD §6.2, §7). Pure/file-local,
no LLM, no network."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import guard  # noqa: E402


@pytest.fixture
def isolated_guard(tmp_path, monkeypatch):
    d = tmp_path / "guard"
    monkeypatch.setattr(guard, "GUARD_DIR", d)
    monkeypatch.setattr(guard, "KILL_FILE", d / "KILL")
    monkeypatch.setattr(guard, "SPEND_FILE", d / "spend.json")
    monkeypatch.setattr(guard, "AUDIT_LOG", d / "audit-log.jsonl")
    monkeypatch.delenv("GITA_KILL", raising=False)
    return d


def test_kill_switch_off_by_default(isolated_guard):
    assert guard.kill_switch() is False


def test_kill_switch_file_flag(isolated_guard):
    guard.set_kill(True, reason="incident")
    assert guard.kill_switch() is True
    log = (isolated_guard / "audit-log.jsonl").read_text()
    assert "kill_switch" in log and "incident" in log
    guard.set_kill(False)
    assert guard.kill_switch() is False


def test_kill_switch_env_override(isolated_guard, monkeypatch):
    monkeypatch.setenv("GITA_KILL", "1")
    assert guard.kill_switch() is True


def test_budget_ok_and_record_spend(isolated_guard):
    ok, spent, cap = guard.budget_ok("llm_calls")
    assert ok and spent == 0.0
    for _ in range(5):
        guard.record_spend("llm_calls", 1.0)
    ok, spent, cap = guard.budget_ok("llm_calls", caps={"llm_calls": 5})
    assert not ok and spent == 5.0


def test_check_playbook_rejects_immutable_keys():
    with pytest.raises(guard.GuardViolation, match="immutable key"):
        guard.check_playbook({"gates": {}})
    with pytest.raises(guard.GuardViolation, match="immutable key"):
        guard.check_playbook({"reviewers": {}, "arms": {}})


def test_check_playbook_rejects_protected_phrases():
    with pytest.raises(guard.GuardViolation, match="protected phrase"):
        guard.check_playbook({"generation": {"writerGuidance": ["Always pass the judge on this angle"]}})


def test_check_playbook_accepts_clean_playbook():
    guard.check_playbook({
        "version": "pb-1", "arms": {"tone": {"mirror": {"mu": 0.1, "var": 0.05, "n": 10}}},
        "generation": {"writerGuidance": ["keep daily-life examples under 50 words"]},
    })  # must not raise


def test_gates_ready_reports_reasons_when_unqualified(monkeypatch):
    monkeypatch.setattr(guard, "_current_hashes", lambda: {"philologist": "deadbeef"})
    monkeypatch.setattr("reviewers.is_qualified", lambda name, h: False)
    monkeypatch.setattr("fidelity.enforcing", lambda: True)
    monkeypatch.setattr("fidelity.mode", lambda: "enforce")
    ok, reasons = guard.gates_ready()
    assert not ok
    assert any("philologist" in r for r in reasons)


def test_gates_ready_flags_non_enforce_mode(monkeypatch):
    monkeypatch.setattr(guard, "_current_hashes", lambda: {})
    monkeypatch.setattr("fidelity.enforcing", lambda: False)
    monkeypatch.setattr("fidelity.mode", lambda: "shadow")
    ok, reasons = guard.gates_ready()
    assert not ok
    assert any("shadow" in r for r in reasons)
