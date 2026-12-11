"""Write planning and read-back verification (no MuseScore needed)."""

from fractions import Fraction

import pytest

from musescore_bridge.pitch import name_to_tpc, tpc_to_name
from musescore_bridge.writing import WriteError, parse_duration, plan_write, verify, written_tpc

D = 480
W = 4 * D
TRUMPET = {"index": 0, "transposition": {"diatonic": -1, "chromatic": -2}}
ALTO = {"index": 1, "transposition": {"diatonic": -5, "chromatic": -9}}
PIANO = {"index": 2, "transposition": {"diatonic": 0, "chromatic": 0}}


def measure(number, tick, len_=W, irregular=False):
    return {"index": number, "number": number, "tick": tick, "len": len_, "irregular": irregular,
            "timesig": {"n": 4, "d": 4}}


SCORE = {
    "division": D,
    "measures": [measure(0, 0, D, irregular=True), measure(1, D), measure(2, D + W), measure(3, D + 2 * W)],
    "staves": [TRUMPET, ALTO, PIANO],
}
EMPTY = {"events": []}


def plan(events, staff=0, start=1, end=1, voice=1, existing=EMPTY, mode="fail_if_not_empty", score=SCORE):
    return plan_write(score, staff, start, end, voice, events, existing, mode)


def test_written_tpc_for_transposing_instruments():
    assert tpc_to_name(written_tpc(name_to_tpc("Bb"), TRUMPET["transposition"])) == "C"
    assert tpc_to_name(written_tpc(name_to_tpc("F"), TRUMPET["transposition"])) == "G"
    assert tpc_to_name(written_tpc(name_to_tpc("C"), ALTO["transposition"])) == "A"
    assert tpc_to_name(written_tpc(name_to_tpc("Gb"), PIANO["transposition"])) == "Gb"


def test_written_tpc_wraps_out_of_range_spellings():
    # Concert B# on a Bb trumpet is written C## (tpc 28): in range, kept.
    assert tpc_to_name(written_tpc(name_to_tpc("B#"), TRUMPET["transposition"])) == "C##"
    # Concert E## on an Eb alto would be tpc 35 (beyond B##): respelled D#.
    assert tpc_to_name(written_tpc(name_to_tpc("E##"), ALTO["transposition"])) == "D#"


@pytest.mark.parametrize("dur,dots,total", [("1/4", None, "1/4"), ("3/8", None, "3/8"), ("3/8", 1, "3/8"),
                                            ("1/4", 1, "3/8"), ("1/2", 2, "7/8"), ("1", None, "1")])
def test_parse_duration(dur, dots, total):
    assert parse_duration(dur, dots) == Fraction(total)


@pytest.mark.parametrize("dur,dots", [("5/16", None), ("3/8", 2), ("0", None), ("abc", None)])
def test_parse_duration_rejects(dur, dots):
    with pytest.raises(WriteError):
        parse_duration(dur, dots)


def test_gaps_are_filled_by_beat():
    # rests.py; the bridge used to write half + quarter + eighth after an eighth note
    from musescore_bridge.writing import rest_values
    bar = {"number": 5, "tick": 4 * 1920, "len": 1920, "timesig": {"n": 4, "d": 4}}
    F = Fraction
    assert rest_values(F(33, 8), F(5), bar, 480) == [F(1, 8), F(1, 4), F(1, 2)]
    assert rest_values(F(4), F(5), bar, 480) == [F(1)]


