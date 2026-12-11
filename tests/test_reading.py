"""Formatting of raw plugin replies (no MuseScore needed)."""

from fractions import Fraction

import pytest

from musescore_bridge.reading import dots_of, format_passage, format_score_info, format_selection

D = 480  # ticks per quarter
W = 4 * D  # ticks per whole note


def measure(index, number, tick, len_, ts=(4, 4), irregular=False):
    return {"index": index, "number": number, "tick": tick, "len": len_, "irregular": irregular,
            "timesig": {"n": ts[0], "d": ts[1]}}


# Pickup of one beat, then two 4/4 measures, then a 3/4 measure.
MEASURES = [
    measure(0, 0, 0, D, irregular=True),
    measure(1, 1, D, W),
    measure(2, 2, D + W, W),
    measure(3, 3, D + 2 * W, 3 * D, ts=(3, 4)),
]

TRUMPET = {"index": 0, "part_name": "Trumpet in Bb", "long_name": "Trumpet in B♭", "short_name": "Tpt.",
           "instrument_id": "bb-trumpet", "transposition": {"diatonic": -1, "chromatic": -2},
           "is_drum": False, "staff_in_part": 0, "staves_in_part": 1, "visible": True}
PIANO_RH = {"index": 2, "part_name": "Piano", "long_name": "Piano", "short_name": "Pno.",
            "instrument_id": "piano", "transposition": {"diatonic": 0, "chromatic": 0},
            "is_drum": False, "staff_in_part": 0, "staves_in_part": 2, "visible": True}


def note(pitch, tpc, back=False, fwd=False):
    return {"pitch": pitch, "tpc1": tpc, "tpc2": tpc + 2, "tie_back": back, "tie_forward": fwd}


def chord(tick, n, d, *notes, tuplet=None):
    ev = {"tick": tick, "duration": {"n": n, "d": d}, "kind": "chord", "notes": list(notes)}
    if tuplet:
        ev["tuplet"] = {"actual": tuplet[0], "normal": tuplet[1]}
    return ev


def rest(tick, n, d, full=False):
    ev = {"tick": tick, "duration": {"n": n, "d": d}, "kind": "rest"}
    if full:
        ev["full_measure"] = True
    return ev


def passage(voices, harmonies=(), concert_pitch=False, staff=TRUMPET):
    return {
        "division": D,
        "concert_pitch": concert_pitch,
        "staff": staff,
        "measures": MEASURES,
        "voices": voices,
        "harmonies": list(harmonies),
        "harmony_staves": {"0": TRUMPET, "2": PIANO_RH},
    }


