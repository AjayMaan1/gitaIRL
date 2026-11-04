"""scripts/publish/manifest.py — build_manifest() against a hand-built angle directory (no LLM, no
network). Covers the three bugs found and fixed during implementation: famous/hazard read from
fields that never existed on the angle JSON, and cta.intent duplicating cta.text."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import output_paths  # noqa: E402


@pytest.fixture
def verse_tree(tmp_path, monkeypatch):
    """BG 2.47 (famous + hazard per the shipped data files) with two angles and a certificate."""
    monkeypatch.setattr(output_paths, "OUTPUT_DIR", tmp_path)
    vdir = output_paths.verse_dir(2, 47)
    vdir.mkdir(parents=True)

    tv = {
        "variants": [
            {"id": "self-awareness", "angle": "Self-Awareness", "fidelity": {"vetoed": False},
             "scores": {"rankScore": 8.0}, "angleFit": {"verseFit": 4, "reason": "fits"},
             "judgements": {"fidelity": {"scores": {"meaning_adherence": 4}}, "redTeam": {"refuted": []}},
             "repairRound": 0},
            {"id": "teaching-devotion", "angle": "Teaching/Devotion", "fidelity": {"vetoed": False},
             "scores": {"rankScore": 2.0}, "angleFit": {"verseFit": 4, "reason": "fits too"},
             "judgements": {"fidelity": {"scores": {"meaning_adherence": 3}}, "redTeam": {"refuted": []}},
             "repairRound": 0},
        ]
    }
    (vdir / "text-variants.json").write_text(json.dumps(tv))

    for angle, hook in [("self-awareness", "You finished the thing. Then asked if it counted."),
                       ("teaching-devotion", "Nobody talks about this part of the verse.")]:
        adir = output_paths.angle_dir(2, 47, angle)
        adir.mkdir(parents=True)
        angle_json = {
            "_id": "BG2.47", "chapter": 2, "verse": 47, "angle": "Self-Awareness" if angle == "self-awareness" else "Teaching/Devotion",
            "hookQuestion": hook, "hookType": "open_question" if angle == "self-awareness" else "nobody_talks",
            "hookStrategy": "mirror", "verseMode": "teaching", "reelStructure": "Teaching",
            "reelFlow": [{"type": "hook"}, {"type": "english"}, {"type": "applyToday"}],
            "estimatedDuration": "20s", "lockedMeaning": {"status": "locked"},
            "_visualStyle": "minimal", "_krishnaTradition": "South Indian",
            "instagram": {"cta": "Share this with someone who's overthinking.", "ctaIntent": "share",
                         "hashtagSet": "karma", "pinnedCommentType": "verse_specific"},
        }
        (adir / "gita_verse.json").write_text(json.dumps(angle_json))
        (adir / "qa-certificate.json").write_text(json.dumps({
            "verseRef": "BG2.47", "angle": angle, "renderedFieldsHash": f"hash-{angle}",
            "checks": {"budgets": "pass"}, "certifiedAt": "2026-11-02T00:00:00",
        }))
        (adir / "image-qa.json").write_text(json.dumps({"images": [{"verdict": "pass"}, {"verdict": "pass"}]}))
    (vdir / "render-qa.json").write_text(json.dumps({"angles": [
        {"angle": "self-awareness", "pass": True}, {"angle": "teaching-devotion", "pass": True}]}))
    return vdir


def test_build_manifest_basic_fields(verse_tree):
    from publish.manifest import build_manifest
    m = build_manifest(2, 47, "self-awareness", slot="06:00")
    assert m["schema"] == "post-manifest/1"
    assert m["verse"] == "BG2.47" and m["chapter"] == 2
    assert m["variantId"] == "self-awareness"
    assert m["mediaId"] is None and m["postedAt"] is None


def test_build_manifest_famous_and_hazard_are_computed_not_read(verse_tree):
    """Regression: these two fields were being read from keys that were never written anywhere
    (always False). BG 2.47 is both famous (classify_hook_type.FAMOUS_VERSES) and a hazard verse
    (scripts/data/hazard-verses.json)."""
    from publish.manifest import build_manifest
    m = build_manifest(2, 47, "self-awareness", slot="06:00")
    assert m["famous"] is True
    assert m["hazard"] is True


def test_build_manifest_cta_intent_is_not_the_cta_text(verse_tree):
    """Regression: manifest.choices.cta.intent used to just repeat choices.cta.text."""
    from publish.manifest import build_manifest
    m = build_manifest(2, 47, "self-awareness", slot="06:00")
    assert m["choices"]["cta"]["intent"] == "share"
    assert m["choices"]["cta"]["text"] == "Share this with someone who's overthinking."
    assert m["choices"]["cta"]["intent"] != m["choices"]["cta"]["text"]


def test_build_manifest_hook_family_grouping(verse_tree):
    from publish.manifest import build_manifest
    a = build_manifest(2, 47, "self-awareness", slot="06:00")
    b = build_manifest(2, 47, "teaching-devotion", slot="19:00")
    assert a["choices"]["hookType"] == "open_question" and a["choices"]["hookFamily"] == "question"
    assert b["choices"]["hookType"] == "nobody_talks" and b["choices"]["hookFamily"] == "authority"


def test_build_manifest_rank_pct_is_within_verse_percentile(verse_tree):
    """Fixes B6: rankScore can't be compared across verses; rankPct (0..1, 1=best OF THIS VERSE) can."""
    from publish.manifest import build_manifest
    best = build_manifest(2, 47, "self-awareness", slot="06:00")      # rankScore 8.0, higher
    worst = build_manifest(2, 47, "teaching-devotion", slot="19:00")  # rankScore 2.0, lower
    assert best["qa"]["rankPct"] == 1.0
    assert worst["qa"]["rankPct"] == 0.0


def test_build_manifest_visual_choices_recorded(verse_tree):
    """Fixes B8: visual style / Krishna tradition used to exist only in a log line."""
    from publish.manifest import build_manifest
    m = build_manifest(2, 47, "self-awareness", slot="06:00")
    assert m["choices"]["visualStyle"] == "minimal"
    assert m["choices"]["krishnaTradition"] == "South Indian"


def test_build_manifest_missing_certificate_raises(verse_tree):
    from publish.manifest import ManifestError, build_manifest
    (verse_tree / "self-awareness" / "qa-certificate.json").unlink()
    with pytest.raises(ManifestError, match="qa-certificate"):
        build_manifest(2, 47, "self-awareness", slot="06:00")


def test_manifest_schema_validates(verse_tree):
    from publish.manifest import build_manifest, validate_manifest
    m = build_manifest(2, 47, "self-awareness", slot="06:00")
    validate_manifest(m)  # must not raise
