"""Validator (M3): textbook voicings must pass cleanly; each check is exercised."""

import pytest

from musescore_bridge.validator import detect_technique, load_config, validate
from musescore_bridge.validator.harmony import chord_profile

CFG = load_config()
TPTS = [{"name": f"tpt{i}", "instrument": "trumpet"} for i in range(1, 5)]
SAXES = [
    {"name": "as1", "instrument": "alto_sax"},
    {"name": "as2", "instrument": "alto_sax"},
    {"name": "ts1", "instrument": "tenor_sax"},
    {"name": "ts2", "instrument": "tenor_sax"},
]
BONES = [{"name": f"tbn{i}", "instrument": "trombone"} for i in range(1, 5)]


def run(voices, *slices):
    return validate({"voices": voices, "slices": list(slices)}, CFG)


def s(chord, pitches, duration="1/2", **kw):
    return {"chord": chord, "pitches": pitches, "duration": duration, **kw}


def checks(result, severity=None):
    return [i["check"] for i in result["issues"] if severity is None or i["severity"] == severity]


# ── textbook voicings: zero errors, zero warnings ──

def test_ii_v_i_drop2_trumpets_is_clean():
    r = run(TPTS,
            s("Dm9", ["F5", "C5", "A4", "E4"]),
            s("G13", ["F5", "B4", "A4", "E4"]),
            s("Cmaj9", ["E5", "B4", "G4", "D4"], "1"))
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    assert [x["technique"] for x in r["slices"]] == ["drop2", "drop2", "drop2"]
    assert r["slices"][0]["degrees"] == "m3 / b7 / 5 / 9"
    assert r["slices"][1]["degrees"] == "b7 / 3 / 9 / 13"


def test_sax_voicing_above_practical_range_is_flagged():
    r = run(SAXES, s("Cmaj7", ["E5", "C5", "B4", "G4"]))
    assert {"as1", "ts1"} <= {v for i in r["issues"] if i["check"] == "range_practical" for v in i["voices"]}


def test_four_way_close_sax_soli_is_clean():
    r = run(SAXES,
            s("Cmaj7", ["C5", "B4", "G4", "E4"]),
            s("G7", ["B4", "G4", "F4", "D4"]),
            s("Cmaj7", ["C5", "B4", "G4", "E4"]))
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    assert r["slices"][0]["technique"] == "close"


def test_five_way_with_lead_doubled_is_clean():
    voices = SAXES + [{"name": "bs", "instrument": "baritone_sax"}]
    r = run(voices, s("Cmaj7", ["C5", "B4", "G4", "E4", "C3"]))
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    assert r["slices"][0]["technique"] == "close + lead 8vb"


def test_dominant_b9_over_root_is_idiomatic():
    r = run(TPTS, s("G7b9", ["Ab5", "F5", "B4", "G4"]))
    assert "minor_ninth" not in checks(r) and "foreign_note" not in checks(r), r["issues"]


# ── physical checks ──

def test_low_interval_limits_in_low_trombones():
    r = run(BONES, s("Bbmaj7", ["D3", "Bb2", "A2", "F2"]))
    msgs = [i["message"] for i in r["issues"] if i["check"] == "low_interval"]
    assert r["errors"] >= 2
    assert any("A2-Bb2" in m for m in msgs)   # minor 2nd below E3
    assert any("F2-A2" in m for m in msgs)    # major 3rd below Bb2


def test_ranges_practical_and_extreme():
    r = run(TPTS, s("C", ["G5", "E5", "C5", "G4"]))   # concert G5 = written A5, above the stave
    assert ("range_practical", "warning") in [(i["check"], i["severity"]) for i in r["issues"]]
    r = run(TPTS, s("C", ["C6", "G5", "E5", "C5"]))   # written D6: beyond a section trumpet
    assert ("range_extreme", "error") in [(i["check"], i["severity"]) for i in r["issues"]]
    r = run(TPTS, s("C", ["G6", "G5", "E5", "C5"]))
    assert ("range_extreme", "error") in [(i["check"], i["severity"]) for i in r["issues"]]
    lead = [{"name": "lead", "instrument": "lead_trumpet"}] + TPTS[1:]
    r = run(lead, s("C", ["C6", "G5", "E5", "C5"]))
    assert not [i for i in r["issues"] if i["check"].startswith("range") and "lead" in i["voices"]]


