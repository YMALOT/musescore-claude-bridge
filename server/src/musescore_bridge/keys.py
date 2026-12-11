"""Written keys and spellings of transposing instruments (M35, DECISIONS.md D42).

Pure Python. All in fifths, like MuseScore's TPCs: a key is its number of
sharps (flats negative), and a written note is the concert note moved by
`written key - concert key`. With the preference "Auto", MuseScore writes the
key with the fewest accidentals: concert F# (6 sharps) is Ab (4 flats) for a
trumpet, not G# (8 sharps). Every note then moves by 12 fifths more, which is
right for the notes of the key and wrong for others: concert G A Bb over D7
becomes Bbb Cb Dbb. The concert spelling never changes here.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from typing import Any

from musescore_bridge.pitch import name_to_tpc, tpc_to_name, transpose_tpc
from musescore_bridge.reading import MAJOR_KEYS, plain_text

FIRST, LAST = 6, 26  # Fb .. B#: at most one accidental
_AWKWARD = {6, 7, 25, 26}  # Fb, Cb, E#, B#
_NAME = r"[A-G](?:bb|b|##|#|♭♭|♭|♯♯|♯)?"
_ROOT = re.compile(_NAME)
_BASS = re.compile(rf"/({_NAME})$")
SETTING = ('in MuseScore, right-click the staff > Staff/Part properties, and set "Prefer sharps or flats for transposed '
           'key signatures" to Auto: the key, the notes and the chord symbols follow')


def key_name(key: int) -> str:
    return MAJOR_KEYS[key + 7] if -7 <= key <= 7 else f"{abs(key)} {'sharps' if key > 0 else 'flats'}"


def simple(tpc: int) -> int:
    """Without double accidentals: Bbb -> A, F## -> G."""
    while tpc < FIRST:
        tpc += 12
    while tpc > LAST:
        tpc -= 12
    return tpc


def best_root(tpc: int, key: int) -> int:
    """The spelling of a chord root to read in a key: the key's own note, else
    no Fb, Cb, E# or B#, else the closest to the key."""
    same = [t for t in range(FIRST, LAST + 1) if (t - tpc) % 12 == 0]
    return min(same, key=lambda t: (not 13 + key <= t <= 19 + key, t in _AWKWARD, abs(t - 16 - key)))


class Staff:
    """Keys of one transposing staff. changes: [{tick, concert, diatonic, chromatic}],
    the transposition (written -> sounding) as MuseScore applies it from there."""

    def __init__(self, raw: dict):
        self.name = raw["name"]
        self.ticks = [c["tick"] for c in raw["changes"]]
        self.keys = []
        for c in raw["changes"]:
            move = transpose_tpc(0, -c["diatonic"], -c["chromatic"])
            # The instrument's own interval: +2 for Bb, +3 for Eb, +1 for F, -3 for A.
            plain = (move + 5) % 12 - 5
            self.keys.append({"tick": c["tick"], "concert": c["concert"], "written": c["concert"] + move,
                              "move": move, "shifted": move != plain})

    def at(self, tick: int) -> dict:
        return self.keys[max(0, bisect_right(self.ticks, tick) - 1)]


def concert_roots(raw: dict, staves: dict[int, Staff]) -> list[tuple[int, int | None]]:
    """(tick, concert root) of the main score's chord symbols; None for N.C.
    At one place, a staff shown in concert pitch wins."""
    found: dict[int, tuple[bool, int | None]] = {}
    for h in raw["harmonies"]:
        text = plain_text(h["text"])
        if not text:
            continue
        staff = None if raw["concert_pitch"] else staves.get(h["staff"])
        m = _ROOT.match(text)
        root = name_to_tpc(m[0]) - (staff.at(h["tick"])["move"] if staff else 0) if m else None
        if h["tick"] not in found or (found[h["tick"]][0] and not staff):
            found[h["tick"]] = (staff is not None, root)
    return sorted(((t, r) for t, (_, r) in found.items()), key=lambda x: x[0])


def written(tpc1: int, key: dict, root: int | None) -> int:
    """Written spelling in a key that MuseScore replaced by its enharmonic: the
    notes over a chord follow its root (over E7, not Fb7: A B C#)."""
    tpc = tpc1 + key["move"]
    if root is not None:
        moved = root + key["move"]
        tpc += best_root(moved, key["written"]) - moved
    return simple(tpc)


def respell_chord(text: str, key: dict) -> str:
    """A chord symbol as a part shows it: Fb7 -> E7, Fb7/Cb -> E7/B."""
    m = _ROOT.match(text)
    if not m or not key["shifted"]:
        return text
    old = name_to_tpc(m[0])
    new = best_root(old, key["written"])
    out = tpc_to_name(new) + text[m.end():] if new != old else text
    b = _BASS.search(out)
    if b:
        bass = name_to_tpc(b[1])
        if simple(bass + new - old) != bass:
            out = out[:b.start()] + "/" + tpc_to_name(simple(bass + new - old))
    return out


