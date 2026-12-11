"""Fills in wind parts (M19, DECISIONS.md D21).

The arranger's rule: "fill" or "fills" in a wind part is a short improvisation. The
player sees the chord symbols, and slashes on the beats left empty. How long:
"fill" to the end of its bar, "fills" to the player's next note or the end of
the section. A fill that already has slashes in its first bar keeps its length.
"""

from __future__ import annotations

import re
from collections import Counter
from fractions import Fraction
from typing import Any

from musescore_bridge import layout, rests, symbols
from musescore_bridge.chords import transpose_chord_text
from musescore_bridge.reading import concert_chord_text, plain_text, ticks_to_whole


def progression(content: dict, cfg: dict) -> list[tuple[int, str]]:
    """(tick, symbol in concert pitch), from the rhythm section if it has any:
    at each place the most frequent one, hidden or not."""
    found: dict[str, dict[int, Counter]] = {}
    staves = {s["index"]: s for s in content["staves"]}
    for h in content["harmonies"]:
        s, text = staves[h["staff"]], plain_text(h["text"])
        if text:
            fam = layout.family(s["instrument_id"], cfg)
            text = concert_chord_text(text, s, content["concert_pitch"])[0]
            found.setdefault("rhythm" if fam == "rhythm" else "other", {}).setdefault(h["tick"], Counter())[text] += 1
    best = found.get("rhythm") or found.get("other") or {}
    return [(t, best[t].most_common(1)[0][0]) for t in sorted(best)]


def _empty(content: dict, staff: int, division: int) -> list[tuple[int, int]]:
    """Rests of the first voice as (start, end), outside tuplets."""
    return sorted((r["tick"], r["tick"] + int(Fraction(r["duration"]["n"], r["duration"]["d"]) * 4 * division))
                  for r in content.get("rests", [])
                  if r["staff"] == staff and r["voice"] == 0 and r["visible"] and not r["tuplet"])


def _length(bars: list, staff: int, tick: int, many: bool, n_bars: int | None, sections: list,
            gaps: list) -> tuple[int, int, bool] | None:
    """(start, end, slashes already there) of the fill written at `tick`."""
    first = layout.bar_at(bars, tick)
    last = first.index
    if n_bars:
        last = min(len(bars) - 1, first.index + n_bars - 1)
    elif many:
        last = next((s.end for s in sections if s.start <= first.index <= s.end), first.index)
    if first.slashes:
        end = first.index
        while end < last and bars[end + 1].slashes and not bars[end + 1].notes:
            end += 1
        return first.raw["staves"][staff].get("first_slash", first.tick), bars[end].end, True
    # A text dragged inside a rest is about the whole rest.
    run = [g for g in gaps if g[1] > tick and g[0] < first.end][:1]
    if not run:
        return None
    for g in gaps:
        if g[0] == run[-1][1] and g[0] < bars[last].end:
            run.append(g)
    return run[0][0], run[-1][1], False


def plan(raw: dict, cfg: dict, lengths: list[dict] | None = None) -> dict[str, Any]:
    """Slashes, symbols to show and symbols to add in the main score.

    lengths: [{staff, measure, bars}] for fills whose length is not the rule's.
    """
    main, division = raw["main"], raw["division"]
    sections, chords, in_parts = layout.score_sections(raw), progression(main, cfg), symbols.shown_in_parts(raw)
    out: dict[str, Any] = {"slashes": [], "lead": [], "show": [], "chords": [], "report": [], "left_alone": []}
    asked = {(x["staff"], x["measure"]): int(x["bars"]) for x in lengths or []}
    seen = set()
    for t in sorted(main.get("wording", []), key=lambda t: (t["staff"], t["tick"])):
        s = main["staves"][t["staff"]]
        m = re.search(cfg["fill_text"], plain_text(t["text"]), re.I)
        if not m or not t["visible"] or t["kind"] == "system" or layout.family(s["instrument_id"], cfg) != "winds":
            continue
        bars = layout.make_bars(main, [t["staff"]])
        bar = layout.bar_at(bars, t["tick"])
        where = {"staff": t["staff"], "name": layout.staff_label(s), "measure": bar.number}
        n_bars = asked.pop((t["staff"], bar.number), None)
        if (t["staff"], bar.index) in seen:
            continue
        seen.add((t["staff"], bar.index))
        gaps = _empty(main, t["staff"], division)
        found = _length(bars, t["staff"], t["tick"], m[0].lower().endswith("s"), n_bars, sections, gaps)
        if not found:
            out["left_alone"].append({**where, "why": "no empty beat after the text in its bar"})
            continue
        start, end, written = found
        slashes = [] if written else _slashes(bars, start, end, t["staff"], division)
        if not written and not slashes:
            out["left_alone"].append({**where, "why": "no whole empty beat after the text"})
            continue
        if slashes:
            start = slashes[0]["tick"]
            out["lead"] += _lead(bar, start, gaps, t["staff"], division)
        show, add = _symbols(main, s, chords, start, end, in_parts)
        if not any(c <= start for c, _ in chords):
            out["left_alone"].append({**where, "why": "no chord symbol found in the score for the start of the fill"})
        if slashes or show or add:
            out["slashes"] += slashes
            out["show"] += show
            out["chords"] += add
            out["report"].append({**where, "measures": layout.span(bars, layout.bar_at(bars, start).index,
                                                                   layout.bar_at(bars, end - 1).index),
                                  "slashes": len(slashes), "symbols_shown": len(show), "symbols_added": len(add)})
    if asked:
        raise ValueError(f"no fill found at (staff, measure) {sorted(asked)}")
    return out