def test_crossing_and_spacing():
    r = run(TPTS, s("Cmaj7", ["E5", "G4", "B4", "C4"]))
    assert "crossing" in checks(r)
    r = run(TPTS, s("Cmaj7", ["E5", "B4", "G3", "E3"]))   # 16 semitones between tpt2 and tpt3
    assert "spacing" in checks(r)
    r = run(TPTS, s("Cmaj7", ["E5", "B4", "G3", "E3"], technique="spread"))
    assert "spacing" not in checks(r)


# ── harmonic checks, relaxed by context (D11) ──

def test_avoid_note_on_held_chord_is_a_warning():
    r = run(TPTS, s("Cmaj7", ["F5", "E5", "B4", "G4"], "1"))
    hits = [i for i in r["issues"] if i["check"] == "avoid_note"]
    assert hits and hits[0]["severity"] == "warning" and "F5" in hits[0]["message"]


def test_harmonic_findings_never_errors():
    r = run(TPTS, s("Cmaj7", ["Db5", "F#4", "Eb4", "C4"], "1"))
    harmonic = [i for i in r["issues"] if i["check"] in ("avoid_note", "foreign_note", "minor_ninth", "doubling")]
    assert harmonic and all(i["severity"] != "error" for i in harmonic)


def test_short_note_downgrades_harmonic_findings_to_info():
    r = run(TPTS, s("Cmaj7", ["F5", "E5", "B4", "G4"], "1/8"))
    hits = [i for i in r["issues"] if i["check"] == "avoid_note"]
    assert hits and hits[0]["severity"] == "info" and "short note" in hits[0]["message"]


def test_auto_detected_approach_tone():
    # Db on an eighth over Cmaj7, resolving down a half step to C: approach, not error.
    r = run(TPTS,
            s("Cmaj7", ["Db5", "Ab4", "F4", "Db4"], "1/8"),
            s("Cmaj7", ["C5", "G4", "E4", "C4"], "1/4"))
    first = [i for i in r["issues"] if i["where"] == "slice 1" and i["check"] in ("foreign_note", "avoid_note")]
    assert first and all(i["severity"] == "info" for i in first)
    assert any("approach" in i["message"] for i in first)


def test_declared_chromatic_approach_skips_harmony_and_checks_coherence():
    target = s("Cmaj7", ["E5", "C5", "B4", "G4"], "1/2")
    ok = run(SAXES, s("Cmaj7", ["F5", "Db5", "C5", "Ab4"], "1/4", role="chromatic approach"), target)
    assert not [i for i in ok["issues"] if i["check"] in ("foreign_note", "avoid_note", "approach")], ok["issues"]
    bad = run(SAXES, s("Cmaj7", ["G5", "Db5", "C5", "Ab4"], "1/4", role="chromatic approach"), target)
    assert "approach" in checks(bad)   # lead moves 3 semitones, structure differs


def test_parallel_approach_structure_must_match():
    target = s("Cmaj7", ["E5", "C5", "B4", "G4"])
    good = run(SAXES, s("Cmaj7", ["F#5", "D5", "C#5", "A4"], "1/4", role="parallel approach"), target)
    assert "approach" not in checks(good), good["issues"]
    bad = run(SAXES, s("Cmaj7", ["F#5", "D5", "B4", "A4"], "1/4", role="parallel approach"), target)
    assert "approach" in checks(bad)


def test_doublings():
    r = run(TPTS, s("C", ["C5", "G4", "E4", "C4"]))
    assert "doubling" in checks(r)
    r = run(TPTS, s("C", ["C5", "C5", "E4", "C4"]))
    assert any("unison" in i["message"] for i in r["issues"] if i["check"] == "doubling")
    r = run(TPTS, s("C", ["C5", "C5", "C5", "C5"], role="unison"))
    assert "doubling" not in checks(r)


def test_unreadable_or_missing_chord_skips_harmony():
    r = run(TPTS, s(None, ["F5", "E5", "B4", "G4"]))
    assert not [i for i in r["issues"] if i["check"] == "avoid_note"]
    assert any(i["severity"] == "info" and "harmonic checks skipped" in i["message"] for i in r["issues"])
    r = run(TPTS, s("H7#?", ["F5", "E5", "B4", "G4"]))
    assert not [i for i in r["issues"] if i["check"] == "avoid_note"]


def test_chord_in_effect_is_inherited():
    r = run(TPTS, s("Cmaj7", ["E5", "C5", "B4", "G4"]), {"pitches": ["F5", "E5", "B4", "G4"], "duration": "1"})
    assert r["slices"][1]["chord"] == "Cmaj7"
    assert "avoid_note" in checks(r)


