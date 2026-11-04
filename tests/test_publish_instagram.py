"""scripts/publish/instagram.py + scripts/publish/graph_api.py — the publish/hold/queue logic end to
end against the StubBackend (no network). Uses the session's real qualification fixture and
FIDELITY_MODE=enforce (set by conftest), so `guard.gates_ready()` reflects real gate state."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import fidelity  # noqa: E402
import guard  # noqa: E402
import output_paths  # noqa: E402
from publish import instagram  # noqa: E402


def _hash64(s: str) -> str:
    import hashlib
    return hashlib.sha256(s.encode()).hexdigest()


def _build_angle(tmp_path, monkeypatch, angle="self-awareness", certified=True, with_video=True):
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    vdir = output_paths.verse_dir(2, 47)
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "text-variants.json").write_text(json.dumps({"variants": [
        {"id": angle, "angle": "Self-Awareness", "fidelity": {"vetoed": False},
         "scores": {"rankScore": 5.0}, "angleFit": {"verseFit": 4, "reason": "fits"},
         "judgements": {"fidelity": {"scores": {}}, "redTeam": {"refuted": []}}, "repairRound": 0},
    ]}))
    adir = output_paths.angle_dir(2, 47, angle)
    adir.mkdir(parents=True, exist_ok=True)
    angle_data = {
        "_id": "BG2.47", "chapter": 2, "verse": 47, "angle": "Self-Awareness",
        "hookQuestion": "You finished the thing.", "hookType": "open_question", "hookStrategy": "mirror",
        "verseMode": "teaching", "reelStructure": "Teaching", "reelFlow": [{"type": "hook"}],
        "estimatedDuration": "20s", "lockedMeaning": {"status": "locked"},
        "instagram": {"caption": "You finished the thing.\n\n#BhagavadGita", "ctaIntent": "share"},
    }
    (adir / "gita_verse.json").write_text(json.dumps(angle_data))
    if certified:
        # verify_certificate() re-derives this hash from the CURRENT angle JSON and compares — it is
        # the "certify exactly what renders" check, so the fixture must use the real function, not
        # an arbitrary placeholder, or every publish looks (correctly!) like a stale certificate.
        (adir / "qa-certificate.json").write_text(json.dumps({
            "verseRef": "BG2.47", "angle": angle, "sourceHash": _hash64("src"), "lockHash": _hash64("lock"),
            "renderedFieldsHash": fidelity.rendered_fields_hash(angle_data), "fields": list(fidelity.RENDERED_FIELDS),
            "checks": {"budgets": "pass"}, "certifiedAt": "2026-11-02T00:00:00", "certifiedBy": "qa_content.py@nogit",
        }))
    (vdir / "render-qa.json").write_text(json.dumps({"angles": [{"angle": angle, "pass": True}]}))
    if with_video:
        (adir / "gita-irl-final.mp4").write_bytes(b"\x00" * 16)
    return vdir, adir


@pytest.fixture
def clean_guard(tmp_path, monkeypatch):
    d = tmp_path / "guard"
    monkeypatch.setattr(guard, "GUARD_DIR", d)
    monkeypatch.setattr(guard, "KILL_FILE", d / "KILL")
    monkeypatch.setattr(guard, "SPEND_FILE", d / "spend.json")
    monkeypatch.setattr(guard, "AUDIT_LOG", d / "audit-log.jsonl")
    monkeypatch.delenv("GITA_KILL", raising=False)
    return d


@pytest.fixture
def stub_graph(monkeypatch):
    from publish import graph_api
    monkeypatch.setenv("GITA_GRAPH_API_BACKEND", "stub")
    monkeypatch.setattr(graph_api, "_stub_singleton", None)  # fresh id sequence per test
    return graph_api


def test_preflight_holds_on_missing_video(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch, with_video=False)
    reasons = instagram.preflight(2, 47, "self-awareness")
    assert any("missing rendered video" in r for r in reasons)


def test_preflight_holds_on_missing_certificate(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch, certified=False)
    reasons = instagram.preflight(2, 47, "self-awareness")
    assert any("certificate" in r for r in reasons)


def test_preflight_holds_on_kill_switch(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch)
    guard.set_kill(True, "test")
    reasons = instagram.preflight(2, 47, "self-awareness")
    assert any("kill switch" in r for r in reasons)
    guard.set_kill(False)


def test_preflight_clear_when_everything_certified(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch)
    assert instagram.preflight(2, 47, "self-awareness") == []


def test_publish_angle_now_posts_and_fills_manifest(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch)
    monkeypatch.setattr(instagram, "QUEUE_FILE", tmp_path / "publish-queue.json")
    m = instagram.publish_angle(2, 47, "self-awareness", slot="06:00", now=True)
    assert m["mediaId"] is not None
    assert m["permalink"].startswith("https://instagram.com/reel/")
    assert m["postedAt"] is not None
    on_disk = json.loads((output_paths.angle_dir(2, 47, "self-awareness") / "post-manifest.json").read_text())
    assert on_disk["mediaId"] == m["mediaId"]


def test_publish_angle_queues_when_not_now(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch)
    qfile = tmp_path / "publish-queue.json"
    monkeypatch.setattr(instagram, "QUEUE_FILE", qfile)
    m = instagram.publish_angle(2, 47, "self-awareness", slot="06:00", now=False)
    assert m["mediaId"] is None
    queue = json.loads(qfile.read_text())
    assert len(queue) == 1 and queue[0]["status"] == "queued" and queue[0]["slot"] == "06:00"


def test_publish_angle_raises_and_holds_never_falls_back(tmp_path, monkeypatch, clean_guard, stub_graph):
    """HLD principle 5 / §4.1: a failed preflight HOLDS — it must never publish something else."""
    _build_angle(tmp_path, monkeypatch, with_video=False)
    monkeypatch.setattr(instagram, "QUEUE_FILE", tmp_path / "publish-queue.json")
    with pytest.raises(instagram.PublishHeld):
        instagram.publish_angle(2, 47, "self-awareness", slot="06:00", now=True)
    hold = json.loads((output_paths.angle_dir(2, 47, "self-awareness") / "publish-hold.json").read_text())
    assert "missing rendered video" in hold["reasons"][0]
    # the manifest is still written (mediaId null) so the attempt is never silently lost
    manifest = json.loads((output_paths.angle_dir(2, 47, "self-awareness") / "post-manifest.json").read_text())
    assert manifest["mediaId"] is None


def test_drain_due_queue_posts_due_and_leaves_not_due(tmp_path, monkeypatch, clean_guard, stub_graph):
    _build_angle(tmp_path, monkeypatch, angle="self-awareness")
    _build_angle(tmp_path, monkeypatch, angle="teaching-devotion")
    qfile = tmp_path / "publish-queue.json"
    monkeypatch.setattr(instagram, "QUEUE_FILE", qfile)
    instagram.publish_angle(2, 47, "self-awareness", slot="06:00", now=False)
    instagram.publish_angle(2, 47, "teaching-devotion", slot="23:59", now=False)

    done = instagram.drain_due_queue(lambda e: e["angle"] == "self-awareness")
    assert len(done) == 1 and done[0]["status"] == "posted" and done[0]["angle"] == "self-awareness"
    remaining = json.loads(qfile.read_text())
    assert len(remaining) == 1 and remaining[0]["angle"] == "teaching-devotion" and remaining[0]["status"] == "queued"


def test_two_sequential_publishes_get_distinct_media_ids(tmp_path, monkeypatch, clean_guard, stub_graph):
    """Regression: StubBackend used to be reconstructed per call, so two angles published in the
    same run collided on the same stub media id (caught during implementation, see graph_api.get_backend)."""
    _build_angle(tmp_path, monkeypatch, angle="self-awareness")
    _build_angle(tmp_path, monkeypatch, angle="teaching-devotion")
    monkeypatch.setattr(instagram, "QUEUE_FILE", tmp_path / "publish-queue.json")
    a = instagram.publish_angle(2, 47, "self-awareness", slot="06:00", now=True)
    b = instagram.publish_angle(2, 47, "teaching-devotion", slot="19:00", now=True)
    assert a["mediaId"] != b["mediaId"]


def test_preflight_holds_on_failed_render_qa(tmp_path, monkeypatch, clean_guard, stub_graph):
    """Render QA is advisory for the RUN, but a flagged reel must not be POSTED (found on BG 2.62: an en dash
    in the multi-verse unit label failed the pre-post caption check and publish went ahead anyway)."""
    vdir, adir = _build_angle(tmp_path, monkeypatch)
    (vdir / "render-qa.json").write_text(json.dumps({"angles": [
        {"angle": "self-awareness", "pass": False, "issues": ["pre-post: Caption contains forbidden dashes: en dash"]}]}))
    reasons = instagram.preflight(2, 47, "self-awareness")
    assert any("render QA failed" in r and "en dash" in r for r in reasons)
    monkeypatch.setenv("GITA_PUBLISH_REQUIRE_RENDER_QA", "0")
    assert instagram.preflight(2, 47, "self-awareness") == []


def test_caption_unit_label_has_no_dashes():
    import generate_instagram_caption as gic
    base = {"chapter": 2, "verse": 62, "hookQuestion": "h", "overallSummary": "s", "applyToday": "a", "yogaPath": "",
            "theme": "saffron", "verseRef": {"unitLabel": "2.62\u201363"}, "literalTranslation": {"text": "t", "author": "A"}}
    cap = gic.generate_caption(base, 1, 20261102)["caption"]
    assert "\u2013" not in cap and "-" not in cap.replace("#", "") and "2.62 to 63" in cap
