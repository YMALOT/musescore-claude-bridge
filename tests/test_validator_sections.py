"""Validator, several sections together (M20, DECISIONS.md D34)."""

import pytest

from musescore_bridge.validator import load_config, validate

CFG = load_config()


def v(name, instrument, **kw):
    return {"name": name, "instrument": instrument, **kw}


TPTS = [v("tpt1", "lead_trumpet"), v("tpt2", "trumpet"), v("tpt3", "trumpet"), v("tpt4", "trumpet")]
SAXES = [v("as1", "alto_sax"), v("as2", "alto_sax"), v("ts1", "tenor_sax"), v("ts2", "tenor_sax"), v("bs", "baritone_sax")]
BONES = [v("tb1", "trombone"), v("tb2", "trombone"), v("tb3", "trombone"), v("tb4", "bass_trombone")]
NEW = {"section_unison", "above_lead", "low_tension_doubling"}


def run(voices, *slices, **kw):
    return validate({"voices": voices, "slices": list(slices), **kw}, CFG)


def s(chord, *groups, duration="1/2", **kw):
    """One string of pitches per section; "-" is a rest."""
    return {"chord": chord, "duration": duration,
            "pitches": [None if p == "-" else p for g in groups for p in g.split()], **kw}


def found(result, check):
    return [i for i in result["issues"] if i["check"] == check]


def new(result):
    return [i for i in result["issues"] if i["check"] in NEW]


# Trumpets close / drop 2, saxes doubling inside the brass, trombones open.
TUTTI = [s("Dm9", "F5 E5 C5 A4", "C5 A4 F4 E4 D3", "F4 C4 A3 D2"),
         s("G13", "E5 B4 A4 F4", "B4 A4 F4 E4 G2", "E4 B3 F3 G2"),
         s("Cmaj9", "D5 B4 G4 E4", "B4 G4 E4 D4 C3", "D4 B3 E3 C2", duration="1")]


def test_tutti_is_clean():
    r = run(TPTS + SAXES + BONES, *TUTTI)
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]
    assert r["sections"] == {"trumpets": ["tpt1", "tpt2", "tpt3", "tpt4"], "saxes": ["as1", "as2", "ts1", "ts2", "bs"],
                             "trombones": ["tb1", "tb2", "tb3", "tb4"]}
    assert r["slices"][0]["sections"]["trumpets"] == {"technique": "close", "voicing": "F5 / E5 / C5 / A4",
                                                      "degrees": "m3 / 9 / b7 / 5"}


def test_trombones_doubling_trumpets_an_octave_down_is_clean():
    r = run(TPTS + BONES, s("Dm9", "F5 C5 A4 E4", "F4 C4 A3 E3"), s("G13", "F5 B4 A4 E4", "F4 B3 A3 E3"))
    assert r["errors"] == 0 and r["warnings"] == 0, r["issues"]


# ── sections and lead ──

def test_small_mixed_group_is_one_voicing():
    r = run([v("tpt", "trumpet"), v("as", "alto_sax"), v("ts", "tenor_sax"), v("tb", "trombone")], s("Cmaj7", "C5 B4 G4 E4"))
    assert "sections" not in r and r["slices"][0]["technique"] == "close"


def test_explicit_sections():
    voices = [v("tpt", "trumpet", section="front"), v("as", "alto_sax", section="front"),
              v("ts", "tenor_sax", section="back"), v("tb", "trombone", section="back")]
    assert run(voices, s("Cmaj7", "C5 B4 G4 E4"))["sections"] == {"front": ["tpt", "as"], "back": ["ts", "tb"]}


@pytest.mark.parametrize("voices, kw, lead", [
    (SAXES + TPTS, {}, "tpt1"),                                  # the lead trumpet, wherever listed
    (SAXES + [v(f"t{i}", "trumpet") for i in (1, 2, 3)], {}, "t1"),  # no lead book: the top trumpet
    (SAXES, {}, "as1"),                                          # a soli: its top voice
    (TPTS + SAXES, {"lead": "ts1"}, "ts1"),                      # as asked
])
def test_who_has_the_lead(voices, kw, lead):
    assert run(voices, {"chord": "C", "pitches": [None] * len(voices)}, **kw)["lead"] == lead


def test_unknown_lead_or_section_is_an_error():
    assert not run(TPTS, s("C", "C5 G4 E4 C4"), lead="alto 1")["ok"]
    r = run(TPTS + BONES, s("Dm9", "F5 C5 A4 E4", "F4 C4 A3 E3", technique={"reeds": "spread"}))
    assert "reeds" in found(r, "input")[0]["message"]


# ── unisons between sections ──

def test_isolated_unison():
    r = run(TPTS + SAXES, s("Cmaj9", "E5 B4 G4 D4", "B4 A4 E4 C4 C3"))
    (i,) = found(r, "section_unison")
    assert i["voices"] == ["tpt2", "as1"] and i["severity"] == "warning" and "B4" in i["message"]
    r = run(TPTS + SAXES, s("Cmaj9", "E5 B4 G4 D4", "B4 A4 E4 C4 C3", duration="1/8"))
    assert found(r, "section_unison")[0]["severity"] == "info"


