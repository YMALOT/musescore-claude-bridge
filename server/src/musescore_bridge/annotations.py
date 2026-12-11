"""Plan and verify chord-symbol and dynamics writes (M6, DECISIONS.md D14).

Same contract as writing.py (D9): everything is checked here before the
score is touched, the plugin gets ticks and ready-made values, and the
result is read back and compared.

Positions are measure + offset (fraction of a whole note), as everywhere.
Chord symbols are given in concert pitch; on a transposing staff with
Concert Pitch off they are sent to MuseScore at written pitch, because
MuseScore reads a chord symbol's text in the pitch the staff displays
(the mirror of D8).
"""

from typing import Any

from musescore_bridge.chords import parse_chord, transpose_chord_text
from musescore_bridge.reading import DYNAMIC_SYMS, ticks_to_whole
from musescore_bridge.writing import WriteError, _frac

MODES = ("merge", "replace")

# Marks accepted by write_dynamics (SPECS.md tool 9).
DYNAMICS = ("pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff",
            "fp", "sf", "sfz", "sffz", "rfz", "fz")

HAIRPINS = ("cresc", "dim")

def dynamic_xml(name: str) -> str:
    """MuseScore text for a dynamic: "mf" -> <sym>dynamicMezzo</sym><sym>dynamicForte</sym>."""
    return "".join(f"<sym>{DYNAMIC_SYMS[c]}</sym>" for c in name)


class _Range:
    """The measure range of a request: numbers -> ticks, with the D9 checks."""

    def __init__(self, score: dict, start_measure: int, end_measure: int):
        self.division = score["division"]
        self.all = sorted(score["measures"], key=lambda m: m["tick"])
        measures = [m for m in self.all if start_measure <= m["number"] <= end_measure]
        if not measures:
            raise WriteError("bad_measures", f"no measures numbered {start_measure}..{end_measure}")
        numbers = [m["number"] for m in measures]
        if len(set(numbers)) != len(numbers):
            raise WriteError("ambiguous_measures", f"measure numbers repeat in this range ({numbers}); can't target them safely")
        self.measures = measures
        self.by_number = {m["number"]: m for m in measures}
        self.start_tick = measures[0]["tick"]
        self.end_tick = measures[-1]["tick"] + measures[-1]["len"]
        self.label = f"{start_measure}..{end_measure}"

    def tick(self, measure: Any, offset: Any, label: str, allow_end: bool = False, anywhere: bool = False) -> int:
        """Absolute tick of measure + offset. `allow_end`: offset may equal the measure length."""
        pool = self.all if anywhere else self.measures
        found = [m for m in pool if m["number"] == measure]
        if not found:
            raise WriteError("bad_position", f"{label}: measure {measure} outside {self.label}")
        if len(found) > 1:
            raise WriteError("ambiguous_measures", f"{label}: measure number {measure} is used twice")
        m = found[0]
        off = _frac(offset if offset is not None else 0, f"{label} offset")
        mlen = ticks_to_whole(m["len"], self.division)
        if off < 0 or off > mlen or (off == mlen and not allow_end):
            raise WriteError("bad_position", f"{label}: offset {off} outside m.{measure} (length {mlen})")
        tick = off * 4 * self.division
        if tick.denominator != 1:
            raise WriteError("bad_position", f"{label}: offset {off} is not on a tick")
        return m["tick"] + int(tick)

    def position(self, tick: int, end: bool = False) -> tuple[int, str]:
        """Tick -> (measure number, offset). With `end`, a tick on a barline
        belongs to the measure it closes ("to the end of m.4" = m.4, offset 1)."""
        found = self.all[0]
        for m in self.all:
            if m["tick"] < tick or (m["tick"] == tick and not end):
                found = m
        return found["number"], str(ticks_to_whole(tick - found["tick"], self.division))


def _check_common(score: dict, mode: str, staff: int) -> None:
    if mode not in MODES:
        raise WriteError("bad_mode", f"mode must be one of {MODES}, got {mode!r}")
    if not 0 <= staff < len(score["staves"]):
        raise WriteError("bad_staff", f"staff {staff} out of range 0..{len(score['staves']) - 1}")


def _transposes(staff_info: dict) -> bool:
    tr = staff_info["transposition"]
    return bool(tr["chromatic"] or tr["diatonic"])


# ── Chord symbols ───────────────────────────────────────────────────