def test_full_measure_plan_with_spelling_and_gaps_filled():
    params, expected = plan([
        {"measure": 1, "offset": "0", "duration": "3/8", "pitches": ["F5"]},
        {"measure": 1, "offset": "3/8", "duration": "1/8", "pitches": ["E5"]},
        # gap on beat 3 -> quarter rest
        {"measure": 1, "offset": "3/4", "duration": "1/4", "pitches": ["Bb4", "D5"]},
    ])
    assert params["staff"] == 0 and params["voice"] == 1 and params["start_tick"] == D
    ev = params["events"]
    assert [e["tick"] for e in ev] == [D, D + 3 * D // 2, D + 2 * D, D + 3 * D]
    assert [e["duration"] for e in ev] == [{"n": 3, "d": 8}, {"n": 1, "d": 8}, {"n": 1, "d": 4}, {"n": 1, "d": 4}]
    assert ev[2]["notes"] == []  # filled rest
    f5 = ev[0]["notes"][0]
    assert (f5["pitch"], tpc_to_name(f5["tpc1"]), tpc_to_name(f5["tpc2"])) == (77, "F", "G")
    assert [e["pitches"] for e in expected] == [["F5"], ["E5"], [], ["D5", "Bb4"]]
    assert [e["offset"] for e in expected] == ["0", "3/8", "1/2", "3/4"]


def test_empty_measures_become_whole_rests_and_pickup_is_measure_zero():
    params, expected = plan([{"measure": 0, "offset": "0", "duration": "1/8", "pitches": ["C5"]}], start=0, end=1)
    assert [(e["measure"], e["offset"], e["duration"], e["pitches"]) for e in expected] == [
        (0, "0", "1/8", ["C5"]), (0, "1/8", "1/8", []), (1, "0", "1", []),
    ]
    assert params["start_tick"] == 0


def test_ties_inside_and_across_barline():
    params, expected = plan([
        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["Ab4"], "tied_to_next": True},
        {"measure": 2, "offset": "0", "duration": "1/2", "pitches": ["Ab4"]},
        {"measure": 2, "offset": "1/2", "duration": "1/4", "pitches": ["C5", "E5"]},
        {"measure": 2, "offset": "3/4", "duration": "1/4", "pitches": ["C5", "Eb5"], "tied_from_previous": ["C5"]},
    ], start=1, end=2)
    ties = [(e["tick"], [n["tie"] for n in e["notes"]]) for e in params["events"] if e["notes"]]
    assert ties == [
        (D + 2 * D, [True]),
        (D + W, [False]),
        (D + W + 2 * D, [True, False]),  # C5 tied, E5 not
        (D + W + 3 * D, [False, False]),
    ]
    assert expected[1]["tied_to_next"] == ["Ab4"]


@pytest.mark.parametrize("events,code", [
    ([{"measure": 1, "offset": "3/4", "duration": "1/2", "pitches": ["C5"]}], "crosses_barline"),
    ([{"measure": 1, "offset": "0", "duration": "1/2", "pitches": ["C5"]},
      {"measure": 1, "offset": "1/4", "duration": "1/4", "pitches": ["D5"]}], "overlap"),
    ([{"measure": 1, "offset": "0", "duration": "5/16", "pitches": ["C5"]}], "unnotatable"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["H5"]}], "bad_pitch"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5", "B#4"]}], "bad_pitch"),
    ([{"measure": 3, "offset": "0", "duration": "1/4", "pitches": ["C5"]}], "bad_event"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"], "tuplet": "3:2"}], "bad_tuplet"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"], "tied_to_next": True},
      {"measure": 1, "offset": "1/4", "duration": "1/4", "pitches": ["D5"]}], "bad_tie"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"], "tied_to_next": True},
      {"measure": 1, "offset": "1/2", "duration": "1/4", "pitches": ["C5"]}], "bad_tie"),
    ([{"measure": 1, "offset": "3/4", "duration": "1/4", "pitches": ["C5"], "tied_to_next": True}], "bad_tie"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"], "tied_from_previous": True}], "bad_tie"),
    ([{"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"], "tied_to_next": ["D5"]}], "bad_tie"),
])
def test_refused_before_touching_the_score(events, code):
    with pytest.raises(WriteError) as e:
        plan(events)
    assert e.value.code == code


def test_mode_and_existing_content():
    notes = {"events": [{"voice": 1, "measure": 1, "offset": "0", "pitches": ["C5"]}]}
    ev = [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["D5"]}]
    with pytest.raises(WriteError) as e:
        plan(ev, existing=notes)
    assert e.value.code == "not_empty"
    plan(ev, existing=notes, mode="replace")
    rests_only = {"events": [{"voice": 1, "measure": 1, "offset": "0", "pitches": []}]}
    plan(ev, existing=rests_only)
    other_voice = {"events": [{"voice": 2, "measure": 1, "offset": "0", "pitches": ["C5"]}]}
    plan(ev, existing=other_voice)
    # Old tuplets in the range no longer block a write: the plugin removes them (M12).
    tuplets = {"events": [{"voice": 1, "measure": 1, "offset": "0", "pitches": [], "tuplet": "3:2"}]}
    plan(ev, existing=tuplets)
    plan(ev, existing=tuplets, mode="replace")
    with pytest.raises(WriteError) as e:
        plan(ev, mode="overwrite")
    assert e.value.code == "bad_mode"