# ── horizontal coherence: each voice reads as a line ──

def test_inner_voice_leap():
    r = run(TPTS, s("C", ["E5", "C5", "G4", "E4"]), s("C", ["E5", "G4", "C5", "E4"]))
    leaps = [i for i in r["issues"] if i["check"] == "leap"]
    assert any("tpt2" in i["voices"] for i in leaps) is False   # 5 semitones: fine
    r = run(TPTS, s("C", ["G5", "E5", "C5", "G4"]), s("C", ["G5", "C5", "E4", "C4"]))
    assert any(i["check"] == "leap" and "tpt3" in i["voices"] for i in r["issues"])   # C5 -> E4: 8 semitones


def test_respelling_and_awkward_intervals():
    r = run(TPTS, s("C7", ["E5", "A#4", "G4", "C4"]), s("C7", ["E5", "Bb4", "G4", "C4"]))
    assert "respelling" in checks(r)
    r = run(TPTS, s("D7", ["F#5", "C5", "A4", "D4"]), s("Gm7", ["Bb5", "D5", "G4", "F4"]))
    awk = [i for i in r["issues"] if i["check"] == "awkward_interval"]
    assert any("F#5->Bb5" in i["message"] and "d4" in i["message"] for i in awk)


def test_chromatic_and_tritone_moves_are_fine():
    r = run(TPTS, s("C7", ["E5", "C5", "Bb4", "G4"]), s("F7", ["Eb5", "C5", "A4", "F4"]),
            s("B7", ["D#5", "B4", "A4", "F#4"]))
    assert "awkward_interval" not in checks(r), r["issues"]


def test_contour_two_big_leaps_same_way():
    r = run(TPTS, s("C", ["C6", "G5", "E5", "C5"]), s("C", ["G5", "E5", "C5", "G4"]),
            s("C", ["G5", "E5", "C5", "G4"]))
    assert "contour" not in checks(r)
    lead = [{"name": "lead", "instrument": "lead_trumpet"}] + TPTS[1:]
    r = run(lead, s("C", ["C4", "G3", "E3", "C3"]), s("C", ["G4", "E4", "C4", "G3"]), s("C", ["E5", "C5", "G4", "E4"]))
    assert any(i["check"] == "contour" and "lead" in i["voices"] for i in r["issues"])


def test_overlap_is_info():
    r = run(TPTS, s("C", ["E5", "C5", "G4", "E4"]), s("C", ["E5", "F4", "E4", "C4"]))
    ov = [i for i in r["issues"] if i["check"] == "overlap"]
    assert ov and all(i["severity"] == "info" for i in ov)


# ── input and helpers ──

def test_input_errors_are_reported():
    r = run(TPTS, s("C", ["C5", "G4", "E4"]))
    assert r["ok"] is False and "input" in checks(r, "error")
    r = run(TPTS, s("C", ["C5", "H4", "E4", "C4"]))
    assert "input" in checks(r, "error")
    assert validate({"voices": [], "slices": []}, CFG)["ok"] is False


def test_rests_are_allowed():
    r = run(TPTS, s("C", ["E5", None, "G4", "C4"]))
    assert r["slices"][0]["voicing"] == "E5 / G4 / C4"


def test_unknown_instrument_is_info():
    r = run([{"name": "x", "instrument": "kazoo"}] + TPTS[1:], s("C", ["E5", "C5", "G4", "E4"]))
    assert any(i["severity"] == "info" and "kazoo" in i["message"] for i in r["issues"])


@pytest.mark.parametrize("pitches,expected", [
    (["E5", "C5", "B4", "G4"], "close"),
    (["E5", "B4", "G4", "C4"], "drop2"),
    (["E5", "C5", "G4", "B3"], "drop3"),
    (["E5", "B4", "C4", "G3"], "drop2+4"),
])
def test_detect_technique(pitches, expected):
    from musescore_bridge.pitch import pitch_to_midi_tpc
    assert detect_technique([pitch_to_midi_tpc(p)[0] for p in pitches]) == expected


