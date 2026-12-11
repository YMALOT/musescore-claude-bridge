"""Where chord symbols are shown: conductor and parts (M37)."""

import copy

from test_fills import BAR, NOTES, Q, REST, SLASHES, score

from musescore_bridge import fills as F
from musescore_bridge import layout as L
from musescore_bridge import server
from musescore_bridge import symbols as S

CFG = L.load_config()


def with_parts(raw):
    """One part per staff of the main score."""
    main = raw["main"]
    main.setdefault("texts", [])
    for s in main["staves"]:
        c = copy.deepcopy(main)
        c["staves"] = [{**s, "index": 0}]
        c["harmonies"] = [{**h, "staff": 0} for h in main["harmonies"] if h["staff"] == s["index"]]
        for b in c["bars"]:
            b["staves"] = [b["staves"][s["index"]]]
        raw["parts"].append({"title": s["part_name"], "content": c})
    return raw


def example(instrument="trumpet"):
    chords = [(i * BAR, "C7") for i in range(4)]
    return with_parts(score([NOTES, SLASHES, REST, [("n", 4), ("s", 2), ("s", 2)]], [], chords,
                            own=[(t, x, True) for t, x in chords] + [(3 * BAR + 2 * Q, "F7", True)],
                            instrument=instrument))


def shown(p, title):
    return [x["tick"] for x in next(j for j in p["parts"] if j["title"] == title)["shown"]]


def apply(raw, p):
    hide = {(x["staff"], x["tick"]) for x in p["main"]}
    for h in raw["main"]["harmonies"]:
        h["visible"] = h["visible"] and (h["staff"], h["tick"]) not in hide
    for part, job in zip(raw["parts"], p["parts"]):
        want = {(x["staff"], x["tick"]) for x in job["shown"]}
        for h in part["content"]["harmonies"]:
            h["visible"] = (h["staff"], h["tick"]) in want


def test_wind_parts_show_them_over_slashes_only_and_the_conductor_on_the_piano():
    raw = example()
    p = S.plan(raw, CFG)
    assert shown(p, "Tpt") == [BAR, 3 * BAR + 2 * Q] and len(shown(p, "Pno")) == 4
    assert p["conductor"] == ["Tpt"] and len(p["main"]) == 5
    assert p["report"] == [{"part": "Tpt", "hidden": "1, 3-4"}]
    apply(raw, p)
    again = S.plan(raw, CFG)
    assert not again["changes"] and again["parts"] == p["parts"]


def test_the_lead_sax_keeps_them_in_the_conductor_not_in_its_part():
    p = S.plan(example("soprano-saxophone"), CFG)
    assert not p["main"] and p["changes"] and shown(p, "Tpt") == [BAR, 3 * BAR + 2 * Q]


def test_a_symbol_hidden_by_hand_stays_hidden():
    raw = example()
    for c in (raw["main"], raw["parts"][0]["content"], raw["parts"][1]["content"]):
        for h in c["harmonies"]:
            if h["tick"] == BAR:
                h["visible"] = False
    p = S.plan(raw, CFG)
    assert shown(p, "Tpt") == [3 * BAR + 2 * Q] and BAR not in shown(p, "Pno")
    assert p["no_chord_at_start"] == [{"part": "Tpt", "measure": 2}]


def test_notes_that_became_a_solo_get_the_lead_sax_symbols_back():
    raw = example("alto-saxophone")
    raw["parts"][0]["content"]["harmonies"][1]["visible"] = False
    assert BAR in shown(S.plan(raw, CFG), "Tpt")


def test_the_conductor_is_left_alone_without_a_staff_to_keep():
    raw = with_parts(score([SLASHES], [], [], own=[(0, "C7", True)]))
    assert not S.plan(raw, CFG)["changes"]


def test_other_steps_know_that_the_part_shows_them():
    raw = example()
    raw["main"]["wording"] = [{"tick": BAR, "staff": 0, "text": "fill", "visible": True, "kind": "staff"}]
    apply(raw, S.plan(raw, CFG))
    assert not F.plan(raw, CFG)["report"]
    assert not L.plan_hidden_chords(raw, CFG)["hidden_over_music"]


def test_two_instruments_with_the_same_name():
    raw = score([SLASHES], [], [(0, "C7")], own=[(0, "C7", True)])
    raw["main"]["staves"][1].update(part_name="Tpt", instrument_id="trumpet")
    assert S.main_staves(with_parts(raw)) == [{0: 0}, {0: 1}]


async def test_tool(monkeypatch):
    raw, calls = example(), []

    async def call(command, params=None, timeout=None):
        calls.append(command)
        apply(raw, params)

    async def read(parts, main_required=False):
        return copy.deepcopy(raw)

    monkeypatch.setattr(server, "_call", call)
    monkeypatch.setattr(server, "_part_layout", read)
    out = await server.place_chord_symbols()
    assert out["verified"] and out["conductor"] == ["Tpt"] and calls == ["placeChordSymbols"]
    assert "undo" not in await server.place_chord_symbols() and len(calls) == 1
