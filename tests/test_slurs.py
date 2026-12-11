"""Slurs (M14, DECISIONS.md D28): reading, write planning, read-back
comparison, copying. No MuseScore needed."""

import pytest

from musescore_bridge.copying import load_instrument_map, plan_copy
from musescore_bridge.reading import format_passage
from musescore_bridge.validator import load_config
from musescore_bridge.writing import WriteError, cut_slur_warnings, plan_section, plan_write, verify_slurs

D, W = 480, 1920


def staff(i):
    return {"index": i, "instrument_id": "bb-trumpet", "long_name": f"Trumpet {i + 1}", "part_name": f"Trumpet {i + 1}",
            "transposition": {"diatonic": -1, "chromatic": -2}}


MEASURES = [{"index": i, "number": i + 1, "tick": i * W, "len": W, "irregular": False, "timesig": {"n": 4, "d": 4}}
            for i in range(4)]
SCORE = {"division": D, "measures": MEASURES, "staves": [staff(0), staff(1), staff(2)]}
EVENTS = [
    {"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"]},
    {"measure": 1, "offset": "1/4", "duration": "1/8", "pitches": ["D5"], "tuplet": "3:2"},
    {"measure": 1, "offset": "1/3", "duration": "1/8", "pitches": ["E5"], "tuplet": "3:2"},
    {"measure": 1, "offset": "5/12", "duration": "1/8", "pitches": ["F5"], "tuplet": "3:2"},
    {"measure": 1, "offset": "1/2", "duration": "1/4", "pitches": []},
    {"measure": 2, "offset": "0", "duration": "1", "pitches": ["G5"]},
]


def slur(m, off, em, eoff, **kw):
    return {"measure": m, "offset": off, "end_measure": em, "end_offset": eoff, **kw}


def plan(slurs, events=EVENTS, voice=1):
    return plan_write(SCORE, 0, 1, 2, voice, events, {"events": []}, "fail_if_not_empty", slurs)[0]


def ticks(params):
    return [(s["tick"], s["end_tick"]) for s in params["slurs"]]


