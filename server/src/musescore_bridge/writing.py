"""Validate a write request and turn it into a plugin writePassage call (M2).

Input events use the read format (SPECS.md): measure, offset and duration as
fractions of a whole note, `pitches` in concert pitch top to bottom ([] =
rest), optional `dots`, `tied_from_previous` / `tied_to_next`, `tuplet`
("3:2", with the written value as duration, M12). Slurs (M14) are a separate
list, each from the start of its first note to the start of its last one.

The plugin gets a complete, gap-free sequence covering the whole measure
range in one staff/voice: gaps are filled with rests here, so "replace" means
the range is entirely rewritten. Anything that can't be written exactly is
refused before MuseScore is touched.
"""

from fractions import Fraction
from typing import Any

from musescore_bridge import rests
from musescore_bridge.pitch import TPC_MAX, TPC_MIN, PitchError, pitch_to_midi_tpc, transpose_tpc
from musescore_bridge.reading import ARTICULATION_ORDER, CHORD_LINES, dots_of, ticks_to_whole

MODES = ("fail_if_not_empty", "replace")

# Articulations write_passage accepts (M7) -> SMuFL symbol given to MuseScore.
# The "Above" form is what the palette uses; MuseScore flips it below the
# note at layout when needed (4.6.5 dom/articulation.cpp, setUp).
ARTICULATIONS = {
    "accent": "articAccentAbove",
    "marcato": "articMarcatoAbove",
    "tenuto": "articTenutoAbove",
    "staccato": "articStaccatoAbove",
    "staccatissimo": "articStaccatissimoAbove",
}
# Pairs MuseScore won't keep together (adding one replaces the other,
# dom/chord.cpp updateArticulations), or that contradict each other.
_EXCLUSIVE = [("accent", "marcato"), ("staccato", "staccatissimo")]
# Falls, doits, plops, scoops (M8): name -> ChordLine (type, straight, wavy).
LINES = {name: key for key, name in CHORD_LINES.items()}
_BEFORE = {n for n, (t, _, _) in LINES.items() if t in (3, 4)}   # plop, scoop, slide in
_AFTER = {n for n, (t, _, _) in LINES.items() if t in (1, 2)}    # fall, doit, slide out


class WriteError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _frac(value: Any, what: str) -> Fraction:
    try:
        f = Fraction(str(value))
    except (ValueError, ZeroDivisionError) as e:
        raise WriteError("bad_event", f"{what} is not a fraction: {value!r}") from e
    return f


def parse_duration(duration: Any, dots: Any = None) -> Fraction:
    """Full length as a fraction of a whole note.

    "3/8" is a dotted quarter. "1/4" with dots=1 is also accepted (base value +
    dots). A dots value that contradicts the duration is an error.
    """
    d = _frac(duration, "duration")
    if d <= 0:
        raise WriteError("bad_event", f"duration must be positive: {duration!r}")
    implied = dots_of(d)
    if dots:
        dots = int(dots)
        if implied == 0:
            d = d * (2 - Fraction(1, 2**dots))
            implied = dots
        elif implied != dots:
            raise WriteError("bad_event", f"duration {duration} has {implied} dot(s), not {dots}")
    if implied is None:
        raise WriteError("unnotatable", f"duration {d} is not a (dotted) note value; split it with ties")
    return d


def parse_tuplet(value: Any, label: str) -> tuple[int, int] | None:
    """"3:2" -> (3, 2): 3 notes in the time of 2 (read_passage's format)."""
    if value in (None, False, ""):
        return None
    try:
        a, n = (int(x) for x in str(value).split(":"))
    except ValueError as e:
        raise WriteError("bad_tuplet", f"{label}: tuplet must look like \"3:2\", got {value!r}") from e
    if a < 2 or n < 1 or a == n or a > 64 or n > 64:
        raise WriteError("bad_tuplet", f"{label}: tuplet {value!r} is not a usable ratio")
    return a, n