def plan_chord_symbols(
    score: dict,
    staff: int,
    start_measure: int,
    end_measure: int,
    symbols: list[dict],
    mode: str = "merge",
    play: bool | None = None,
) -> tuple[dict, list[dict], list[str]]:
    """Return (plugin params, expected symbols in read format, warnings)."""
    _check_common(score, mode, staff)
    rng = _Range(score, start_measure, end_measure)
    if not symbols and mode != "replace":
        raise WriteError("bad_request", "no chord symbols to write (an empty list only makes sense with mode='replace')")
    info = score["staves"][staff]
    tr = info["transposition"]
    shown_written = _transposes(info) and not score.get("concert_pitch")

    planned = []
    seen: dict[int, str] = {}
    for i, sym in enumerate(symbols):
        label = f"chord symbol {i}"
        if "measure" not in sym or "text" not in sym:
            raise WriteError("bad_symbol", f"{label}: needs measure, offset, text")
        text = str(sym["text"]).strip()
        parsed = parse_chord(text)
        if not text or "parse_error" in parsed:
            raise WriteError("bad_symbol", f"{label}: can't read {text!r} ({parsed.get('parse_error', 'empty')}); nothing written")
        tick = rng.tick(sym["measure"], sym.get("offset", 0), label)
        if tick in seen:
            raise WriteError("bad_symbol", f"{label}: two chord symbols at m.{sym['measure']} offset {sym.get('offset', 0)}")
        seen[tick] = text
        sent = text
        if shown_written and not parsed.get("no_chord"):
            sent = transpose_chord_text(text, -tr["diatonic"], -tr["chromatic"])
        p = sym.get("play", play)
        item: dict[str, Any] = {"tick": tick, "text": sent}
        if p is not None:
            item["play"] = bool(p)
        planned.append((tick, item, text, p))

    planned.sort(key=lambda x: x[0])
    params = {
        "staff": staff,
        "start_tick": rng.start_tick,
        "end_tick": rng.end_tick,
        "mode": mode,
        "symbols": [item for _, item, _, _ in planned],
    }
    expected = []
    for tick, _, text, p in planned:
        measure, offset = rng.position(tick)
        e: dict[str, Any] = {"measure": measure, "offset": offset, "text": text}
        if p is not None:
            e["play"] = bool(p)
        expected.append(e)

    warnings = []
    if shown_written and expected:
        warnings.append(f"Concert Pitch is off: entered at written pitch on this staff "
                        f"({expected[0]['text']} shown as {planned[0][1]['text']})")
    return params, expected, warnings


def _same_chord(a: str | None, b: str | None) -> bool:
    if a == b:
        return True
    if a is None or b is None:
        return False
    pa = {k: v for k, v in parse_chord(a).items() if k != "raw"}
    pb = {k: v for k, v in parse_chord(b).items() if k != "raw"}
    return "parse_error" not in pa and pa == pb


def verify_chord_symbols(expected: list[dict], readback: dict, staff: int, mode: str) -> tuple[list[dict], list[str]]:
    """Compare with read_passage output. Returns (symbols on this staff, problems)."""
    mine = [c for c in readback.get("chord_symbols", []) if staff in c.get("staves", [])]
    by_pos = {(c["measure"], c["offset"]): c for c in mine}
    problems = []
    for want in expected:
        where = f"m.{want['measure']} offset {want['offset']}"
        have = by_pos.get((want["measure"], want["offset"]))
        if have is None:
            problems.append(f"{where}: no chord symbol read back, expected {want['text']!r}")
            continue
        if not _same_chord(have.get("text"), want["text"]):
            problems.append(f"{where}: read back {have.get('text')!r}, expected {want['text']!r}")
        if "play" in want and have.get("play", True) != want["play"]:
            problems.append(f"{where}: play is {have.get('play', True)}, expected {want['play']}")
    if mode == "replace":
        wanted = {(w["measure"], w["offset"]) for w in expected}
        for c in mine:
            if (c["measure"], c["offset"]) not in wanted:
                problems.append(f"m.{c['measure']} offset {c['offset']}: {c.get('text')!r} still there after replace")
    out = [{k: v for k, v in c.items() if k != "staves"} for c in mine]
    return out, problems


# ── Dynamics and hairpins ───────────────────────────────────────────


