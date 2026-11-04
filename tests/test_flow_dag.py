"""Unit tests for the async DAG scheduler (scripts/flow/dag.py). In-process, no LLM, < 1 s."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from flow.dag import Flow, Policy  # noqa: E402
from flow.artifacts import atomic_write_json, read_json  # noqa: E402


def _flow(calls, tmp_path, fail_at=None, advisory_fail=None):
    f = Flow("t")

    def mk(name):
        async def fn(ctx):
            calls.append(name)
            if name == fail_at:
                raise RuntimeError("boom")
            if name == advisory_fail:
                raise RuntimeError("meh")
            (tmp_path / f"{name}.out").write_text("x")
            return {"n": name}
        return fn

    f.node("a", outputs=lambda c: [tmp_path / "a.out"])(mk("a"))
    f.node("b", deps=["a"], outputs=lambda c: [tmp_path / "b.out"])(mk("b"))
    f.node("adv", deps=["a"], policy=Policy.ADVISORY)(mk("adv"))
    f.node("c", deps=["b", "adv"], outputs=lambda c: [tmp_path / "c.out"])(mk("c"))
    f.node("d", deps=["c"], skippable=False)(mk("d"))
    return f


def run(f, tmp_path, **kw):
    return asyncio.run(f.run(None, manifest_path=tmp_path / "m.json", **kw))


def test_topological_order_and_cycle_detection():
    f = Flow("t")
    f.node("x", deps=["y"])(lambda c: None)
    f.node("y", deps=["x"])(lambda c: None)
    with pytest.raises(ValueError, match="cycle"):
        f.validate()
    f2 = Flow("t2")
    f2.node("x", deps=["missing"])(lambda c: None)
    with pytest.raises(ValueError, match="unknown node"):
        f2.validate()


def test_full_run_then_skip_then_force(tmp_path):
    calls = []
    f = _flow(calls, tmp_path)
    r = run(f, tmp_path)
    assert [r[n].status for n in ("a", "b", "adv", "c", "d")] == ["ok"] * 5
    assert calls.index("a") < calls.index("b") < calls.index("c") < calls.index("d")

    calls.clear()
    r = run(f, tmp_path)                                   # nothing changed → skip (except skippable=False)
    assert {n: r[n].status for n in r} == {"a": "skipped", "b": "skipped", "adv": "skipped", "c": "skipped", "d": "ok"}
    assert calls == ["d"]

    calls.clear()
    r = run(f, tmp_path, force=["b"])                      # forced node + everything downstream re-run
    assert r["a"].status == "skipped" and r["adv"].status == "skipped"
    assert r["b"].status == r["c"].status == r["d"].status == "ok"
    assert calls == ["b", "c", "d"]


def test_missing_output_invalidates_skip(tmp_path):
    calls = []
    f = _flow(calls, tmp_path)
    run(f, tmp_path)
    (tmp_path / "b.out").unlink()
    calls.clear()
    r = run(f, tmp_path)
    assert r["b"].status == "ok" and r["c"].status == "ok"   # b re-ran, c followed
    assert "a" not in calls


def test_version_bump_invalidates_node_and_downstream(tmp_path):
    calls = []
    f = _flow(calls, tmp_path)
    run(f, tmp_path)
    f.nodes["b"].version = "2"
    calls.clear()
    r = run(f, tmp_path)
    assert calls == ["b", "c", "d"] and r["a"].status == "skipped"


def test_gate_failure_cancels_downstream_but_not_siblings(tmp_path):
    calls = []
    f = _flow(calls, tmp_path, fail_at="b")
    r = run(f, tmp_path)
    assert r["b"].status == "failed"
    assert r["adv"].status == "ok"                         # sibling branch still ran
    assert r["c"].status == "cancelled" and r["d"].status == "cancelled"
    m = read_json(tmp_path / "m.json")
    assert m["nodes"]["b"]["status"] == "failed" and "boom" in m["nodes"]["b"]["error"]


def test_advisory_failure_does_not_block(tmp_path):
    calls = []
    f = _flow(calls, tmp_path, advisory_fail="adv")
    r = run(f, tmp_path)
    assert r["adv"].status == "failed" and r["c"].status == "ok" and r["d"].status == "ok"


def test_targets_limit_the_subgraph_and_dry_run_executes_nothing(tmp_path):
    calls = []
    f = _flow(calls, tmp_path)
    r = run(f, tmp_path, targets=["b"])
    assert set(r) == {"a", "b"} and calls == ["a", "b"]
    calls.clear()
    r = run(f, tmp_path, targets=["d"], dry_run=True, force=["a"])
    assert calls == [] and all(v.status == "ok" for v in r.values())
    assert not (tmp_path / "m.json").read_text().count('"dry_run"')   # dry run never writes the manifest


def test_atomic_write_replaces_whole_file(tmp_path):
    p = tmp_path / "x.json"
    atomic_write_json(p, {"a": 1})
    atomic_write_json(p, {"b": 2})
    assert read_json(p) == {"b": 2}
    assert not list(tmp_path.glob(".x.json.*.tmp"))


def test_mermaid_lists_every_edge(tmp_path):
    f = _flow([], tmp_path)
    m = f.mermaid()
    for edge in ("a --> b", "a --> adv", "b --> c", "adv --> c", "c --> d"):
        assert edge in m


def test_cancellation_propagates_through_advisory_nodes(tmp_path):
    """gate fails → advisory child cancelled → grandchild (depends only on the advisory) must be cancelled too."""
    calls = []
    f = Flow("t")

    def mk(name, fail=False):
        async def fn(ctx):
            calls.append(name)
            if fail:
                raise RuntimeError("boom")
            return {}
        return fn

    f.node("gate")(mk("gate", fail=True))
    f.node("adv", deps=["gate"], policy=Policy.ADVISORY)(mk("adv"))
    f.node("final", deps=["adv"], skippable=False)(mk("final"))
    r = asyncio.run(f.run(None, manifest_path=tmp_path / "m.json"))
    assert r["gate"].status == "failed"
    assert r["adv"].status == "cancelled" and r["final"].status == "cancelled"
    assert calls == ["gate"]