def _is_note_value(f: Fraction) -> bool:
    """Undotted note value from a whole down to a 1/128."""
    return f.numerator == 1 and f.denominator <= 128 and (f.denominator & (f.denominator - 1)) == 0


def group_tuplets(planned: list[dict]) -> None:
    """Split the tuplet events into tuplets (M12, DECISIONS.md D25).

    Consecutive events with the same ratio, back to back in one measure, are
    cut into tuplets: a tuplet closes as soon as the written (nominal) values
    so far add up to `actual` notes of a base value b, with b an undotted note
    value no shorter than the shortest undotted value in it. Six triplet
    eighths -> two eighth triplets; three quarters -> one quarter triplet.
    Sets e["tuplet_start"] = {actual, normal, base, span} on each tuplet's
    first event. A group that doesn't fill whole tuplets is refused.
    """
    i = 0
    while i < len(planned):
        e = planned[i]
        if not e["ratio"]:
            i += 1
            continue
        a, n = e["ratio"]
        first, content, shortest = i, Fraction(0), None
        closed = False
        while i < len(planned):
            cur = planned[i]
            if i > first:
                prev = planned[i - 1]
                if (cur["ratio"] != (a, n) or cur["measure"] != e["measure"]
                        or prev["start"] + prev["dur"] != cur["start"]):
                    break
            content += cur["nominal"]
            base_value = cur["nominal"] / (2 - Fraction(1, 2 ** (dots_of(cur["nominal"]) or 0)))
            shortest = base_value if shortest is None else min(shortest, base_value)
            i += 1
            b = content / a
            if _is_note_value(b) and b >= shortest:
                span = b * n
                if dots_of(span) is None:
                    raise WriteError("bad_tuplet", f"m.{e['measure']} offset {e['offset']}: a {a}:{n} tuplet of "
                                     f"{b} notes would last {span}, which isn't a note value")
                e["tuplet_start"] = {"actual": a, "normal": n, "base": b, "span": span}
                closed = True
                break
        if not closed:
            raise WriteError("bad_tuplet", f"m.{e['measure']} offset {e['offset']}: the {a}:{n} events from here add "
                             f"up to {content} written, not a whole {a}:{n} tuplet (e.g. three 1/8 in a 3:2)")


def written_tpc(tpc1: int, transposition: dict) -> int:
    """Concert TPC -> written TPC for a staff (MuseScore's tpc2)."""
    tpc = transpose_tpc(tpc1, -transposition["diatonic"], -transposition["chromatic"])
    while tpc > TPC_MAX:
        tpc -= 12
    while tpc < TPC_MIN:
        tpc += 12
    return tpc


def rest_values(start: Fraction, end: Fraction, measure: dict, division: int) -> list[Fraction]:
    """Rests for a gap inside one measure (absolute positions), grouped by beat (rests.py)."""
    bar_start = ticks_to_whole(measure["tick"], division)
    length = ticks_to_whole(measure["len"], division)
    shift = rests.pickup_shift(measure, length)
    try:
        return rests.spell(start - bar_start + shift, end - bar_start + shift, length + shift, measure.get("timesig"))
    except ValueError as e:
        raise WriteError("unnotatable", str(e)) from e


def _tie_spec(value: Any, pitches: list[str], label: str) -> set[str]:
    """`true` = all pitches, a list = those pitches, false/None = none."""
    if value is True:
        return set(pitches)
    if not value:
        return set()
    if isinstance(value, list):
        missing = [p for p in value if p not in pitches]
        if missing:
            raise WriteError("bad_tie", f"{label}: tied pitch(es) {missing} not in {pitches}")
        return set(value)
    raise WriteError("bad_tie", f"{label}: tie must be true/false or a list of pitches, got {value!r}")