def test_ambiguous_measure_numbers_refused():
    score = dict(SCORE, measures=SCORE["measures"] + [measure(3, D + 3 * W)])
    with pytest.raises(WriteError) as e:
        plan([{"measure": 3, "offset": "0", "duration": "1", "pitches": []}], start=3, end=3, score=score)
    assert e.value.code == "ambiguous_measures"


def test_voice_and_staff_bounds():
    ev = [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["C5"]}]
    with pytest.raises(WriteError):
        plan(ev, voice=5)
    with pytest.raises(WriteError):
        plan(ev, staff=9)


def test_verify_matches_and_mismatches():
    _, expected = plan([{"measure": 1, "offset": "0", "duration": "1/2", "pitches": ["Ab4"], "tied_to_next": True},
                        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["Ab4"]}])
    readback = {"events": [
        {"voice": 1, "measure": 1, "offset": "0", "duration": "1/2", "pitches": ["Ab4"], "tied_to_next": True},
        {"voice": 1, "measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["Ab4"], "tied_to_next": False},
    ]}
    assert verify(expected, readback, 1) == []
    readback["events"][1]["pitches"] = ["G#4"]
    readback["events"][0]["tied_to_next"] = False
    problems = verify(expected, readback, 1)
    assert any("G#4" in p for p in problems) and any("tie" in p for p in problems)


# ── write_section (M11) ──────────────────────────────────────────────

from musescore_bridge.writing import check_section_parts, plan_section  # noqa: E402

BAR = [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["C5"]}]


def test_section_plans_every_part():
    parts = [{"staff": 0, "events": BAR}, {"staff": 1, "voice": 1, "events": BAR},
             {"staff": 2, "voice": 2, "events": BAR}]
    params, expected = plan_section(SCORE, 1, 1, parts, {}, "fail_if_not_empty")
    assert [(p["staff"], p["voice"]) for p in params] == [(0, 1), (1, 1), (2, 2)]
    assert all(e[0]["pitches"] == ["C5"] for e in expected)
    # Each staff gets its own written spelling: concert C is D on Bb trumpet, A on alto.
    assert tpc_to_name(params[0]["events"][0]["notes"][0]["tpc2"]) == "D"
    assert tpc_to_name(params[1]["events"][0]["notes"][0]["tpc2"]) == "A"


def test_section_allows_two_voices_of_one_staff():
    parts = [{"staff": 2, "voice": 1, "events": BAR}, {"staff": 2, "voice": 2, "events": BAR}]
    assert check_section_parts(parts) == [(2, 1), (2, 2)]


@pytest.mark.parametrize("parts,code", [
    ([], "bad_request"),
    ("x", "bad_request"),
    ([{"events": BAR}], "bad_request"),
    ([{"staff": 0, "events": BAR}, {"staff": 0, "voice": 1, "events": BAR}], "duplicate_part"),
])
def test_section_rejects_bad_shapes(parts, code):
    with pytest.raises(WriteError) as e:
        check_section_parts(parts)
    assert e.value.code == code


def test_section_one_bad_part_refuses_all_and_names_it():
    parts = [{"staff": 0, "events": BAR},
             {"staff": 1, "events": [{"measure": 1, "offset": "0", "duration": "5/16", "pitches": ["C5"]}]}]
    with pytest.raises(WriteError) as e:
        plan_section(SCORE, 1, 1, parts, {}, "fail_if_not_empty")
    assert e.value.code == "unnotatable"
    assert "part 1 (staff 1 voice 1)" in str(e.value)


