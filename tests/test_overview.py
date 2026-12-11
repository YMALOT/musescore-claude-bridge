"""Score overview (M23, D37) on a small hand-built score."""

import pytest

from musescore_bridge import overview, reading, server
from tests.test_layout import BAR, KINDS


def staff(i, name, tr=(0, 0), in_part=0, of=1):
    return {"index": i, "part_name": name, "long_name": name, "instrument_id": "x", "staff_in_part": in_part,
            "staves_in_part": of, "visible": True, "transposition": {"diatonic": tr[0], "chromatic": tr[1]}}


STAVES = [staff(0, "Trumpet 1", (-1, -2)), staff(1, "Alto"), staff(2, "Piano", of=2), staff(3, "Piano", in_part=1, of=2)]


def replies(rows, pickup=False, harmonies=(), marks=((0, "A"), (4, "B")), concert=False):
    """rows: one string of KINDS per staff, one letter per bar."""
    keys = ("notes", "slashes", "rests", "repeats")
    bars = [{"index": i, "number": i if pickup else i + 1, "tick": i * BAR, "len": BAR, "irregular": False,
             "timesig": {"n": 3, "d": 4} if i >= 6 else {"n": 4, "d": 4}, "barline": "NORMAL",
             "staves": [dict(zip(keys, KINDS[r[i]])) for r in rows]} for i in range(len(rows[0]))]
    main = {"concert_pitch": concert, "bars": bars, "staves": STAVES,
            "harmonies": [{"tick": int(b * BAR), "staff": s, "text": t, "visible": v} for b, s, t, v in harmonies],
            "rehearsal_marks": [{"tick": i * BAR, "text": t} for i, t in marks]}
    info = {"division": 480, "measures": bars, "staves": STAVES,
            "key_signatures": [{"tick": 0, "concert_key": -2}, {"tick": 4 * BAR, "concert_key": 1}],
            "tempos": [{"tick": 0, "tempo_bps": 2.0, "text": "Swing"}]}
    return info, {"division": 480, "main": main, "part_in_front": None, "part_titles": [], "parts": []}


ROWS = ["nnnnrrrr", "rrrrrrnw", "ssssss%%", "rrrrrrrr"]


def test_who_plays_where():
    out = overview.build(*replies(ROWS))
    assert out["measures"] == "1..8"
    assert out["staves"] == [
        {"staff": 0, "name": "Trumpet 1", "notes": "1-4", "empty": "5-8"},
        {"staff": 1, "name": "Alto", "notes": "7-8", "empty": "1-6"},
        {"staff": 2, "name": "Piano (staff 1 of 2)", "slashes": "1-6", "repeat_signs": "7-8"},
        {"staff": 3, "name": "Piano (staff 2 of 2)", "empty": "all"},
    ]
    assert out["sections"] == [
        {"name": "A", "measures": "1-4", "bars": 4, "empty_staves": [1, 3]},
        {"name": "B", "measures": "5-8", "bars": 4, "empty_staves": [0, 3]},
    ]


def test_range_keeps_what_is_in_effect():
    out = overview.build(*replies(ROWS), 6, 7)
    assert out["measures"] == "6..7"
    assert out["sections"] == [{"name": "B", "measures": "6-7", "bars": 2, "empty_staves": [0, 3]}]
    assert out["staves"][1] == {"staff": 1, "name": "Alto", "notes": "7", "empty": "6"}
    assert [(k["measure"], k["fifths"]) for k in out["key_signatures"]] == [(5, 1)]
    assert [(t["measure"], t["time"]) for t in out["time_signatures"]] == [(1, "4/4"), (7, "3/4")]
    assert [t["bpm"] for t in out["tempo_marks"]] == [120]


def test_chords_in_concert_pitch_merged_hidden_included():
    # Trumpet shows E-7 for concert D-7; the piano's G7 is hidden; bar 3 disagrees; bar 4 can't be read.
    out = overview.build(*replies(ROWS, harmonies=[
        (0, 0, "Em7", True), (0, 2, "Dm7", True), (0.5, 2, "G7", False), (2, 0, "D7", True), (2, 2, "Cmaj7", True),
        (3, 2, "", True)]))
    assert out["chord_symbols"] == {"1": "Dm7, G7@1/2", "3": "C7 or Cmaj7", "4": "?"}
    assert out["chord_symbol_staves"] == [0, 2]
    assert out["chord_symbols_differ_in"] == [3]
    assert "chord_symbols_differ_in" not in overview.build(*replies(ROWS))