def _articulations(value: Any, has_notes: bool, label: str) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise WriteError("bad_articulation", f"{label}: articulations must be a list, got {value!r}")
    if not has_notes:
        raise WriteError("bad_articulation", f"{label}: articulations on a rest")
    names = [str(v).strip() for v in value]
    unknown = [n for n in names if n not in ARTICULATIONS and n not in LINES]
    if unknown:
        raise WriteError("bad_articulation", f"{label}: unknown articulation(s) {unknown}; use "
                         f"{', '.join(ARTICULATIONS)}, {', '.join(LINES)}")
    if len(set(names)) != len(names):
        raise WriteError("bad_articulation", f"{label}: articulation listed twice in {names}")
    for a, b in _EXCLUSIVE:
        if a in names and b in names:
            raise WriteError("bad_articulation", f"{label}: {a} and {b} can't be combined")
    for side, group in (("before", _BEFORE), ("after", _AFTER)):
        both = [n for n in names if n in group]
        if len(both) > 1:
            raise WriteError("bad_articulation", f"{label}: only one line {side} the note, got {both}")
    return names


def _canonical(names: list[str]) -> list[str]:
    """Same order as reading.py reports them."""
    return sorted(names, key=ARTICULATION_ORDER.index)


_SLUR_KEYS = ("measure", "offset", "end_measure", "end_offset")


def slur_key(s: dict) -> tuple[int, Fraction, int, Fraction]:
    return s["measure"], Fraction(str(s["offset"])), s["end_measure"], Fraction(str(s["end_offset"]))


def _plan_slurs(slurs: Any, planned: list[dict], voice: int) -> list[dict]:
    """Check each slur runs from one planned note to a later one (M14, D28)."""
    if slurs is None:
        return []
    if not isinstance(slurs, list):
        raise WriteError("bad_slur", f"slurs must be a list, got {slurs!r}")
    by_pos = {(e["measure"], e["offset"]): e for e in planned}
    out, seen = [], set()
    for i, s in enumerate(slurs):
        label = f"slur {i}"
        if not isinstance(s, dict) or any(k not in s for k in _SLUR_KEYS):
            raise WriteError("bad_slur", f"{label}: needs {', '.join(_SLUR_KEYS)}")
        if s.get("voice", voice) != voice or s.get("end_voice", voice) != voice or "end_staff" in s:
            raise WriteError("bad_slur", f"{label}: both ends must be in the voice being written (voice {voice})")
        ends = []
        for which, m_key, o_key in (("starts", "measure", "offset"), ("ends", "end_measure", "end_offset")):
            off = _frac(s[o_key], f"{label} {o_key}")
            e = by_pos.get((s[m_key], off))
            if e is None or not e["notes"]:
                raise WriteError("bad_slur", f"{label} {which} at m.{s[m_key]} offset {off}, where no note written here "
                                 "starts (the end is the START of the last slurred note, inside the range)")
            ends.append(e)
        first, last = ends
        if last["start"] <= first["start"]:
            raise WriteError("bad_slur", f"{label}: must end on a later note than it starts on")
        if (first["start"], last["start"]) in seen:
            raise WriteError("bad_slur", f"{label}: the same slur is listed twice")
        seen.add((first["start"], last["start"]))
        out.append({"start": first["start"], "end": last["start"],
                    "measure": first["measure"], "offset": str(first["offset"]),
                    "end_measure": last["measure"], "end_offset": str(last["offset"])})
    return sorted(out, key=lambda x: (x["start"], x["end"]))


def slurs_cut(existing: dict, start_measure: int, end_measure: int) -> list[dict]:
    """Existing slurs with one end inside the range and one outside: rewriting
    the range removes them, and they can't be written back from here."""
    def inside(m: int) -> bool:
        return start_measure <= m <= end_measure
    return [s for s in existing.get("slurs", []) if inside(s["measure"]) != inside(s["end_measure"])]


def cut_slur_warnings(existing: dict, start_measure: int, end_measure: int) -> list[str]:
    return [f"slur from m.{s['measure']} offset {s['offset']} to m.{s['end_measure']} offset {s['end_offset']} "
            "crossed the edge of the range and was removed; add it back by hand if it still applies"
            for s in slurs_cut(existing, start_measure, end_measure)]


