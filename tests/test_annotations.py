"""Chord-symbol and dynamics write planning, read-back formatting and verification (M6)."""

import pytest

from musescore_bridge.annotations import (
    dynamic_xml,
    plan_chord_symbols,
    plan_dynamics,
    verify_chord_symbols,
    verify_dynamics,
)
from musescore_bridge.reading import dynamic_name, format_passage
from musescore_bridge.writing import WriteError

D = 480
W = 4 * D
TRUMPET = {"index": 0, "long_name": "Trumpet", "transposition": {"diatonic": -1, "chromatic": -2}}
PIANO = {"index": 1, "long_name": "Piano", "transposition": {"diatonic": 0, "chromatic": 0}}


def measure(number, tick, len_=W, irregular=False):
    return {"index": number, "number": number, "tick": tick, "len": len_, "irregular": irregular,
            "timesig": {"n": 4, "d": 4}}


MEASURES = [measure(0, 0, D, irregular=True), measure(1, D), measure(2, D + W), measure(3, D + 2 * W)]


def score(concert_pitch=True):
    return {"division": D, "concert_pitch": concert_pitch, "measures": MEASURES, "staves": [TRUMPET, PIANO]}


# ── Dynamics text and names ─────────────────────────────────────────


def test_dynamic_xml_matches_musescore_table():
    # 4.6.5 dom/dynamic.cpp DYN_LIST
    assert dynamic_xml("mf") == "<sym>dynamicMezzo</sym><sym>dynamicForte</sym>"
    assert dynamic_xml("sffz") == "<sym>dynamicSforzando</sym><sym>dynamicForte</sym><sym>dynamicForte</sym><sym>dynamicZ</sym>"
    assert dynamic_xml("rfz") == "<sym>dynamicRinforzando</sym><sym>dynamicForte</sym><sym>dynamicZ</sym>"


@pytest.mark.parametrize("dtype,text,name", [
    (8, None, "mf"), (6, None, "p"), (3, None, "pppp"), (18, None, "sfz"), (25, None, "rfz"), (27, None, "fz"),
    (0, "<sym>dynamicPiano</sym><sym>dynamicPiano</sym>", "pp"),  # type OTHER: from the symbols
    (0, "subito p", "subito p"),
])
def test_dynamic_name(dtype, text, name):
    assert dynamic_name(dtype, text) == name


# ── Chord symbols ───────────────────────────────────────────────────


def test_chord_symbols_concert_pitch_on_sent_as_is():
    params, expected, warnings = plan_chord_symbols(
        score(True), 0, 1, 2, [{"measure": 2, "offset": "1/2", "text": "Gm11"}, {"measure": 1, "offset": 0, "text": "Bbmaj9(#11)"}])
    assert params["symbols"] == [{"tick": D, "text": "Bbmaj9(#11)"}, {"tick": D + W + 2 * D, "text": "Gm11"}]
    assert params["start_tick"] == D and params["end_tick"] == D + 2 * W and params["mode"] == "merge"
    assert expected[0] == {"measure": 1, "offset": "0", "text": "Bbmaj9(#11)"}
    assert expected[1] == {"measure": 2, "offset": "1/2", "text": "Gm11"}
    assert warnings == []


def test_chord_symbols_written_pitch_on_transposing_staff_when_concert_off():
    params, expected, warnings = plan_chord_symbols(score(False), 0, 1, 1, [{"measure": 1, "text": "Bbmaj7/D"}])
    assert params["symbols"][0]["text"] == "Cmaj7/E"
    assert expected[0]["text"] == "Bbmaj7/D"  # reported in concert
    assert warnings and "written pitch" in warnings[0]


def test_chord_symbols_not_transposed_on_piano_or_for_nc():
    params, _, _ = plan_chord_symbols(score(False), 1, 1, 1, [{"measure": 1, "text": "Bbmaj7"}])
    assert params["symbols"][0]["text"] == "Bbmaj7"
    params, _, _ = plan_chord_symbols(score(False), 0, 1, 1, [{"measure": 1, "text": "N.C."}])
    assert params["symbols"][0]["text"] == "N.C."


def test_chord_symbols_play_flag():
    params, expected, _ = plan_chord_symbols(score(), 1, 1, 1, [{"measure": 1, "text": "C7"},
                                                               {"measure": 1, "offset": "1/2", "text": "F7", "play": True}], play=False)
    assert [s.get("play") for s in params["symbols"]] == [False, True]
    assert [e.get("play") for e in expected] == [False, True]


