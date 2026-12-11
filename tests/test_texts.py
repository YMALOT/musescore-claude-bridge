"""write_text planning and text reading (M15, DECISIONS.md D29). No MuseScore needed."""

import pytest

from musescore_bridge.copying import load_instrument_map
from musescore_bridge.reading import format_passage, plain_text
from musescore_bridge.texts import plan_text, technique_of, verify_text
from musescore_bridge.writing import WriteError

IMAP = load_instrument_map()
D, W = 480, 1920


def staff(i, inst, name):
    return {"index": i, "instrument_id": inst, "long_name": name, "part_name": name,
            "transposition": {"diatonic": 0, "chromatic": 0}}


MEASURES = [{"index": i, "number": i + 1, "tick": i * W, "len": W, "irregular": False, "timesig": {"n": 4, "d": 4}}
            for i in range(4)]
SCORE = {"division": D, "measures": MEASURES, "staves": [
    staff(0, "bb-trumpet", "Trumpet 1"), staff(1, "trombone", "Trombone 4"), staff(2, "alto-saxophone", "Alto 1")]}


def t(text, m=1, off="0", **kw):
    return {"measure": m, "offset": off, "text": text, **kw}


def plan(marks, staves=(0,), mode="merge", system=False):
    return plan_text(SCORE, list(staves), 1, 2, marks, mode, system, IMAP)


def read(raw):
    return format_passage({"division": D, "concert_pitch": True, "staff": SCORE["staves"][0],
                           "measures": MEASURES[:2], "voices": [], "texts": raw})


@pytest.mark.parametrize("text,tech", [
    ("Cup", "mute"), ("cup mute", "mute"), ("Harmon", "mute"), ("Harmon (stem out)", "mute"), ("Harmon, no stem", "mute"),
    ("Straight", "mute"), ("Straight mute", "mute"), ("w/ plunger", "mute"), ("In hat", "mute"), ("con sord.", "mute"),
    ("Open", "open"), ("senza sord.", "open"), ("Mute out", "open"),
    ("Straight 8ths", None), ("To cup", None), ("To Flgn.", None), ("Solo", None), ("Open solo", None), ("Swing", None),
])
def test_technique_of(text, tech):
    assert technique_of(text) == tech


def test_mute_is_a_technique_on_brass_only():
    params, expected, _ = plan([t("Cup")], staves=(0, 1, 2))
    assert [(i["staff"], i["technique"]) for i in params["items"]] == [(0, "Mute"), (1, "Mute"), (2, None)]
    assert expected[0] == [t("Cup", kind="technique", technique="mute")]
    assert expected[2] == [t("Cup", kind="staff")]


def test_technique_can_be_forced_or_refused():
    params, _, _ = plan([t("Sotto voce", technique="mute"), t("Open", m=2, technique=None)])
    assert [i["technique"] for i in params["items"]] == ["Mute", None]
    assert plan([t("muffled", technique="mute")], staves=(2,))[0]["items"][0]["technique"] == "Mute"


def test_ticks_and_escaping():
    params, expected, _ = plan([t("Soli", m=2, off="1/4"), t("Tpt & Tbn <2>")])
    assert [(i["tick"], i["text"]) for i in params["items"]] == [(0, "Tpt &amp; Tbn &lt;2&gt;"), (W + D, "Soli")]
    assert expected[0][0]["text"] == "Tpt & Tbn <2>"
    assert plain_text("<b>Tpt &amp; Tbn &lt;2&gt;</b>") == "Tpt & Tbn <2>"


def test_system_text():
    params, expected, warnings = plan([t("Swing")], staves=(), system=True)
    assert params["system"] and params["staves"] == [] and len(params["items"]) == 1
    assert expected == {0: [t("Swing", kind="system")]}
    assert "text only" in warnings[0]
    # Never a technique, even though staff 0 is a trumpet.
    assert plan([t("Open")], staves=(), system=True)[0]["items"][0]["technique"] is None


@pytest.mark.parametrize("kw,code", [
    ({"marks": []}, "bad_request"), ({"marks": [t("")]}, "bad_text"), ({"marks": [t("a\nb")]}, "bad_text"),
    ({"marks": [{"measure": 1}]}, "bad_text"), ({"marks": [t("Cup", technique="wah")]}, "bad_text"),
    ({"marks": [t("Solo"), t("Solo")]}, "bad_text"), ({"marks": [t("Cup"), t("Open")]}, "bad_text"),
    ({"marks": [t("Solo", m=3)]}, "bad_position"), ({"marks": [t("Solo", off="1")]}, "bad_position"),
    ({"marks": [t("Solo")], "staves": ()}, "bad_staff"), ({"marks": [t("Solo")], "staves": (0, 0)}, "bad_staff"),
    ({"marks": [t("Solo")], "staves": (9,)}, "bad_staff"), ({"marks": [t("Solo")], "system": True}, "bad_staff"),
    ({"marks": [t("x", technique="mute")], "staves": (), "system": True}, "bad_text"),
    ({"marks": [t("Solo")], "mode": "overwrite"}, "bad_mode"),
])
def test_refusals(kw, code):
    with pytest.raises(WriteError) as e:
        plan(**kw)
    assert e.value.code == code


def test_two_texts_at_one_place_and_clearing():
    assert len(plan([t("Solo"), t("Cup")])[0]["items"]) == 2
    assert plan([], mode="replace")[0]["items"] == []


RAW = [
    {"tick": 0, "staff": 0, "kind": "system", "text": "Swing", "technique": None},
    {"tick": 0, "staff": 2, "kind": "system", "text": "Swing", "technique": None},
    {"tick": W, "staff": 0, "kind": "technique", "text": "Cup", "technique": "Mute"},
    {"tick": D, "staff": 0, "kind": "staff", "text": "<i>Solo</i>", "technique": None},
    {"tick": D, "staff": 0, "kind": "expression", "text": "dolce", "technique": None},
]


def test_read_texts():
    assert read(RAW)["texts"] == [
        t("Swing", kind="system"), t("Solo", off="1/4", kind="staff"), t("dolce", off="1/4", kind="expression"),
        t("Cup", m=2, kind="technique", technique="mute")]
    assert read([])["texts"] == []


def test_verify():
    expected = [t("Cup", m=2, kind="technique", technique="mute")]
    assert verify_text(expected, read(RAW), "merge", False)[1] == []
    assert "'Solo' still there" in verify_text(expected, read(RAW), "replace", False)[1][0]
    plain = [{**RAW[2], "kind": "staff", "technique": None}]
    assert "0 times" in verify_text(expected, read(plain), "merge", False)[1][0]
    assert "2 times" in verify_text(expected, read([RAW[2]] * 2), "merge", False)[1][0]
    assert verify_text([t("Swing", kind="system")], read(RAW), "replace", True)[1] == []
