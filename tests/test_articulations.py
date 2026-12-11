"""Articulations and fermatas: write planning, read formatting, verification (M7)."""

import pytest

from musescore_bridge.reading import articulation_names, format_passage
from musescore_bridge.writing import WriteError, plan_write, verify

D = 480
W = 4 * D
TRUMPET = {"index": 0, "transposition": {"diatonic": -1, "chromatic": -2}}


def measure(number, tick):
    return {"index": number, "number": number, "tick": tick, "len": W, "irregular": False, "timesig": {"n": 4, "d": 4}}


# chord_lines_writable: MuseScore 4.6 without parts, where falls etc. are written (D27).
SCORE = {"division": D, "measures": [measure(1, 0), measure(2, W)], "staves": [TRUMPET], "chord_lines_writable": True}


def plan(events):
    return plan_write(SCORE, 0, 1, 1, 1, events, {"events": []}, "fail_if_not_empty")


def test_articulations_and_fermata_planned():
    params, expected = plan([
        {"measure": 1, "offset": 0, "duration": "1/4", "pitches": ["Bb4"], "articulations": ["staccato", "accent"]},
        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["F4"], "articulations": "tenuto", "fermata": True},
    ])
    ev = params["events"]
    assert ev[0]["artics"] == ["articStaccatoAbove", "articAccentAbove"]
    held = next(e for e in ev if e["tick"] == 2 * D)
    assert held["artics"] == ["articTenutoAbove"] and held["fermata"] == "fermataAbove"
    rest = next(e for e in ev if e["tick"] == D)
    assert "artics" not in rest and "fermata" not in rest
    assert params["end_tick"] == W
    assert expected[0]["articulations"] == ["accent", "staccato"]  # read order
    assert expected[2]["articulations"] == ["tenuto"] and expected[2]["fermata"] is True
    assert expected[1]["articulations"] == [] and expected[1]["fermata"] is False


def test_fermata_on_a_rest_is_allowed():
    params, expected = plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": [], "fermata": True}])
    assert params["events"][0]["fermata"] == "fermataAbove"


@pytest.mark.parametrize("ev", [
    {"pitches": ["Bb4"], "articulations": ["accent", "marcato"]},
    {"pitches": ["Bb4"], "articulations": ["staccato", "staccatissimo"]},
    {"pitches": ["Bb4"], "articulations": ["accent", "accent"]},
    {"pitches": ["Bb4"], "articulations": ["bend"]},
    {"pitches": ["Bb4"], "articulations": {"accent": True}},
    {"pitches": [], "articulations": ["accent"]},
    {"pitches": ["Bb4"], "fermata": "long"},
])
def test_bad_articulations_refused(ev):
    with pytest.raises(WriteError):
        plan([{"measure": 1, "offset": 0, "duration": "1", **ev}])


def test_articulation_names_split_combined_and_flag_unknown():
    warnings = []
    names = articulation_names([{"sym": "articAccentStaccatoBelow"}, {"sym": "articTenutoAbove"},
                                {"sym": None, "name": "Doit"}], "m.1", warnings)
    assert names == ["accent", "tenuto", "staccato", "other: Doit"]
    assert warnings and "Doit" in warnings[0]


def test_format_passage_articulations_and_fermatas():
    raw = {
        "division": D,
        "staff": {"index": 0, "part_name": "Trumpet", "transposition": {"diatonic": -1, "chromatic": -2}},
        "measures": [measure(1, 0)],
        "voices": [{"voice": 1, "events": [
            {"tick": 0, "duration": {"n": 1, "d": 2}, "kind": "chord",
             "notes": [{"pitch": 70, "tpc1": 12, "tpc2": 14, "tie_back": False, "tie_forward": False}],
             "artics": [{"sym": "articMarcatoAbove", "name": "Marcato"}]},
            {"tick": 2 * D, "duration": {"n": 1, "d": 2}, "kind": "rest"},
        ]}],
        "harmonies": [],
        "fermatas": [{"tick": 2 * D, "track": 0, "sym": "fermataAbove"},
                     {"tick": 0, "track": 0, "sym": "fermataLongBelow"},
                     {"tick": D, "track": 0, "sym": "fermataAbove"}],
    }
    out = format_passage(raw)
    first, rest = out["events"]
    assert first["articulations"] == ["marcato"] and first["fermata"] == "long"
    assert rest["fermata"] is True and "articulations" not in rest
    assert any("fermata" in w for w in out["warnings"])  # the one at a tick with no event


