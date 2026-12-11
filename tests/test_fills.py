"""Fills in wind parts: slashes and chord symbols (M19)."""

import copy

import pytest

from musescore_bridge import fills as F
from musescore_bridge import layout as L

CFG, Q = L.load_config(), 480
BAR = 4 * Q
NAMES = {"whole": (1, 1), "half": (1, 2), "quarter": (1, 4), "eighth": (1, 8)}


def score(bars, texts, piano, own=(), instrument="trumpet", tr=(0, 0), concert=True, marks=()):
    """bars: lists of (kind, length in eighths) on staff 0, kind n, r or s; piano: [(tick, symbol)] on staff 1."""
    main = {"concert_pitch": concert, "bars": [], "marks": [], "rests": [], "texts": [],
            "staves": [{"index": i, "part_name": n, "instrument_id": x, "staff_in_part": 0,
                        "transposition": {"diatonic": t[0], "chromatic": t[1]}}
                       for i, (n, x, t) in enumerate((("Tpt", instrument, tr), ("Pno", "piano", (0, 0))))],
            "harmonies": [{"tick": t, "staff": 1, "text": x, "visible": True} for t, x in piano]
            + [{"tick": t, "staff": 0, "text": x, "visible": v} for t, x, v in own],
            "wording": [{"tick": t, "staff": 0, "text": x, "visible": True, "kind": "expression"} for t, x in texts],
            "rehearsal_marks": [{"tick": i * BAR, "text": t} for i, t in marks]}
    for i, b in enumerate(bars):
        st, at = {"notes": 0, "slashes": 0, "rests": 0, "repeats": 0}, i * BAR
        for kind, n in b:
            st[{"n": "notes", "r": "rests", "s": "slashes"}[kind]] += 1
            if kind == "s":
                st.setdefault("first_slash", at)
            if kind == "r":
                main["rests"].append({"bar": i, "staff": 0, "voice": 0, "tick": at, "duration": {"n": n, "d": 8},
                                      "tuplet": False, "visible": True, "full": n == 8})
            at += n * Q // 2
        main["bars"].append({"index": i, "number": i + 1, "tick": i * BAR, "len": BAR, "irregular": False,
                             "timesig": {"n": 4, "d": 4}, "barline": "NORMAL", "break_mmr": False, "breaks": [],
                             "staves": [st, {"notes": 0, "slashes": 4, "rests": 0, "repeats": 0, "first_slash": i * BAR}]})
    return {"main": main, "parts": [], "part_titles": [], "division": Q}


def beats(p):
    return [x["tick"] / Q for x in p["slashes"]]


REST, NOTES, SLASHES = [("r", 8)], [("n", 8)], [("s", 2)] * 4


def test_fill_is_one_bar_and_fills_go_to_the_next_note_or_section():
    chords = [(0, "C-6"), (2 * BAR, "F-7")]
    bars = [REST, REST, REST, NOTES, REST]
    one = F.plan(score(bars, [(0, "fill")], chords), CFG)
    assert beats(one) == [0, 1, 2, 3] and [c["text"] for c in one["chords"]] == ["C-6"]
    many = F.plan(score(bars, [(0, "Fills around vocal")], chords), CFG)
    assert beats(many) == list(range(12)) and many["report"][0]["measures"] == "1-3"
    assert [(c["tick"], c["text"]) for c in many["chords"]] == chords
    assert len(beats(F.plan(score(bars, [(0, "fills")], chords, marks=((0, "A"), (2, "B"))), CFG))) == 8
    assert len(beats(F.plan(score(bars, [(0, "fills")], chords), CFG, [{"staff": 0, "measure": 1, "bars": 2}]))) == 8


def test_written_notes_stay_and_the_chord_already_sounding_is_written():
    p = F.plan(score([NOTES, [("n", 4), ("r", 4)]], [(BAR, "fill")], [(0, "C-6")]), CFG)
    assert beats(p) == [6, 7] and p["chords"] == [{"staff": 0, "tick": BAR + 2 * Q, "text": "C-6"}]


