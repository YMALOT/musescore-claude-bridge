"""Adding measures at the end of the score (M9, DECISIONS.md D17) or
inserting them before a measure (M17, D32).

The plugin adds them; this module checks the request and turns the measure
lists read before and after into a report.
"""

from typing import Any

from musescore_bridge.reading import plain_text
from musescore_bridge.writing import WriteError

MAX_COUNT = 200


def check_count(count: Any) -> int:
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
        raise WriteError("bad_request", f"count must be an integer 1-{MAX_COUNT}, got {count!r}")
    return count


def _ts(m: dict) -> str | None:
    ts = m.get("timesig")
    return f"{ts['n']}/{ts['d']}" if ts else None


def report(before: list[dict], after: list[dict], count: int) -> dict[str, Any]:
    """Compare the raw measure lists (getScoreInfo "measures") around an append."""
    added = after[len(before):]
    problems = []
    if len(after) - len(before) != count:
        problems.append(f"asked for {count} measures, the score has {len(after) - len(before)} more")
    if [m["number"] for m in after[:len(before)]] != [m["number"] for m in before]:
        problems.append("existing measure numbers changed")
    out: dict[str, Any] = {
        "verified": not problems,
        "added": len(added),
        "new_measures": f"{added[0]['number']}..{added[-1]['number']}" if added else None,
        "time_signature": sorted({_ts(m) for m in added if _ts(m)}) if added else [],
        "measure_count": len(after),
        "undo": "call undo once to remove all the added measures",
    }
    if len(out["time_signature"]) == 1:
        out["time_signature"] = out["time_signature"][0]
    if problems:
        out["mismatches"] = problems
    return out


def find_index(measures: list[dict], number: Any) -> int:
    """Index of the measure to insert before."""
    if isinstance(number, bool) or not isinstance(number, int):
        raise WriteError("bad_request", f"before_measure must be a measure number, got {number!r}")
    found = [i for i, m in enumerate(measures) if m["number"] == number]
    if not found:
        last = measures[-1]["number"] if measures else 0
        hint = "; to add bars at the end use add_measures" if number == last + 1 else ""
        raise WriteError("bad_measures", f"no measure {number} (the score ends at {last}){hint}")
    if len(found) > 1:
        raise WriteError("bad_measures", f"{len(found)} measures are numbered {number}: can't tell which one is meant")
    if number == 0:
        raise WriteError("bad_measures", "measure 0 is the pickup: bars before it would turn it into an ordinary short bar; "
                                         "use before_measure=1 to insert after the pickup")
    return found[0]


def _names(staves: list[int], info: dict) -> str:
    names = {s["index"]: s.get("long_name") or s.get("part_name") or f"staff {s['index']}" for s in info.get("staves", [])}
    return ", ".join(dict.fromkeys(names.get(i, f"staff {i}") for i in staves))


def boundary_notes(info: dict, index: int, count: int) -> list[str]:
    """What happens to the signs found where the bars go in, from the score before the write."""
    ms = info["measures"]
    tick = ms[index]["tick"]
    old = ms[index]["number"]
    out = []
    marks = {plain_text(m["text"]) for m in info.get("rehearsal_marks", []) if m["index"] == index}
    rep = info.get("repeats") or {"starts": [], "ends": [], "voltas": [], "signs": []}
    stay = [f"rehearsal mark {t!r}" for t in sorted(marks)]
    stay += list(dict.fromkeys(s.get("marker", "jump").lower() for s in rep["signs"] if s["index"] == index))
    stay += ["tempo mark" for t in info.get("tempos", []) if t["tick"] == tick][:1]
    if stay:
        out.append(f"{', '.join(stay)}: still on the old measure {old}, now {old + count}; the new bars come before")
    barline = next((b["type"] for b in info.get("barlines", []) if b["index"] == index - 1), None)
    if barline and barline != "NORMAL":
        out.append(f"the {barline.lower().replace('_', ' ')} barline after measure {ms[index - 1]['number']} stays there, "
                   "before the new bars")
    if index in [s["index"] for s in rep["starts"]]:
        out.append("the repeat now starts at the first new bar")
    if rep["voltas"] and any(v["start"] is not None and v["start"] <= index <= v["end"] for v in rep["voltas"]):
        out.append("the new bars are inside the ending bracket found there, which got longer")
    elif rep["voltas"] is None and rep["ends"]:
        out.append("check the ending brackets near the new bars: they can't be read on MuseScore 4.6")
    changes = []
    if index > 0:
        if _ts(ms[index]) != _ts(ms[index - 1]):
            changes.append("time signature")
        keys = [k for k in info.get("key_signatures", []) if k["tick"] <= tick]
        if len(keys) > 1 and keys[-1]["tick"] == tick and keys[-1]["concert_key"] != keys[-2]["concert_key"]:
            changes.append("key signature")
    if changes:
        out.append(f"the {' and '.join(changes)} change now comes at the first new bar")
    return out


def insert_report(before: dict, after: dict, index: int, count: int, done: dict) -> dict[str, Any]:
    """Compare getScoreInfo around an insertion; `done` is the plugin's reply."""
    a, b = before["measures"], after["measures"]
    problems = []
    if len(b) - len(a) != count:
        problems.append(f"asked for {count} measures, the score has {len(b) - len(a)} more")
    new = b[index:index + count]
    shift = sum(m["len"] for m in new)
    if [(m["tick"], m["len"]) for m in b[:index]] != [(m["tick"], m["len"]) for m in a[:index]]:
        problems.append("measures before the insertion changed")
    if [(m["tick"], m["len"]) for m in b[index + count:]] != [(m["tick"] + shift, m["len"]) for m in a[index:]]:
        problems.append("measures after the insertion are not where expected")

    def marks(info: dict, moved: bool) -> set:
        return {(m["index"] + (count if moved and m["index"] >= index else 0), plain_text(m["text"]))
                for m in info.get("rehearsal_marks", [])}

    if marks(before, True) != marks(after, False):
        problems.append("rehearsal marks are not where expected")

    out: dict[str, Any] = {
        "verified": not problems,
        "inserted": len(b) - len(a),
        "new_measures": f"{new[0]['number']}..{new[-1]['number']}" if new else None,
        "old_measure_now": {str(a[index]["number"]): b[index + count]["number"]} if len(b) > index + count else None,
        "time_signature": _ts(new[0]) if new else None,
        "measure_count": len(b),
        "undo": "call undo once to remove all the inserted measures",
    }
    notes = boundary_notes(before, index, count)
    if done.get("ties_removed"):
        notes.append(f"ties over the insertion point removed: {_names(done['ties_removed'], before)}")
    for kind in ("slur", "hairpin"):
        staves = [s["staff"] for s in done.get("stretched", []) if s["kind"] == kind]
        if staves:
            notes.append(f"{kind}s now stretched over the new bars: {_names(staves, before)}")
    if notes:
        out["notes"] = notes
    if problems:
        out["mismatches"] = problems
    return out