def test_positions_durations_and_pickup():
    v1 = [
        chord(0, 1, 8, note(72, 14)),                     # pickup C5 eighth
        chord(D // 2, 1, 8, note(74, 16)),                # D5
        chord(D, 3, 8, note(77, 13)),                     # m1 dotted quarter F5
        chord(D + 3 * D // 2, 1, 8, note(76, 18)),        # m1 offset 3/8, E5
        chord(D + 2 * D, 1, 2, note(74, 16)),             # m1 half D5
    ]
    out = format_passage(passage([{"voice": 1, "events": v1}]))
    ev = out["events"]
    assert [(e["measure"], e["offset"], e["duration"]) for e in ev] == [
        (0, "0", "1/8"), (0, "1/8", "1/8"), (1, "0", "3/8"), (1, "3/8", "1/8"), (1, "1/2", "1/2"),
    ]
    assert ev[2]["dots"] == 1
    assert "dots" not in ev[0]
    assert ev[2]["pitches"] == ["F5"]
    assert out["measures"][0] == {"measure": 0, "time": "4/4", "length": "1/4", "excluded_from_count": True}
    assert out["measures"][3]["time"] == "3/4"
    assert out["voices_present"] == [1]


def test_chord_pitches_top_down_spelled_and_rests():
    v1 = [chord(D, 1, 2, note(65, 13), note(69, 17), note(72, 14)), rest(D + 2 * D, 1, 2)]
    out = format_passage(passage([{"voice": 1, "events": v1}]))
    assert out["events"][0]["pitches"] == ["C5", "A4", "F4"]
    assert out["events"][1]["pitches"] == []
    assert out["events"][1]["tied_from_previous"] is False


def test_enharmonic_spelling_kept():
    v1 = [chord(D, 1, 4, note(66, 20)), chord(D + D, 1, 4, note(66, 8)), chord(D + 2 * D, 1, 4, note(71, 7))]
    out = format_passage(passage([{"voice": 1, "events": v1}]))
    assert [e["pitches"][0] for e in out["events"]] == ["F#4", "Gb4", "Cb5"]


def test_ties_whole_and_partial():
    v1 = [
        chord(D + 2 * D, 1, 2, note(68, 10, fwd=True)),                 # m1 Ab4 tied to next
        chord(D + W, 1, 2, note(68, 10, back=True)),                    # m2 Ab4 tied from previous
        chord(D + W + 2 * D, 1, 2, note(72, 14, back=True), note(76, 18)),  # partial tie
    ]
    out = format_passage(passage([{"voice": 1, "events": v1}]))
    e = out["events"]
    assert e[0]["tied_to_next"] is True and e[0]["tied_from_previous"] is False
    assert e[1]["tied_from_previous"] is True
    assert e[2]["tied_from_previous"] == ["C5"]


def test_tuplet_reported_not_mangled():
    third = D // 3
    v1 = [chord(D + D + i * third, 1, 8, note([70, 69, 67][i], [12, 17, 15][i]), tuplet=(3, 2)) for i in range(3)]
    out = format_passage(passage([{"voice": 1, "events": v1}]))
    e = out["events"]
    assert [x["offset"] for x in e] == ["1/4", "1/3", "5/12"]
    assert all(x["duration"] == "1/8" and x["tuplet"] == "3:2" for x in e)
    assert [x["pitches"][0] for x in e] == ["Bb4", "A4", "G4"]


def test_multiple_voices_sorted_by_voice_then_position():
    v1 = [chord(D, 1, 1, note(65, 13))]
    v2 = [chord(D, 1, 4, note(62, 16)), chord(2 * D, 1, 4, note(60, 14))]
    out = format_passage(passage([{"voice": 1, "events": v1}, {"voice": 2, "events": v2}, {"voice": 3, "events": []}]))
    assert [(e["voice"], e["pitches"][0]) for e in out["events"]] == [(1, "F4"), (2, "D4"), (2, "C4")]
    assert out["voices_present"] == [1, 2]


def test_chord_symbols_transposed_to_concert_and_merged():
    # Concert pitch OFF: the trumpet staff shows written chords (Gm7 -> Am7).
    harmonies = [
        {"tick": D, "staff": 0, "text": "Am7", "harmony_type": 0},
        {"tick": D, "staff": 2, "text": "Gm7", "harmony_type": 0},
        {"tick": D + 2 * D, "staff": 0, "text": "D7", "harmony_type": 0},
        {"tick": D + 2 * D, "staff": 2, "text": "C7", "harmony_type": 0},
    ]
    out = format_passage(passage([{"voice": 1, "events": []}], harmonies, concert_pitch=False))
    cs = out["chord_symbols"]
    assert [(c["measure"], c["offset"], c["text"], c["staves"]) for c in cs] == [
        (1, "0", "Gm7", [0, 2]), (1, "1/2", "C7", [0, 2]),
    ]
    assert cs[0]["parsed"]["quality"] == "minor"
    assert cs[0]["shown_as"] == "Am7"


def test_chord_symbols_untouched_when_concert_pitch_shown():
    harmonies = [{"tick": D, "staff": 0, "text": "Gm7", "harmony_type": 0}]
    out = format_passage(passage([{"voice": 1, "events": []}], harmonies, concert_pitch=True))
    assert out["chord_symbols"][0]["text"] == "Gm7"
    assert "shown_as" not in out["chord_symbols"][0]


def test_staff_description():
    out = format_passage(passage([{"voice": 1, "events": []}]))
    assert out["staff"]["transposition"]["semitones"] == -2
    assert "2 semitones below" in out["staff"]["transposition"]["description"]
    piano = format_passage(passage([{"voice": 1, "events": []}], staff=PIANO_RH))
    assert piano["staff"]["name"] == "Piano (staff 1 of 2)"


@pytest.mark.parametrize("d,dots", [("1/4", 0), ("3/8", 1), ("7/16", 2), ("1/1", 0), ("3/2", 1), ("2/1", 0), ("5/16", None)])
def test_dots(d, dots):
    assert dots_of(Fraction(d)) == dots


def test_score_info():
    raw = {
        "title": "M1", "name": "m1", "division": D, "concert_pitch": False,
        "measures": MEASURES,
        "staves": [TRUMPET, PIANO_RH],
        "key_signatures": [{"tick": 0, "concert_key": -1, "key": 1}, {"tick": D + W, "concert_key": -1, "key": 1},
                           {"tick": D + 2 * W, "concert_key": -2, "key": 0}],
        "tempos": [{"tick": D, "tempo_bps": 160 / 60, "text": "Medium Swing"}],
    }
    out = format_score_info(raw)
    assert out["measures"] == "0..3" and out["pickup"] is True and out["measure_count"] == 4
    assert out["key_signatures"] == [
        {"measure": 0, "concert_key": "F major (-1)", "fifths": -1},
        {"measure": 3, "concert_key": "Bb major (-2)", "fifths": -2},
    ]
    assert out["time_signatures"] == [{"measure": 0, "time": "4/4"}, {"measure": 3, "time": "3/4"}]
    assert out["tempo_marks"] == [{"measure": 1, "offset": "0", "bpm": 160.0, "text": "Medium Swing"}]
    assert out["excluded_from_count"] == [0]
    assert "warnings" not in out


def test_selection_range_and_list():
    rng = format_selection({
        "kind": "range", "division": D, "start_tick": D, "end_tick": D + 2 * W,
        "start_measure": MEASURES[1], "end_measure": MEASURES[2], "staves": [TRUMPET],
    })
    assert rng == {"kind": "range", "staves": [rng["staves"][0]], "start_measure": 1, "end_measure": 2}
    partial = format_selection({
        "kind": "range", "division": D, "start_tick": D + D, "end_tick": D + W + D,
        "start_measure": MEASURES[1], "end_measure": MEASURES[2], "staves": [TRUMPET],
    })
    assert partial["start_offset"] == "1/4" and partial["end_offset"] == "1/4"
    assert format_selection({"kind": "none"}) == {"kind": "none"}
    lst = format_selection({"kind": "list", "count": 1, "elements": [{"type": 93, "name": "Note", "staff": 0, "tick": D, "measure": 1}]})
    assert lst == {"kind": "list", "count": 1, "elements": [{"name": "Note", "staff": 0, "measure": 1}]}


def test_unreadable_chord_symbols_flagged_not_merged():
    harmonies = [
        {"tick": D, "staff": 0, "text": "", "harmony_type": 0},
        {"tick": D, "staff": 2, "text": "", "harmony_type": 0},
        {"tick": D + 2 * D, "staff": 2, "text": "C7", "harmony_type": 0},
    ]
    cs = format_passage(passage([{"voice": 1, "events": []}], harmonies))["chord_symbols"]
    assert [(c["measure"], c["offset"], c["text"], c["staves"]) for c in cs] == [
        (1, "0", None, [0]), (1, "0", None, [2]), (1, "1/2", "C7", [2]),
    ]
    assert "imported from MusicXML" in cs[0]["unreadable"]


def test_tempo_text_markup_stripped():
    from musescore_bridge.reading import plain_text

    assert plain_text("<sym>metNoteQuarterUp</sym> = 160") == "♩ = 160"
    assert plain_text("<b>Medium Swing</b>") == "Medium Swing"
    assert plain_text(None) == ""