def test_pickup_bar():
    out = overview.build(*replies(ROWS, pickup=True, marks=((1, "A"),)))
    assert out["measures"] == "0..7"
    assert out["staves"][0]["notes"] == "0-3"
    assert out["sections"][0]["measures"] == "1-7"


def test_score_info_of_a_part_that_opens_with_a_long_rest():
    info, _ = replies(ROWS)
    info["barlines"] = [{"index": 1, "number": 2, "type": None}, {"index": 3, "number": 4, "type": "DOUBLE"}]
    info["key_signatures"] = [{"tick": 2 * BAR, "concert_key": 0}, {"tick": 4 * BAR, "concert_key": -3}]
    out = reading.format_score_info(info)
    assert out["barlines"] == [{"measure": 4, "type": "double"}]
    assert [(k["measure"], k["fifths"]) for k in out["key_signatures"]] == [(1, 0), (5, -3)]


def test_refusals():
    info, raw = replies(ROWS)
    with pytest.raises(overview.OverviewError, match="1..8"):
        overview.build(info, raw, 20, 30)
    with pytest.raises(overview.OverviewError, match="main score's tab"):
        overview.build(info, {**raw, "main": None, "part_in_front": "Alto"})


def split(raw, groups):
    """The main score's reply -> the same music as parts, main score unreadable."""
    main, parts = raw["main"], []
    for title, idx in groups:
        parts.append({"title": title, "content": {
            **main, "staves": [{**main["staves"][k], "index": n} for n, k in enumerate(idx)],
            "bars": [{**b, "staves": [b["staves"][k] for k in idx]} for b in main["bars"]],
            "harmonies": [{**h, "staff": idx.index(h["staff"])} for h in main["harmonies"] if h["staff"] in idx]}})
    return {**raw, "main": None, "part_in_front": groups[0][0], "parts": parts}


def test_from_the_parts():
    info, raw = replies(ROWS, harmonies=[(0, 0, "Em7", True), (0, 2, "Dm7", True), (2, 2, "G7", True)])
    whole = overview.build(info, raw)
    # "Horns" holds the trumpet and the alto again: each is listed once.
    out = overview.build(info, split(raw, [("Alto", [1]), ("Trumpet 1", [0]), ("Horns", [0, 1]), ("Piano", [2, 3])]))
    name = {s["staff"]: s["name"] for s in whole["staves"]}
    by_name = {s["name"]: s for s in out["staves"]}
    assert len(out["staves"]) == 4
    for s in whole["staves"]:
        assert by_name[s["name"]] == {k: v for k, v in s.items() if k != "staff"}
    for a, b in zip(whole["sections"], out["sections"], strict=True):
        assert sorted(name[k] for k in a["empty_staves"]) == sorted(b["empty_staves"])
    assert out["chord_symbols"] == whole["chord_symbols"] == {"1": "Dm7", "3": "G7"}
    assert sorted(out["chord_symbol_staves"]) == ["Piano (staff 1 of 2)", "Trumpet 1"]
    assert "'Alto' is in front" in out["note"] and "note" not in whole


def test_from_a_drum_part_the_keys_are_not_known():
    info, raw = replies(ROWS)
    parts = split(raw, [("Alto", [1]), ("Piano", [2, 3])])
    assert "key_signatures" in overview.build(info, parts)
    out = overview.build({**info, "staves": [{**STAVES[1], "is_drum": True}]}, parts)
    assert "key_signatures" not in out and "keys are not known" in out["note"]


async def test_tool_asks_for_the_parts_only_when_needed(monkeypatch):
    info, raw = replies(ROWS)
    parts = split(raw, [("Alto", [1]), ("Piano", [2, 3])])
    asked = []

    async def call(command, params=None):
        if command == "getScoreInfo":
            return info
        asked.append(params["parts"])
        return parts if params["parts"] is None else {**parts, "parts": []}

    monkeypatch.setattr(server, "_call", call)
    out = await server.get_score_overview()
    assert asked == [[], None] and len(out["staves"]) == 3


async def test_tool_reads_only(monkeypatch):
    info, raw = replies(ROWS)
    seen = []

    async def call(command, params=None):
        seen.append(command)
        return info if command == "getScoreInfo" else raw

    monkeypatch.setattr(server, "_call", call)
    out = await server.get_score_overview(1, 4)
    assert out["measures"] == "1..4" and seen == ["getScoreInfo", "getPartLayout"]
