"""Piano parts on one staff (M34)."""

from musescore_bridge import layout, piano

CFG = layout.load_config()


def count(kind):
    return {"notes": 4 * (kind == "n"), "slashes": {"s": 4, "h": 2}.get(kind, 0), "repeats": int(kind == "%"),
            "rests": int(kind == ".")}


def content(treble, bass, **more):
    """One letter per bar: n notes, s slashes, h slashes in another rhythm, % repeat sign, . rest."""
    bars = [{"number": i + 1, "tick": i * 1920, "len": 1920, "breaks": [], "barline": "NORMAL",
             "staves": [count(t), count(b)]} for i, (t, b) in enumerate(zip(treble, bass))]
    staves = [{"index": k, "instrument_id": "piano", "staves_in_part": 2, "staff_in_part": k, "part_name": "Piano",
               "long_name": "Piano", "short_name": "Pno."} for k in (0, 1)]
    return {"staves": staves, "bars": bars, "harmonies": [], "texts": [], "marks": [], "rehearsal_marks": [], **more}


def cleared(treble, bass):
    return [c["tick"] // 1920 + 1 for c in piano.plan({"main": content(treble, bass)}, CFG)["clear"]]


def test_only_doubled_slashes_are_cleared():
    assert cleared("ssnn.s", "s.ns s".replace(" ", ".")) == [1, 6]


def test_repeat_signs_follow_what_they_repeat():
    assert cleared("s%%n%", "s%%n%") == [1, 2, 3]


def test_another_rhythm_is_left_alone():
    p = piano.plan({"main": content("ss", "hs")}, CFG)
    assert [c["tick"] for c in p["clear"]] == [1920]
    assert p["left_alone"][0]["measures"] == "1"


def test_chord_symbols_are_hidden_only_if_the_treble_shows_them():
    h = [{"tick": 0, "staff": 0, "visible": True, "text": "C7"}, {"tick": 0, "staff": 1, "visible": True, "text": "C7"},
         {"tick": 1920, "staff": 1, "visible": True, "text": "F7"}]
    assert piano.plan({"main": content("ss", "ss", harmonies=h)}, CFG)["hide"] == [{"staff": 1, "tick": 0}]


def part(bass, staves, **more):
    c = content("s" * len(bass), bass, **more)
    lines = [{"start_tick": i * 1920, "end_tick": (i + 4) * 1920, "locked": False, "staves": st}
             for i, st in zip(range(0, len(bass), 4), staves)]
    return {"title": "Piano", "content": c, "layout": {"pages": [{"systems": lines}], "mmrests": []}}


def test_lines_with_an_empty_bass_staff():
    assert piano.empty_lines(part("....n.......", [[0, 1], [0, 1], [0]]), CFG) == [(0, 3, False)]
    text = [{"tick": 0, "staff": 1, "visible": True, "text": "x", "system": False}]
    assert piano.empty_lines(part("....", [[0, 1]], texts=text), CFG) == [(0, 3, True)]


def test_a_line_starts_where_the_left_hand_enters():
    raw = part("." * 12 + "nnnn" + "." * 8, [[0, 1]] * 6)
    p = layout.make_part(raw, [layout.Section(0, 23, "A")], CFG)
    assert p.two_hands == {12, 13, 14, 15}
    lines = layout.plan_lines(p, CFG)
    assert (12, 15) in lines


def test_other_instruments_are_not_concerned():
    c = content("ss", "ss")
    for s in c["staves"]:
        s["instrument_id"] = "marimba"
    assert piano.plan({"main": c}, CFG)["clear"] == []
    assert piano.two_hands(c, CFG) is None