def without_lines(score: dict) -> dict:
    """The score as one where falls, doits, plops and scoops can't be written."""
    return {**score, "chord_lines_writable": False}


def plan_write(
    score: dict,
    staff: int,
    start_measure: int,
    end_measure: int,
    voice: int,
    events: list[dict],
    existing: dict | None,
    mode: str,
    slurs: list[dict] | None = None,
) -> tuple[dict, list[dict]]:
    """Return (plugin params, expected events in read format).

    The slurs to expect in the read-back are params["slurs"] (verify_slurs).
    """
    if mode not in MODES:
        raise WriteError("bad_mode", f"mode must be one of {MODES}, got {mode!r}")
    if not 1 <= voice <= 4:
        raise WriteError("bad_voice", f"voice must be 1-4, got {voice}")
    if not 0 <= staff < len(score["staves"]):
        raise WriteError("bad_staff", f"staff {staff} out of range 0..{len(score['staves']) - 1}")
    if not events:
        raise WriteError("bad_request", "no events to write")
    division = score["division"]
    transposition = score["staves"][staff]["transposition"]
    # Falls, doits, plops, scoops: the plugin says whether it can write them
    # (D27, D36). If not, they are left out and listed to add by hand.
    no_lines = not score.get("chord_lines_writable", False)
    skipped_lines: list[dict] = []

    measures = [m for m in score["measures"] if start_measure <= m["number"] <= end_measure]
    if not measures:
        raise WriteError("bad_measures", f"no measures numbered {start_measure}..{end_measure}")
    numbers = [m["number"] for m in measures]
    if len(set(numbers)) != len(numbers):
        raise WriteError("ambiguous_measures", f"measure numbers repeat in this range ({numbers}); can't target them safely")
    by_number = {m["number"]: m for m in measures}

    if existing is not None:
        # Old tuplets in the range are removed by the plugin before writing (M12).
        mine = [e for e in existing.get("events", []) if e.get("voice", 1) == voice]
        if mode == "fail_if_not_empty" and any(e.get("pitches") for e in mine):
            raise WriteError("not_empty", f"staff {staff} voice {voice} already has notes in m.{start_measure}-{end_measure}; use mode='replace' to overwrite")

    # Requested events -> absolute positions (in whole-note fractions).
    planned = []
    for i, ev in enumerate(events):
        label = f"event {i}"
        if "measure" not in ev or "pitches" not in ev or "duration" not in ev:
            raise WriteError("bad_event", f"{label}: needs measure, offset, duration, pitches")
        m = by_number.get(ev["measure"])
        if m is None:
            raise WriteError("bad_event", f"{label}: measure {ev['measure']} outside {start_measure}..{end_measure}")
        offset = _frac(ev.get("offset", 0), f"{label} offset")
        ratio = parse_tuplet(ev.get("tuplet"), label)
        try:
            nominal = parse_duration(ev["duration"], ev.get("dots"))
        except WriteError as e:
            if ratio and e.code == "unnotatable":
                hint = _frac(ev["duration"], "duration") * ratio[0] / ratio[1]
                raise WriteError("unnotatable", f"{label}: inside a tuplet give the written value, as read_passage "
                                 f"does: {ev['duration']} in a {ratio[0]}:{ratio[1]} tuplet is written {hint}") from e
            raise
        # Inside a tuplet the duration is the written (nominal) value; it lasts
        # nominal * normal / actual (a 3:2 eighth lasts 1/12).
        dur = nominal * ratio[1] / ratio[0] if ratio else nominal
        mlen = ticks_to_whole(m["len"], division)
        if offset < 0 or offset + dur > mlen:
            raise WriteError("crosses_barline", f"{label}: m.{ev['measure']} offset {offset} + {dur} exceeds the measure ({mlen}); split it and tie")
        pitches = list(ev["pitches"])
        notes = []
        for p in pitches:
            try:
                midi, tpc1 = pitch_to_midi_tpc(p)
            except PitchError as e:
                raise WriteError("bad_pitch", f"{label}: {e}") from e
            notes.append({"pitch": midi, "tpc1": tpc1, "tpc2": written_tpc(tpc1, transposition), "name": p})
        if len({n["pitch"] for n in notes}) != len(notes):
            raise WriteError("bad_pitch", f"{label}: the same sounding pitch appears twice in {pitches}")
        start = ticks_to_whole(m["tick"], division) + offset
        artics = _articulations(ev.get("articulations"), bool(notes), label)
        if no_lines and any(a in LINES for a in artics):
            skipped_lines.append({"measure": ev["measure"], "offset": str(offset),
                                  "pitches": pitches, "marks": [a for a in artics if a in LINES]})
            artics = [a for a in artics if a not in LINES]
        fermata = ev.get("fermata", False)
        if fermata not in (True, False, None):
            raise WriteError("bad_event", f"{label}: fermata must be true or false (normal fermata only), got {fermata!r}")
        planned.append({
            "artics": artics, "fermata": bool(fermata),
            "ratio": ratio, "nominal": nominal,
            "start": start, "dur": dur, "notes": notes, "pitches": pitches, "measure": ev["measure"], "offset": offset,
            "tie_fwd": _tie_spec(ev.get("tied_to_next"), pitches, label),
            "tie_back": _tie_spec(ev.get("tied_from_previous"), pitches, label),
        })

    planned.sort(key=lambda e: e["start"])
    for a, b in zip(planned, planned[1:]):
        if a["start"] + a["dur"] > b["start"]:
            raise WriteError("overlap", f"m.{a['measure']} offset {a['offset']} overlaps m.{b['measure']} offset {b['offset']}")
    group_tuplets(planned)
    planned_slurs = _plan_slurs(slurs, planned, voice)

    # tied_from_previous on an event = tie forward on the event just before it.
    for i, e in enumerate(planned):
        if not e["tie_back"]:
            continue
        if i == 0:
            raise WriteError("bad_tie", f"m.{e['measure']} offset {e['offset']}: tie from before the range isn't supported")
        prev = planned[i - 1]
        if prev["start"] + prev["dur"] != e["start"]:
            raise WriteError("bad_tie", f"m.{e['measure']} offset {e['offset']}: tied from a note that doesn't end here")
        missing = e["tie_back"] - set(prev["pitches"])
        if missing:
            raise WriteError("bad_tie", f"m.{e['measure']} offset {e['offset']}: previous event has no {sorted(missing)}")
        prev["tie_fwd"] |= e["tie_back"]
    for i, e in enumerate(planned):
        if not e["tie_fwd"]:
            continue
        nxt = planned[i + 1] if i + 1 < len(planned) else None
        if nxt is None or e["start"] + e["dur"] != nxt["start"]:
            raise WriteError("bad_tie", f"m.{e['measure']} offset {e['offset']}: tie needs a note right after it, inside the range")
        missing = e["tie_fwd"] - set(nxt["pitches"])
        if missing:
            raise WriteError("bad_tie", f"m.{e['measure']} offset {e['offset']}: next event has no {sorted(missing)} to tie to")

    # Fill every gap (and the space before/after) with rests, measure by measure.
    sequence = []
    cursor = ticks_to_whole(measures[0]["tick"], division)
    end_of_range = ticks_to_whole(measures[-1]["tick"] + measures[-1]["len"], division)
    boundaries = sorted({ticks_to_whole(m["tick"], division) for m in measures} | {end_of_range})

    def fill(upto: Fraction):
        nonlocal cursor
        while cursor < upto:
            bar_end = min(b for b in boundaries if b > cursor)
            stop = min(bar_end, upto)
            bar = next(m for m in reversed(measures) if ticks_to_whole(m["tick"], division) <= cursor)
            for v in rest_values(cursor, stop, bar, division):
                sequence.append({"start": cursor, "dur": v, "nominal": v, "ratio": None, "notes": [], "pitches": [],
                                 "tie_fwd": set(), "artics": [], "fermata": False})
                cursor += v

    for e in planned:
        fill(e["start"])
        sequence.append(e)
        cursor = e["start"] + e["dur"]
    fill(end_of_range)

    whole_ticks = 4 * division
    params_events = []
    expected = []
    for e in sequence:
        tick = e["start"] * whole_ticks
        if tick.denominator != 1:
            # Only tuplets can do this: MuseScore positions are whole ticks for
            # the plugin (Cursor.tick is an int), e.g. septuplet 16ths aren't.
            raise WriteError("unnotatable", f"m.{e.get('measure', '?')} offset {e.get('offset', '?')}: this tuplet puts notes between "
                             f"MuseScore ticks ({whole_ticks} per whole note); not supported")
        pe: dict[str, Any] = {
            "tick": int(tick),
            # Written value: inside a tuplet the plugin enters the nominal
            # value and MuseScore scales it (D25).
            "duration": {"n": e["nominal"].numerator, "d": e["nominal"].denominator},
            "notes": [
                {"pitch": n["pitch"], "tpc1": n["tpc1"], "tpc2": n["tpc2"], "tie": n["name"] in e["tie_fwd"]}
                for n in e["notes"]
            ],
        }
        if e["artics"]:
            syms = [ARTICULATIONS[a] for a in e["artics"] if a in ARTICULATIONS]
            lines = [LINES[a] for a in e["artics"] if a in LINES]
            if syms:
                pe["artics"] = syms
            if lines:
                pe["lines"] = [{"type": t, "straight": st, "wavy": w} for t, st, w in lines]
        if e["fermata"]:
            pe["fermata"] = "fermataAbove"
        if e.get("tuplet_start"):
            t = e["tuplet_start"]
            pe["tuplet"] = {"actual": t["actual"], "normal": t["normal"],
                            "span": {"n": t["span"].numerator, "d": t["span"].denominator},
                            "base": {"n": t["base"].numerator, "d": t["base"].denominator}}
        params_events.append(pe)
        m = max((x for x in measures if ticks_to_whole(x["tick"], division) <= e["start"]), key=lambda x: x["tick"])
        sorted_pitches = [n["name"] for n in sorted(e["notes"], key=lambda n: -n["pitch"])]
        expected.append({
            "measure": m["number"],
            "offset": str(e["start"] - ticks_to_whole(m["tick"], division)),
            "duration": str(e["nominal"]),
            "tuplet": f"{e['ratio'][0]}:{e['ratio'][1]}" if e["ratio"] else None,
            "pitches": sorted_pitches,
            "tied_to_next": sorted(e["tie_fwd"]) if e["tie_fwd"] else False,
            "articulations": _canonical(e["artics"]),
            "fermata": e["fermata"],
        })

    params = {
        "staff": staff,
        "voice": voice,
        "start_tick": measures[0]["tick"],
        "end_tick": measures[-1]["tick"] + measures[-1]["len"],
        "events": params_events,
        # Note starts, so whole ticks (checked above). The positions are for
        # verify_slurs; the plugin only uses the ticks.
        "slurs": [{"tick": int(s["start"] * whole_ticks), "end_tick": int(s["end"] * whole_ticks),
                   **{k: s[k] for k in _SLUR_KEYS}} for s in planned_slurs],
    }
    if skipped_lines:
        # Not sent to the plugin: the server pops it and reports it.
        params["skipped_lines"] = skipped_lines
    return params, expected


