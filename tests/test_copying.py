"""copy_passage planning (M13, DECISIONS.md D26): intervals, spelling,
event conversion, instrument mapping, range checks. No MuseScore needed."""

import pytest

from musescore_bridge.copying import (
    load_instrument_map, parse_interval, plan_copy, source_events, staff_instrument, transpose_pitch,
)
from musescore_bridge.validator import load_config
from musescore_bridge.writing import WriteError, plan_section

CFG = load_config()
IMAP = load_instrument_map()
D, W = 480, 1920


def staff(i, inst_id, name, dia=0, chrom=0):
    return {"index": i, "instrument_id": inst_id, "long_name": name, "part_name": name,
            "transposition": {"diatonic": dia, "chromatic": chrom}}


SCORE = {
    "division": D,
    "measures": [{"index": i, "number": i + 1, "tick": i * W, "len": W, "irregular": False} for i in range(4)],
    "staves": [
        staff(0, "alto-saxophone", "Alto Saxophone 1", -5, -9),
        staff(1, "tenor-saxophone", "Tenor Saxophone 1", -8, -14),
        staff(2, "baritone-saxophone", "Baritone Saxophone", -12, -21),
        staff(3, "bb-trumpet", "Trumpet in B♭ 1", -1, -2),
        staff(4, "bb-trumpet", "Trumpet in B♭ 2", -1, -2),
        staff(5, "trombone", "Trombone 4"),
        staff(6, "piano", "Piano"),
    ],
}


def ev(m, off, dur, pitches, **kw):
    return {"measure": m, "offset": off, "duration": dur, "pitches": pitches, "voice": 1, **kw}


@pytest.mark.parametrize("text,expected", [
    ("P1", (0, 0)), ("-P8", (-7, -12)), ("+P8", (7, 12)), ("M3", (2, 4)), ("-M6", (-5, -9)),
    ("m3", (2, 3)), ("+A4", (3, 6)), ("d5", (4, 6)), ("-P15", (-14, -24)), ("M9", (8, 14)),
    ("-A1", (0, -1)), ("-P1", (0, 0)),
])
def test_parse_interval(text, expected):
    assert parse_interval(text) == expected


@pytest.mark.parametrize("text", ["M4", "P3", "m5", "8", "up an octave", "d1", "P0", "-M23"])
def test_parse_interval_refuses(text):
    with pytest.raises(WriteError) as e:
        parse_interval(text)
    assert e.value.code == "bad_interval"


@pytest.mark.parametrize("pitch,interval,expected", [
    ("F#4", "M3", "A#4"), ("Bb4", "-P8", "Bb3"), ("Eb5", "-M6", "Gb4"), ("C5", "-M9", "Bb3"),
    ("B4", "m2", "C5"), ("C5", "A1", "C#5"), ("Db4", "-A1", "Dbb4"),
])
def test_transpose_keeps_spelling(pitch, interval, expected):
    w = []
    assert transpose_pitch(pitch, *parse_interval(interval), w, "x") == expected and not w


def test_triple_accidental_respelled_with_warning():
    w = []
    out = transpose_pitch("A##4", *parse_interval("A1"), w, "m.1")
    assert out == "B#4" and w  # A### -> B#


def test_instrument_mapping_with_staff_name_rules():
    staves = SCORE["staves"]
    assert staff_instrument(staves[0], IMAP) == "alto_sax"
    assert staff_instrument(staves[2], IMAP) == "baritone_sax"
    assert staff_instrument(staves[3], IMAP) == "lead_trumpet"   # trumpet 1
    assert staff_instrument(staves[4], IMAP) == "trumpet"
    assert staff_instrument(staves[5], IMAP) == "bass_trombone"  # trombone 4
    assert staff_instrument(staves[6], IMAP) is None
    assert staff_instrument(staff(9, "bb-trumpet", "Lead Trumpet"), IMAP) == "lead_trumpet"
    assert staff_instrument(staff(9, "trombone", "Trombone 1"), IMAP) == "trombone"