def test_section_not_empty_checked_per_part():
    full = {"events": [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["G4"], "voice": 1}]}
    parts = [{"staff": 0, "events": BAR}, {"staff": 1, "events": BAR}]
    with pytest.raises(WriteError) as e:
        plan_section(SCORE, 1, 1, parts, {(1, 1): full}, "fail_if_not_empty")
    assert e.value.code == "not_empty" and "part 1" in str(e.value)
    params, _ = plan_section(SCORE, 1, 1, parts, {(1, 1): full}, "replace")
    assert len(params) == 2


# ── Tuplets (M12, DECISIONS.md D25) ──────────────────────────────────

def trip(offset, pitches, dur="1/8", **kw):
    return {"measure": 1, "offset": offset, "duration": dur, "pitches": pitches, "tuplet": "3:2", **kw}


def test_eighth_triplet_on_beat_two():
    params, expected = plan([
        {"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"]},
        trip("1/4", ["D5"]), trip("1/3", ["E5"]), trip("5/12", ["F5"]),
    ])
    ev = params["events"]
    # Positions are actual (a 3:2 eighth lasts 1/12 = 160 ticks), durations written.
    assert [e["tick"] for e in ev] == [D, 2 * D, 2 * D + 160, 2 * D + 320, 3 * D]
    assert [e["duration"] for e in ev[1:4]] == [{"n": 1, "d": 8}] * 3
    assert ev[1]["tuplet"] == {"actual": 3, "normal": 2, "span": {"n": 1, "d": 4}, "base": {"n": 1, "d": 8}}
    assert "tuplet" not in ev[0] and "tuplet" not in ev[2] and "tuplet" not in ev[3]
    assert ev[4]["notes"] == [] and ev[4]["duration"] == {"n": 1, "d": 2}  # rest fills the bar
    assert [(e["offset"], e["duration"], e["tuplet"]) for e in expected] == [
        ("0", "1/4", None), ("1/4", "1/8", "3:2"), ("1/3", "1/8", "3:2"), ("5/12", "1/8", "3:2"), ("1/2", "1/2", None),
    ]


def test_six_triplet_eighths_make_two_triplets_and_quarters_one():
    params, _ = plan([trip(f"{i}/12", ["C5"]) for i in range(6)] +
                     [trip(f"{6 + 2 * i}/12", ["D5"], dur="1/4") for i in range(3)])
    starts = [(e["tick"], e["tuplet"]["span"], e["tuplet"]["base"]) for e in params["events"] if "tuplet" in e]
    assert starts == [(D, {"n": 1, "d": 4}, {"n": 1, "d": 8}), (2 * D, {"n": 1, "d": 4}, {"n": 1, "d": 8}),
                      (3 * D, {"n": 1, "d": 2}, {"n": 1, "d": 4})]


def test_mixed_values_rests_and_ties_in_a_triplet():
    # Swing-style quarter + eighth triplet, a rest inside one, a tie out of one.
    params, expected = plan([
        trip("0", ["C5"], dur="1/4"), trip("1/6", ["D5"]),
        trip("1/4", []), trip("1/3", ["E5"]), trip("5/12", ["F5"], tied_to_next=True),
        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["F5"]},
    ])
    ev = params["events"]
    assert [e["tick"] for e in ev] == [D, D + 320, 2 * D, 2 * D + 160, 2 * D + 320, 3 * D]
    assert ev[0]["tuplet"]["base"] == {"n": 1, "d": 8} and ev[2]["tuplet"]["span"] == {"n": 1, "d": 4}
    assert ev[4]["notes"][0]["tie"] is True
    assert expected[2]["pitches"] == [] and expected[2]["tuplet"] == "3:2"


def test_quintuplet_and_sextuplet():
    q = [{"measure": 1, "offset": f"{i}/20", "duration": "1/16", "pitches": ["C5"], "tuplet": "5:4"} for i in range(5)]
    s = [{"measure": 1, "offset": f"{6 + i}/24", "duration": "1/16", "pitches": ["D5"], "tuplet": "6:4"} for i in range(6)]
    params, _ = plan(q + s)
    tup = [(e["tick"], e["tuplet"]["actual"], e["tuplet"]["base"]) for e in params["events"] if "tuplet" in e]
    # The sextuplet is one tuplet of six 16ths, not two of three 32nd-based ones.
    assert tup == [(D, 5, {"n": 1, "d": 16}), (2 * D, 6, {"n": 1, "d": 16})]
    assert [e["tick"] for e in params["events"]][:6] == [D + 96 * i for i in range(6)]


