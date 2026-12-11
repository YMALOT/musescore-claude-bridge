"""Mute changes announced on the rests before them (M36, DECISIONS.md D43).

The arranger's rule: wherever a brass player has a mute, "To cup" (or the mute's
name) stands a few bars earlier, on the first rest after the last notes played
without it.
"""

from __future__ import annotations

import html
import re
from fractions import Fraction
from typing import Any

from musescore_bridge import layout, notation
from musescore_bridge.reading import plain_text
from musescore_bridge.texts import technique_of

_BEFORE = r"(?:with |w/ ?|in )?"
_NAMED = r"cup|harmon|bucket|plunger|pixie|solotone"
# Besides the texts that are only a mute: "plunger + growl", "Cup, soft". "Straight 8ths" is not one.
_STARTS = re.compile(rf"{_BEFORE}({_NAMED}|straight(?= mute))\b", re.I)
_OUT = re.compile(rf"(?:(?:{_NAMED}|straight|mute)(?: mute)? (?:out|off)\b|open\s*[,+(/&]).*", re.I)
_TO = re.compile(r"to\s+", re.I)
OPEN, ANY = "open", "mute"


def mute_of(text: str) -> str | None:
    """"cup", "harmon (stem out)"..., "mute" when it isn't named, "open", or None."""
    text = " ".join(text.split())
    technique = technique_of(text)
    if technique == "open" or _OUT.fullmatch(text):
        return OPEN
    if technique == "mute":
        bare = re.sub(rf"^{_BEFORE}|(?<=\w) mute\b", "", text, flags=re.I).lower()
        return ANY if re.match(r"mute|con sord", bare) else bare
    m = _STARTS.match(text)
    return m[1].lower() if m else None


def _same(a: str, b: str) -> bool:
    """The same object in the player's hand: "harmon" and "harmon (stem out)"."""
    first = lambda x: re.match(r"\w+", x)[0]
    return first(a) == first(b)


def silences(main: dict, staff: int, division: int) -> list[tuple[int, int]]:
    """Where the staff has only rests, as (start, end), joined over the barlines.
    Both ends are the start of a rest or a note."""
    out: list[tuple[int, int]] = []
    by_bar: dict[int, list[dict]] = {}
    for r in main.get("rests", []):
        if r["staff"] == staff:
            by_bar.setdefault(r["bar"], []).append(r)
    for i, b in enumerate(main["bars"]):
        st, end = b["staves"][staff], b["tick"] + b["len"]
        if st["repeats"]:
            continue
        if not (st["notes"] or st["slashes"]):
            found = [(b["tick"], end)] if st["rests"] else []
        elif any(r["voice"] or r["full"] for r in by_bar.get(i, [])):
            continue  # several voices: one of them plays
        else:
            found = sorted((r["tick"], r["tick"] + int(Fraction(r["duration"]["n"], r["duration"]["d"]) * 4 * division))
                           for r in by_bar.get(i, []) if r["visible"] and not r["tuplet"])
        for a, z in found:
            if out and out[-1][1] == a:
                out[-1] = (out[-1][0], z)
            else:
                out.append((a, z))
    return out


def plan(raw: dict, cfg: dict) -> dict[str, list[dict[str, Any]]]:
    """`items` to write in the main score, their `report`, and what is for the user: `no_rest`, `to_check`."""
    main, rules = raw["main"], cfg["mute_notice"]
    least = int(Fraction(rules["min_rest"]) * 4 * raw["division"])
    bars, out = layout.make_bars(main), {"items": [], "report": [], "no_rest": [], "to_check": []}
    end = bars[-1].end if bars else 0
    for s in main["staves"]:
        if not re.search(rules["instruments"], s["instrument_id"] or "", re.I):
            continue
        changes, notices = [], []  # (tick, mute, text)
        for t in sorted(main.get("wording", []), key=lambda t: t["tick"]):
            if t["staff"] != s["index"] or not t["visible"] or t["kind"] == "system":
                continue
            text = " ".join(plain_text(t["text"]).split())
            to = _TO.match(text)
            mute = mute_of(text[to.end():] if to else text)
            if mute and to and mute != OPEN:
                notices.append((t["tick"], mute, text))
            elif mute:  # after "To open" the player is open, with or without "Open" at the entry
                changes.append((t["tick"], mute, text))
        if not any(m != OPEN for _, m, _ in changes):
            continue
        quiet = silences(main, s["index"], raw["division"])
        for k, (tick, mute, text) in enumerate(changes):
            if mute == OPEN:
                continue
            # The rest before the first muted note; none when the player comes straight from other notes.
            start, entry = next(((a, z) for a, z in quiet if a <= tick <= z), (tick, tick))
            if entry >= end or any(tick < c[0] <= entry for c in changes[k + 1:]):
                continue  # nothing is played with it
            before = [m for c, m, _ in changes[:k] if c < start]
            if start > 0 and before and _same(before[-1], mute):
                continue  # a reminder
            if layout.bar_at(bars, tick).index < layout.bar_at(bars, entry).index:
                continue  # the mute itself is written over the rests, ahead of the entry
            where = {"staff": s["index"], "name": layout.staff_label(s), "measure": layout.bar_at(bars, entry).number,
                     "mute": text}
            fits = lambda m: _same(m, mute) or ANY in (m, mute)
            near = [n for n in notices if start <= n[0] <= entry]
            since = changes[k - 1][0] if k else 0
            early = [n for n in notices if since <= n[0] < start and fits(n[1])]
            if any(fits(n[1]) for n in near):
                continue
            if near or early:
                n = (near or early)[-1]
                out["to_check"].append({**where, "found": n[2], "found_in": layout.bar_at(bars, n[0]).number,
                                        "why": "another mute is announced" if near else
                                        "announced before the last notes without it"})
            elif start == 0 and layout.bar_at(bars, entry).index == 0:
                continue  # muted from the start
            elif entry - start < least:
                out["no_rest"].append(where)
            elif tick - start >= least:
                new = notation.spell(html.escape(f"To {mute}", quote=False), cfg["texts"])
                out["items"].append({"staff": s["index"], "tick": start, "text": new, "technique": None})
                out["report"].append({**where, "text": plain_text(new), "written_in": layout.bar_at(bars, start).number})
    return out


def request(main: dict, items: list[dict]) -> dict[str, Any]:
    """Parameters of the plugin's writeText: adds, removes nothing."""
    last = main["bars"][-1]
    return {"system": False, "staves": sorted({i["staff"] for i in items}), "start_tick": 0,
            "end_tick": last["tick"] + last["len"], "mode": "merge", "items": items}


def without(content: dict, items: list[dict]) -> list:
    """Everything but the texts in `items` (each taken out once): must not change."""
    wording = [(t["tick"], t["staff"], t["kind"], t["visible"], t["text"]) for t in content["wording"]]
    for i in items:
        one = (i["tick"], i["staff"], "staff", True, i["text"])
        if one in wording:
            wording.remove(one)
    return [content["bars"], content["harmonies"], content["marks"], content["rehearsal_marks"], content["rests"],
            sorted(wording)]
