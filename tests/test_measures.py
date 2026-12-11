"""add_measures, insert_measures: request checks and read-back reports (no MuseScore needed)."""

import pytest

from musescore_bridge.measures import boundary_notes, check_count, find_index, insert_report, report
from musescore_bridge.writing import WriteError


def ms(numbers, ts=(4, 4)):
    return [{"number": n, "timesig": {"n": ts[0], "d": ts[1]}} for n in numbers]


@pytest.mark.parametrize("count", [1, 8, 200])
def test_count_accepted(count):
    assert check_count(count) == count


@pytest.mark.parametrize("count", [0, -1, 201, 2.0, "4", True, None])
def test_count_refused(count):
    with pytest.raises(WriteError):
        check_count(count)


def test_report_with_pickup():
    before = ms([0, 1, 2, 3, 4])
    after = before + ms([5, 6, 7, 8])
    out = report(before, after, 4)
    assert out["verified"]
    assert out["added"] == 4
    assert out["new_measures"] == "5..8"
    assert out["time_signature"] == "4/4"
    assert out["measure_count"] == 9
    assert "mismatches" not in out


def test_report_count_mismatch():
    before = ms([1, 2])
    out = report(before, before + ms([3]), 2)
    assert not out["verified"]
    assert out["new_measures"] == "3..3"
    assert out["mismatches"]


def test_report_renumbered():
    out = report(ms([1, 2]), ms([2, 3, 4]), 1)
    assert not out["verified"]
    assert any("numbers changed" in p for p in out["mismatches"])


def test_report_nothing_added():
    out = report(ms([1, 2]), ms([1, 2]), 3)
    assert not out["verified"]
    assert out["new_measures"] is None


# ── insert_measures (M17) ───────────────────────────────────────────

def full(numbers, ts=(4, 4), **info):
    return {"measures": [{"index": i, "number": n, "tick": i * 1920, "len": 1920, "timesig": {"n": ts[0], "d": ts[1]}}
                         for i, n in enumerate(numbers)],
            "staves": [{"index": 0, "long_name": "Trumpet 1"}, {"index": 1, "long_name": "Trumpet 2"}], **info}


def test_find_index_with_pickup():
    assert find_index(full([0, 1, 2])["measures"], 1) == 1


@pytest.mark.parametrize("numbers, before, words", [
    ([1, 2, 3], 4, "add_measures"), ([1, 2, 3], 9, "no measure 9"), ([0, 1], 0, "pickup"),
    ([1, 2, 2, 3], 2, "numbered 2"), ([1, 2], True, "measure number"), ([1, 2], "2", "measure number"),
])
def test_find_index_refused(numbers, before, words):
    with pytest.raises(WriteError, match=words):
        find_index(full(numbers)["measures"], before)


def test_insert_report():
    a = full([1, 2, 3, 4], rehearsal_marks=[{"index": 0, "text": "A"}, {"index": 2, "text": "<b>B</b>"}],
             barlines=[{"index": 1, "type": "DOUBLE"}, {"index": 3, "type": "END"}], tempos=[{"tick": 0}])
    b = full(range(1, 7), rehearsal_marks=[{"index": 0, "text": "A"}, {"index": 4, "text": "B"}])
    out = insert_report(a, b, 2, 2, {"ties_removed": [1, 1], "stretched": [{"kind": "slur", "staff": 0}]})
    assert out["verified"], out.get("mismatches")
    assert out["new_measures"] == "3..4" and out["old_measure_now"] == {"3": 5}
    assert out["notes"] == [
        "rehearsal mark 'B': still on the old measure 3, now 5; the new bars come before",
        "the double barline after measure 2 stays there, before the new bars",
        "ties over the insertion point removed: Trumpet 2",
        "slurs now stretched over the new bars: Trumpet 1"]


def test_insert_report_mid_section_has_no_notes():
    out = insert_report(full([1, 2, 3]), full([1, 2, 3, 4]), 1, 1, {})
    assert out["verified"] and "notes" not in out


def test_insert_report_problems():
    a = full([1, 2, 3], rehearsal_marks=[{"index": 2, "text": "B"}])
    out = insert_report(a, full([1, 2, 3, 4], rehearsal_marks=[{"index": 2, "text": "B"}]), 1, 2, {})
    assert not out["verified"] and len(out["mismatches"]) == 3


def test_boundary_notes_repeats_and_signatures():
    info = full([1, 2, 3, 4], key_signatures=[{"tick": 0, "concert_key": 0}, {"tick": 3840, "concert_key": 2}],
                repeats={"starts": [{"index": 2}], "ends": [{"index": 3}], "signs": [{"index": 2, "marker": "SEGNO"}],
                         "voltas": [{"start": 3, "end": 3}]})
    info["measures"][2]["timesig"] = info["measures"][3]["timesig"] = {"n": 3, "d": 4}
    notes = " | ".join(boundary_notes(info, 2, 1))
    for words in ("segno: still", "repeat now starts", "time signature and key signature change"):
        assert words in notes
    assert "ending bracket" not in notes
    assert "ending bracket" in " ".join(boundary_notes(info, 3, 1))
    info["repeats"]["voltas"] = None
    assert "4.6" in " ".join(boundary_notes(info, 3, 1))