def plan_dynamics(
    score: dict,
    staves: list[int],
    start_measure: int,
    end_measure: int,
    marks: list[dict],
    mode: str = "merge",
) -> tuple[dict, list[dict]]:
    """Return (plugin params, expected marks in read format, the same for every staff)."""
    if not staves:
        raise WriteError("bad_staff", "no staves given")
    if len(set(staves)) != len(staves):
        raise WriteError("bad_staff", f"staff listed twice: {staves}")
    for s in staves:
        _check_common(score, mode, s)
    rng = _Range(score, start_measure, end_measure)
    if not marks and mode != "replace":
        raise WriteError("bad_request", "no marks to write (an empty list only makes sense with mode='replace')")

    dynamics, hairpins = [], []
    for i, mark in enumerate(marks):
        label = f"mark {i}"
        if "measure" not in mark:
            raise WriteError("bad_mark", f"{label}: needs measure and offset")
        has_dyn, has_hp = "dynamic" in mark, "hairpin" in mark
        if has_dyn == has_hp:
            raise WriteError("bad_mark", f"{label}: give either 'dynamic' or 'hairpin'")
        tick = rng.tick(mark["measure"], mark.get("offset", 0), label)
        if has_dyn:
            name = str(mark["dynamic"]).strip()
            if name not in DYNAMICS:
                raise WriteError("bad_mark", f"{label}: unknown dynamic {name!r}; use one of {', '.join(DYNAMICS)}")
            if any(d["tick"] == tick for d in dynamics):
                raise WriteError("bad_mark", f"{label}: two dynamics at m.{mark['measure']} offset {mark.get('offset', 0)}")
            dynamics.append({"tick": tick, "type": name.upper(), "text": dynamic_xml(name), "name": name})
        else:
            kind = str(mark["hairpin"]).strip()
            if kind not in HAIRPINS:
                raise WriteError("bad_mark", f"{label}: hairpin must be 'cresc' or 'dim', got {kind!r}")
            if "end_measure" not in mark:
                raise WriteError("bad_mark", f"{label}: a hairpin needs end_measure and end_offset")
            end = rng.tick(mark["end_measure"], mark.get("end_offset", 0), f"{label} end", allow_end=True, anywhere=True)
            if end <= tick:
                raise WriteError("bad_mark", f"{label}: hairpin ends before it starts")
            if end > rng.end_tick:
                raise WriteError("bad_mark", f"{label}: hairpin ends after the range {rng.label}; widen the range")
            hairpins.append({"tick": tick, "end_tick": end, "type": kind})

    hairpins.sort(key=lambda h: h["tick"])
    for a, b in zip(hairpins, hairpins[1:]):
        if b["tick"] < a["end_tick"]:
            m, o = rng.position(b["tick"])
            raise WriteError("bad_mark", f"hairpins overlap at m.{m} offset {o}")
    dynamics.sort(key=lambda d: d["tick"])

    params = {
        "staves": list(staves),
        "start_tick": rng.start_tick,
        "end_tick": rng.end_tick,
        "mode": mode,
        "dynamics": [{"tick": d["tick"], "type": d["type"], "text": d["text"]} for d in dynamics],
        "hairpins": hairpins,
    }
    expected = []
    for d in dynamics:
        m, o = rng.position(d["tick"])
        expected.append({"measure": m, "offset": o, "dynamic": d["name"]})
    for h in hairpins:
        m, o = rng.position(h["tick"])
        em, eo = rng.position(h["end_tick"], end=True)
        expected.append({"measure": m, "offset": o, "hairpin": h["type"], "end_measure": em, "end_offset": eo})
    return params, expected


def verify_dynamics(expected: list[dict], readback: dict, mode: str) -> tuple[list[dict], list[str]]:
    """Compare one staff's read_passage output with the expected marks."""
    have = list(readback.get("dynamics", [])) + list(readback.get("hairpins", []))

    def key(m: dict) -> tuple:
        if "hairpin" in m:
            return ("hairpin", m["measure"], m["offset"], m["hairpin"], m["end_measure"], m["end_offset"])
        return ("dynamic", m["measure"], m["offset"], m.get("dynamic"))

    have_keys = [key(m) for m in have]
    problems = []
    for want in expected:
        if key(want) not in have_keys:
            what = want.get("dynamic") or f"{want['hairpin']} to m.{want['end_measure']} offset {want['end_offset']}"
            problems.append(f"m.{want['measure']} offset {want['offset']}: {what} not read back")
    if mode == "replace":
        wanted = {key(w) for w in expected}
        for m, k in zip(have, have_keys):
            if k not in wanted:
                what = m.get("dynamic") or m.get("hairpin")
                problems.append(f"m.{m['measure']} offset {m['offset']}: {what} still there after replace")
    return have, problems

