"""Personal preferences laid over config/layout.yaml (M38)."""

import asyncio

import pytest

from musescore_bridge import layout as L
from musescore_bridge import notation, preferences, server


def test_no_file_means_the_defaults():
    assert preferences.load() == {}
    assert L.load_config()["fonts"]["music"] == "Petaluma"  # config/layout.yaml


def test_saved_preferences_change_the_config_and_survive_a_reload():
    preferences.save({"fonts": "leland", "chord_style": "standard", "conductor_paper": "A4",
                      "conductor_chords": "piano", "style": " latin jazz "})
    cfg = L.load_config()
    assert cfg["fonts"]["music"] == "Leland" and cfg["fonts"]["text"] == "Edwin"
    assert cfg["fonts"]["stack_alterations"] is True  # untouched settings stay
    assert cfg["chords"]["minor"] == "m" and cfg["chords"]["parenthesize_alterations"] is True
    assert cfg["conductor"] == {**cfg["conductor"], "paper": "A4", "chords_on": ["piano|keyboard|organ"]}
    assert preferences.load()["style"] == "latin jazz"
    text = preferences.path().read_text(encoding="utf-8")
    assert text.startswith("# musescore-bridge preferences") and "fonts: leland" in text


def test_none_removes_a_setting_and_bad_values_are_refused():
    preferences.save({"fonts": "musejazz", "chord_style": "jazz"})
    assert preferences.save({"fonts": None}) == {"chord_style": "jazz"}
    with pytest.raises(ValueError, match="fonts"):
        preferences.save({"fonts": "comic"})
    assert preferences.load() == {"chord_style": "jazz"}  # nothing written
    assert preferences.check({"paper": "A3"}) == ["unknown settings: paper"]


def test_a_file_edited_by_hand_with_a_bad_value_is_ignored_and_reported():
    preferences.path().write_text("fonts: comic\nchord_style: standard\n", encoding="utf-8")
    cfg = L.load_config()
    assert cfg["fonts"]["music"] == "Petaluma" and cfg["chords"]["minor"] == "m"
    out = asyncio.run(server.get_preferences())
    assert out["set"] and out["problems"] == ["fonts: 'comic' is not one of petaluma, musejazz, leland"]


@pytest.mark.parametrize("style, given, now", [
    ("jazz", "Cmaj7", "C^"), ("jazz", "Cm7(b5)", "C07"), ("jazz", "Cdim7", "Co7"), ("jazz", "Cm9", "C-9"),
    ("standard", "C^", "Cmaj7"), ("standard", "CΔ9", "Cmaj9"), ("standard", "C-7", "Cm7"),
    ("standard", "C07", "Cm7(b5)"), ("standard", "Co7", "Cdim7"), ("standard", "G7b9", "G7(b9)"),
    ("as_typed", "C-7", "C-7"), ("as_typed", "CΔ", "CΔ"),
])
def test_chord_styles(style, given, now):
    cfg = preferences.apply_layout(L.load_config(), {"chord_style": style})
    assert notation.respell_chord(given, cfg["chords"]) == now


def test_the_target_style_reaches_the_arranging_rules():
    assert "Target style" not in server.arranging_rules_text()
    preferences.save({"style": "big band swing"})
    assert server.arranging_rules_text().rstrip().endswith("still apply.")
    assert "big band swing. Choose voicings" in server.arranging_rules_text()


def test_the_tools():
    out = asyncio.run(server.get_preferences())
    assert out["set"] is False and set(out["choices"]) == {"fonts", "chord_style", "conductor_chords", "conductor_paper"}
    assert out["in_effect"]["conductor"]["paper"] == "A3"
    saved = asyncio.run(server.set_preferences(chord_style="standard"))
    assert saved["saved"] == {"chord_style": "standard"}
    assert asyncio.run(server.get_preferences())["in_effect"]["chords"]["major"] == "maj"
    assert asyncio.run(server.set_preferences(clear=["chord_style"]))["saved"] == {}
    with pytest.raises(Exception, match="bad_preference"):
        asyncio.run(server.set_preferences(conductor_paper="A5"))
    with pytest.raises(Exception, match="nothing_to_set"):
        asyncio.run(server.set_preferences())
