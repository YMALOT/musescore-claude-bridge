"""Where chord symbols are shown (M37, DECISIONS.md D44).

The arranger's rule: in the conductor's score, on the piano and the lead sax only; in
a wind part, only where the player improvises (slashes: solos and fills).
Rhythm section parts keep theirs. Symbols are hidden, never deleted.
"""

from __future__ import annotations

import re
from typing import Any

from musescore_bridge import layout


def _key(staff: dict) -> tuple:
    return staff.get("part_name"), staff["staff_in_part"]


def main_staves(raw: dict) -> list[dict[int, int]]:
    """For each part, {its staff: the same staff in the main score}. Instruments
    with the same name are taken in order."""
    where: dict[tuple, list[int]] = {}
    for s in raw["main"]["staves"] if raw.get("main") else []:
        where.setdefault(_key(s), []).append(s["index"])
    used: dict[tuple, int] = {}
    out = []
    for p in raw.get("parts", []):
        found = {}
        for s in p["content"]["staves"]:
            same = where.get(_key(s), [])
            if same:
                n = used.get(_key(s), 0)
                used[_key(s)] = n + 1
                found[s["index"]] = same[min(n, len(same) - 1)]
        out.append(found)
    return out


def shown_in_parts(raw: dict) -> set[tuple[int, int]]:
    """(staff of the main score, tick) of the symbols that a part shows."""
    return {(same[h["staff"]], h["tick"]) for p, same in zip(raw.get("parts", []), main_staves(raw))
            for h in p["content"]["harmonies"] if h["visible"] and h["staff"] in same}


def improvises(bar: layout.Bar, staff: int, tick: int) -> bool:
    """Whether the player has slashes at this place of the bar."""
    return bool(bar.slashes) and tick >= bar.raw["staves"][staff].get("first_slash", bar.tick)


def conductor_staves(main: dict, cfg: dict) -> list[int]:
    """The first staff of each kind in config/layout.yaml: the piano's treble, the lead sax."""
    out = []
    for kind in cfg["conductor"]["chords_on"]:
        out += [s["index"] for s in main["staves"] if re.search(kind, s["instrument_id"] or "", re.I)][:1]
    return out


def plan(raw: dict, cfg: dict) -> dict[str, Any]:
    """`main`: symbols to hide in the main score; `parts`: all the symbols each
    part must show (hiding in the main score reaches the parts too)."""
    main = raw["main"]
    out: dict[str, Any] = {"main": [], "parts": [], "conductor": [], "report": [], "no_chord_at_start": [], "changes": False}
    keep = conductor_staves(main, cfg)
    if any(h["visible"] and h["staff"] in keep for h in main["harmonies"]):
        out["main"] = [{"staff": h["staff"], "tick": h["tick"]} for h in main["harmonies"]
                       if h["visible"] and h["staff"] not in keep]
        hit = {x["staff"] for x in out["main"]}
        out["conductor"] = [layout.staff_label(s) for s in main["staves"] if s["index"] in hit]
    in_main = {(h["staff"], h["tick"]) for h in main["harmonies"] if h["visible"]}
    out["changes"] = bool(out["main"])
    for p, same in zip(raw["parts"], main_staves(raw)):
        content, shown, hit, back = p["content"], [], set(), set()
        for group in layout.players(content):
            idx = [s["index"] for s in group]
            bars = layout.make_bars(content, idx)
            fam = layout.family(group[0]["instrument_id"], cfg)
            rests = layout.hidden_by_rule(bars, fam, cfg)
            for h in content["harmonies"]:
                if h["staff"] not in idx:
                    continue
                bar = layout.bar_at(bars, h["tick"])
                want = h["visible"] and bar.index not in rests
                if fam == "winds":
                    # Hidden in the part while the notes were written, then turned into slashes.
                    want = improvises(bar, h["staff"], h["tick"]) and (
                        h["visible"] or (same.get(h["staff"]), h["tick"]) in in_main)
                if want:
                    shown.append({"staff": h["staff"], "tick": h["tick"]})
                if want != h["visible"]:
                    (back if want else hit).add(bar.index)
            if fam == "winds":
                out["no_chord_at_start"] += _silent_starts(p["title"], bars, idx[0], shown)
        bars = layout.make_bars(content)
        if content["harmonies"]:
            out["parts"].append({"title": p["title"], "shown": shown})
        if hit or back:
            out["changes"] = True
            out["report"].append({"part": p["title"], **({"hidden": layout.spans(bars, sorted(hit))} if hit else {}),
                                  **({"shown": layout.spans(bars, sorted(back))} if back else {})})
    return out


def _silent_starts(title: str, bars: list, staff: int, shown: list[dict]) -> list[dict]:
    """Solos whose first slash has no symbol: the chord is only written earlier, over the notes."""
    out = []
    ticks = {x["tick"] for x in shown if x["staff"] == staff}
    for b in bars:
        before = bars[b.index - 1] if b.index else None
        if not b.slashes or (before and before.slashes and not b.notes):
            continue
        start = b.raw["staves"][staff].get("first_slash", b.tick)
        if start not in ticks:
            out.append({"part": title, "measure": b.number})
    return out


def over_notes(part: Any) -> list[int]:
    """Bars of a wind part whose symbols stand over written notes."""
    if part.family != "winds":
        return []
    return sorted({b.index for h in part.content["harmonies"] if h["visible"]
                   for b in [layout.bar_at(part.bars, h["tick"])] if not b.silent and not improvises(b, h["staff"], h["tick"])})


def without_visibility(content: dict) -> list:
    """What showing and hiding chord symbols must not change."""
    return [content["bars"], [{k: v for k, v in h.items() if k != "visible"} for h in content["harmonies"]],
            content["texts"], content["marks"], content["rehearsal_marks"], content.get("wording")]