@pytest.mark.parametrize("chord,rel,category", [
    ("Cmaj7", 5, "avoid"), ("Cmaj7", 2, "tension"), ("Cmaj7", 11, "tone"), ("Cmaj7", 10, "foreign"),
    ("C7", 5, "avoid"), ("C7", 1, "tension"), ("C7", 11, "foreign"),
    ("C7sus4", 5, "tone"), ("C7sus4", 4, "avoid"),
    ("C7b9", 1, "tone"), ("C7b9", 2, "foreign"),
    ("Cm7", 5, "tension"), ("Cm7", 8, "avoid"), ("Cm7", 9, "tension"),
    ("Cm7b5", 1, "avoid"), ("Cm7b5", 2, "tension"),
    ("C°7", 2, "tension"), ("C°7", 9, "tone"),
    ("C6", 9, "tone"), ("C/E", 4, "tone"), ("D7/F#", 4, "tone"),
])
def test_chord_categories(chord, rel, category):
    assert chord_profile(chord).category(rel) == category


def test_config_is_loaded_from_yaml():
    assert CFG.ranges["trumpet"]["extreme"] == (52, 82)   # E3 - Bb5 (written F#3 - C6)
    assert CFG.low_limits[1] == 52                        # minor 2nd: E3
    assert CFG.severity["low_interval"] == "error"


# ── tone registers (config zones, source: Evan Rogers) ──

ALTOS = [{"name": "as1", "instrument": "alto_sax"}, {"name": "as2", "instrument": "alto_sax"}]
ALTO_TENORS = [{"name": "as1", "instrument": "alto_sax"}, {"name": "as2", "instrument": "alto_sax"},
               {"name": "ts1", "instrument": "tenor_sax"}]


def registers(r):
    return [(i["voices"][0], i["severity"]) for i in r["issues"] if i["check"] == "register"]


def test_sax_bottom_notes_depend_on_dynamic():
    # alto concert F3 = written D4 (bottom notes): info at mf, warning at p.
    r = run(ALTO_TENORS, s("Dm7", ["C4", "A3", "F3"], dynamic="mf"))
    assert not [v for v, _ in registers(r) if v == "as2"]   # alto A3 (written F#4): flagged only when soft
    r = run(ALTOS, s("Bb", ["Bb3", "F3"], dynamic="mf"))
    assert ("as2", "info") in registers(r)
    r = run(ALTOS, s("Bb", ["Bb3", "F3"], dynamic="p"))
    assert ("as2", "warning") in registers(r)
    msg = [i["message"] for i in r["issues"] if i["check"] == "register"][0]
    assert "written D4" in msg and "quietly" in msg


def test_sax_written_middle_c_sharp_is_noted():
    r = run([{"name": "as1", "instrument": "alto_sax"}], s("E", ["E4"]))   # written C#5
    assert ("as1", "info") in registers(r)


def test_trombone_low_register_ok_only_for_bottom_voice():
    bones = [{"name": f"tbn{i}", "instrument": "trombone"} for i in range(1, 4)]
    r = run(bones, s("E7", ["D3", "B2", "G#2"], dynamic="f"))   # B2 inner: warning; G#2 bottom: info
    regs = registers(r)
    assert ("tbn2", "warning") in regs and ("tbn3", "info") in regs


def test_trumpet_low_octave_ignored_for_bottom_voice():
    r = run(TPTS, s("C", ["C5", "G4", "E4", "C4"]))
    regs = registers(r)
    assert ("tpt3", "info") in regs and not [v for v, _ in regs if v == "tpt4"]


def test_written_name_in_messages():
    from musescore_bridge.validator.core import written_name
    assert written_name("F3", (5, 9)) == "D4"      # alto
    assert written_name("Bb3", (8, 14)) == "C5"    # tenor
    assert written_name("C2", (12, 21)) == "A3"    # bari low A
    assert written_name("Bb4", (1, 2)) == "C5"     # trumpet
    assert written_name("E2", (0, 0)) == "E2"


