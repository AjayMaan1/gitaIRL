"""Angle selection decision logic (select_angles.choose) — pure, no LLM."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import select_angles as sa  # noqa: E402


def _v(vid, angle, fit, rank, vetoed=False, judge_ok=True):
    return {"id": vid, "angle": angle,
            "fidelity": {"panelStage": "done", "vetoed": vetoed, "judgeQualified": judge_ok},
            "judgements": {"judgeQualified": judge_ok},
            "scores": {"verseFit": fit, "rankScore": rank}}


def _base(status="locked", vid="BG3.5"):
    return {"_id": vid, "lockedMeaning": {"status": status}}


def test_top_k_by_fit_then_rank(monkeypatch):
    monkeypatch.setattr(sa, "is_selectable", lambda v: not v["fidelity"]["vetoed"])
    vs = [_v("a", "Psychology", 3, 9.0), _v("b", "Relationships", 4, 2.0), _v("c", "Career/Professional", 3, 5.0),
          _v("d", "Modern Life", 4, 1.0)]
    chosen, ranking = sa.choose(vs, _base(), k=2)
    assert chosen == ["b", "d"]                        # both fit 4; rank breaks the tie
    assert [r["id"] for r in ranking] == ["b", "d", "a", "c"]


def test_vetoed_and_unscored_never_selected(monkeypatch):
    monkeypatch.setattr(sa, "is_selectable", lambda v: not v["fidelity"]["vetoed"])
    vs = [_v("a", "Psychology", 4, 9.0, vetoed=True), _v("b", "Relationships", None, 9.0), _v("c", "Short-Form", 2, 1.0)]
    chosen, ranking = sa.choose(vs, _base(), k=2)
    assert chosen == ["c"]
    assert "a" not in [r["id"] for r in ranking]
    assert next(r for r in ranking if r["id"] == "b")["reasons"] == ["angle fit not scored"]


def test_conservative_lock_requires_fit_3_outside_conservative_angles(monkeypatch):
    monkeypatch.setattr(sa, "is_selectable", lambda v: True)
    vs = [_v("a", "Career/Professional", 2, 10.0), _v("b", "Self-Awareness", 2, 1.0), _v("c", "Relationships", 3, 5.0)]
    chosen, ranking = sa.choose(vs, _base(status="locked_conservative"), k=2)
    assert chosen == ["c", "b"]                        # a (fit 2, non-conservative) is excluded
    assert "hazard/conservative" in next(r for r in ranking if r["id"] == "a")["reasons"][0]


def test_min_fit_threshold(monkeypatch):
    monkeypatch.setattr(sa, "is_selectable", lambda v: True)
    vs = [_v("a", "Psychology", 1, 10.0), _v("b", "Relationships", 0, 9.0)]
    chosen, _ = sa.choose(vs, _base(), k=2)
    assert chosen == []