def test_verify_articulations_and_fermata():
    _, expected = plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": ["Bb4"],
                         "articulations": ["accent"], "fermata": True}])
    good = {"events": [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["Bb4"], "tied_to_next": False,
                        "articulations": ["accent"], "fermata": True, "voice": 1}]}
    assert verify(expected, good, 1) == []
    bad = {"events": [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["Bb4"], "tied_to_next": False,
                       "voice": 1}]}
    problems = verify(expected, bad, 1)
    assert any("articulations" in p for p in problems) and any("fermata" in p for p in problems)


# ── Falls, doits, plops, scoops (M8) ────────────────────────────────


def test_chord_lines_planned_next_to_accents():
    params, expected = plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": ["Bb4"],
                              "articulations": ["fall", "accent", "scoop"]}])
    ev = params["events"][0]
    assert ev["artics"] == ["articAccentAbove"]
    assert ev["lines"] == [{"type": 1, "straight": False, "wavy": False},
                           {"type": 4, "straight": False, "wavy": False}]
    assert expected[0]["articulations"] == ["scoop", "accent", "fall"]  # read order: in, on, out


def test_straight_and_rough_variants():
    params, _ = plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": ["Bb4"],
                       "articulations": ["slide out up (rough)", "slide in above"]}])
    assert params["events"][0]["lines"] == [{"type": 2, "straight": True, "wavy": True},
                                            {"type": 3, "straight": True, "wavy": False}]
    assert "artics" not in params["events"][0]


@pytest.mark.parametrize("names", [["fall", "doit"], ["plop", "scoop"], ["slide out down", "fall"]])
def test_two_lines_on_the_same_side_refused(names):
    with pytest.raises(WriteError) as e:
        plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": ["Bb4"], "articulations": names}])
    assert "only one line" in str(e.value)


def test_chord_line_on_a_rest_refused():
    with pytest.raises(WriteError):
        plan([{"measure": 1, "offset": 0, "duration": "1", "pitches": [], "articulations": ["fall"]}])


def test_chord_lines_read():
    warnings = []
    names = articulation_names([{"sym": "articStaccatoAbove"}], "m.1", warnings,
                               [{"type": 2, "straight": False, "wavy": False},
                                {"type": 3, "straight": True, "wavy": True}])
    assert names == ["slide in above (rough)", "staccato", "doit"] and warnings == []
    # Wavy without straight doesn't exist in MuseScore's names: read as the curved one.
    assert articulation_names([], "m.1", warnings, [{"type": 1, "straight": False, "wavy": True}]) == ["fall"]
    names = articulation_names([], "m.1", warnings, [{"type": 9, "straight": False, "wavy": False}])
    assert names[0].startswith("other") and warnings


def test_format_passage_reads_chord_lines():
    raw = {
        "division": D,
        "staff": {"index": 0, "part_name": "Trumpet", "transposition": {"diatonic": -1, "chromatic": -2}},
        "measures": [measure(1, 0)],
        "voices": [{"voice": 1, "events": [
            {"tick": 0, "duration": {"n": 1, "d": 1}, "kind": "chord",
             "notes": [{"pitch": 70, "tpc1": 12, "tpc2": 14, "tie_back": False, "tie_forward": False}],
             "lines": [{"type": 1, "straight": False, "wavy": False}]},
        ]}],
        "harmonies": [],
    }
    assert format_passage(raw)["events"][0]["articulations"] == ["fall"]