def test_m5_approved_harmonization_stays_clean():
    """The drop 2 voicing approved by ear in M5 (tests/fixtures/m5_plan.py)."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent / "fixtures"))
    from m5_plan import proposal

    r = validate(proposal(), CFG)
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    assert all(s["technique"] == "drop2" for s in r["slices"])
    assert r["slices"][8]["role"] == "chromatic approach"


def test_ravel_like_colour_voicings():
    """Rules section 'Ravel-like colour': maj7 a half step under the root on
    top, open bottom, declared spread; appoggiatura resolving down by step."""
    voices = [{"name": "as1", "instrument": "alto_sax"}, {"name": "as2", "instrument": "alto_sax"},
              {"name": "ts1", "instrument": "tenor_sax"}, {"name": "ts2", "instrument": "tenor_sax"},
              {"name": "bs", "instrument": "baritone_sax"}]
    # Cmaj9: C5 over B4 (the half-step rub), D4/E4 colour, C2-G2? bari takes the root low.
    r = run(voices, s("Cmaj9", ["C5", "B4", "E4", "D4", "C3"], "1", technique="spread", dynamic="mf"))
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    # The harsh version: root a minor 9th above the maj7 is flagged.
    harsh = run(voices[:2], s("Cmaj7", ["C5", "B3"], "1"))
    assert "minor_ninth" in checks(harsh)
    # Appoggiatura: D5 over Cmaj7 on the beat (it's the 9: fine anyway); use F5 (avoid 11)
    # resolving down to E5: declared role -> no harmonic warning, resolution checked.
    app = run(voices[:4], s("Cmaj7", ["F5", "B4", "G4", "E4"], "1/4", role="appoggiatura"),
              s("Cmaj7", ["E5", "B4", "G4", "E4"], "3/4"))
    assert not [i for i in app["issues"] if i["check"] in ("avoid_note", "approach") and i["where"] == "slice 1"], app["issues"]
    bad = run(voices[:4], s("Cmaj7", ["F5", "B4", "G4", "E4"], "1/4", role="appoggiatura"),
              s("Cmaj7", ["C5", "B4", "G4", "E4"], "3/4"))
    assert "approach" in checks(bad)   # F5 -> C5 doesn't resolve by step


# ── quartal voicings and planing (rules: "Quartal voicings / parallel 4ths") ──

@pytest.mark.parametrize("pitches,expected", [
    (["G5", "D5", "A4", "E4"], "quartal"),              # pure 4ths (would also read as drop 2)
    (["C5", "G4", "D4", "A3"], "quartal"),
    (["F5", "C5", "G4", "D4"], "quartal"),
    (["B4", "F4", "C4", "G3"], "quartal"),              # tritone on top: diatonic stack
    (["B4", "G4", "D4", "A3", "E3"], "so what"),        # 3 fourths + major 3rd on top
    (["F5", "C5", "A4", "E4"], "drop2"),                # Dm9 drop 2 stays drop 2
])
def test_detect_quartal_and_so_what(pitches, expected):
    from musescore_bridge.pitch import pitch_to_midi_tpc
    assert detect_technique([pitch_to_midi_tpc(p)[0] for p in pitches]) == expected


def test_declared_quartal_relaxes_harmony():
    # Stack of 4ths over Cmaj7 containing Bb and F: foreign / avoid notes.
    r = run(TPTS, s("Cmaj7", ["Bb4", "F4", "C4", "G3"], "1"))
    assert any(i["check"] == "foreign_note" and i["severity"] == "warning" for i in r["issues"])
    r = run(TPTS, s("Cmaj7", ["Bb4", "F4", "C4", "G3"], "1", technique="quartal"))
    harm = [i for i in r["issues"] if i["check"] in ("avoid_note", "foreign_note")]
    assert harm and all(i["severity"] == "info" and "declared quartal" in i["message"] for i in harm)
    em = run(TPTS, s("Em7", ["D5", "A4", "E4", "B3"], "1"))   # b7 / 11 / R / 5: natural fit
    assert em["warnings"] == 0 and em["slices"][0]["technique"] == "quartal", em["issues"]


def test_planing_keeps_the_structure():
    # Chromatic planing: exact 4ths moving in parallel.
    ok = run(TPTS, s("Dm7", ["G5", "D5", "A4", "E4"], "1/4", technique="chromatic planing"),
             s("Dm7", ["F#5", "C#5", "G#4", "D#4"], "1/4", technique="chromatic planing"))
    assert "planing" not in checks(ok), ok["issues"]
    # Diatonic planing: a perfect 4th may become a tritone (one semitone change).
    dia = run(TPTS, s("Dm7", ["G5", "D5", "A4", "E4"], "1/4", technique="diatonic planing"),
              s("Dm7", ["F5", "C5", "G4", "D4"], "1/4", technique="diatonic planing"),
              s("Dm7", ["E5", "B4", "F4", "C4"], "1/4", technique="diatonic planing"))
    assert "planing" not in checks(dia), dia["issues"]
    # Broken structure: flagged.
    bad = run(TPTS, s("Dm7", ["G5", "D5", "A4", "E4"], "1/4", technique="chromatic planing"),
              s("Dm7", ["F5", "C5", "G4", "C4"], "1/4", technique="chromatic planing"))
    assert "planing" in checks(bad)
