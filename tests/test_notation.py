"""One way of writing texts, chord symbols and +/o signs (M19)."""

import copy

import pytest

from musescore_bridge import layout, server
from musescore_bridge import notation as N
from musescore_bridge.chords import parse_chord

CFG = layout.load_config()


@pytest.mark.parametrize("old, new", [
    ("harmon.", "Harmon"), ("Harmon mute", "Harmon"), ("to harmon mute", "To Harmon"), ("plunger + growl", "Plunger + growl"),
    ("Straight 8ths", "Straight 8ths"), ("straight mute", "Straight"), ("mute out", "Open"), ("open", "Open"),
    ("to latin", "To Latin"), ("a tempo", "a tempo"), ("w/ brushes", "w/ brushes"), ("Rall. to 4/4", "rall. to 4/4"),
    ("Rallentando", "Rallentando"), ("Comp. in 2", "Comp in 2"), ("1st time only", "1st time only"),
    ("med. swing<br/>brushes", "Med. swing<br/>Brushes"), ("<b>fill</b>......", "<b>Fill</b>......"),
    ("congas<br/>3<sup>rd</sup> &amp; 4<sup>th</sup> time", "Congas<br/>3<sup>rd</sup> &amp; 4<sup>th</sup> time"),
    ("<sym>metNoteQuarterUp</sym> = latin", "<sym>metNoteQuarterUp</sym> = Latin"),
])
def test_spell(old, new):
    assert N.spell(old, CFG["texts"]) == new
    assert N.spell(new, CFG["texts"]) == new


def test_most_frequent_form_wins_and_length_dots_stay():
    assert N.spell_all(["tacet 3&amp;4", "tacet 3 &amp; 4", "Tacet 3 &amp; 4", "fill.....", "fill", "tacet 3"], CFG["texts"]) == [
        "Tacet 3 &amp; 4", "Tacet 3 &amp; 4", "Tacet 3 &amp; 4", "Fill.....", "Fill", "Tacet 3"]


@pytest.mark.parametrize("old, new", [
    ("Cm7(b5)", "C07"), ("Cmin7(b5)", "C07"), ("D-7b5", "D07"), ("Eø", "E07"), ("Eø7", "E07"), ("Bbm7b5/Ab", "Bb07/Ab"),
    ("Cdim7", "Co7"), ("Cdim", "Co"), ("C°7/Eb", "Co7/Eb"), ("Cm7", "C-7"), ("Am", "A-"), ("F#min9/E", "F#-9/E"), ("C-6", "C-6"), ("Cmaj7", "C^"),
    ("Cmaj9", "C^9"), ("CMaj7(#11)/E", "C^(#11)/E"), ("Cma13", "C^13"), ("CM7", "C^"), ("CΔ", "C^"), ("CΔ7", "C^"),
    ("C^7", "C^"), ("CΔ(#11)", "C^(#11)"), ("Cmaj", "Cmaj"), ("Cm(maj7)", "C-(maj7)"), ("C6/9", "C6/9"),
    ("Cm7(b5,b9)", "C-7(b9b5)"), ("C7(#9,b13)", "C7(b13#9)"), ("C7b9,b13", "C7(b13b9)"),
    ("C7(b9#9#11b13)", "C7(b13#11#9b9)"), ("C13(b9,#11)/E", "C13(#11b9)/E"), ("C7(#5,b9)", "C7(b9#5)"),
    ("C7(b9,13)", "C7(13b9)"), ("C7(b9)", "C7(b9)"), ("Gsus4b9", "Gsus4(b9)"), ("G7b9sus4", "G7sus4(b9)"),
    ("C7b9", "C7(b9)"), ("C13#11", "C13(#11)"), ("C7#9(b13)", "C7(b13#9)"), ("C7#5b9", "C7#5(b9)"), ("C7b9/E", "C7(b9)/E"),
    ("C7alt", "C7alt"), ("Bb13sus", "Bb13sus"), ("C7(b9)(#11)", "C7(#11b9)"), ("Cadd9", "Cadd9"), ("C6,9", "C6,9"), ("G7(b5)", "G7(b5)"), ("N.C.", "N.C."), ("", ""),
])
def test_respell_chord_keeps_its_meaning(old, new):
    assert N.respell_chord(old, CFG["chords"]) == new
    assert N.respell_chord(new, CFG["chords"]) == new
    if old:
        a, b = parse_chord(old), parse_chord(new)
        assert {**a, "raw": 0, "alterations": sorted(a.get("alterations", []))} == {
            **b, "raw": 0, "alterations": sorted(b.get("alterations", []))}


def test_sus_with_alterations_is_not_stacked():
    assert [N.unstacked(c) for c in ("Gsus4(b9)", "G7sus4", "C7(b9)")] == [True, False, False]
    c = content()
    c["harmonies"] = [{"tick": 0, "staff": 0, "text": "Gsus4(b9)", "visible": True, "unstacked": False},
                      {"tick": 1920, "staff": 0, "text": "Gsus4(b9)", "visible": True, "unstacked": True}]
    assert [(h["tick"], h["new_text"], h["unstack"]) for h in N.plan(c, CFG)["chords"]] == [(0, "Gsus4(b9)", True)]


def test_alterations_left_alone_when_asked():
    assert N.respell_chord("G7b9sus4", {**CFG["chords"], "parenthesize_alterations": False}) == "G7b9sus4"