@pytest.mark.parametrize("symbols,mode,code", [
    ([{"measure": 1, "text": "Hmaj7"}], "merge", "bad_symbol"),          # no root
    ([{"measure": 1, "text": "Cfoo"}], "merge", "bad_symbol"),           # unparsed suffix
    ([{"measure": 1, "text": ""}], "merge", "bad_symbol"),
    ([{"measure": 3, "text": "C7"}], "merge", "bad_position"),           # outside 1..2
    ([{"measure": 1, "offset": "1", "text": "C7"}], "merge", "bad_position"),  # on the barline
    ([{"measure": 1, "text": "C7"}, {"measure": 1, "offset": 0, "text": "F7"}], "merge", "bad_symbol"),
    ([], "merge", "bad_request"),
    ([{"measure": 1, "text": "C7"}], "overwrite", "bad_mode"),
])
def test_chord_symbols_refused(symbols, mode, code):
    with pytest.raises(WriteError) as e:
        plan_chord_symbols(score(), 1, 1, 2, symbols, mode)
    assert e.value.code == code


def test_chord_symbols_empty_replace_clears():
    params, expected, _ = plan_chord_symbols(score(), 1, 1, 2, [], "replace")
    assert params["symbols"] == [] and expected == []


def readback_symbols(*items):
    return {"chord_symbols": [{"measure": m, "offset": o, "text": t, "staves": st, **extra}
                              for m, o, t, st, extra in items]}


def test_verify_chord_symbols():
    expected = [{"measure": 1, "offset": "0", "text": "Bbmaj9(#11)"}]
    ok = readback_symbols((1, "0", "Bbmaj9(#11)", [1], {}), (1, "1/2", "C7", [0], {}))
    written, problems = verify_chord_symbols(expected, ok, 1, "replace")
    assert problems == [] and written == [{"measure": 1, "offset": "0", "text": "Bbmaj9(#11)"}]
    # Same chord, other spelling of the suffix: accepted.
    _, problems = verify_chord_symbols(expected, readback_symbols((1, "0", "Bbmaj9#11", [1], {})), 1, "merge")
    assert problems == []
    _, problems = verify_chord_symbols(expected, readback_symbols((1, "0", "Bbmaj7", [1], {})), 1, "merge")
    assert problems and "expected" in problems[0]
    _, problems = verify_chord_symbols(expected, readback_symbols(), 1, "merge")
    assert problems and "no chord symbol" in problems[0]


def test_verify_chord_symbols_replace_leftovers_and_play():
    expected = [{"measure": 1, "offset": "0", "text": "C7", "play": False}]
    rb = readback_symbols((1, "0", "C7", [1], {}), (2, "0", "F7", [1], {}))
    _, problems = verify_chord_symbols(expected, rb, 1, "replace")
    assert any("play" in p for p in problems)
    assert any("still there" in p for p in problems)
    _, problems = verify_chord_symbols(expected[:0], rb, 1, "merge")
    assert problems == []


# ── Dynamics and hairpins ───────────────────────────────────────────