def test_doubled_line_is_on_purpose():
    # tenor 1 alone with the lead trumpet's line; the other saxes rest
    line = [s("Cmaj7", f"{a} {b} {c} {d}", f"- - {a} - -") for a, b, c, d in
            (("C5", "B4", "G4", "E4"), ("B4", "G4", "E4", "C4"), ("A4", "G4", "E4", "C4"))]
    assert not found(run(TPTS + SAXES, *line), "section_unison")
    held = [s("Cmaj7", "E5 B4 G4 D4", "- - G4 E4 C3")] * 3  # a held note is not a line
    assert found(run(TPTS + SAXES, *held), "section_unison")


def test_bass_doubling_is_normal():
    r = run(SAXES + BONES, s("G7", "B4 A4 F4 D4 G2", "E4 B3 F3 G2"))
    assert not found(r, "section_unison"), r["issues"]


def test_declared_unison_is_quiet():
    r = run(TPTS + SAXES, s("C", "C5 C5 C5 C5", "C5 C5 C4 C4 C3", role="unison"))
    assert not new(r) and not found(r, "doubling")


# ── above the lead ──

def test_alto_above_the_lead_trumpet():
    r = run(TPTS + SAXES, s("Cmaj9", "B4 G4 E4 D4", "D5 A4 F#4 C4 C3"))
    (i,) = found(r, "above_lead")
    assert i["voices"] == ["as1"] and i["severity"] == "warning"
    r = run(TPTS + SAXES, s("Cmaj9", "B4 G4 E4 D4", "D5 A4 F#4 C4 C3", dynamic={"trumpets": "mf", "saxes": "p"}))
    assert found(r, "above_lead")[0]["severity"] == "info"


def test_sax_lead_under_brass_punches():
    sl = s("Cmaj9", "E5 B4 G4 D4", "C5 A4 F#4 C4 C3")
    assert not found(run(TPTS + SAXES, sl), "above_lead")
    assert found(run(TPTS + SAXES, sl, lead="as1"), "above_lead")[0]["voices"] == ["tpt1"]


def test_melody_an_octave_up_is_not_above_the_lead():
    r = run(TPTS + SAXES, s("C6", "C6 - - -", "C5 A4 G4 E4 C3"), lead="as1")
    assert not found(r, "above_lead")


def test_resting_lead_checks_nothing():
    assert not found(run(TPTS + SAXES, s("Cmaj9", "- - - -", "D5 B4 G4 E4 C3")), "above_lead")


# ── low tensions doubled ──

def test_low_tension_doubled():
    r = run(TPTS + BONES, s("Cmaj9", "E5 D5 B4 G4", "G4 E4 B3 D3"))
    (i,) = found(r, "low_tension_doubling")
    assert i["voices"] == ["tb4", "tpt2"] and "the 9 of Cmaj9" in i["message"]


@pytest.mark.parametrize("chord, tpts, bones", [
    ("Cmaj9", "E5 D5 B4 G4", "G4 E4 B3 D4"),   # doubled, but not low
    ("Cmaj9", "E5 C5 B4 G4", "G4 E4 A3 D3"),   # low, not doubled
    ("Cmaj7", "E5 C5 B4 G4", "G4 E4 G3 C3"),   # a chord tone
    ("C/D", "E5 D5 C5 G4", "G4 E4 C4 D3"),     # the written bass
    ("G7b9", "B4 Ab4 G4 F4", "F4 D4 B3 G2"),   # half step in a closed voicing
])
def test_other_tensions_are_fine(chord, tpts, bones):
    r = run(TPTS + BONES, s(chord, tpts, bones))
    assert not found(r, "low_tension_doubling") and not found(r, "minor_ninth"), r["issues"]


def test_bari_doubling_alto_1_may_hit_a_low_tension():
    line = [s("Cmaj9", "G5 E5 D5 B4", "D4 B3 G3 E3 D3"), s("Cmaj9", "G5 E5 C5 B4", "E4 C4 A3 G3 E3")]
    assert not found(run(TPTS + SAXES, *line), "low_tension_doubling")


# ── existing checks, by section ──

def test_low_interval_between_sections():
    r = run(SAXES + BONES, s("Bb7", "D5 Bb4 Ab4 F4 D2", "D4 Ab3 F3 Bb1"))
    assert {"bs", "tb4"} in [set(i["voices"]) for i in found(r, "low_interval")]


def test_technique_per_section():
    sl = {"chord": "Cmaj7", "duration": "1/2", "pitches": ["E5", "C5", "B4", "G4", "B4", "E3", "G2", "C2"]}
    assert found(run(TPTS + BONES, sl), "spacing")
    r = run(TPTS + BONES, {**sl, "technique": {"trombones": "spread"}})
    assert not found(r, "spacing")
    assert [p["technique"] for p in r["slices"][0]["sections"].values()] == ["close", "spread"]


def test_structure_excuses_only_its_section():
    r = run(TPTS + BONES, s("C7", "F5 E5 Bb4 G4", "F4 C4 G3 D3", technique={"trombones": "quartal"}))
    assert {i["voices"][0]: i["severity"] for i in found(r, "avoid_note")} == {"tpt1": "warning", "tb1": "info"}


def test_parallel_approach_while_a_section_rests():
    r = run(TPTS + BONES, s("C6", "G#5 F5 C#5 Bb4", "- - - -", role="chromatic approach", duration="1/8"),
            s("C6", "A5 F#5 D5 B4", "C4 G3 E3 C2"))
    assert not found(r, "approach"), r["issues"]