def test_lowest_alteration_first_when_not_stacked():
    assert N.respell_chord("C7(b13,#9,b9)", {}) == "C7(b9#9b13)"


def test_minor_chords():
    dash = CFG["chords"]
    assert N.respell_chord("Cm7", {**dash, "minor": None}) == "Cm7"
    assert [N.respell_chord(c, dash) for c in ("Cm7", "Cmin9", "C-6", "Cmaj7", "Cma7", "Cm7b5")] == [
        "C-7", "C-9", "C-6", "C^", "C^", "C07"]


def content(tr=0):
    staves = [{"index": 0, "part_name": "Trumpet", "instrument_id": "trumpet", "staff_in_part": 0, "staves_in_part": 1,
               "transposition": {"diatonic": 0, "chromatic": 0}}]
    return {"concert_pitch": True, "staves": staves, "marks": [], "texts": [], "rehearsal_marks": [], "rests": [],
            "bars": [{"index": i, "number": i + 1, "tick": i * 1920, "len": 1920, "irregular": False, "barline": "NORMAL",
                      "timesig": {"n": 4, "d": 4}, "break_mmr": False, "breaks": [],
                      "staves": [{"notes": 4, "slashes": 0, "rests": 0, "repeats": 0}]} for i in range(2)],
            "harmonies": [{"tick": 0, "staff": 0, "text": "Cm7b5", "visible": True}],
            "wording": [{"tick": 0, "staff": 0, "kind": "technique", "text": "harmon.", "visible": True},
                        {"tick": 1920, "staff": 0, "kind": "staff", "text": "hidden", "visible": False}],
            "mute_stacks": [{"tick": 0, "staff": 0, "track": 0, "signs": ["+", "o"]},
                            {"tick": 1920, "staff": 0, "track": 0, "signs": ["o", "+"]}], "mute_pairs": []}


def test_plan_and_report():
    c = content()
    plan = N.plan(c, CFG)
    assert plan["texts"] == [{"staff": 0, "tick": 0, "kind": "technique", "text": "harmon.", "new_text": "Harmon"}]
    assert [s["new_text"] for s in plan["signs"]] == ["+/o", "o/+"]
    assert [(r["was"], r["now"], r["measures"]) for r in layout.notation_changes(c, plan)] == [
        ("harmon.", "Harmon", "1"), ("Cm7b5", "C07", "1"), ("o over +", "+/o", "1"), ("+ over o", "o/+", "2")]


def test_one_order_for_all_the_signs():
    c = content()
    c["mute_pairs"] = [{"tick": 960, "staff": 0, "track": 0, "text": t} for t in ("o/+", "+/o", "o/+/o")]
    plan = N.plan(c, CFG, "+/o")["signs"]
    assert [(s.get("text"), s["new_text"]) for s in plan] == [(None, "+/o"), (None, "+/o"), ("o/+", "+/o")]
    assert [s["new_text"] for s in N.plan(c, CFG)["signs"]] == ["+/o", "o/+"]
    assert {s[2] for s in N.signs(c, "+/o")} == {"+/o", "o/+/o"}
    assert ("o/+", "+/o") in [(r["was"], r["now"]) for r in layout.notation_changes(c, N.plan(c, CFG, "+/o"))]


class Plugin:
    def __init__(self, part_root="C"):
        self.main, self.part_root, self.calls = content(), part_root, 0

    async def call(self, command, params=None, timeout=None):
        assert command == "unifyNotation"
        self.calls += 1
        c = self.main
        c["harmonies"][0]["text"] = params["chords"][0]["new_text"]
        c["wording"][0]["text"] = params["texts"][0]["new_text"]
        c["mute_pairs"] = [{"tick": s["tick"], "staff": s["staff"], "text": s["new_text"]} for s in params["signs"]]
        c["mute_stacks"] = []

    async def layout(self, parts, main_required=False):
        part = copy.deepcopy(self.main)
        if self.calls:
            part["harmonies"][0]["text"] = self.part_root + "07"
        return {"main": copy.deepcopy(self.main), "division": 480, "part_titles": ["Trumpet"],
                "parts": [{"title": "Trumpet", "content": part, "player_texts": []}]}


async def test_tool(monkeypatch):
    p = Plugin()
    monkeypatch.setattr(server, "_call", p.call)
    monkeypatch.setattr(server, "_part_layout", p.layout)
    out = await server.unify_notation()
    assert out["verified"] and len(out["changed"]) == 4
    assert (await server.unify_notation())["changed"] == [] and p.calls == 1


async def test_tool_sees_a_wrong_root_in_a_part(monkeypatch):
    p = Plugin(part_root="D")
    monkeypatch.setattr(server, "_call", p.call)
    monkeypatch.setattr(server, "_part_layout", p.layout)
    out = await server.unify_notation()
    assert not out["verified"] and "differ between" in str(out["mismatches"])


def test_saxophone_is_shortened_in_the_part_names():
    parts = [{"title": "S", "name_text": "Saxophone Soprano"}, {"title": "A", "name_text": "Alto Sax 1"}, {"title": "X"}]
    out = N.name_changes(parts, CFG)
    assert [(n["part"], n["new_text"]) for n in out] == [("S", "Sax. Soprano")]
    assert N.name_changes([{"title": "S", "name_text": "Sax. Soprano"}], CFG) == []
    assert N.name_changes([{"title": "T", "name_text": "<b>tenor saxophone</b>"}], CFG)[0]["new_text"] == "<b>tenor Sax.</b>"
