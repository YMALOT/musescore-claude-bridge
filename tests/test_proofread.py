"""Proofreading (M30, D39) on small hand-built scores: 480 ticks a quarter, 120 bpm."""

import asyncio
import copy

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import copying, proofread, server, texts, validator, writing
from musescore_bridge.pitch import pitch_to_midi_tpc

Q, BAR = 480, 1920
CFG, RULES, IMAP = validator.load_config(), proofread.load_config(), copying.load_instrument_map()


def staff(i, name, iid):
    return {"index": i, "part_name": name, "long_name": name, "instrument_id": iid, "staff_in_part": 0,
            "staves_in_part": 1, "visible": True, "is_drum": False, "transposition": {"diatonic": 0, "chromatic": 0}}


TPTS = [staff(i, f"Trumpet {i + 1}", "bb-trumpet") for i in range(4)]


def line(text, start=0):
    """"C5 . E5~/2 ~E5": quarters, "." a rest, "/2" a length in quarters, "~" a tie."""
    events, tick = [], start
    for word in text.split():
        word, _, length = word.partition("/")
        ticks = int(float(length or 1) * Q)
        e = {"tick": tick, "duration": {"n": ticks, "d": 4 * Q}, "tuplet": None, "kind": "rest"}
        if word != ".":
            name = word.strip("~")
            midi, tpc = pitch_to_midi_tpc(name)
            e |= {"kind": "chord", "artics": [], "lines": [], "notes": [
                {"pitch": midi, "tpc1": tpc, "tpc2": tpc, "tie_back": word.startswith("~"), "tie_forward": word.endswith("~")}]}
        events.append(e)
        tick += ticks
    return events


def passage(music, **marks):
    out = {"division": Q, "voices": [{"voice": 1, "events": line(music)}],
           "dynamics": [], "hairpins": [], "slurs": [], "texts": [], **marks}
    return out


def technique(tick, text):
    return {"tick": tick, "kind": "technique", "text": text, "staff": 0}