def test_plan_dynamics():
    params, expected = plan_dynamics(score(), [0, 1], 1, 2, [
        {"measure": 1, "offset": 0, "dynamic": "p"},
        {"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 2, "end_offset": "1"},
        {"measure": 2, "offset": "1/4", "dynamic": "mf"},
    ])
    assert params["staves"] == [0, 1]
    assert params["dynamics"] == [
        {"tick": D, "type": "P", "text": "<sym>dynamicPiano</sym>"},
        {"tick": D + W + D, "type": "MF", "text": dynamic_xml("mf")},
    ]
    assert params["hairpins"] == [{"tick": D + 2 * D, "end_tick": D + 2 * W, "type": "cresc"}]
    assert {"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 2, "end_offset": "1"} in expected
    assert {"measure": 2, "offset": "1/4", "dynamic": "mf"} in expected


def test_hairpin_end_on_next_barline_is_normalized_to_closing_measure():
    _, expected = plan_dynamics(score(), [0], 1, 2, [
        {"measure": 1, "offset": 0, "hairpin": "dim", "end_measure": 2, "end_offset": 0}])
    assert expected == [{"measure": 1, "offset": "0", "hairpin": "dim", "end_measure": 1, "end_offset": "1"}]


@pytest.mark.parametrize("marks,staves,code", [
    ([{"measure": 1, "dynamic": "mezzo"}], [0], "bad_mark"),
    ([{"measure": 1, "dynamic": "p", "hairpin": "cresc"}], [0], "bad_mark"),
    ([{"measure": 1, "hairpin": "swell", "end_measure": 1, "end_offset": "1"}], [0], "bad_mark"),
    ([{"measure": 1, "hairpin": "cresc"}], [0], "bad_mark"),                                   # no end
    ([{"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 1, "end_offset": "1/4"}], [0], "bad_mark"),
    ([{"measure": 2, "hairpin": "cresc", "end_measure": 3, "end_offset": "1/2"}], [0], "bad_mark"),  # past the range
    ([{"measure": 1, "hairpin": "cresc", "end_measure": 1, "end_offset": "1"},
      {"measure": 1, "offset": "1/2", "hairpin": "dim", "end_measure": 2, "end_offset": "1"}], [0], "bad_mark"),  # overlap
    ([{"measure": 1, "dynamic": "p"}, {"measure": 1, "dynamic": "f"}], [0], "bad_mark"),
    ([{"measure": 1, "dynamic": "p"}], [], "bad_staff"),
    ([{"measure": 1, "dynamic": "p"}], [0, 0], "bad_staff"),
    ([{"measure": 1, "dynamic": "p"}], [5], "bad_staff"),
])
def test_plan_dynamics_refused(marks, staves, code):
    with pytest.raises(WriteError) as e:
        plan_dynamics(score(), staves, 1, 2, marks)
    assert e.value.code == code


def test_verify_dynamics():
    expected = [{"measure": 1, "offset": "0", "dynamic": "p"},
                {"measure": 1, "offset": "0", "hairpin": "cresc", "end_measure": 1, "end_offset": "1"}]
    rb = {"dynamics": [{"measure": 1, "offset": "0", "dynamic": "p"}, {"measure": 2, "offset": "0", "dynamic": "f"}],
          "hairpins": [{"measure": 1, "offset": "0", "hairpin": "cresc", "end_measure": 1, "end_offset": "1"}]}
    _, problems = verify_dynamics(expected, rb, "merge")
    assert problems == []
    _, problems = verify_dynamics(expected, rb, "replace")
    assert problems == ["m.2 offset 0: f still there after replace"]
    _, problems = verify_dynamics(expected, {"dynamics": [], "hairpins": []}, "merge")
    assert len(problems) == 2


# ── Read-back formatting ────────────────────────────────────────────


def test_format_passage_reports_dynamics_and_hairpins():
    raw = {
        "division": D, "concert_pitch": True,
        "staff": {"index": 0, "part_name": "Trumpet", "transposition": {"diatonic": -1, "chromatic": -2}},
        "measures": MEASURES[1:3],
        "voices": [{"voice": 1, "events": []}],
        "harmonies": [{"tick": D, "staff": 0, "text": "C7", "harmony_type": 0, "play": False}],
        "harmony_staves": {"0": {"transposition": {"diatonic": -1, "chromatic": -2}}},
        "dynamics": [{"tick": D + W, "track": 0, "dynamic_type": 9, "text": "<sym>dynamicForte</sym>"},
                     {"tick": D, "track": 1, "dynamic_type": 6, "text": "<sym>dynamicPiano</sym>"}],
        "hairpins": [{"tick": D + 2 * D, "end_tick": D + W, "type": 0, "track": 0,
                      "end_measure": {"number": 1, "tick": D}},
                     {"tick": D + W, "end_tick": D + W + D, "type": 3, "track": 0,
                      "end_measure": {"number": 2, "tick": D + W}}],
    }
    out = format_passage(raw)
    assert out["dynamics"] == [{"measure": 1, "offset": "0", "dynamic": "p", "voice": 2},
                               {"measure": 2, "offset": "0", "dynamic": "f"}]
    assert out["hairpins"] == [
        {"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 1, "end_offset": "1"},
        {"measure": 2, "offset": "0", "hairpin": "dim", "end_measure": 2, "end_offset": "1/4", "line": True},
    ]
    assert out["chord_symbols"][0]["play"] is False
    # The planner's expected marks and the formatter agree on the end convention.
    _, expected = plan_dynamics(score(), [0], 1, 2, [
        {"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 2, "end_offset": 0}])
    _, problems = verify_dynamics(expected, out, "merge")
    assert problems == []


def test_format_passage_without_m6_fields():
    # Replies from a 0.3 plugin (no dynamics/hairpins) still format.
    raw = {"division": D, "staff": {"index": 0, "part_name": "Piano", "transposition": {"diatonic": 0, "chromatic": 0}},
           "measures": MEASURES[1:2], "voices": [], "harmonies": []}
    out = format_passage(raw)
    assert out["dynamics"] == [] and out["hairpins"] == []
