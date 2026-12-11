"""Time signatures before export (M19)."""

import pytest

from musescore_bridge import meter as M


def content(bars, sigs, first=1):
    """bars: [(n, d, length in wholes)]; sigs: [(bar index, n, d, {changes})]."""
    out, tick = [], 0
    for i, (n, d, length) in enumerate(bars):
        out.append({"number": i + first, "tick": tick, "len": int(length * 1920), "timesig": {"n": n, "d": d},
                    "irregular": length != n / d})
        tick += out[-1]["len"]
    return {"bars": out, "timesigs": [{"tick": out[i]["tick"], "staff": 0, "n": n, "d": d, "type": 0, "top": "", "bottom": "",
                                       "visible": True, **extra} for i, n, d, extra in sigs]}


def test_right_signatures():
    assert M.check(content([(4, 4, 1)] * 3 + [(2, 4, .5), (4, 4, 1)], [(0, 4, 4, {"type": 1}), (3, 2, 4, {}), (4, 4, 4, {})])) == []
    assert M.check(content([(2, 2, 1)] * 2, [(0, 2, 2, {"type": 2})])) == []
    assert M.check(content([(5, 4, 1.25)], [(0, 5, 4, {"top": "3+2"})])) == []


def test_the_sign_must_say_the_real_meter():
    for extra, text in (({"type": 2}, "barred C is shown"), ({"type": 1, "n": 2, "d": 2}, "C is shown"), ({"top": "3"}, "3/4 is shown")):
        n, d = extra.get("n", 4), extra.get("d", 4)
        found = M.check(content([(n, d, 1)] * 2, [(0, 4, 4, extra)]))
        assert len(found) == 1 and found[0][0] == 1 and text in found[0][1], found


def test_a_change_must_be_shown():
    bars = [(4, 4, 1), (2, 4, .5), (2, 4, .5), (4, 4, 1)]
    assert M.check(content(bars, [(0, 4, 4, {}), (1, 2, 4, {"visible": False}), (3, 4, 4, {})])) == [
        (2, "in 2/4, but the last time signature shown is 4/4")]


def test_staves_must_agree():
    c = content([(4, 4, 1)], [(0, 4, 4, {}), (0, 4, 4, {"staff": 1, "type": 1})])
    assert "different time signatures: 4/4, C" in M.check(c)[0][1]


def test_bar_lengths():
    sig = [(0, 4, 4, {})]
    assert M.check(content([(4, 4, .25), (4, 4, 1), (4, 4, .75)], sig, first=0)) == []             # pickup, completed
    assert M.check(content([(4, 4, .25), (4, 4, 1), (4, 4, 1)], sig, first=0)) == []
    assert M.check(content([(4, 4, 1), (4, 4, .75), (4, 4, .25), (4, 4, 1)], sig)) == []           # split at a repeat
    assert M.check(content([(4, 4, 1), (4, 4, .75), (4, 4, 1)], sig)) == [(2, "the bar is 3/4 long in 4/4")]


def test_suggestions_only_for_plain_numbers():
    c = content([(4, 4, 1), (2, 2, 1), (3, 4, .75), (4, 4, 1)], [(0, 4, 4, {}), (1, 2, 2, {}), (2, 3, 4, {}), (3, 4, 4, {"type": 1})])
    assert M.suggestions(c) == [{"shown": "4/4", "could_be": "C", "measures": [1]},
                                {"shown": "2/2", "could_be": "barred C", "measures": [2]}]


Q, H, E, DOT = ("<sym>metNoteQuarterUp</sym>", "<sym>metNoteHalfUp</sym>", "<sym>metNote8thUp</sym>",
                "<sym>metAugmentationDot</sym>")


@pytest.mark.parametrize("n, d, text, beat", [
    (4, 4, Q + '<font face="MuseJazz Text"/> = 164', None), (3, 4, Q + " = 90", None), (2, 2, H + " = 120", None),
    (12, 8, Q + DOT + " = 60", None), (12, 8, Q + " " + DOT + " = 60", None),
    (7, 8, E + " = 200", None), (4, 4, H + " = 82", "quarter note"), (2, 2, Q + " = 164", "half note"),
    (6, 8, Q + " = 90", "dotted quarter note"), (4, 4, Q + DOT + " = 90", "quarter note"),
    (4, 4, "Medium swing", None), (2, 2, Q + " = " + H, None), (2, 2, "Swing " + Q + " = c. 160", "half note"),
])
def test_the_tempo_uses_the_beat_of_the_meter(n, d, text, beat):
    c = content([(n, d, n / d)] * 2, [(0, n, d, {})])
    c["tempos"] = [{"tick": 0, "text": text, "visible": True}]
    found = M.check_tempos(c)
    assert (not found) if beat is None else found[0][0] == 1 and found[0][1].endswith(f"the beat in {n}/{d} is a {beat}")