SRC = {"events": [
    ev(1, "0", "1/4", ["Eb5"], articulations=["accent", "soft accent"], tied_from_previous=True),
    ev(1, "1/4", "1/4", []),
    ev(1, "1/2", "1/8", ["F5"], tuplet="3:2"),
    ev(1, "7/12", "1/8", [], tuplet="3:2"),
    ev(1, "2/3", "1/8", ["G5", "Eb5"], tuplet="3:2", tied_to_next=["G5"]),
    ev(1, "3/4", "1/4", ["G5", "C5"], tied_from_previous=["G5"], fermata="long"),
    ev(2, "0", "1", ["Ab4"], tied_to_next=True),
    ev(1, "0", "1", ["C4"], voice=2),
]}


def test_source_events_conversion():
    w = []
    out = source_events(SRC, 1, *parse_interval("-P8"), w)
    assert [e["pitches"] for e in out] == [["Eb4"], ["F4"], [], ["G4", "Eb4"], ["G4", "C4"], ["Ab3"]]
    assert out[0]["articulations"] == ["accent"]                 # soft accent can't be written
    assert out[2]["tuplet"] == "3:2" and out[2]["pitches"] == []  # rest inside the tuplet kept
    assert out[3]["tied_to_next"] == ["G4"]                     # partial tie, transposed
    assert out[4]["fermata"] is True
    assert "tied_to_next" not in out[5]                         # tie out of the range dropped
    assert not any("tied_from_previous" in e for e in out)
    text = " | ".join(w)
    for bit in ("soft accent", "long fermata", "tie from before", "tie out of the range"):
        assert bit in text, bit


def test_copied_events_plan_cleanly():
    w = []
    events = source_events(SRC, 1, *parse_interval("-P8"), w)
    params, expected = plan_section(SCORE, 1, 2, [{"staff": 1, "events": events}], {}, "fail_if_not_empty")
    assert [e["tuplet"] for e in expected[0] if e["pitches"] or e["tuplet"]][1:4] == ["3:2"] * 3
    assert params[0]["events"][0]["notes"][0]["pitch"] == 63  # Eb4


def test_source_refuses_what_it_cannot_copy():
    for bad, code in [({"events": [ev(1, "0", "1", [], measure_repeat=True)]}, "cannot_copy"),
                      ({"events": [ev(1, "0", "1", ["midi:61"])]}, "cannot_copy")]:
        with pytest.raises(WriteError) as e:
            source_events(bad, 1, 0, 0, [])
        assert e.value.code == code


def test_plan_copy_bari_doubles_alto_8vb():
    src = {"events": [ev(1, "0", "1/2", ["Eb5"]), ev(1, "1/2", "1/2", ["C5"])]}
    parts, report = plan_copy(SCORE, 0, [2], src, 1, "-P8", CFG, IMAP)
    assert parts == [{"staff": 2, "voice": 1, "events": [
        {"measure": 1, "offset": "0", "duration": "1/2", "pitches": ["Eb4"]},
        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["C4"]}]}]
    assert report["instruments"] == {2: "baritone_sax"}


def test_plan_copy_range_refuse_and_warn():
    src = {"events": [ev(1, "0", "1", ["F5"])]}
    # Alto line copied to the bari at pitch: F5 is far above the bari.
    with pytest.raises(WriteError) as e:
        plan_copy(SCORE, 0, [2], src, 1, "P1", CFG, IMAP)
    assert e.value.code == "out_of_range" and "baritone_sax" in str(e.value)
    parts, report = plan_copy(SCORE, 0, [2], src, 1, "P1", CFG, IMAP, range_check="warn")
    assert parts and any("baritone_sax" in x for x in report["warnings"])
    # Piano: no mapping, written with a warning.
    _, report = plan_copy(SCORE, 0, [6], src, 1, "P1", CFG, IMAP)
    assert any("not range-checked" in x for x in report["warnings"])


@pytest.mark.parametrize("dst,code", [([], "bad_request"), ([0], "bad_request"), ([1, 1], "duplicate_part"),
                                      ([99], "bad_staff"), ("1", "bad_request")])
def test_plan_copy_bad_destinations(dst, code):
    with pytest.raises(WriteError) as e:
        plan_copy(SCORE, 0, dst, {"events": [ev(1, "0", "1", ["C5"])]}, 1, "P1", CFG, IMAP)
    assert e.value.code == code


def test_plan_copy_empty_source_refused():
    with pytest.raises(WriteError) as e:
        plan_copy(SCORE, 0, [1], {"events": [ev(1, "0", "1", [])]}, 1, "P1", CFG, IMAP)
    assert e.value.code == "nothing_to_copy"
