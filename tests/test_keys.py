"""Written keys of transposing instruments (M35)."""

import copy

import pytest

from musescore_bridge import keys as K
from musescore_bridge import server
from musescore_bridge.pitch import name_to_tpc, tpc_to_name

# Transposition (written -> sounding) as MuseScore gives it: (concert key, diatonic, chromatic).
TRUMPET_F_SHARP = (6, -2, -2)  # written Ab, not G#
TRUMPET_C = (0, -1, -2)  # written D
TENOR_B_SHARPS = (5, -1, -2)  # written C#, the setting "None"


def staff(*changes, index=0, name="Trumpet"):
    return {"staff": index, "name": name,
            "changes": [{"tick": t, "concert": k, "diatonic": d, "chromatic": c} for t, (k, d, c) in changes]}


def raw(key, notes, chords=(), part_chords=()):
    """notes: concert names, one per 480 ticks; "~" ties to the note before."""
    s = staff((0, key))
    move = K.Staff(s).keys[0]["move"]
    out = []
    for i, n in enumerate(notes):
        tpc = name_to_tpc(n.strip("~"))
        out.append({"staff": 0, "track": 0, "tick": 480 * i, "grace": -1, "note": 0, "pitch": tpc * 7 % 12,
                    "tpc1": tpc, "tpc2": tpc + move, "tie_back": n.startswith("~"), "slash": False})
    return {"concert_pitch": True, "bars": [{"tick": 1920 * i, "number": i + 1} for i in range(4)], "staves": [s],
            "notes": out, "harmonies": [{"staff": 5, "tick": t, "text": c, "visible": True} for t, c in chords],
            "parts": [{"title": "Trumpet", "staves": [s],
                       "harmonies": [{"staff": 0, "tick": t, "text": c, "visible": True} for t, c in part_chords]}]}


def names(r):
    new = {n["tick"]: n["tpc2"] for n in K.plan(r)["notes"]}
    return " ".join(tpc_to_name(new.get(n["tick"], n["tpc2"])) for n in r["notes"])


@pytest.mark.parametrize("key, written, shifted", [
    (TRUMPET_F_SHARP, "Ab", True), (TRUMPET_C, "D", False), (TENOR_B_SHARPS, "C#", False),
    ((6, -6, -9), "Eb", True), ((6, -5, -9), "9 sharps", False), ((-6, -1, -2), "Ab", False), ((0, -8, -14), "D", False),
    ((0, -4, -7), "G", False), ((0, -2, -3), "Eb", False)])
def test_written_key(key, written, shifted):
    k = K.Staff(staff((0, key))).keys[0]
    assert (K.key_name(k["written"]), k["shifted"]) == (written, shifted)


def test_key_changes():
    s = K.Staff(staff((0, TRUMPET_F_SHARP), (1920, TRUMPET_C)))
    assert [K.key_name(s.at(t)["written"]) for t in (0, 1919, 1920, 9999)] == ["Ab", "Ab", "D", "D"]


def test_notes_follow_the_chord_in_a_replaced_key():
    notes = ["G", "A", "Bb", "B", "D", "E"]
    assert names(raw(TRUMPET_F_SHARP, notes, [(0, "D7")])) == "A B C C# E F#"
    assert names(raw(TRUMPET_F_SHARP, ["F#", "A#", "C#"], [(0, "F#6/9")])) == "Ab C Eb"
    assert names(raw(TRUMPET_F_SHARP, ["G", "F#"])) == "A Ab"  # no chord symbol
    assert names(raw(TRUMPET_F_SHARP, ["G", "F#"], [(0, "N.C.")])) == "A Ab"


def test_ordinary_key_loses_only_double_accidentals():
    assert names(raw(TRUMPET_C, ["E#", "D#", "C#", "Eb", "Ab"], [(0, "B7")])) == "G E# D# F Bb"


def test_tied_note_keeps_its_spelling():
    r = raw(TRUMPET_F_SHARP, ["F#", "~F#", "F#"], [(0, "D7"), (480, "F#")])
    assert names(r) == "G# G# Ab"


def test_slashes_stay():
    r = raw(TRUMPET_F_SHARP, ["G"])
    r["notes"][0]["slash"] = True
    assert not K.plan(r)["notes"]


def test_chord_roots_from_a_transposed_main_score():
    r = raw(TRUMPET_F_SHARP, ["G", "A"])
    r["concert_pitch"] = False
    r["harmonies"] = [{"staff": 0, "tick": 0, "text": "Fb7", "visible": True}]
    assert names(r) == "A B"


@pytest.mark.parametrize("key, old, new", [
    (TRUMPET_F_SHARP, "Fb7", "E7"), (TRUMPET_F_SHARP, "Fb7/Cb", "E7/B"), (TRUMPET_F_SHARP, "Ab6/9", "Ab6/9"),
    (TRUMPET_F_SHARP, "Ab/C", "Ab/C"), (TRUMPET_F_SHARP, "Bbb-7", "A-7"), (TRUMPET_F_SHARP, "N.C.", "N.C."),
    (TRUMPET_C, "E#-7", "E#-7")])
def test_chord_symbols_of_a_part(key, old, new):
    k = K.Staff(staff((0, key))).keys[0]
    assert K.respell_chord(old, k) == new
    assert K.respell_chord(new, k) == new


def test_seven_sharps_need_the_setting():
    (line,) = K.blocking(raw(TENOR_B_SHARPS, ["B"]))
    assert "from bar 1: written in C#, Db has fewer accidentals" in line and "Auto" in line


class Plugin:
    def __init__(self, state, broken=False):
        self.state, self.broken, self.writes = state, broken, 0

    async def call(self, command, params=None, timeout=None):
        if command == "getSpelling":
            return copy.deepcopy(self.state)
        assert command == "setSpelling"
        self.writes += 1
        for n in params["notes"]:
            next(x for x in self.state["notes"] if x["tick"] == n["tick"])["tpc2"] = n["tpc2"]
        for c in params["chords"]:
            next(h for h in self.state["parts"][0]["harmonies"] if h["tick"] == c["tick"])["text"] = c["new_text"]
        if self.broken:
            self.state["harmonies"][0]["text"] = "E7"


async def test_tool(monkeypatch):
    p = Plugin(raw(TRUMPET_F_SHARP, ["G", "A"], [(0, "D7")], [(0, "Fb7")]))
    monkeypatch.setattr(server, "_call", p.call)
    out = await server.simplify_keys()
    assert out["verified"] and "undo" in out and "keys" not in out
    assert out["notes"] == [{"name": "Trumpet", "measure": 1, "was": "Bbb Cb", "now": "A B"}]
    assert out["chords"] == [{"part": "Trumpet", "measures": [1], "was": "Fb7", "now": "E7"}]
    again = await server.simplify_keys()
    assert p.writes == 1 and "undo" not in again and not again["notes"]


async def test_tool_sees_a_changed_main_score(monkeypatch):
    p = Plugin(raw(TRUMPET_F_SHARP, ["G"], [(0, "D7")], [(0, "Fb7")]), broken=True)
    monkeypatch.setattr(server, "_call", p.call)
    out = await server.simplify_keys()
    assert not out["verified"] and "something else changed" in out["mismatches"]
