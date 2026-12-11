"""apply_structure: section checks, plan and read-back report (no MuseScore needed)."""

import pytest

from musescore_bridge.reading import format_score_info
from musescore_bridge.structure import check_sections, default_label, plan, report
from musescore_bridge.writing import WriteError


def ms(numbers):
    return [{"index": i, "number": n, "tick": i * 1920, "len": 1920, "irregular": False,
             "timesig": {"n": 4, "d": 4}} for i, n in enumerate(numbers)]


SECTIONS = [{"name": "Intro", "bars": 2}, {"bars": 3}, {"name": "Chorus", "bars": 2}]


def test_default_labels():
    assert [default_label(i) for i in (0, 1, 25, 26, 27)] == ["A", "B", "Z", "AA", "BB"]


def test_check_sections_labels():
    secs = check_sections(SECTIONS)
    assert [s["label"] for s in secs] == ["Intro", "B", "Chorus"]


@pytest.mark.parametrize("bad", [
    [], "Intro 8", [{"name": "Intro"}], [{"bars": 0}], [{"bars": 2.0}], [{"bars": True}],
    [{"bars": 4, "name": ""}], [{"bars": 4, "name": "x" * 41}], [{"bars": 4, "repeat": True}],
    [{"bars": 500}] * 5,
])
def test_check_sections_refused(bad):
    with pytest.raises(WriteError):
        check_sections(bad)


def test_plan_no_pickup():
    p = plan(ms([1, 2, 3]), check_sections(SECTIONS), labels=True)
    assert p["target_count"] == 7
    assert p["starts"] == [0, 2, 5]
    assert p["ends"] == [1, 4, 6]
    assert p["labels"] == [{"index": 0, "text": "Intro"}, {"index": 2, "text": "B"}, {"index": 5, "text": "Chorus"}]


def test_plan_pickup_left_alone():
    p = plan(ms([0, 1, 2]), check_sections(SECTIONS), labels=False)
    assert p["first_index"] == 1
    assert p["target_count"] == 8
    assert p["ends"] == [2, 5, 7]
    assert p["labels"] is None


def info_for(numbers, barlines, marks):
    return {"measures": ms(numbers),
            "barlines": [{"index": i, "type": t} for i, t in barlines.items()],
            "rehearsal_marks": [{"index": i, "text": t, "tick": i * 1920} for i, t in marks]}


