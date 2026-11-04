import pytest
import verse_context as vc


def test_verse_id_canonical_and_parse():
    assert vc.verse_id(2, 47) == "BG2.47"
    assert vc.parse_verse_id("BG 2.47") == (2, 47)
    assert vc.parse_verse_id("bg2:47") == (2, 47)
    assert vc.normalize_verse_id("BG 11.32") == "BG11.32"
    with pytest.raises(ValueError):
        vc.parse_verse_id("chapter two")


@pytest.mark.parametrize("slok,attrib,first,last", [
    ("श्री भगवानुवाच\n\nअशोच्यानन्वशोचस्त्वं प्रज्ञावादांश्च भाषसे।\n\nगतासूनगतासूंश्च नानुशोचन्ति पण्डिताः।।2.11।।",
     "श्री भगवानुवाच", "अशोच्यानन्वशोचस्त्वं प्रज्ञावादांश्च भाषसे।", "गतासूनगतासूंश्च नानुशोचन्ति पण्डिताः॥"),
    ("अर्जुन उवाच |\nयोऽयं योगस्त्वया प्रोक्तः |\nएतस्याहं न पश्यामि ||६-३३||",
     "अर्जुन उवाच |", "योऽयं योगस्त्वया प्रोक्तः |", "एतस्याहं न पश्यामि॥"),
    ("सञ्जय उवाच।\nएवमुक्त्वा ततो राजन्।\nदर्शयामास पार्थाय॥11.9॥",
     "सञ्जय उवाच।", "एवमुक्त्वा ततो राजन्।", "दर्शयामास पार्थाय॥"),
    ("कर्मण्येवाधिकारस्ते मा फलेषु कदाचन।\n\nमा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि।।2.47।।",
     None, "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन।", "मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि॥"),
])
def test_split_sanskrit_handles_attribution_and_suffix(slok, attrib, first, last):
    a, lines = vc.split_sanskrit(slok)
    assert a == attrib
    assert lines[0] == first
    assert lines[-1] == last
    assert len(lines) == 2


def test_classify_speaker_roles_and_modes():
    k = vc.classify_speaker("श्रीभगवान्", "BG2.47")
    assert (k["speaker"], k["speakerRole"], k["verseMode"]) == ("Sri Krishna", "teacher", "teaching")
    a = vc.classify_speaker("अर्जुन", "BG6.34")
    assert (a["speakerRole"], a["verseMode"], a["answeredIn"]) == ("questioner", "question", "BG6.35")
    s = vc.classify_speaker("सञ्जय", "BG11.9")
    assert (s["speaker"], s["speakerRole"], s["verseMode"]) == ("Sanjaya", "narrator", "narration")
    # overrides: praise / resolution / lament
    assert vc.classify_speaker("अर्जुन", "BG11.20")["verseMode"] == "praise"
    assert vc.classify_speaker("अर्जुन", "BG18.73")["verseMode"] == "resolution"
    assert vc.classify_speaker("अर्जुन", "BG1.30")["verseMode"] == "lament"
    # Krishna spelled differently
    assert vc.classify_speaker("श्री भगवान", "BG3.3")["speaker"] == "Sri Krishna"


def test_unit_lookup():
    u = vc.unit_for("BG2.63")
    assert u["unit"] == ["BG2.62", "BG2.63"] and u["label"] == "2.62–63"
    assert vc.unit_for("BG 2.47")["unit"] == ["BG2.47"]
    assert vc.unit_last_verse("BG6.34") == (6, 35)


def test_compose_apply_today_is_derived():
    assert vc.compose_apply_today({"applyTodayContext": "Next time you X,", "applyTodayEmphasis": "Do Y."}) == "Next time you X, Do Y."
    assert vc.compose_apply_today({"applyToday": "legacy"}) == "legacy"
    assert vc.compose_apply_today({"applyTodayContext": "", "applyTodayEmphasis": "Only emphasis.", "applyToday": "stale"}) == "stale"


def test_assert_identity_mismatch_raises():
    with pytest.raises(vc.IdentityError):
        vc.assert_identity(2, 47, {"_id": "BG2.48", "chapter": 2, "verse": 48})
    with pytest.raises(vc.IdentityError):
        vc.assert_identity(2, 47, {"chapter": 2, "verse": 47})  # _id missing
    vc.assert_identity(2, 47, {"_id": "BG 2.47", "chapter": 2, "verse": 47})  # spelling tolerant
