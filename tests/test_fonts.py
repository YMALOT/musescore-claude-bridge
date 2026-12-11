"""Fonts of the score and its parts (M19): what to write, what differs, what is missing; the tool's guards."""

import copy

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import fonts as F
from musescore_bridge import layout, server

PETALUMA = {"music": "Petaluma", "music_text": "Petaluma Text", "text": "Petaluma Script", "chords": "Petaluma Script"}
JAZZ = {"music": "MuseJazz", "music_text": F.JAZZ, "text": F.JAZZ, "chords": F.JAZZ}


def raw(cfg, installed=tuple(PETALUMA.values())):
    values = dict(F.wanted(cfg))
    return {"installed": list(installed), "scores": [
        {"title": t, "values": dict(values), "own_fonts": 0} for t in (None, "Trumpet")]}


def test_default_config_is_petaluma():
    assert layout.load_config()["fonts"] == {**PETALUMA, "music_text": "Bandstand Text", "stack_alterations": True,
                                             "offset_bass": True}


def test_alterations_are_stacked_unless_the_config_says_no():
    assert dict(F.wanted(PETALUMA))["verticallyStackModifiers"] is True
    assert dict(F.wanted({**PETALUMA, "stack_alterations": False}))["verticallyStackModifiers"] is False
    assert F.missing(raw(JAZZ), {**PETALUMA, "stack_alterations": True}) == []


def test_chord_style_is_written_between_the_two_styles_that_reload_chord_fonts():
    for cfg in (PETALUMA, JAZZ):
        keys = [k for k, _ in F.wanted(cfg)]
        assert keys.index("musicalTextFont") < keys.index("chordStyle") < keys.index("chordDescriptionFile")
        assert len(keys) == len(set(keys))


def test_chord_style_follows_the_chord_font():
    std, jazz = dict(F.wanted(PETALUMA)), dict(F.wanted(JAZZ))
    assert (std["chordStyle"], std["chordDescriptionFile"]) == (0, "chords_std.xml")
    assert (jazz["chordStyle"], jazz["chordDescriptionFile"]) == (1, "chords_jazz.xml")


def test_differences():
    assert F.differences(raw(PETALUMA), PETALUMA) == []
    r = raw(PETALUMA)
    r["scores"][0]["values"]["titleFontFace"] = "Edwin"
    r["scores"][0]["values"]["whammyBarFontFace"] = None  # no such style in 4.6
    r["scores"][1]["own_fonts"] = 2
    assert F.differences(r, PETALUMA) == [
        {"score": "main score", "styles": {"titleFontFace": "Edwin"}, "texts_with_their_own_font": 0},
        {"score": "Trumpet", "styles": {}, "texts_with_their_own_font": 2}]


def test_missing():
    assert F.missing(raw(JAZZ), PETALUMA) == []
    assert F.missing(raw(JAZZ, ["Petaluma", "Petaluma Text"]), PETALUMA) == ["Petaluma Script"]


class Plugin:
    """getFonts / setFonts on a fake score; `breaks`: setFonts also changes the music."""

    def __init__(self, start, breaks=False):
        self.fonts, self.breaks, self.written = start, breaks, 0
        self.content = {"bars": [1], "harmonies": [], "marks": [], "rehearsal_marks": [],
                        "texts": [{"tick": 0, "text": '<font face="Edwin"/>Solo'}]}

    async def call(self, command, params=None, timeout=None):
        if command == "setFonts":
            assert timeout and timeout > 60
            self.written += 1
            for s in self.fonts["scores"]:
                s["values"].update(dict(params["values"]))
            self.content["texts"][0]["text"] = '<font face="Petaluma Script"/>Solo'
            if self.breaks:
                self.content["bars"] = [2]
        return copy.deepcopy(self.fonts)

    async def layout(self, parts, main_required=False):
        assert main_required
        return copy.deepcopy({"main": self.content, "parts": [{"content": self.content}]})


def use(monkeypatch, plugin):
    monkeypatch.setattr(layout, "load_config", lambda: {"fonts": PETALUMA})
    monkeypatch.setattr(server, "_call", plugin.call)
    monkeypatch.setattr(server, "_part_layout", plugin.layout)
    return server.use_fonts()


async def test_tool_writes_once_and_verifies(monkeypatch):
    p = Plugin(raw(JAZZ))
    out = await use(monkeypatch, p)
    assert out["verified"] and [c["score"] for c in out["changed"]] == ["main score", "Trumpet"] and "undo" in out
    out = await use(monkeypatch, p)
    assert out["verified"] and out["changed"] == [] and "undo" not in out and p.written == 1


async def test_tool_refuses_a_missing_font(monkeypatch):
    p = Plugin(raw(JAZZ, ["Petaluma", "Petaluma Text"]))
    with pytest.raises(ToolError, match="font_missing.*Petaluma Script"):
        await use(monkeypatch, p)
    assert p.written == 0


async def test_tool_reports_any_other_change(monkeypatch):
    out = await use(monkeypatch, Plugin(raw(JAZZ), breaks=True))
    assert not out["verified"] and out["mismatches"]


def test_bandstand_text_is_renamed_and_has_the_signs_chord_symbols_use():
    ttlib = pytest.importorskip("fontTools.ttLib")
    font = ttlib.TTFont(layout.DEFAULT_CONFIG_DIR.parent / "fonts" / "BandstandText.otf")
    names = {n.nameID: str(n) for n in font["name"].names}
    assert names[1] == "Bandstand Text" and "Petaluma" not in names[4] + names[6]
    assert "SIL Open Font License" in names[13]
    assert {0xE870, 0xE871, 0xE874, 0xED60, 0xED62} <= set(font.getBestCmap())
    assert font["hmtx"][font.getBestCmap()[0xE871]][0] == 754  # 377 in Petaluma Text