def verify(expected: list[dict], readback: dict, voice: int) -> list[str]:
    """Compare the planned events with what was read back from the score."""
    got = [e for e in readback.get("events", []) if e.get("voice", 1) == voice]
    problems = []
    if len(got) != len(expected):
        problems.append(f"{len(got)} events read back, {len(expected)} expected")
    for want, have in zip(expected, got):
        where = f"m.{want['measure']} offset {want['offset']}"
        for key in ("measure", "offset", "duration", "pitches"):
            if have.get(key) != want[key]:
                problems.append(f"{where}: {key} is {have.get(key)!r}, expected {want[key]!r}")
        if have.get("tuplet") != want.get("tuplet"):
            problems.append(f"{where}: tuplet is {have.get('tuplet')!r}, expected {want.get('tuplet')!r}")
        tie = have.get("tied_to_next")
        have_tie = sorted(have["pitches"]) if tie is True else (sorted(tie) if tie else False)
        if have_tie != want["tied_to_next"]:
            problems.append(f"{where}: tie to next is {have_tie!r}, expected {want['tied_to_next']!r}")
        if have.get("articulations", []) != want.get("articulations", []):
            problems.append(f"{where}: articulations {have.get('articulations', [])}, expected {want.get('articulations', [])}")
        if bool(have.get("fermata", False)) != want.get("fermata", False):
            problems.append(f"{where}: fermata is {have.get('fermata', False)!r}, expected {want.get('fermata', False)!r}")
    return problems


