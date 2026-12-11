"""Applying a tune structure (M10, DECISIONS.md D19; repeats and jumps M16, D31).

Pure Python: checks the sections, turns them into a plan of measure
indexes for the plugin, and checks the score read back afterwards.
Sections start at the first full measure; a pickup (measure 0) is left
out of the count.
"""

from string import ascii_uppercase
from typing import Any

from musescore_bridge.reading import format_repeats, plain_text
from musescore_bridge.writing import WriteError

MAX_SECTIONS = 100
MAX_BARS = 500
MAX_TOTAL = 2000
MAX_NAME = 40
MAX_TIMES = 20

# name -> MuseScore's MarkerType; where it goes when no bar is given.
MARKERS = {"segno": ("SEGNO", "start"), "coda": ("CODA", "start"),
           "to_coda": ("TOCODA", "end"), "fine": ("FINE", "end")}
# name -> text, jumpTo, playUntil, continueAt: MuseScore's own table
# (jumpTypeTable, dom/jump.cpp 4.7.7; same values in 4.6.5). The last three
# are marker labels. Always at the end of a bar.
JUMPS = {
    "dc": ("D.C.", "start", "end", ""),
    "dc_al_fine": ("D.C. al Fine", "start", "fine", ""),
    "dc_al_coda": ("D.C. al Coda", "start", "coda", "codab"),
    "ds": ("D.S.", "segno", "end", ""),
    "ds_al_fine": ("D.S. al Fine", "segno", "fine", ""),
    "ds_al_coda": ("D.S. al Coda", "segno", "coda", "codab"),
}