def test_text_dragged_inside_a_rest_and_rest_off_the_beat():
    assert beats(F.plan(score([REST], [(Q * 3 // 2, "fills")], [(0, "C7")]), CFG)) == [0, 1, 2, 3]
    p = F.plan(score([[("n", 1), ("r", 7)]], [(0, "fill")], [(0, "C7")]), CFG)
    assert beats(p) == [1, 2, 3] and p["lead"] == [{"staff": 0, "tick": Q // 2, "n": 1, "d": 8}]


def test_hidden_symbols_are_shown_and_own_ones_not_repeated():
    p = F.plan(score([REST], [(0, "fill")], [(0, "C7")], own=[(0, "C7", False)]), CFG)
    assert p["show"] == [{"staff": 0, "tick": 0}] and not p["chords"]
    p = F.plan(score([REST], [(0, "fill")], [(0, "C7")], own=[(Q, "C7", True)]), CFG)
    assert not p["show"] and not p["chords"]


def test_transposed_for_a_staff_shown_at_written_pitch():
    p = F.plan(score([REST], [(0, "fill")], [(0, "C-6")], tr=(-1, -2), concert=False), CFG)
    assert p["chords"][0]["text"] == "D-6"


def test_left_alone():
    assert F.plan(score([REST], [(0, "fill")], [(0, "C7")], instrument="drumset"), CFG)["report"] == []
    assert F.plan(score([REST], [(0, "drum fill")], [(0, "C7")]), CFG)["report"] == []
    p = F.plan(score([NOTES], [(0, "fill")], [(0, "C7")]), CFG)
    assert not p["report"] and p["left_alone"]
    # Slashes there already: their length is the user's choice.
    assert F.plan(score([SLASHES, REST], [(0, "fills")], [(0, "C7")], own=[(0, "C7", True)]), CFG)["report"] == []
    with pytest.raises(ValueError):
        F.plan(score([REST], [(0, "fill")], []), CFG, [{"staff": 0, "measure": 9, "bars": 2}])


def test_checker_blocks_until_written_then_finds_no_chord_difference():
    chords = [(0, "C-6"), (2 * BAR, "F-7")]
    bars = [NOTES, REST, NOTES]
    raw = score(bars, [(BAR, "fill")], chords)
    assert any("write_fills" in b for b in L.check(raw, CFG)["export"]["blocking"])
    done = score([NOTES, SLASHES, NOTES], [(BAR, "fill")], chords, own=[(BAR, "C-6", True)])
    out = L.check(done, CFG)
    # C-6 written again at the fill, F-7 not shown over written notes: no difference.
    assert out["chord_symbols"] == [] and not any("write_fills" in b for b in out["export"]["blocking"])
    wrong = copy.deepcopy(done)
    wrong["main"]["harmonies"][-1]["text"] = "C7"
    assert L.check(wrong, CFG)["chord_symbols"]


def test_fills_block_only_in_the_parts_read():
    # A fill whose chord symbols are hidden in the conductor's score: with its
    # part not read, they would look missing (get_part_layout on other parts).
    raw = score([REST, NOTES], [(0, "fill")], [(0, "C-6")])
    assert F.plan(raw, CFG)["report"] and len(L.fills_blocking(raw, CFG)) == 1  # no parts: the main score's
    tpt = {"title": "Tpt", "content": {"staves": [dict(raw["main"]["staves"][0], index=0)], "harmonies": []}}
    pno = {"title": "Pno", "content": {"staves": [dict(raw["main"]["staves"][1], index=0)], "harmonies": []}}
    raw["part_titles"], raw["parts"] = ["Tpt", "Pno"], [pno]
    assert L.fills_blocking(raw, CFG) == []
    raw["parts"] = [tpt]
    assert len(L.fills_blocking(raw, CFG)) == 1