def _slashes(bars: list, start: int, end: int, staff: int, division: int) -> list[dict]:
    """One slash per whole beat between start and end."""
    out = []
    for b in bars:
        if b.end <= start or b.tick >= end:
            continue
        beat = rests.beat_of(b.raw["timesig"])
        if not beat:
            continue
        step = int(beat * 4 * division)
        # Beats count back from the barline in a pickup bar.
        pos = b.tick + (b.end - b.tick) % step
        while pos < b.end:
            if pos >= start and pos + step <= end:
                out.append({"staff": staff, "tick": pos, "n": beat.numerator, "d": beat.denominator})
            pos += step
    return out


def _lead(bar: Any, start: int, gaps: list[tuple[int, int]], staff: int, division: int) -> list[dict]:
    """When the first slash falls inside a rest: the rests to write before it."""
    a = next(g[0] for g in gaps if g[0] <= start < g[1])
    if a == start:
        return []
    length = ticks_to_whole(bar.end - bar.tick, division)
    out = []
    for v in rests.spell(ticks_to_whole(a - bar.tick, division), ticks_to_whole(start - bar.tick, division), length,
                         bar.raw["timesig"]):
        out.append({"staff": staff, "tick": a, "n": v.numerator, "d": v.denominator})
        a += int(v * 4 * division)
    return out


def _symbols(main: dict, staff: dict, chords: list[tuple[int, str]], start: int, end: int,
             in_parts: set[tuple[int, int]]) -> tuple[list, list]:
    """(to show, to add) so that every chord from start to end is seen on this staff,
    in the main score or only in the part (symbols.py)."""
    now = [c for c in chords if c[0] <= start][-1:]
    wanted = [(start, x) for _, x in now] + [c for c in chords if start < c[0] < end]
    own = [(h["tick"], *concert_chord_text(plain_text(h["text"]), staff, main["concert_pitch"]),
            h["visible"] or (h["staff"], h["tick"]) in in_parts)
           for h in main["harmonies"] if h["staff"] == staff["index"] and start <= h["tick"] < end and plain_text(h["text"])]
    show = [{"staff": staff["index"], "tick": t} for t, _, _, visible in own if not visible]
    add = []
    for (tick, text), upto in zip(wanted, [t for t, _ in wanted[1:]] + [end]):
        # The player's own symbol wins: a different one is for the user to correct.
        if any(t == tick or (tick <= t < upto and layout.same_symbol(text, x, moved)) for t, x, moved, _ in own):
            continue
        tr = staff["transposition"]
        if not main["concert_pitch"] and (tr["diatonic"] or tr["chromatic"]):
            text = transpose_chord_text(text, -tr["diatonic"], -tr["chromatic"])
        add.append({"staff": staff["index"], "tick": tick, "text": text})
    return show, add


def unchanged(content: dict, plan_: dict) -> list:
    """What writing the fills must not change: everything outside them."""
    touched = {(x["staff"], layout.bar_at(layout.make_bars(content), x["tick"]).index) for x in plan_["slashes"]}
    symbols = {(x["staff"], x["tick"]) for x in plan_["show"] + plan_["chords"]}
    return [[[(s["notes"], None if (k, i) in touched else (s["slashes"], s["rests"], s["repeats"]))
              for k, s in enumerate(b["staves"])] for i, b in enumerate(content["bars"])],
            [h for h in content["harmonies"] if (h["staff"], h["tick"]) not in symbols],
            content.get("wording"), content["rehearsal_marks"]]