def score(passages, chords=(), staves=None, solos=()):
    staves = (staves or TPTS)[:len(passages)]
    end = max(e["tick"] + e["duration"]["n"] for p in passages for e in p["voices"][0]["events"])
    n = -(-end // BAR)
    bars = [{"index": i, "number": i + 1, "tick": i * BAR, "len": BAR, "irregular": False, "timesig": {"n": 4, "d": 4},
             "barline": "NORMAL", "staves": [
                 {"notes": 1, "slashes": 4, "rests": 0, "repeats": 0, "first_slash": i * BAR} if (k, i + 1) in solos
                 else {"notes": 1, "slashes": 0, "rests": 0, "repeats": 0} for k in range(len(staves))]}
            for i in range(n)]
    main = {"concert_pitch": True, "bars": bars, "staves": staves, "rehearsal_marks": [],
            "harmonies": [{"tick": t, "staff": 0, "text": c, "visible": True} for t, c in chords]}
    info = {"division": Q, "measures": bars, "staves": staves, "tempos": [{"tick": 0, "tempo_bps": 2.0, "text": ""}]}
    return info, main, dict(enumerate(passages))


def run(*args, start=None, end=None, only=None, rules=RULES, **kw):
    return proofread.run(*score(*args, **kw), rules, CFG, IMAP, start, end, only)


def found(*args, **kw):
    return [(f["check"], f["where"], f["staves"]) for f in run(*args, **kw)[0]["findings"]]


def test_clean_passage():
    assert found([passage("G4 A4 Bb4 D5")] * 4, [(0, "Gm7")]) == []


def test_note_foreign_to_the_chord_and_its_comment():
    parts = [passage("C5/4"), passage("G4/4"), passage("Eb4/4"), passage("Bb3/4")]
    out, comments = run(parts, [(0, "C7")])
    assert [(f["check"], f["staves"]) for f in out["findings"]] == []  # Eb is C7's #9
    parts[2] = passage("B4/4")
    out, comments = run(parts, [(0, "C7")])
    assert [(f["check"], f["where"], f["staves"]) for f in out["findings"]] == [("suspect_note", "m.1 beat 1", ["Trumpet 3"])]
    assert comments == [{"staff": 2, "tick": 0, "text": "Clash with C5, Trumpet 1?", "severity": "warning"}]


@pytest.mark.parametrize("music, chords", [
    ("C5 B4 Bb4/2", [(0, "C7")]),        # passing
    ("B4/0.5 C5/3.5", [(0, "C7")]),      # approach
    ("G4/3.5 F#4/4.5", [(0, "C7"), (BAR, "D7")]),  # anticipates the next chord
    ("B4/4", [(0, "N.C.")]),
    ("B4/4", []),
])
def test_explained_notes(music, chords):
    assert found([passage(music)], chords) == []


def test_many_players_off_are_one_question_about_the_symbol():
    out, comments = run([passage(f"{n}/4") for n in ("C#5", "Ab4", "Eb4", "C#4")], [(0, "C6")])
    assert [f["check"] for f in out["findings"]] == ["band_vs_chord"]
    assert len(comments) == 1 and comments[0]["staff"] == 0


def test_unison_and_doubling():
    same, off = passage("G4 A4 Bb4 C5 D5"), passage("G4 A4 B4 C5 D5")
    assert found([same, same, off]) == [("unison_break", "m.1 beat 3", ["Trumpet 3"])]
    # Two players only: the one foreign to the chord is named.
    assert found([same, off], [(0, "Gm7")]) == [("doubling_break", "m.1 beat 3", ["Trumpet 2"])]


def test_marks_compared_on_the_same_rhythm():
    plain = passage("G4 A4/3")
    dyn = [{"tick": 0, "dynamic_type": None, "text": "f"}]
    loud = passage("G4 A4/3", dynamics=dyn)
    assert [c for c, _, _ in found([loud, loud, plain])] == ["dynamic"]
    assert found([loud, loud, passage("G4/4")]) == []  # another rhythm, another role
    assert found([loud, plain]) == []  # two players are not a section
    slurred = passage("G4 A4/3", slurs=[{"tick": 0, "end_tick": Q}])
    assert found([slurred, slurred, plain]) == [("slur", "m.1 beat 1", ["Trumpet 3"])]


def test_mutes():
    def one(music, *marks, **kw):
        return [c for c, _, _ in found([passage(music, texts=[technique(*m) for m in marks])], **kw)]
    assert one("G4/4 ./8 G4/4", (0, "Cup")) == ["mute_not_opened"]
    assert one("G4/4 ./8 G4/4", (0, "Cup"), (3 * BAR, "Open")) == []
    assert one("G4/4 . G4/3", (0, "Cup"), (BAR, "Open")) == ["change_time"]
    assert one("G4/4 . G4/3", (0, "Cup"), (BAR // 2, "To open"), (BAR, "Open")) == ["change_time"]  # said once
    # Improvised bars are playing: no time to change after them.
    assert one("G4/4 ./8 G4/4", (0, "Cup"), (3 * BAR, "Open"), solos={(0, 2), (0, 3)}) == ["change_time"]


def test_breath_ties_and_range():
    assert found([passage("G4~/4 " + "~G4~/4 " * 5 + "~G4/4")]) == [("breath", "m.1 beat 1", ["Trumpet 1"])]
    assert found([passage("C7/4")]) == [("range_extreme", "m.1 beat 1", ["Trumpet 1"])]


def test_range_staves_and_repeats():
    parts = [passage("C7/4 C7/4 C7/4")]
    out, comments = run(parts)
    assert out["findings"][0]["times"] == 3 and out["findings"][0]["measures"] == "1-3"
    assert len(comments) == 3
    assert len(run(parts, rules={**RULES, "comment_places": 2})[1]) == 1
    assert run(parts, rules={**RULES, "comment_places": 2})[1][0]["text"].endswith("(and 2 more)")
    assert [c["tick"] for c in run(parts, start=2, end=2)[1]] == [BAR]
    assert run(parts * 2, only=[1])[1][0]["staff"] == 1
    with pytest.raises(proofread.ProofreadError):
        run(parts, start=8, end=9)


def test_severity_off():
    rules = copy.deepcopy(RULES)
    rules["severity"]["range_extreme"] = False  # YAML's bare off
    assert found([passage("C7/4")], rules=rules) == []


class Plugin:
    def __init__(self, info, main, passages):
        self.info, self.main, self.passages, self.sent = info, main, passages, []

    async def __call__(self, cmd, params=None):
        if cmd == "getScoreInfo":
            return self.info
        if cmd == "getPartLayout":
            return {"main": self.main, "part_in_front": None if self.main else "Trumpet 1"}
        if cmd == "readPassage":
            return self.passages[params["staff"]]
        assert cmd == "writeComments"
        self.sent.append(params)
        return {"removed": 0, "written": len(params["items"]), "comments": params["items"]}


def test_tool_writes_warnings_unless_told_not_to(monkeypatch):
    plugin = Plugin(*score([passage("C7/4 G4/4")]))
    monkeypatch.setattr(server, "_call", plugin)
    out = asyncio.run(server.proofread_score(1, 1))
    assert out["comments"]["verified"] and out["comments"]["written"] == 1
    assert plugin.sent == [{"items": [{"staff": 0, "tick": 0, "text": "Too high?"}],
                            "remove": {"staves": [0], "start_tick": 0, "end_tick": BAR}}]
    assert "comments" not in asyncio.run(server.proofread_score(comments="none"))
    assert len(plugin.sent) == 1
    with pytest.raises(ToolError):
        asyncio.run(server.proofread_score(staves=[7]))
    plugin.main = None
    with pytest.raises(ToolError, match="in front"):
        asyncio.run(server.proofread_score())


def test_own_comments(monkeypatch):
    plugin = Plugin(*score([passage("G4/4 G4/4")]))
    monkeypatch.setattr(server, "_call", plugin)
    asyncio.run(server.write_comments([{"staff": 0, "measure": 2, "offset": "1/4", "text": "A < B?"}]))
    assert plugin.sent[-1] == {"items": [{"staff": 0, "tick": BAR + Q, "text": "A &lt; B?"}], "remove": None}
    asyncio.run(server.write_comments([], clear=True))
    assert plugin.sent[-1] == {"items": [], "remove": {"staves": [0], "start_tick": 0, "end_tick": 2 * BAR}}
    with pytest.raises(ToolError):
        asyncio.run(server.write_comments([]))
    with pytest.raises(writing.WriteError):
        texts.plan_comments(plugin.info, [{"staff": 0, "measure": 1, "text": " "}])
