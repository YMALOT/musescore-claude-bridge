"""Pages of the conductor's score (M33, DECISIONS.md D40).

Printed two-sided with the title alone on page 1: page 2 is on the left, and pages turn after
3, 5, 7... One system per page. The best place to turn is the end of a section,
then 8 bars, then 4 bars into one. Solos may be cut: the conductor doesn't play.
"""

from __future__ import annotations

import re
from typing import Any

from musescore_bridge import layout

PAGE_COST = 6        # one more page
TURN_WEIGHT = 3      # a page end matters more where the page is turned
INCH = 25.4


def end_cost(sections: list[layout.Section], last: int, i: int) -> int:
    """How bad it is to end a page after bar index i."""
    if i == last or any(s.end == i for s in sections):
        return 0
    s = next((s for s in sections if s.start <= i <= s.end), None)
    if s is None:
        return 4  # a pickup alone
    done = i - s.start + 1
    return 1 if done % 8 == 0 else 3 if done % 4 == 0 else 4


def plan_pages(count: int, sections: list[layout.Section], cfg: dict,
               too_wide: set[tuple[int, int]] = frozenset()) -> list[tuple[int, int]]:
    """First and last bar index of each page of music, page 2 first. too_wide: runs of
    bars that MuseScore could not put on one line (nor anything that contains them)."""
    c = cfg["conductor"]
    target, most = c["bars_per_page"], c["max_bars_per_page"]
    # best[(bars placed, pages modulo 2)] = (cost, pages)
    best: dict[tuple[int, int], tuple[float, list[tuple[int, int]]]] = {(0, 0): (0, [])}
    for i in range(count):
        for side in (0, 1):  # 0: left page, 1: right page, turned after
            if (i, side) not in best:
                continue
            cost, pages = best[i, side]
            for end in range(i, min(i + most, count)):
                if end > i and any(i <= a and b <= end for a, b in too_wide):
                    break
                n = end - i + 1
                new = (cost + PAGE_COST + ((n - target) ** 2 / 2 if n > target else (target - n) / 2)
                       + end_cost(sections, count - 1, end) * (TURN_WEIGHT if side else 1))
                key = (end + 1, 1 - side)
                if key not in best or new < best[key][0]:
                    best[key] = (new, pages + [(i, end)])
    return min((best[count, s] for s in (0, 1) if (count, s) in best), key=lambda b: b[0])[1]


def page_style(cfg: dict) -> dict[str, Any]:
    """Style values of the page; MuseScore keeps page sizes in inches."""
    c = cfg["conductor"]
    (width, height), margin = c["papers"][c["paper"]], c["margin"]
    out: dict[str, Any] = {"pageWidth": width / INCH, "pageHeight": height / INCH,
                           "pagePrintableWidth": (width - 2 * margin) / INCH, "pageTwosided": True,
                           # every bar numbered, above the top staff
                           "showMeasureNumber": True, "showMeasureNumberOne": True, "measureNumberSystem": False,
                           "measureNumberInterval": 1, "measureNumberPlacementMode": 0,
                           "measureNumberFontSize": c["number_size"],
                           # the same staves on every page
                           "hideEmptyStaves": False, "showPageNumberOne": False}
    for side in ("Even", "Odd"):
        out |= {f"page{side}{edge}Margin": margin / INCH for edge in ("Top", "Bottom")}
        out[f"page{side}LeftMargin"] = margin / INCH
    return out


def staff_numbers(staves: list[dict], bars: list[layout.Bar], cfg: dict) -> list[dict]:
    """Every bar's number on one more staff: the piano's first. Not a pickup's."""
    wanted = cfg["conductor"]["numbers_also_on"]
    staff = next((k for k, s in enumerate(staves) if k and wanted and re.search(wanted, s["instrument_id"] or "", re.I)), None)
    return [] if staff is None else [{"staff": staff, "tick": b.tick, "text": str(b.number)} for b in bars if b.number]