def raw_slur(tick, end, track=0, end_track=None):
    def m(t):
        x = MEASURES[t // W]
        return {"number": x["number"], "tick": x["tick"]}
    return {"tick": tick, "end_tick": end, "track": track, "end_track": track if end_track is None else end_track,
            "start_measure": m(tick), "end_measure": m(end)}


def read(slurs, measures=MEASURES[:2], **kw):
    return format_passage({"division": D, "concert_pitch": True, "staff": staff(0), "measures": measures,
                           "voices": [], "slurs": slurs, **kw})


# ── Reading ─────────────────────────────────────────────────────────

def test_read_end_is_the_start_of_the_last_note():
    # Ends on the downbeat of m.2: m.2 offset 0, not m.1 offset 1 (hairpins differ).
    assert read([raw_slur(D, W)])["slurs"] == [slur(1, "1/4", 2, "0", voice=1)]


def test_read_slur_outside_the_measures_read():
    out = read([raw_slur(0, W), raw_slur(W + D, 2 * W)], measures=MEASURES[1:2])
    assert out["slurs"] == [slur(1, "0", 2, "0", voice=1), slur(2, "1/4", 3, "0", voice=1)]


def test_read_cross_voice_and_cross_staff():
    assert read([raw_slur(0, D, 0, 1)])["slurs"] == [slur(1, "0", 1, "1/4", voice=1, end_voice=2)]
    assert read([raw_slur(0, D, 0, 4)])["slurs"] == [slur(1, "0", 1, "1/4", voice=1, end_staff=1)]


def test_read_zero_length_slur_is_a_warning():
    out = read([raw_slur(D, D)])
    assert out["slurs"] == [] and "grace note" in out["warnings"][0]


def test_read_old_plugin_and_unread():
    raw = {"division": D, "concert_pitch": True, "staff": staff(0), "measures": MEASURES[:1], "voices": []}
    assert format_passage(raw)["slurs"] == []
    assert read([], slurs_unread="refused")["warnings"] == ["slurs not read: refused"]


# ── Planning ────────────────────────────────────────────────────────

def test_plan_ticks_tuplets_and_barline():
    assert ticks(plan([slur(1, "1/3", 2, "0"), slur(1, "0", 1, "1/3")])) == [(0, 640), (640, W)]


def test_plan_without_slurs():
    assert plan(None)["slurs"] == [] and plan([])["slurs"] == []


def test_plan_nested_slurs_and_equivalent_fractions():
    assert ticks(plan([slur(1, 0, 2, 0), slur(1, "0", 1, "2/8")])) == [(0, D), (0, W)]


@pytest.mark.parametrize("bad,text", [
    (slur(1, "1/2", 2, "0"), "starts at"),           # rest
    (slur(1, "0", 1, "1/2"), "ends at"),             # rest
    (slur(1, "0", 2, "1"), "START of the last"),     # release, not attack
    (slur(1, "0", 3, "0"), "inside the range"),
    (slur(1, "1/4", 1, "0"), "later note"),
    (slur(1, "0", 1, "0"), "later note"),
    (slur(1, "0", 2, "0", voice=2), "voice being written"),
    (slur(1, "0", 2, "0", end_staff=1), "voice being written"),
    ({"measure": 1, "offset": "0"}, "needs"),
])
def test_plan_refuses(bad, text):
    with pytest.raises(WriteError) as e:
        plan([bad])
    assert e.value.code == "bad_slur" and text in str(e.value)


def test_plan_refuses_duplicates():
    with pytest.raises(WriteError) as e:
        plan([slur(1, "0", 2, "0"), slur(1, 0, 2, 0)])
    assert "twice" in str(e.value)


def test_read_slurs_can_be_written_back():
    got = read([raw_slur(D, W)])["slurs"]
    assert ticks(plan(got)) == [(D, W)]


def test_section_slurs_per_part():
    parts = [{"staff": 1, "events": EVENTS, "slurs": [slur(1, "0", 2, "0")]}, {"staff": 2, "events": EVENTS}]
    params, _ = plan_section(SCORE, 1, 2, parts, {}, "replace")
    assert [ticks(p) for p in params] == [[(0, W)], []]
    parts[1]["slurs"] = [slur(1, "1/2", 2, "0")]
    with pytest.raises(WriteError) as e:
        plan_section(SCORE, 1, 2, parts, {}, "replace")
    assert "part 1 (staff 2" in str(e.value)


# ── Read-back ───────────────────────────────────────────────────────

def test_verify_slurs():
    want = plan([slur(1, "0", 2, "0")])["slurs"]
    assert verify_slurs(want, read([raw_slur(0, W)]), 1) == []
    assert "not found" in verify_slurs(want, read([]), 1)[0]
    assert "not requested" in verify_slurs([], read([raw_slur(0, W)]), 1)[0]
    assert verify_slurs([], read([raw_slur(0, W, 1)]), 1) == []  # voice 2's


def test_verify_slur_ending_on_another_staff():
    want = plan([slur(1, "0", 2, "0")])["slurs"]
    assert "another voice or staff" in verify_slurs(want, read([raw_slur(0, W, 0, 4)]), 1)[0]


def test_verify_ignores_a_slur_passing_over_the_range():
    assert verify_slurs([], read([raw_slur(0, 2 * W)], measures=MEASURES[1:2]), 1) == []


def test_cut_slur_warnings():
    existing = read([raw_slur(0, W), raw_slur(W, W + D), raw_slur(W + D, 2 * W), raw_slur(0, 2 * W)],
                    measures=MEASURES[1:2])
    warns = cut_slur_warnings(existing, 2, 2)
    assert len(warns) == 2
    assert "from m.1 offset 0 to m.2 offset 0" in warns[0] and "to m.3 offset 0" in warns[1]


# ── Copying ─────────────────────────────────────────────────────────

def test_copy_takes_the_slurs_inside_the_range():
    evs = [{"measure": 1, "offset": "0", "duration": "1/2", "pitches": ["C5"], "voice": 1},
           {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["D5"], "voice": 1}]
    src = read([raw_slur(0, 2 * D), raw_slur(2 * D, W)], measures=MEASURES[:1])
    src["events"] = evs
    parts, report = plan_copy(SCORE, 0, [1, 2], src, 1, "-M3", load_config(), load_instrument_map())
    assert [p["slurs"] for p in parts] == [[slur(1, "0", 1, "1/2")]] * 2
    assert any("leaves the range" in w for w in report["warnings"])
