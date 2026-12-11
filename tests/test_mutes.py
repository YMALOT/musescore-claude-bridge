"""Mute changes announced on the rests before them (M36)."""

import copy

import pytest
from test_fills import BAR, NOTES, Q, REST, SLASHES, score

from musescore_bridge import layout as L
from musescore_bridge import mutes as M
from musescore_bridge import server

CFG = L.load_config()
HALF = [("n", 4), ("r", 4)]


def plan(bars, texts, **kw):
    return M.plan(score(bars, texts, [], **kw), CFG)


def written(p):
    return [(i["tick"], i["text"]) for i in p["items"]]


@pytest.mark.parametrize("text, mute", [
    ("Cup", "cup"), ("cup mute", "cup"), ("harmon.", "harmon"), ("Harmon (stem out)", "harmon (stem out)"),
    ("w/ plunger", "plunger"), ("plunger + growl", "plunger"), ("Straight", "straight"), ("Straight mute, soft", "straight"),
    ("In hat", "hat"), ("Muted", "mute"), ("con sord.", "mute"), ("open", "open"), ("Cup out", "open"), ("Open, soli", "open"),
    ("Straight 8ths", None), ("Open solo", None), ("Soli", None), ("cupboard", None)])
def test_mute_of(text, mute):
    assert M.mute_of(text) == mute


def test_on_the_first_rest_after_the_last_open_notes():
    p = plan([NOTES, HALF, REST, REST, NOTES], [(4 * BAR, "Cup")])
    assert written(p) == [(BAR + 2 * Q, "To cup")]
    assert p["report"] == [{"staff": 0, "name": "Tpt", "measure": 5, "mute": "Cup", "text": "To cup", "written_in": 2}]
    assert written(plan([NOTES, REST, REST, NOTES], [(3 * BAR, "harmon.")])) == [(BAR, "To Harmon")]
    # Slashes are playing too.
    assert written(plan([NOTES, REST, SLASHES, REST, NOTES], [(4 * BAR, "plunger + growl")])) == [(3 * BAR, "To plunger")]


def test_before_the_first_entry():
    assert written(plan([REST, REST, NOTES], [(2 * BAR, "Cup")])) == [(0, "To cup")]
    for bars, at in (([NOTES], 0), ([[("r", 4), ("n", 4)]], 2 * Q)):
        p = plan(bars, [(at, "Cup")])
        assert not any(p.values())


def test_from_one_mute_to_another_but_not_for_a_reminder():
    bars = [NOTES, REST, NOTES, REST, NOTES]
    assert written(plan(bars, [(0, "Cup"), (2 * BAR, "Cup"), (4 * BAR, "Harmon")])) == [(3 * BAR, "To Harmon")]
    # Back to open in between, said at the entry or only ahead of it.
    assert written(plan(bars, [(0, "Cup"), (2 * BAR, "Open"), (4 * BAR, "Cup")])) == [(3 * BAR, "To cup")]
    assert written(plan(bars, [(0, "Cup"), (BAR, "to open"), (4 * BAR, "Cup")])) == [(3 * BAR, "To cup")]


def test_already_announced():
    bars = [NOTES, REST, REST, NOTES]
    for text in ("to cup", "To cup mute", "To mute"):
        assert not any(plan(bars, [(2 * BAR, text), (3 * BAR, "Cup")]).values())
    # The mute's own text over the rests, ahead of the entry.
    assert not any(plan(bars, [(BAR, "Cup")]).values())


def test_for_the_user_to_correct():
    p = plan([NOTES, NOTES], [(BAR, "Cup")])
    assert not p["items"] and p["no_rest"] == [{"staff": 0, "name": "Tpt", "measure": 2, "mute": "Cup"}]
    assert plan([[("n", 7), ("r", 1)], NOTES], [(BAR, "Cup")])["no_rest"]
    bars = [NOTES, REST, REST, NOTES]
    for at, text, why in ((0, "To cup", "before the last notes"), (BAR, "To Harmon", "another mute")):
        p = plan(bars, [(at, text), (3 * BAR, "Cup")])
        assert not p["items"] and why in p["to_check"][0]["why"] and p["to_check"][0]["found"] == text


def test_left_alone():
    bars = [NOTES, REST, REST, NOTES]
    assert not any(plan(bars, [(3 * BAR, "Straight")], instrument="alto-saxophone").values())
    assert not any(plan(bars, [(3 * BAR, "Straight 8ths")]).values())
    assert not any(plan([NOTES, REST, REST], [(2 * BAR, "Cup")]).values())  # nothing played with it
    raw = score(bars, [(3 * BAR, "Cup")], [])
    raw["main"]["wording"][0]["visible"] = False
    assert not any(M.plan(raw, CFG).values())


def test_bars_that_only_look_silent():
    raw = score([NOTES, REST, REST, NOTES], [(3 * BAR, "Cup")], [])
    raw["main"]["bars"][1]["staves"][0].update(rests=0, repeats=1)  # second bar of a 2-bar repeat
    assert written(M.plan(raw, CFG)) == [(2 * BAR, "To cup")]
    raw["main"]["bars"][1]["staves"][0].update(rests=1, repeats=0, notes=2)  # notes in voice 2
    assert written(M.plan(raw, CFG)) == [(2 * BAR, "To cup")]


class Plugin:
    def __init__(self, raw, broken=False):
        self.raw, self.broken, self.writes = raw, broken, 0

    async def call(self, command, params=None, timeout=None):
        if command == "getPartLayout":
            return copy.deepcopy(self.raw)
        assert command == "writeText" and params["mode"] == "merge" and not params["system"]
        self.writes += 1
        for i in params["items"]:
            self.raw["main"]["wording"].append({**{k: i[k] for k in ("staff", "tick", "text")}, "visible": True, "kind": "staff"})
        if self.broken:
            self.raw["main"]["bars"][0]["staves"][0]["notes"] += 1


@pytest.mark.parametrize("broken", [False, True])
async def test_tool(monkeypatch, broken):
    raw = score([NOTES, REST, REST, NOTES], [(3 * BAR, "Cup")], [])
    blocking = lambda: [b for b in L.check(raw, CFG)["export"]["blocking"] if "announce_mutes" in b]
    assert blocking() == ['Tpt, bar 4: "Cup" is not announced on the rests before it (announce_mutes fixes this)']
    p = Plugin(raw, broken)
    monkeypatch.setattr(server, "_call", p.call)
    out = await server.announce_mutes()
    assert out["verified"] is not broken and "undo" in out and out["written"][0]["written_in"] == 2
    again = await server.announce_mutes()
    assert p.writes == 1 and again == {"verified": True, "written": []} and not blocking()


def test_switched_off_no_longer_blocks():
    # D49: a step the user switched off (preferences, steps_off) is not asked for
    raw = score([NOTES, REST, REST, NOTES], [(3 * BAR, "Cup")], [])
    off = {**CFG, "steps_off": ["announce_mutes"]}
    assert not [b for b in L.check(raw, off)["export"]["blocking"] if "announce_mutes" in b]