def verify_slurs(expected: list[dict], readback: dict, voice: int) -> list[str]:
    """Compare the slurs sent with those read back in this voice."""
    want = {slur_key(s) for s in expected}
    # A slur passing over the whole range isn't touched by the write.
    inside = {m["measure"] for m in readback.get("measures", [])}
    have = {slur_key(s) for s in readback.get("slurs", [])
            if s.get("voice", 1) == voice and (s["measure"] in inside or s["end_measure"] in inside)}

    def show(k: tuple) -> str:
        return f"slur m.{k[0]} offset {k[1]} to m.{k[2]} offset {k[3]}"
    # Slurs we write stay in their voice (MuseScore once put their end on the top staff, D28).
    strayed = [slur_key(s) for s in readback.get("slurs", [])
               if s.get("voice", 1) == voice and slur_key(s) in want and ("end_voice" in s or "end_staff" in s)]
    return ([f"{show(k)}: ends in another voice or staff" for k in strayed]
            + [f"{show(k)}: not found in the score" for k in sorted(want - have)]
            + [f"{show(k)}: in the score, not requested" for k in sorted(have - want)])


def check_section_parts(parts: Any) -> list[tuple[int, int]]:
    """Validate the shape of a write_section request (M11).

    Returns the (staff, voice) of each part. Refuses an empty list, a part
    without staff/events and the same staff/voice twice.
    """
    if not isinstance(parts, list) or not parts:
        raise WriteError("bad_request", "parts must be a non-empty list of {staff, voice, events}")
    keys = []
    for i, p in enumerate(parts):
        if not isinstance(p, dict) or "staff" not in p or "events" not in p:
            raise WriteError("bad_request", f"part {i}: needs staff and events (voice defaults to 1)")
        key = (int(p["staff"]), int(p.get("voice", 1)))
        if key in keys:
            raise WriteError("duplicate_part", f"part {i}: staff {key[0]} voice {key[1]} appears twice")
        keys.append(key)
    return keys


def plan_section(
    score: dict,
    start_measure: int,
    end_measure: int,
    parts: list[dict],
    existing: dict[tuple[int, int], dict],
    mode: str,
) -> tuple[list[dict], list[list[dict]]]:
    """Plan every part of a write_section; one bad part refuses the whole call.

    `existing` maps (staff, voice) to that voice's current read-back.
    Returns (plugin params per part, expected events per part).
    """
    keys = check_section_parts(parts)
    params, expected = [], []
    for i, (p, key) in enumerate(zip(parts, keys)):
        try:
            pp, ex = plan_write(score, key[0], start_measure, end_measure, key[1], p["events"], existing.get(key), mode,
                                p.get("slurs"))
        except WriteError as e:
            raise WriteError(e.code, f"part {i} (staff {key[0]} voice {key[1]}): {e}") from e
        params.append(pp)
        expected.append(ex)
    return params, expected