def same_part(a: dict, b: dict) -> bool:
    """Nothing changed in a part, and its section letters are as level as before.
    They are levelled again, so their heights may move a little together. Section bar
    numbers that had drifted may be back in place, not the other way round."""
    def rest(p):
        # Minimum distances reset in the main score reach the copies (D47).
        out = {k: v for k, v in p.items() if k not in ("section_marks", "numbers", "player_texts", "texts_on_staff")}
        if "content" in out:
            out["content"] = {**out["content"], "texts": [{k: v for k, v in t.items() if k != "min_distance"}
                                                          for t in out["content"]["texts"]]}
        out["player_texts"] = [{k: v for k, v in t.items() if k != "pulled"} for t in p.get("player_texts", [])]
        return out

    def numbers(p):
        return [{k: v for k, v in n.items() if k not in ("off", "placed")} for n in p.get("numbers", [])]

    def in_place(n):
        return n.get("placed", True) and abs(n.get("off", 0)) <= 0.05

    return rest(a) == rest(b) and numbers(a) == numbers(b) and all(
        x == y or in_place(y) for x, y in zip(a.get("numbers", []), b.get("numbers", []))) and len(layout.section_lines(b)) <= len(layout.section_lines(a))


def relaid(a: dict, b: dict) -> bool:
    """Only the lines, pages, letters or section bar numbers of the part moved:
    what a text reset in the main score can do to its copy (D47)."""
    keep = ("layout", "section_marks", "numbers")
    return same_part({k: v for k, v in a.items() if k not in keep}, {k: v for k, v in b.items() if k not in keep})


def split_pages(pages: list[tuple[int, int]], bars: list[layout.Bar], state: dict) -> set[tuple[int, int]]:
    """Planned pages that MuseScore broke into several systems."""
    starts = {s["start_tick"] for p in state["pages"] for s in p["systems"]}
    return {(a, b) for a, b in pages if any(bars[i].tick in starts for i in range(a + 1, b + 1))}


def problems(state: dict, pages: list[tuple[int, int]], bars: list[layout.Bar], numbers: list[dict], cfg: dict) -> list[str]:
    """What differs from the plan in the score as it is now."""
    out = []
    style = page_style(cfg)
    if any(abs(float(state["style"][k]) - float(v)) > 0.001 for k, v in style.items()):
        out.append("page format")
    if sorted((n["tick"], n["staff"], n["text"]) for n in state["staff_numbers"]) != \
            [(n["tick"], n["staff"], n["text"]) for n in numbers]:
        out.append("bar numbers above the piano")
    if state["numbers_off"]:
        out.append("bar numbers above the piano not at the start of their bar: bars "
                   + ", ".join(str(layout.bar_at(bars, t).number) for t in state["numbers_off"]))
    if state["numbers_on_chords"]:
        out.append("bar numbers on or above the piano's chord symbols: bars "
                   + ", ".join(str(layout.bar_at(bars, t).number) for t in state["numbers_on_chords"]))
    if not state["title_page"]:
        out.append("no title page")
    got = [[(s["start_tick"], s["end_tick"]) for s in p["systems"]] for p in state["pages"]]
    if got != [[]] + [[(bars[a].tick, bars[b].end)] for a, b in pages]:
        out.append("pages")
    if not state["fits"]:
        out.append("the staves don't fit the page height")
    return out


def report(pages: list[tuple[int, int]], bars: list[layout.Bar], sections: list[layout.Section]) -> dict[str, Any]:
    """Bars on each page, and the page turns that are not at the end of a section."""
    inside = []
    for k, (_, end) in enumerate(pages[:-1]):
        s = next((s for s in sections if s.start <= end < s.end), None)
        if k % 2 and s:
            inside.append({"after_page": k + 2, "after_measure": bars[end].number, "section": s.label,
                           "bars_into_it": end - s.start + 1})
    return {"pages": len(pages) + 1,
            "openings": [{"pages": f"{k + 2}-{k + 3}" if k + 1 < len(pages) else str(k + 2),
                          "measures": [layout.span(bars, a, b) for a, b in pages[k:k + 2]]}
                         for k in range(0, len(pages), 2)],
            "turns_inside_a_section": inside}
