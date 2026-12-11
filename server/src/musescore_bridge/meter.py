"""Time signatures before export (M19, DECISIONS.md D21): does the tempo use their
beat, is the sign right, are the bars as long as it says, and could 4/4 be C and 2/2 a barred C?"""

from __future__ import annotations

import re
from fractions import Fraction
from itertools import groupby
from typing import Any

NORMAL, COMMON, CUT = 0, 1, 2  # MuseScore's TimeSigType (dom/timesig.h)
SIGNS = {COMMON: ("C", (4, 4)), CUT: ("barred C", (2, 2))}


def _sum(text: str) -> int | None:
    return sum(map(int, text.split("+"))) if re.fullmatch(r"\d+(\+\d+)*", text.replace(" ", "")) else None


def shown(sig: dict) -> tuple[str, tuple[int, int] | None]:
    """What the player reads, and its meaning (None: can't tell)."""
    if sig["type"] in SIGNS:
        return SIGNS[sig["type"]]
    if sig["type"] != NORMAL:
        return "a special sign", None
    top, bottom = sig["top"] or str(sig["n"]), sig["bottom"] or str(sig["d"])
    n, d = _sum(top), _sum(bottom)
    return f"{top}/{bottom}", (n, d) if n and d else None


# SMuFL metronome notes as MuseScore writes them in tempo texts.
_NOTE = re.compile(r"<sym>metNote(Whole|Half|Quarter|8th|16th)(?:Up|Down)?</sym>((?:\s|<[^>]*>)*?<sym>metAugmentationDot</sym>)?")
_NAMES = {"Whole": "whole note", "Half": "half note", "Quarter": "quarter note", "8th": "eighth note", "16th": "16th note"}


def beats(n: int, d: int) -> list[str]:
    """Note values a tempo can be given in, the usual one first."""
    if d == 8:
        return ["dotted quarter note"] if n % 3 == 0 and n > 3 else ["eighth note", "quarter note", "dotted quarter note"]
    return {1: ["whole note"], 2: ["half note"], 4: ["quarter note"], 16: ["16th note", "eighth note", "dotted eighth note"]}.get(d, [])


def check_tempos(content: dict) -> list[tuple[int, str]]:
    """Tempo marks whose note isn't the beat of the meter: a half note in 4/4."""
    out = []
    for t in content.get("tempos", []):
        notes = list(_NOTE.finditer(t["text"]))
        # Two notes: one value equals another ("quarter = dotted quarter"), not a tempo.
        if not t["visible"] or len(notes) != 1 or not re.search(r"\d", re.sub(r"<[^>]*>", "", t["text"][notes[0].end():])):
            continue
        bar = [b for b in content["bars"] if b["tick"] <= t["tick"]][-1]
        n, d = bar["timesig"]["n"], bar["timesig"]["d"]
        name = ("dotted " if notes[0][2] else "") + _NAMES[notes[0][1]]
        if beats(n, d) and name not in beats(n, d):
            out.append((bar["number"], f"the tempo is given for a {name}, but the beat in {n}/{d} is a {beats(n, d)[0]}"))
    return out


def check(content: dict) -> list[tuple[int, str]]:
    """(measure number, problem)."""
    bars, sigs = content["bars"], sorted(content.get("timesigs", []), key=lambda s: s["tick"])
    if not bars or not sigs:
        return []
    number = {b["tick"]: b["number"] for b in bars}
    out: list[tuple[int, str]] = []
    changes: dict[int, tuple[int, int] | None] = {}
    for tick, group in groupby(sigs, key=lambda s: s["tick"]):
        group = list(group)
        seen = sorted({shown(s)[0] for s in group if s["visible"]})
        if len(seen) > 1:
            out.append((number.get(tick, 0), f"the staves show different time signatures: {', '.join(seen)}"))
        for text, meaning, real in sorted({(*shown(s), (s["n"], s["d"])) for s in group if s["visible"]}, key=str):
            if meaning and meaning != real:
                out.append((number.get(tick, 0), f"{text} is shown, but the time signature is {real[0]}/{real[1]}"))
        visible = [s for s in group if s["visible"]]
        if visible:
            changes[tick] = (visible[0]["n"], visible[0]["d"])
    current, told = None, None
    for b in bars:
        real = (b["timesig"]["n"], b["timesig"]["d"])
        if b["tick"] in changes:
            current, told = changes[b["tick"]], None
        if current != real and told != real:
            out.append((b["number"], f"in {real[0]}/{real[1]}, but " + (
                f"the last time signature shown is {current[0]}/{current[1]}" if current else "no time signature is shown")))
            told = real
    # A quarter is a fixed number of ticks, whatever the division.
    lengths = [Fraction(b["len"]) for b in bars]
    whole = next((l / Fraction(b["timesig"]["n"], b["timesig"]["d"]) for l, b in zip(lengths, bars) if not b["irregular"]),
                 Fraction(1920))
    full = [whole * Fraction(b["timesig"]["n"], b["timesig"]["d"]) for b in bars]
    ok = [l == f for l, f in zip(lengths, full)]
    if not ok[0] and lengths[0] < full[0]:  # a pickup, and the last bar that completes it
        ok[0] = True
        ok[-1] = ok[-1] or lengths[0] + lengths[-1] == full[-1]
    i = 0
    while i < len(bars) - 1:  # a bar split in two, at a repeat for example
        if not ok[i] and not ok[i + 1] and lengths[i] + lengths[i + 1] == full[i] == full[i + 1]:
            ok[i] = ok[i + 1] = True
            i += 1
        i += 1
    for b, l, good in zip(bars, lengths, ok):
        if not good:
            have = l / whole * b["timesig"]["d"]
            size = f"{have}/{b['timesig']['d']}" if have.denominator == 1 else f"{l / whole} of a whole note"
            out.append((b["number"], f"the bar is {size} long in {b['timesig']['n']}/{b['timesig']['d']}"))
    return out


def suggestions(content: dict) -> list[dict[str, Any]]:
    """4/4 that could be C, 2/2 that could be a barred C: only to propose."""
    number = {b["tick"]: b["number"] for b in content["bars"]}
    out = []
    for sign, meter in SIGNS.values():
        ticks = {s["tick"] for s in content.get("timesigs", []) if s["type"] == NORMAL and s["visible"]
                 and (s["n"], s["d"]) == meter and shown(s)[1] == meter}
        if ticks:
            out.append({"shown": f"{meter[0]}/{meter[1]}", "could_be": sign, "measures": sorted(number[t] for t in ticks)})
    return out


def without_signs(content: dict) -> dict:
    """What drawing C instead of 4/4 must not change."""
    return {**content, "timesigs": [{k: v for k, v in s.items() if k != "type"} for s in content.get("timesigs", [])]}