def test_report_verified():
    secs = check_sections(SECTIONS)
    before = ms([1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    p = plan(before, secs, True)
    # system-object copies: the same mark twice is fine
    info = info_for(range(1, 8), {1: "DOUBLE", 4: "DOUBLE", 6: "END"},
                    [(0, "Intro"), (2, "B"), (2, "B"), (5, "<b>Chorus</b>")])
    out = report(before, info, secs, p, True)
    assert out["verified"], out.get("mismatches")
    assert out["sections"][1] == {"label": "B", "bars": 3, "measures": "3..5"}
    assert out["removed"] == 3 and out["added"] == 0


def test_report_problems():
    secs = check_sections(SECTIONS)
    before = ms([1, 2])
    p = plan(before, secs, True)
    info = info_for(range(1, 8), {1: "DOUBLE", 3: "DOUBLE"}, [(0, "Intro"), (3, "Old")])
    out = report(before, info, secs, p, True)
    assert not out["verified"]
    text = " ".join(out["mismatches"])
    assert "index 4" in text and "stray DOUBLE" in text and "last measure" in text
    assert "stray rehearsal mark" in text and "expected 'B'" in text
    assert out["added"] == 5


def test_report_labels_off_ignores_marks():
    secs = check_sections([{"bars": 2}])
    before = ms([1, 2])
    p = plan(before, secs, False)
    out = report(before, info_for([1, 2], {1: "END"}, [(0, "Whatever")]), secs, p, False)
    assert out["verified"]


def test_score_info_lists_barlines_and_marks():
    raw = {"division": 480, "measures": ms([1, 2, 3]), "staves": [],
           "barlines": [{"index": 1, "number": 2, "type": "DOUBLE"}, {"index": 2, "number": 3, "type": "END"}],
           "rehearsal_marks": [{"tick": 0, "index": 0, "number": 1, "staff": 0, "text": "Intro"},
                               {"tick": 0, "index": 0, "number": 1, "staff": 5, "text": "Intro"}]}
    out = format_score_info(raw)
    assert out["barlines"] == [{"measure": 2, "type": "double"}, {"measure": 3, "type": "end"}]
    assert out["rehearsal_marks"] == [{"measure": 1, "text": "Intro"}]


# ── Repeats, endings, markers, jumps (M16) ──────────────────────────

AABA = [{"name": "Intro", "bars": 4}, {"name": "A", "bars": 9, "repeat": {"endings": [[1], [2]]}, "marks": ["segno"]},
        {"name": "B", "bars": 8, "marks": [{"type": "to_coda", "bar": 6}]},
        {"name": "C", "bars": 4, "marks": ["ds_al_coda"]}, {"name": "Coda", "bars": 4, "marks": ["coda"]}]


def repeats_of(sections, numbers=(1, 2)):
    return plan(ms(numbers), check_sections(sections), True)["repeats"]


def test_no_repeat_fields_leaves_repeats_alone():
    assert repeats_of(SECTIONS) is None


@pytest.mark.parametrize("field", [{"repeat": False}, {"repeat": None}, {"marks": []}])
def test_empty_repeat_field_clears(field):
    assert repeats_of([{"bars": 4, **field}]) == {"starts": [], "ends": [], "voltas": [], "signs": []}


def test_plan_whole_section_repeat_after_pickup():
    r = repeats_of([{"bars": 4}, {"bars": 4, "repeat": {"times": 3}}], numbers=(0, 1))
    assert r["starts"] == [5]
    assert r["ends"] == [{"index": 8, "count": 3, "show_count": True}]
    assert r["voltas"] == []


def test_plan_endings_and_jump():
    r = repeats_of(AABA)
    assert r["starts"] == [4]
    assert r["ends"] == [{"index": 11, "count": 2, "show_count": False}]
    assert r["voltas"] == [{"start": 11, "end": 11, "passes": [1], "text": "1.", "closed": True},
                           {"start": 12, "end": 12, "passes": [2], "text": "2.", "closed": False}]
    assert r["signs"] == [
        {"index": 4, "marker": "SEGNO"}, {"index": 18, "marker": "TOCODA"},
        {"index": 24, "text": "D.S. al Coda", "jump_to": "segno", "play_until": "coda", "continue_at": "codab"},
        {"index": 25, "marker": "CODA"}]


@pytest.mark.parametrize("repeat, ends, spans, texts", [
    ({"endings": [[1, 2], [3]], "ending_bars": [2, 1]}, [(8, 3)], [(7, 8), (9, 9)], ["1., 2.", "3."]),
    # the last ending goes back once too (after pass 2)
    ({"endings": [[1, 3], [2, 4]]}, [(8, 3), (9, 2)], [(8, 8), (9, 9)], ["1., 3.", "2., 4."]),
    ({"times": 4, "endings": [[1, 2, 3], [4]], "ending_bars": 2}, [(7, 4)], [(6, 7), (8, 9)], ["1.–3.", "4."]),
])
def test_plan_endings_counts(repeat, ends, spans, texts):
    r = repeats_of([{"bars": 10, "repeat": repeat}])
    assert [(e["index"], e["count"]) for e in r["ends"]] == ends
    assert [(v["start"], v["end"]) for v in r["voltas"]] == spans
    assert [v["text"] for v in r["voltas"]] == texts


@pytest.mark.parametrize("repeat", [
    True, 2, {"times": 1}, {"times": 21}, {"times": True}, {"count": 2}, {"ending_bars": 2},
    {"endings": [[1]]}, {"endings": [[1], []]}, {"endings": [[1], [3]]}, {"endings": [[1], [1, 2]]},
    {"endings": [[2], [1]]}, {"endings": [1, 2]}, {"times": 3, "endings": [[1], [2]]},
    {"endings": [[1], [2]], "ending_bars": 4}, {"endings": [[1], [2]], "ending_bars": [1]},
    {"endings": [[1], [2]], "ending_bars": 0},
])
def test_bad_repeats_refused(repeat):
    with pytest.raises(WriteError) as e:
        check_sections([{"bars": 8, "repeat": repeat}])
    assert e.value.code == "bad_repeat"


@pytest.mark.parametrize("marks", [
    "segno", ["signo"], [3], [{"bar": 2}], [{"type": ["segno"]}], [{"type": "segno", "bar": 9}], [{"type": "segno", "at": 2}],
    ["segno", "segno"], ["ds"], ["dc_al_fine"], ["segno", "to_coda", "ds_al_coda"], ["dc", "segno", "ds"],
    [{"type": "ds", "bar": 2}, {"type": "segno", "bar": 3}],
    [{"type": "dc_al_fine", "bar": 4}, {"type": "fine", "bar": 6}],
    ["segno", {"type": "to_coda", "bar": 4}, {"type": "coda", "bar": 5}, "ds_al_coda"],
])
def test_bad_marks_refused(marks):
    with pytest.raises(WriteError) as e:
        check_sections([{"bars": 8, "marks": marks}])
    assert e.value.code == "bad_mark"


def read_back(p, barlines, voltas=True):
    """What getScoreInfo would give for the planned repeats."""
    n = p["target_count"]
    r = p["repeats"]
    info = info_for(range(1, n + 1), barlines, [])
    info["repeats"] = {
        "starts": [{"index": i, "number": i + 1} for i in r["starts"]],
        "ends": [{"index": e["index"], "number": e["index"] + 1, "count": e["count"]} for e in r["ends"]],
        "voltas": [{**v, "start_number": v["start"] + 1, "end_number": v["end"] + 1} for v in r["voltas"]] if voltas else None,
        "signs": [{"text": "x", **s, "number": s["index"] + 1} for s in r["signs"]]}
    return info


def test_report_repeats():
    secs = check_sections(AABA)
    p = plan(ms([1]), secs, False)
    # no barline at index 3: hidden before the start repeat
    bars = {11: "END_REPEAT", 12: "DOUBLE", 20: "DOUBLE", 24: "DOUBLE", 28: "END"}
    info = read_back(p, bars)
    info["repeats"]["signs"] *= 2  # copies on another system-object staff
    out = report(ms([1]), info, secs, p, False)
    assert out["verified"], out.get("mismatches")
    assert out["repeats"]["starts"] == [5]
    assert out["repeats"]["endings"][1] == {"start_measure": 13, "end_measure": 13, "passes": [2], "text": "2."}
    assert [m["type"] for m in out["repeats"]["marks"]] == ["segno", "to_coda", "jump", "coda"]

    info["repeats"]["voltas"][0]["passes"] = []
    out = report(ms([1]), info, secs, p, False)
    assert not out["verified"] and "endings" in out["mismatches"][0]


def test_report_repeats_on_46_uses_the_written_voltas():
    secs = check_sections(AABA)
    p = plan(ms([1]), secs, False)
    info = read_back(p, {11: "END_REPEAT", 12: "DOUBLE", 20: "DOUBLE", 24: "DOUBLE", 28: "END"}, voltas=False)
    assert report(ms([1]), info, secs, p, False, p["repeats"]["voltas"])["verified"]
    assert not report(ms([1]), info, secs, p, False, None)["verified"]


def test_report_repeats_left_alone():
    secs = check_sections([{"bars": 4}, {"bars": 4}])
    p = plan(ms([1]), secs, False)
    info = info_for(range(1, 9), {3: "END_REPEAT", 7: "END"}, [])
    info["repeats"] = {"starts": [{"index": 0, "number": 1}], "ends": [{"index": 3, "number": 4, "count": 2}],
                       "voltas": [], "signs": []}
    out = report(ms([1]), info, secs, p, False)
    assert out["verified"] and out["repeats_left_alone"]