def default_label(i: int) -> str:
    """A, B, ... Z, AA, BB, ... (rehearsal-letter style)."""
    return ascii_uppercase[i % 26] * (i // 26 + 1)


def is_int(v: Any, lo: int, hi: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def check_repeat(rep: Any, bars: int, where: str) -> dict[str, Any] | None:
    """{"times", "endings": [{"passes", "bars"}]}; None for no repeat (null or false)."""
    if rep is None or rep is False:
        return None
    if not isinstance(rep, dict):
        raise WriteError("bad_repeat", f'{where}: repeat must be like {{"times": 2}} or {{"endings": [[1], [2]]}}, got {rep!r}')
    unknown = set(rep) - {"times", "endings", "ending_bars"}
    if unknown:
        raise WriteError("bad_repeat", f"{where}: unknown repeat field(s) {sorted(unknown)}")
    endings = rep.get("endings")
    passes: list[int] = []
    if endings is not None:
        if (not isinstance(endings, list) or len(endings) < 2
                or not all(isinstance(e, list) and e and all(is_int(p, 1, MAX_TIMES) for p in e) for e in endings)):
            raise WriteError("bad_repeat", f"{where}: endings must be two or more lists of passes, e.g. [[1], [2]] or [[1, 2], [3]]")
        passes = [p for e in endings for p in e]
    times = rep.get("times", max(passes) if passes else 2)
    if not is_int(times, 2, MAX_TIMES):
        raise WriteError("bad_repeat", f"{where}: times must be an integer 2-{MAX_TIMES}, got {times!r}")
    if endings is None:
        if "ending_bars" in rep:
            raise WriteError("bad_repeat", f"{where}: ending_bars without endings")
        return {"times": times, "endings": []}
    if sorted(passes) != list(range(1, times + 1)):
        raise WriteError("bad_repeat", f"{where}: the endings must cover passes 1 to {times} once each, got {endings}")
    if times not in endings[-1]:
        raise WriteError("bad_repeat", f"{where}: the last ending must hold the last pass ({times}), got {endings}")
    lengths = rep.get("ending_bars", 1)
    if not isinstance(lengths, list):
        lengths = [lengths] * len(endings)
    if len(lengths) != len(endings) or not all(is_int(n, 1, MAX_BARS) for n in lengths):
        raise WriteError("bad_repeat", f"{where}: ending_bars must be a number of bars, or one per ending")
    if sum(lengths) >= bars:
        raise WriteError("bad_repeat", f"{where}: the endings take {sum(lengths)} bars of {bars}; bars counts every "
                                       "written bar, endings included, with at least one bar before them")
    return {"times": times, "endings": [{"passes": sorted(e), "bars": n} for e, n in zip(endings, lengths)]}


def check_marks(marks: Any, bars: int, where: str) -> list[dict[str, Any]]:
    """[{"type", "bar"}], bar counted from 1 in the section."""
    if marks is None:
        return []
    if not isinstance(marks, list):
        raise WriteError("bad_mark", f'{where}: marks must be a list, e.g. ["segno", {{"type": "to_coda", "bar": 6}}]')
    out = []
    for m in marks:
        if isinstance(m, str):
            m = {"type": m}
        kind = m.get("type") if isinstance(m, dict) else None
        if not isinstance(kind, str) or kind not in (*MARKERS, *JUMPS) or set(m) - {"type", "bar"}:
            raise WriteError("bad_mark", f"{where}: unknown mark {m!r}; use {', '.join((*MARKERS, *JUMPS))}")
        bar = m.get("bar", 1 if kind in MARKERS and MARKERS[kind][1] == "start" else bars)
        if not is_int(bar, 1, bars):
            raise WriteError("bad_mark", f"{where}: {kind}: bar must be 1-{bars}, got {bar!r}")
        out.append({"type": kind, "bar": bar})
    return out


def check_jump(sections: list[dict]) -> None:
    """A jump must find its markers in playing order, or MuseScore silently ignores it."""
    at: dict[str, int] = {}
    first = 0
    for s in sections:
        for m in s["marks"]:
            if m["type"] in at:
                raise WriteError("bad_mark", f"{m['type']} appears twice")
            at[m["type"]] = first + m["bar"]
        first += s["bars"]
    jumps = [k for k in at if k in JUMPS]
    if len(jumps) > 1:
        raise WriteError("bad_mark", f"only one jump is supported, got {', '.join(jumps)}")
    if not jumps:
        return
    jump = jumps[0]
    _, to, until, then = JUMPS[jump]
    needs = (["segno"] if to == "segno" else []) + (["fine"] if until == "fine" else []) \
        + (["to_coda", "coda"] if then else [])
    missing = [n for n in needs if n not in at]
    if missing:
        raise WriteError("bad_mark", f"{jump} also needs {' and '.join(missing)}")
    start = at["segno"] if to == "segno" else 1
    if start > at[jump]:
        raise WriteError("bad_mark", f"segno must come before {jump}")
    for stop in ("fine", "to_coda"):
        if stop in needs and not start <= at[stop] <= at[jump]:
            raise WriteError("bad_mark", f"{stop} must lie between the {'segno' if to == 'segno' else 'start'} and {jump}")
    if then and at["coda"] <= at[jump]:
        raise WriteError("bad_mark", f"coda must come after {jump}")


def passes_text(passes: list[int]) -> str:
    """"1.", "1., 2.", "1.–3."."""
    if len(passes) > 2 and passes[-1] - passes[0] == len(passes) - 1:
        return f"{passes[0]}.–{passes[-1]}."
    return ", ".join(f"{p}." for p in passes)


def check_sections(sections: Any) -> list[dict[str, Any]]:
    if not isinstance(sections, list) or not 1 <= len(sections) <= MAX_SECTIONS:
        raise WriteError("bad_request", f"sections must be a list of 1-{MAX_SECTIONS} sections")
    out = []
    for i, sec in enumerate(sections):
        if not isinstance(sec, dict):
            raise WriteError("bad_request", f"section {i + 1}: expected an object with 'bars' (and 'name')")
        unknown = set(sec) - {"name", "bars", "repeat", "marks"}
        if unknown:
            raise WriteError("bad_request", f"section {i + 1}: unknown field(s) {sorted(unknown)}")
        bars = sec.get("bars")
        if isinstance(bars, bool) or not isinstance(bars, int) or not 1 <= bars <= MAX_BARS:
            raise WriteError("bad_request", f"section {i + 1}: bars must be an integer 1-{MAX_BARS}, got {bars!r}")
        name = sec.get("name")
        if name is not None:
            if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_NAME:
                raise WriteError("bad_request", f"section {i + 1}: name must be a non-empty string of at most {MAX_NAME} characters")
            name = name.strip()
        where = f"section {i + 1}"
        out.append({"name": name, "bars": bars, "label": name or default_label(i),
                    "repeat": check_repeat(sec.get("repeat"), bars, where),
                    "marks": check_marks(sec.get("marks"), bars, where),
                    # Any of the two fields, even false or [], means the
                    # sections describe the score's repeats.
                    "has_repeats": "repeat" in sec or "marks" in sec})
    total = sum(s["bars"] for s in out)
    if total > MAX_TOTAL:
        raise WriteError("bad_request", f"{total} bars in all, more than {MAX_TOTAL}")
    check_jump(out)
    return out


def plan_repeats(sections: list[dict], starts: list[int]) -> dict[str, Any] | None:
    """Repeats, voltas and signs for the plugin, or None to leave the score's alone."""
    if not any(s["has_repeats"] for s in sections):
        return None
    out: dict[str, Any] = {"starts": [], "ends": [], "voltas": [], "signs": []}
    for s, first in zip(sections, starts):
        rep = s["repeat"]
        if rep:
            out["starts"].append(first)
            if not rep["endings"]:
                out["ends"].append({"index": first + s["bars"] - 1, "count": rep["times"], "show_count": True})
            i = first + s["bars"] - sum(e["bars"] for e in rep["endings"])
            for e in rep["endings"]:
                last = i + e["bars"] - 1
                # How often this ending goes back to the start. MuseScore
                # adds up count - 1 over the endings to get the number of
                # passes (RepeatList, dom/repeatlist.cpp).
                back = sum(p < rep["times"] for p in e["passes"])
                if back:
                    out["ends"].append({"index": last, "count": back + 1, "show_count": False})
                out["voltas"].append({"start": i, "end": last, "passes": e["passes"],
                                      "text": passes_text(e["passes"]), "closed": back > 0})
                i = last + 1
        for m in s["marks"]:
            index = first + m["bar"] - 1
            if m["type"] in MARKERS:
                out["signs"].append({"index": index, "marker": MARKERS[m["type"]][0]})
            else:
                text, to, until, then = JUMPS[m["type"]]
                out["signs"].append({"index": index, "text": text, "jump_to": to, "play_until": until, "continue_at": then})
    return out


def sign_key(s: dict) -> tuple:
    """What identifies a marker or jump (the text of a marker is MuseScore's)."""
    return (s["index"], s.get("marker"), s.get("jump_to"), s.get("play_until"), s.get("continue_at"))


def check_repeats(want: dict, got: dict, written: list[dict] | None) -> list[str]:
    """Differences between the planned repeats and the score's. `written`: the
    voltas as the plugin left them, used when the score can't list its own (4.6)."""
    voltas = got["voltas"] if got["voltas"] is not None else written or []

    def volta_key(v: dict) -> tuple:
        return (v["start"], v["end"], tuple(v["passes"]), plain_text(v["text"]), v["closed"])

    pairs = [
        ("start repeats", set(want["starts"]), {s["index"] for s in got["starts"]}),
        ("end repeats (index, times)", {(e["index"], e["count"]) for e in want["ends"]},
         {(e["index"], e["count"]) for e in got["ends"]}),
        # Sets: system-object staves carry copies.
        ("endings", {volta_key(v) for v in want["voltas"]}, {volta_key(v) for v in voltas}),
        ("markers and jumps", {sign_key(s) for s in want["signs"]}, {sign_key(s) for s in got["signs"]}),
    ]
    return [f"{what}: expected {sorted(w, key=str)}, the score has {sorted(g, key=str)}" for what, w, g in pairs if w != g]


def plan(measures: list[dict], sections: list[dict], labels: bool) -> dict[str, Any]:
    """Measure indexes for the plugin, from the score's current measure list."""
    first = 1 if measures and measures[0].get("number") == 0 else 0
    starts, ends = [], []
    i = first
    for s in sections:
        starts.append(i)
        i += s["bars"]
        ends.append(i - 1)
    return {
        "first_index": first,
        "target_count": i,
        "starts": starts,
        "ends": ends,
        "labels": [{"index": st, "text": s["label"]} for st, s in zip(starts, sections)] if labels else None,
        "repeats": plan_repeats(sections, starts),
    }


def report(before: list[dict], info: dict, sections: list[dict], p: dict, labels: bool,
           voltas: list[dict] | None = None) -> dict[str, Any]:
    """Check the score read back after the write against the plan.
    `voltas`: those the plugin wrote (see check_repeats)."""
    after = info["measures"]
    problems = []
    if len(after) != p["target_count"]:
        problems.append(f"expected {p['target_count']} measures, the score has {len(after)}")

    barlines = {b["index"]: b["type"] for b in info.get("barlines", [])}
    repeats = info.get("repeats") or {"starts": [], "ends": [], "voltas": [], "signs": []}
    # A repeat barline takes the place of the double or final one. Before a
    # start repeat MuseScore hides the end barline (createEndBarLines,
    # measurelayout.cpp), unless the line breaks there.
    repeat_at = {e["index"] for e in repeats["ends"]} | {s["index"] - 1 for s in repeats["starts"]}
    for idx in p["ends"][:-1]:
        if idx not in repeat_at and barlines.get(idx) != "DOUBLE":
            problems.append(f"measure index {idx}: barline {barlines.get(idx, 'NORMAL')}, expected DOUBLE")
    last = len(after) - 1
    if last not in repeat_at and barlines.get(last) not in ("END", "FINAL"):
        problems.append(f"last measure: barline {barlines.get(last, 'NORMAL')}, expected END")
    for idx, t in barlines.items():
        if t in ("DOUBLE", "END") and idx not in p["ends"]:
            problems.append(f"measure index {idx}: stray {t} barline")

    if p.get("repeats") is not None:
        problems += check_repeats(p["repeats"], repeats, voltas)

    if labels:
        marks = {}
        for m in info.get("rehearsal_marks", []):
            marks.setdefault(m["index"], set()).add(plain_text(m["text"]))
        expected = {lab["index"]: lab["text"] for lab in p["labels"]}
        for idx, text in expected.items():
            if marks.get(idx) != {text}:
                problems.append(f"measure index {idx}: rehearsal mark {sorted(marks.get(idx, []))}, expected {text!r}")
        for idx in marks:
            if idx not in expected:
                problems.append(f"measure index {idx}: stray rehearsal mark {sorted(marks[idx])}")

    def number(idx: int) -> Any:
        return after[idx]["number"] if 0 <= idx < len(after) else None

    out: dict[str, Any] = {
        "verified": not problems,
        "sections": [
            {"label": s["label"], "bars": s["bars"], "measures": f"{number(a)}..{number(b)}"}
            for s, a, b in zip(sections, p["starts"], p["ends"])
        ],
        "pickup_left_alone": p["first_index"] == 1,
        "measures_before": len(before),
        "measure_count": len(after),
        "added": max(0, len(after) - len(before)),
        "removed": max(0, len(before) - len(after)),
        "undo": "call undo once to revert the whole structure (bars, barlines, repeats, rehearsal marks)",
    }
    found = format_repeats(info)
    if found:
        out["repeats"] = found
        if p.get("repeats") is None:
            out["repeats_left_alone"] = True
    if problems:
        out["mismatches"] = problems
    return out