@pytest.mark.parametrize("events,code", [
    # Actual duration instead of the written one: refused with a hint.
    ([trip("0", ["C5"], dur="1/12")], "unnotatable"),
    # Incomplete triplet.
    ([trip("0", ["C5"]), trip("1/12", ["D5"])], "bad_tuplet"),
    # Triplet interrupted by a plain note.
    ([trip("0", ["C5"]), trip("1/12", ["D5"]),
      {"measure": 1, "offset": "1/6", "duration": "1/8", "pitches": ["E5"]}], "bad_tuplet"),
    # Gap inside a triplet group.
    ([trip("0", ["C5"]), trip("1/12", ["D5"]), trip("1/4", ["E5"])], "bad_tuplet"),
    # A tuplet can't cross the barline.
    ([trip("5/6", ["C5"]), trip("11/12", ["D5"]),
      {"measure": 2, "offset": "0", "duration": "1/8", "pitches": ["E5"], "tuplet": "3:2"}], "bad_tuplet"),
    # Septuplet 16ths fall between ticks.
    ([{"measure": 1, "offset": "0", "duration": "1/16", "pitches": ["C5"], "tuplet": "7:4"}] * 1 +
     [{"measure": 1, "offset": f"{i}/28", "duration": "1/16", "pitches": ["C5"], "tuplet": "7:4"} for i in range(1, 7)],
     "unnotatable"),
    ([trip("0", ["C5"], tuplet="3")], "bad_tuplet"),
    ([trip("0", ["C5"], tuplet="2:2")], "bad_tuplet"),
])
def test_tuplets_refused(events, code):
    with pytest.raises(WriteError) as e:
        plan(events, end=2)
    assert e.value.code == code


def test_actual_duration_hint_names_the_written_value():
    with pytest.raises(WriteError) as e:
        plan([trip("0", ["C5"], dur="1/12")])
    assert "written 1/8" in str(e.value)


def test_verify_checks_tuplet_ratio():
    _, expected = plan([trip("0", ["C5"]), trip("1/12", ["D5"]), trip("1/6", ["E5"])])
    good = [{"measure": x["measure"], "offset": x["offset"], "duration": x["duration"], "pitches": x["pitches"],
             "tuplet": x["tuplet"], "tied_to_next": False, "voice": 1} for x in expected]
    for g in good:
        if g["tuplet"] is None:
            del g["tuplet"]
    assert verify(expected, {"events": good}, 1) == []
    bad = [dict(g) for g in good]
    bad[0].pop("tuplet")
    assert any("tuplet" in p for p in verify(expected, {"events": bad}, 1))


# ── Chord lines only where MuseScore survives them (D27) ─────────────

def test_chord_lines_left_out_unless_writable():
    events = [{"measure": 1, "offset": "0", "duration": "1/2", "pitches": ["C5"], "articulations": ["accent", "fall"]},
              {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["D5"], "articulations": ["scoop"]}]
    params, expected = plan(events)  # SCORE has no chord_lines_writable flag: unsafe
    assert params["skipped_lines"] == [
        {"measure": 1, "offset": "0", "pitches": ["C5"], "marks": ["fall"]},
        {"measure": 1, "offset": "1/2", "pitches": ["D5"], "marks": ["scoop"]},
    ]
    assert params["events"][0]["artics"] == ["articAccentAbove"] and "lines" not in params["events"][0]
    assert "lines" not in params["events"][1] and "artics" not in params["events"][1]
    assert expected[0]["articulations"] == ["accent"] and expected[1]["articulations"] == []
    # 4.6 without parts: written.
    params, expected = plan(events, score=dict(SCORE, chord_lines_writable=True))
    assert "skipped_lines" not in params and params["events"][0]["lines"]
    assert expected[0]["articulations"] == ["accent", "fall"]