def plan(raw: dict) -> dict[str, list[dict]]:
    """notes: [{staff, track, tick, grace, note, pitch, was, tpc2}] in the main
    score; chords: [{part, staff, tick, text, new_text}] in the parts."""
    staves = {s["staff"]: Staff(s) for s in raw["staves"]}
    roots = concert_roots(raw, staves)
    root_ticks = [t for t, _ in roots]
    notes = []
    last: dict[tuple[int, int], int] = {}  # (track, pitch) -> spelling, for ties
    for n in raw["notes"]:
        if n["slash"]:
            continue
        key = staves[n["staff"]].at(n["tick"])
        new = simple(n["tpc2"])
        if key["shifted"] and abs(key["written"]) <= 6:
            i = bisect_right(root_ticks, n["tick"]) - 1
            new = written(n["tpc1"], key, roots[i][1] if i >= 0 else None)
        if n["tie_back"]:
            new = last.get((n["track"], n["pitch"]), new)
        last[(n["track"], n["pitch"])] = new
        if new != n["tpc2"]:
            notes.append({**{k: n[k] for k in ("staff", "track", "tick", "grace", "note", "pitch")},
                          "was": n["tpc2"], "tpc2": new})
    chords = []
    for p in raw["parts"]:
        own = {s["staff"]: Staff(s) for s in p["staves"]}
        for h in p["harmonies"]:
            key = own[h["staff"]].at(h["tick"]) if h["staff"] in own else None
            if key and abs(key["written"]) <= 6:
                new_text = respell_chord(h["text"], key)
                if new_text != h["text"]:
                    chords.append({"part": p["title"], **{k: h[k] for k in ("staff", "tick", "text")},
                                   "new_text": new_text})
    return {"notes": notes, "chords": chords}


def unchanged(raw: dict) -> list:
    """What the rewrite must not change: all but the written spellings."""
    return [raw["staves"], raw["harmonies"], [{k: v for k, v in n.items() if k != "tpc2"} for n in raw["notes"]],
            [(p["title"], p["staves"], [(h["staff"], h["tick"], h["visible"]) for h in p["harmonies"]])
             for p in raw["parts"]]]


def report(raw: dict, todo: dict) -> dict[str, list[dict[str, Any]]]:
    """The plan by instrument, with bar numbers. keys: written keys of 7 sharps
    or flats, whose enharmonic has 5."""
    ticks = [b["tick"] for b in raw["bars"]]

    def bar(tick: int) -> int:
        return raw["bars"][bisect_right(ticks, tick) - 1]["number"]

    names = {s["staff"]: s["name"] for s in raw["staves"]}
    notes: dict[tuple[int, int], list[dict]] = {}
    for n in todo["notes"]:
        notes.setdefault((n["staff"], bar(n["tick"])), []).append(n)
    chords: dict[tuple[str, str, str], set[int]] = {}
    for c in todo["chords"]:
        chords.setdefault((c["part"], c["text"], c["new_text"]), set()).add(bar(c["tick"]))
    return {
        "keys": [{"name": s["name"], "from_measure": bar(k["tick"]), "written": key_name(k["written"]),
                  "better": key_name(k["written"] - 12 if k["written"] > 0 else k["written"] + 12)}
                 for s in raw["staves"] for k in Staff(s).keys if abs(k["written"]) > 6],
        "notes": [{"name": names[s], "measure": b, "was": " ".join(tpc_to_name(n["was"]) for n in ns),
                   "now": " ".join(tpc_to_name(n["tpc2"]) for n in ns)} for (s, b), ns in notes.items()],
        "chords": [{"part": p, "measures": sorted(bars), "was": a, "now": b} for (p, a, b), bars in chords.items()],
    }


def blocking(raw: dict) -> list[str]:
    """For the export verdict."""
    found = report(raw, plan(raw))
    out = [f"{k['name']}, from bar {k['from_measure']}: written in {k['written']}, {k['better']} has fewer accidentals "
           f"({SETTING})" for k in found["keys"]]
    where: dict[str, set[int]] = {}
    for n in found["notes"]:
        where.setdefault(n["name"], set()).add(n["measure"])
    for c in found["chords"]:
        where.setdefault(c["part"], set()).update(c["measures"])
    return out + [f"{name}, bars {', '.join(map(str, sorted(bars)))}: spellings that don't suit the written key "
                  "(simplify_keys fixes this)" for name, bars in where.items()]
