"""Rests inside a bar (M18): grouped by beat, never across one from off the beat."""

from fractions import Fraction as F

import pytest

from musescore_bridge import layout as L
from musescore_bridge import rests as R

C = {"n": 4, "d": 4}


def s(a, b, ts=C):
    return [str(x) for x in R.spell(F(a), F(b), F(ts["n"], ts["d"]), ts)]


@pytest.mark.parametrize("a,b,want", [
    ("1/8", "1", ["1/8", "1/4", "1/2"]),            # the user's example
    ("1/16", "1", ["1/16", "1/8", "1/4", "1/2"]),   # a sixteenth, then never a quarter rest
    ("1/4", "1", ["1/4", "1/2"]),
    ("0", "5/8", ["1/2", "1/8"]),
    ("5/8", "7/8", ["1/8", "1/8"]),                 # not a quarter rest across beat 4
    ("3/8", "3/4", ["1/8", "1/4"]),
    ("0", "1", ["1"]),
])
def test_spell_four_four(a, b, want):
    assert s(a, b) == want
    assert s(a, b, {"n": 2, "d": 2}) == want


def test_spell_other_meters():
    assert s("1/8", "3/4", {"n": 3, "d": 4}) == ["1/8", "1/4", "1/4"]
    assert s("1/8", "3/4", {"n": 6, "d": 8}) == ["1/4", "3/8"]
    assert s("1/8", "5/8", {"n": 5, "d": 8}) == ["1/2"]  # no single beat: as before


def test_two_beats():
    half = "a half rest covers beats 2 and 3"
    for a in ("0", "1/2"):                                     # first two, last two beats
        b = str(F(a) + F(1, 4))
        assert p((a, "1/4"), (b, "1/4")) == "more rests than needed"
        assert s(a, F(a) + F(1, 2)) == ["1/2"]
    assert s("1/4", "3/4") == ["1/4", "1/4"]
    assert p(("1/4", "1/2")) == half
    assert p(("1/4", "1/2"), ("3/4", "1/4")) == half            # quarter + half instead
    assert p(("1/4", "1/2"), ts={"n": 2, "d": 2}) == half
    five = {"n": 5, "d": 4}
    assert p(("1/4", "1/2"), ts=five) is None
    assert s("1/4", "5/4", five) == ["1/4", "1/4", "1/2"]
    assert p(("3/4", "1/4"), ("1", "1/4"), ts=five) == "more rests than needed"
    three = {"n": 3, "d": 4}
    assert p(("1/4", "1/2"), ts=three) is None and p(("1/4", "1/4"), ("1/2", "1/4"), ts=three) is None


def test_every_gap_adds_up_and_is_accepted():
    grid = [F(i, 16) for i in range(29)]
    for ts in (C, {"n": 3, "d": 4}, {"n": 2, "d": 2}, {"n": 6, "d": 8}, {"n": 5, "d": 4}, {"n": 7, "d": 4}):
        bar = F(ts["n"], ts["d"])
        for a in grid:
            for b in grid:
                if a < b <= bar and (a, b) != (0, bar):
                    out, pos, run = R.spell(a, b, bar, ts), a, []
                    for v in out:
                        run.append((pos, v))
                        pos += v
                    assert pos == b and R.problem(run, bar, ts) is None, (ts, a, b, out)


def p(*run, ts=C):
    return R.problem([(F(a), F(d)) for a, d in run], F(ts["n"], ts["d"]), ts)


def test_problems():
    assert "half rest starts off the beat" in p(("1/8", "1/2"), ("5/8", "1/4"), ("7/8", "1/8"))
    assert "quarter rest starts off the beat" in p(("1/16", "1/4"))
    assert "quarter rest starts off the beat" in p(("1/8", "1/4"))
    assert "middle of a beat" in p(("0", "3/8"))
    assert p(("0", "1/4"), ("1/4", "1/4")) == "more rests than needed"


def test_accepted():
    assert p(("1/8", "1/8"), ("1/4", "3/4")) is None          # dotted half
    assert p(("1/8", "1/8"), ("1/4", "1/4"), ("1/2", "1/2")) is None
    assert p(("1/16", "3/16")) is None                        # dotted eighth to the beat


def raw(items, number=1, notes=1, length=1920, full=False):
    bar = {"index": 0, "number": number, "tick": 0, "len": length, "timesig": C,
           "staves": [{"notes": notes, "slashes": 0, "rests": 1, "repeats": 0}]}
    rs = [{"bar": 0, "staff": 0, "voice": 0, "tick": t, "duration": {"n": n, "d": d}, "tuplet": tup, "visible": vis,
           "full": full}
          for t, n, d, tup, vis in items]
    return {"division": 480, "main": {"bars": [bar], "rests": rs, "staves": [{"index": 0, "part_name": "Tpt"}]}}


def test_plan():
    plan = L.plan_rests(raw([(240, 1, 2, False, True), (1200, 1, 4, False, True), (1680, 1, 8, False, True)]))
    assert plan["runs"] == [{"staff": 0, "voice": 0, "tick": 240,
                             "rests": [{"n": 1, "d": 8}, {"n": 1, "d": 4}, {"n": 1, "d": 2}]}]
    assert plan["report"][0]["now"] == ["1/2", "1/4", "1/8"]


def test_plan_leaves_alone():
    assert not L.plan_rests(raw([(240, 1, 2, True, True)]))["runs"]         # tuplet
    assert not L.plan_rests(raw([(240, 1, 2, False, False)]))["runs"]       # hidden
    extra_voice = L.plan_rests(raw([(0, 1, 2, False, True), (960, 1, 2, False, True)]))
    assert not extra_voice["report"]


def test_silent_bar_becomes_a_full_measure_rest():
    for items in ([(0, 1, 4, False, True), (480, 1, 4, False, True), (960, 1, 2, False, True)], [(0, 1, 1, False, True)]):
        plan = L.plan_rests(raw(items, notes=0))
        assert plan["full"] == [{"staff": 0, "voice": 0, "tick": 0}] and not plan["runs"]
    assert not L.plan_rests(raw([(0, 4, 4, False, True)], notes=0, full=True))["report"]


def test_pickup_is_counted_from_its_end():
    # One-beat pickup: eighth rest + eighth note is beat 4 of a full bar.
    assert not L.plan_rests(raw([(0, 1, 8, False, True)], number=0, length=480))["runs"]
