"""Piano parts on one staff, two where the left hand is written (M34, DECISIONS.md D41).

Slashes leave the voicing to the pianist: in both staves at once, the bass
staff's say nothing more and become rests. The part then hides the bass staff
on the lines where it is empty.
"""

from __future__ import annotations

import re
from typing import Any

from musescore_bridge import layout


def pairs(content: dict, cfg: dict) -> list[tuple[int, int]]:
    """(treble, bass) staff indexes of the instruments concerned."""
    return [(s["index"], s["index"] + 1) for s in content["staves"]
            if s.get("staves_in_part") == 2 and s["staff_in_part"] == 0
            and re.search(cfg["one_staff_piano"], s["instrument_id"] or "", re.I)]


def duplicates(bars: list[dict], treble: int, bass: int) -> tuple[list[int], list[int]]:
    """Bar indexes where the bass staff only doubles the treble's slashes, and those
    where its slashes have another rhythm. A repeat sign counts as what it repeats."""
    same, other = [], []
    repeated = False  # what a repeat sign in both staves would repeat: doubled slashes
    for i, b in enumerate(bars):
        t, s = b["staves"][treble], b["staves"][bass]
        if t["repeats"] and s["repeats"]:
            if repeated:
                same.append(i)
            continue
        repeated = False
        if t["slashes"] and s["slashes"] and not t["notes"] and not s["notes"]:
            if t["slashes"] == s["slashes"]:
                same.append(i)
                repeated = True
            else:
                other.append(i)
    return same, other


def plan(raw: dict, cfg: dict) -> dict[str, Any]:
    """What to clear in the main score: `clear` = [{staff, tick, end}], `hide` = the bass
    staff's chord symbols that the treble shows too."""
    main = raw["main"]
    bars = layout.make_bars(main)
    out: dict[str, Any] = {"clear": [], "hide": [], "report": [], "left_alone": []}
    for treble, bass in pairs(main, cfg):
        name = layout.staff_label(main["staves"][treble])
        same, other = duplicates(main["bars"], treble, bass)
        out["clear"] += [{"staff": bass, "tick": bars[i].tick, "end": bars[i].end} for i in same]
        above = {(h["tick"], h["text"]) for h in main["harmonies"] if h["staff"] == treble and h["visible"]}
        out["hide"] += [{"staff": bass, "tick": h["tick"]} for h in main["harmonies"]
                        if h["staff"] == bass and h["visible"] and (h["tick"], h["text"]) in above]
        if same:
            out["report"].append({"name": name, "measures": layout.spans(bars, same)})
        if other:
            out["left_alone"].append({"name": name, "measures": layout.spans(bars, other),
                                      "why": "slashes with another rhythm than the treble staff"})
    return out


def two_hands(content: dict, cfg: dict) -> set[int] | None:
    """Bars of a piano part with something in the bass staff; None for other parts."""
    if len(content["staves"]) != 2 or not pairs(content, cfg):
        return None
    return {i for i, b in enumerate(content["bars"])
            if any(b["staves"][1][k] for k in ("notes", "slashes", "repeats"))}


def empty_lines(raw_part: dict, cfg: dict) -> list[tuple[int, int, bool]]:
    """Lines (first and last bar index) that show a bass staff without music, and whether a
    chord symbol, a text or another mark there keeps it."""
    c = raw_part["content"]
    played = two_hands(c, cfg)
    if played is None:
        return []
    marks = [m["tick"] for k in ("harmonies", "texts", "marks") for m in c[k]
             if m["staff"] == 1 and m["visible"] and not m.get("system") and m.get("name") != "Fermata"]
    out = []
    for s in (s for p in raw_part["layout"]["pages"] for s in p["systems"]):
        idx = [i for i, b in enumerate(c["bars"]) if s["start_tick"] <= b["tick"] < s["end_tick"]]
        if idx and 1 in s.get("staves", []) and not played & set(idx):
            out.append((idx[0], idx[-1], any(s["start_tick"] <= t < s["end_tick"] for t in marks)))
    return out


def without_bass(raw: dict, cfg: dict) -> list:
    """The main score without what the tool may change."""
    main = raw["main"]
    bass = {b for _, b in pairs(main, cfg)}
    return [[{**b, "staves": [None if k in bass else s for k, s in enumerate(b["staves"])]} for b in main["bars"]],
            [(b["staves"][k]["notes"]) for b in main["bars"] for k in bass],
            [h if h["staff"] not in bass else {**h, "visible": None} for h in main["harmonies"]],
            main["texts"], main["rehearsal_marks"], [m for m in main["marks"] if m["staff"] not in bass]]
