"""Turn the plugin's raw read replies into the model-facing format (SPECS.md).

Positions: measure number as shown in MuseScore (a leading pickup is 0) +
offset from the start of the measure, as a fraction of a whole note.
Durations: notated length as a fraction of a whole note ("3/8" = dotted
quarter), plus `dots`. Pitches: concert pitch, spelled ("Bb4").
"""

import html
import re
from fractions import Fraction
from typing import Any

from musescore_bridge.chords import parse_chord, transpose_chord_text
from musescore_bridge.pitch import PitchError, midi_tpc_to_pitch

_SYM_TEXT = {"metNoteQuarterUp": "♩", "metNoteHalfUp": "𝅗𝅥", "metNote8thUp": "♪", "metAugmentationDot": "."}
UNREADABLE_CHORD = (
    "chord symbol has no text: MuseScore 4.6 doesn't expose the name of chord symbols "
    "imported from MusicXML to plugins; retype it in MuseScore to make it readable"
)


def plain_text(text: str | None) -> str:
    """MuseScore rich text -> plain text (<sym>metNoteQuarterUp</sym> -> ♩, tags dropped)."""
    if not text:
        return ""
    text = re.sub(r"<sym>(\w+)</sym>", lambda m: _SYM_TEXT.get(m.group(1), ""), text)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()


MAJOR_KEYS = ["Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B", "F#", "C#"]

# MuseScore's DynamicType enum, in order (4.6.5 src/engraving/types/types.h).
DYNAMIC_TYPES = ("other", "pppppp", "ppppp", "pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff",
                 "ffff", "fffff", "ffffff", "fp", "pf", "sf", "sfz", "sff", "sffz", "sfff", "sfffz",
                 "sfp", "sfpp", "rfz", "rf", "fz", "m", "r", "s", "z", "n")
# Text MuseScore gives each dynamic: one SMuFL symbol per letter
# (4.6.5 dom/dynamic.cpp, Dynamic::DYN_LIST).
DYNAMIC_SYMS = {"p": "dynamicPiano", "m": "dynamicMezzo", "f": "dynamicForte",
                "s": "dynamicSforzando", "z": "dynamicZ", "r": "dynamicRinforzando", "n": "dynamicNiente"}
# HairpinType enum (4.6.5 dom/hairpin.h): hairpins, then "cresc."/"dim." lines.
HAIRPIN_TYPES = {0: ("cresc", False), 1: ("dim", False), 2: ("cresc", True), 3: ("dim", True)}


# Articulation symbols (SMuFL names without Above/Below, 4.6.5 api
# apitypes.h SymId) -> what the model sees. MuseScore 4 splits combined
# symbols when it edits a chord (dom/chord.cpp updateArticulations), but
# older or imported scores may still contain them.
ARTICULATION_SYMS = {
    "articAccent": ["accent"], "articMarcato": ["marcato"], "articTenuto": ["tenuto"],
    "articStaccato": ["staccato"], "articStaccatissimo": ["staccatissimo"],
    "articStaccatissimoStroke": ["staccatissimo"], "articStaccatissimoWedge": ["staccatissimo"],
    "articAccentStaccato": ["accent", "staccato"], "articMarcatoStaccato": ["marcato", "staccato"],
    "articMarcatoTenuto": ["marcato", "tenuto"], "articTenutoAccent": ["accent", "tenuto"],
    "articTenutoStaccato": ["tenuto", "staccato"], "articSoftAccent": ["soft accent"],
    "articSoftAccentStaccato": ["soft accent", "staccato"], "articSoftAccentTenuto": ["soft accent", "tenuto"],
    "articSoftAccentTenutoStaccato": ["soft accent", "tenuto", "staccato"],
    "articStress": ["stress"], "articUnstress": ["unstress"], "articLaissezVibrer": ["laissez vibrer"],
}
# Canonical order in events (written order is irrelevant to MuseScore).
# Falls, doits, plops, scoops (M8, D16): ChordLine elements in MuseScore,
# (type, straight, wavy) -> name, after typesconv.cpp CHORDLINE_TYPES.
# ChordLineType: 1 FALL, 2 DOIT, 3 PLOP, 4 SCOOP (types.h).
CHORD_LINES = {
    (1, False, False): "fall", (2, False, False): "doit",
    (3, False, False): "plop", (4, False, False): "scoop",
    (1, True, False): "slide out down", (2, True, False): "slide out up",
    (3, True, False): "slide in above", (4, True, False): "slide in below",
    (1, True, True): "slide out down (rough)", (2, True, True): "slide out up (rough)",
    (3, True, True): "slide in above (rough)", (4, True, True): "slide in below (rough)",
}
# Canonical order in events (written order is irrelevant to MuseScore):
# lines into the note, then marks on it, then lines out of it.
ARTICULATION_ORDER = (
    [n for (t, _, _), n in CHORD_LINES.items() if t in (3, 4)]
    + ["accent", "marcato", "soft accent", "stress", "unstress", "tenuto",
       "staccato", "staccatissimo", "laissez vibrer"]
    + [n for (t, _, _), n in CHORD_LINES.items() if t in (1, 2)]
)
FERMATA_SYMS = {"fermata": True, "fermataShort": "short", "fermataVeryShort": "very short",
                "fermataLong": "long", "fermataVeryLong": "very long",
                "fermataShortHenze": "short (Henze)", "fermataLongHenze": "long (Henze)"}


def _strip_direction(sym: str) -> str:
    for suffix in ("Above", "Below"):
        if sym.endswith(suffix):
            return sym[: -len(suffix)]
    return sym


def articulation_names(raw: list[dict], where: str, warnings: list[str],
                       lines: list[dict] | None = None) -> list[str]:
    """Plugin articulations ({"sym": SMuFL name or null, "name": shown name})
    and chord lines ({"type", "straight", "wavy"}) -> sorted names."""
    out: list[str] = []
    for line in lines or []:
        key = (line.get("type"), bool(line.get("straight")), bool(line.get("wavy")))
        name = CHORD_LINES.get(key) or CHORD_LINES.get((key[0], key[1], False))
        if name is None:
            name = f"other: chord line {key}"
            warnings.append(f"{where}: chord line {key} not known to the bridge")
        if name not in out:
            out.append(name)
    for a in raw:
        names = ARTICULATION_SYMS.get(_strip_direction(a.get("sym") or ""))
        if names is None:
            label = a.get("name") or a.get("sym") or "?"
            names = [f"other: {label}"]
            warnings.append(f"{where}: articulation {label!r} not known to the bridge")
        for n in names:
            if n not in out:
                out.append(n)
    order = {n: i for i, n in enumerate(ARTICULATION_ORDER)}
    return sorted(out, key=lambda n: order.get(n, len(order)))


def fermata_value(sym: str | None) -> bool | str:
    return FERMATA_SYMS.get(_strip_direction(sym or ""), True)


def dynamic_name(dynamic_type: int | None, text: str | None) -> str | None:
    """Name of a dynamic read from the score, from its type or else its symbols."""
    if dynamic_type and 0 < dynamic_type < len(DYNAMIC_TYPES):
        return DYNAMIC_TYPES[dynamic_type]
    if not text:
        return None
    letters = {v: k for k, v in DYNAMIC_SYMS.items()}
    syms = re.findall(r"<sym>(\w+)</sym>", text)
    if syms and all(s in letters for s in syms):
        return "".join(letters[s] for s in syms)
    return plain_text(text) or None


def frac_str(f: Fraction) -> str:
    return str(f)


def ticks_to_whole(ticks: int, division: int) -> Fraction:
    """MuseScore ticks -> fraction of a whole note (division = ticks per quarter)."""
    return Fraction(ticks, 4 * division)


def dots_of(duration: Fraction) -> int | None:
    """Number of dots for a notated duration, or None if it isn't a dotted power of two."""
    for dots in range(4):
        base = duration / (2 - Fraction(1, 2**dots))
        if base.numerator == 1 and (base.denominator & (base.denominator - 1)) == 0:
            return dots
        if base.denominator == 1 and base.numerator in (1, 2, 4):  # whole, breve, longa
            return dots
    return None


def key_name(fifths: int) -> str:
    if -7 <= fifths <= 7:
        return f"{MAJOR_KEYS[fifths + 7]} major ({fifths:+d})" if fifths else "C major (0)"
    return f"fifths {fifths}"


def describe_transposition(tr: dict) -> str:
    chromatic = tr.get("chromatic", 0)
    if not chromatic:
        return "concert (non-transposing)"
    return f"sounds {abs(chromatic)} semitones {'below' if chromatic < 0 else 'above'} written"


def staff_out(info: dict) -> dict:
    name = info.get("long_name") or info.get("part_name") or ""
    if info.get("staves_in_part", 1) > 1:
        name = f"{name} (staff {info['staff_in_part'] + 1} of {info['staves_in_part']})"
    return {
        "index": info["index"],
        "name": name,
        "part": info.get("part_name"),
        "instrument_id": info.get("instrument_id"),
        "transposition": {
            "semitones": info["transposition"]["chromatic"],
            "diatonic_steps": info["transposition"]["diatonic"],
            "description": describe_transposition(info["transposition"]),
        },
        **({"drums": True} if info.get("is_drum") else {}),
        **({"hidden": True} if not info.get("visible", True) else {}),
    }


class MeasureMap:
    """Tick -> (measure number, offset) using the plugin's measure list."""

    def __init__(self, measures: list[dict], division: int):
        self.measures = sorted(measures, key=lambda m: m["tick"])
        self.division = division

    def at(self, tick: int) -> dict:
        found = self.measures[0]
        for m in self.measures:
            if m["tick"] <= tick:
                found = m
            else:
                break
        return found

    def position(self, tick: int) -> tuple[int, Fraction]:
        m = self.at(tick)
        return m["number"], ticks_to_whole(tick - m["tick"], self.division)


def _event(raw: dict, mm: MeasureMap, voice: int, warnings: list[str]) -> dict:
    measure, offset = mm.position(raw["tick"])
    d = Fraction(raw["duration"]["n"], raw["duration"]["d"])
    ev: dict[str, Any] = {"measure": measure, "offset": frac_str(offset), "duration": frac_str(d)}
    dots = dots_of(d)
    if dots:
        ev["dots"] = dots
    elif dots is None:
        warnings.append(f"m.{measure} offset {offset}: unusual duration {d}")

    kind = raw.get("kind")
    if kind == "chord":
        notes = sorted(raw["notes"], key=lambda n: -n["pitch"])
        pitches = []
        for n in notes:
            try:
                pitches.append(midi_tpc_to_pitch(n["pitch"], n["tpc1"]))
            except PitchError as e:
                warnings.append(f"m.{measure} offset {offset}: {e}")
                pitches.append(f"midi:{n['pitch']}")
        ev["pitches"] = pitches
        ties_back = [p for p, n in zip(pitches, notes) if n["tie_back"]]
        ties_fwd = [p for p, n in zip(pitches, notes) if n["tie_forward"]]
        # Boolean when the whole chord is (or isn't) tied; the tied pitches when only some are.
        ev["tied_from_previous"] = True if len(ties_back) == len(pitches) else (ties_back or False)
        ev["tied_to_next"] = True if len(ties_fwd) == len(pitches) else (ties_fwd or False)
        if raw.get("artics") or raw.get("lines"):
            ev["articulations"] = articulation_names(raw.get("artics") or [], f"m.{measure} offset {offset}",
                                                     warnings, raw.get("lines"))
        if raw.get("grace_notes"):
            ev["grace_notes_before"] = raw["grace_notes"]
            warnings.append(f"m.{measure} offset {offset}: {raw['grace_notes']} grace note(s) not reported")
    elif kind == "rest":
        ev["pitches"] = []
        ev["tied_from_previous"] = False
        if raw.get("full_measure"):
            ev["full_measure_rest"] = True
    elif kind == "measure_repeat":
        ev["measure_repeat"] = True
        warnings.append(f"m.{measure}: measure repeat sign, content not expanded")
    else:
        ev["other"] = raw.get("name")
        warnings.append(f"m.{measure} offset {offset}: unsupported element {raw.get('name')}")

    if raw.get("tuplet"):
        t = raw["tuplet"]
        ev["tuplet"] = f"{t['actual']}:{t['normal']}"
    if voice:
        ev["voice"] = voice
    return ev


def concert_chord_text(text: str, staff: dict | None, concert_pitch_shown: bool | None) -> tuple[str, bool]:
    """Bring a chord symbol back to concert pitch if it is shown transposed.

    On a transposing staff with Concert Pitch off, MuseScore stores the chord
    symbol at written pitch (dom/score.cpp cmdConcertPitchChanged). Staff
    transposition = written -> sounding, so applying it gives concert.
    Returns (text, was_transposed).
    """
    if concert_pitch_shown or not staff:
        return text, False
    tr = staff["transposition"]
    if not tr["chromatic"] and not tr["diatonic"]:
        return text, False
    return transpose_chord_text(text, tr["diatonic"], tr["chromatic"]), True


def chord_symbols(raw: dict, mm: MeasureMap) -> list[dict]:
    """Chord symbols in the passage, from every staff, merged when identical."""
    staves = {int(k): v for k, v in (raw.get("harmony_staves") or {}).items()}
    merged: dict[tuple[int, str], dict] = {}
    for h in raw.get("harmonies", []):
        shown = plain_text(h["text"])
        if not shown:
            # Unreadable: never merge it with anything, keep it per staff.
            measure, offset = mm.position(h["tick"])
            merged[(h["tick"], "", h["staff"])] = {
                "measure": measure, "offset": frac_str(offset), "text": None,
                "staves": [h["staff"]], "unreadable": UNREADABLE_CHORD,
            }
            continue
        text, moved = concert_chord_text(shown, staves.get(h["staff"]), raw.get("concert_pitch"))
        key = (h["tick"], text)
        if key not in merged:
            measure, offset = mm.position(h["tick"])
            parsed = parse_chord(text)
            entry = {"measure": measure, "offset": frac_str(offset), "text": text, "staves": []}
            if moved:
                entry["shown_as"] = shown
            if h.get("harmony_type", 0) != 0:
                entry["non_standard"] = "roman or nashville numeral"
            else:
                entry["parsed"] = {k: v for k, v in parsed.items() if k != "raw"}
            if h.get("play") is False:
                entry["play"] = False
            merged[key] = entry
        if h["staff"] not in merged[key]["staves"]:
            merged[key]["staves"].append(h["staff"])
    return sorted(merged.values(), key=lambda c: (c["measure"], Fraction(c["offset"])))


def dynamics_out(raw: dict, mm: MeasureMap) -> list[dict]:
    """Dynamics of the staff (any voice); `voice` only when not voice 1."""
    out = []
    for d in raw.get("dynamics", []):
        measure, offset = mm.position(d["tick"])
        entry: dict[str, Any] = {"measure": measure, "offset": frac_str(offset),
                                 "dynamic": dynamic_name(d.get("dynamic_type"), d.get("text"))}
        if d.get("track", 0) % 4:
            entry["voice"] = d["track"] % 4 + 1
        out.append(entry)
    return sorted(out, key=lambda e: (e["measure"], Fraction(e["offset"])))


def hairpins_out(raw: dict, mm: MeasureMap, division: int) -> list[dict]:
    """Hairpins starting in the passage. The end is given in the measure it
    closes: ending on the barline after m.4 is m.4 offset 1 (in 4/4)."""
    out = []
    for h in raw.get("hairpins", []):
        measure, offset = mm.position(h["tick"])
        kind, line = HAIRPIN_TYPES.get(h.get("type"), (f"type {h.get('type')}", False))
        em = h["end_measure"]
        entry: dict[str, Any] = {"measure": measure, "offset": frac_str(offset), "hairpin": kind,
                                 "end_measure": em["number"],
                                 "end_offset": frac_str(ticks_to_whole(h["end_tick"] - em["tick"], division))}
        if line:
            entry["line"] = True
        if h.get("track", 0) % 4:
            entry["voice"] = h["track"] % 4 + 1
        out.append(entry)
    return sorted(out, key=lambda e: (e["measure"], Fraction(e["offset"])))


def texts_out(raw: dict, mm: MeasureMap) -> list[dict]:
    """Texts of the staff (M15, D29): kind "staff", "technique" (with the
    `technique` MuseScore plays), "expression", and "system" (applies to every
    staff, reported once whichever staves carry a copy)."""
    out, seen = [], set()
    for t in raw.get("texts", []):
        text = plain_text(t["text"])
        if t["kind"] == "system":
            if (t["tick"], text) in seen:
                continue
            seen.add((t["tick"], text))
        measure, offset = mm.position(t["tick"])
        entry = {"measure": measure, "offset": frac_str(offset), "text": text, "kind": t["kind"]}
        if t.get("technique"):
            entry["technique"] = t["technique"].lower()
        out.append(entry)
    return sorted(out, key=lambda e: (e["measure"], Fraction(e["offset"])))


def slurs_out(raw: dict, division: int, warnings: list[str]) -> list[dict]:
    """Slurs touching the passage (M14, D28), from the start of their first
    note to the START of their last note. Either end may be outside the range
    read. `voice` as in events; `end_voice` / `end_staff` only when the last
    note is in another voice or staff."""
    out = []
    for s in raw.get("slurs", []):
        sm, em = s["start_measure"], s["end_measure"]
        offset = ticks_to_whole(s["tick"] - sm["tick"], division)
        if s["end_tick"] <= s["tick"]:
            warnings.append(f"m.{sm['number']} offset {offset}: slur to or from a grace note, or partial slur, not reported")
            continue
        entry: dict[str, Any] = {"measure": sm["number"], "offset": frac_str(offset), "end_measure": em["number"],
                                 "end_offset": frac_str(ticks_to_whole(s["end_tick"] - em["tick"], division)),
                                 "voice": s["track"] % 4 + 1}
        end_track = s.get("end_track", s["track"])
        if end_track % 4 != s["track"] % 4:
            entry["end_voice"] = end_track % 4 + 1
        if end_track // 4 != s["track"] // 4:
            entry["end_staff"] = end_track // 4
        out.append(entry)
    return sorted(out, key=lambda e: (e["voice"], e["measure"], Fraction(e["offset"]),
                                      e["end_measure"], Fraction(e["end_offset"])))


def format_passage(raw: dict) -> dict:
    division = raw["division"]
    mm = MeasureMap(raw["measures"], division)
    warnings: list[str] = []
    events: list[dict] = []
    for v in raw["voices"]:
        if not v["events"]:
            continue
        for e in v["events"]:
            events.append(_event(e, mm, v["voice"], warnings))
    events.sort(key=lambda e: (e.get("voice", 1), e["measure"], Fraction(e["offset"])))

    # Fermatas are segment annotations: attach each to the event of its
    # voice starting at the same tick.
    for f in raw.get("fermatas", []):
        measure, offset = mm.position(f["tick"])
        voice = f.get("track", 0) % 4 + 1
        target = next((e for e in events if e.get("voice", 1) == voice and e["measure"] == measure
                       and e["offset"] == frac_str(offset)), None)
        if target is None:
            warnings.append(f"m.{measure} offset {offset}: fermata (voice {voice}) not on a note or rest read here")
        else:
            target["fermata"] = fermata_value(f.get("sym"))

    measures = []
    for m in raw["measures"]:
        entry = {
            "measure": m["number"],
            "time": f"{m['timesig']['n']}/{m['timesig']['d']}" if m.get("timesig") else None,
            "length": frac_str(ticks_to_whole(m["len"], division)),
        }
        if m.get("irregular"):
            entry["excluded_from_count"] = True
        measures.append(entry)

    out = {
        "staff": staff_out(raw["staff"]),
        "measures": measures,
        "events": events,
        "chord_symbols": chord_symbols(raw, mm),
        "dynamics": dynamics_out(raw, mm),
        "hairpins": hairpins_out(raw, mm, division),
        "slurs": slurs_out(raw, division, warnings),
        "texts": texts_out(raw, mm),
    }
    if raw.get("slurs_unread"):
        warnings.append(f"slurs not read: {raw['slurs_unread']}")
    if raw.get("hairpins_unread"):
        warnings.append(f"hairpins not read: {raw['hairpins_unread']}")
    voices = sorted({e["voice"] for e in events})
    out["voices_present"] = voices
    if warnings:
        out["warnings"] = warnings
    return out


def rehearsal_marks(raw: dict) -> list[dict]:
    """One entry per position: system-object staves carry copies of each mark."""
    out, seen = [], set()
    for m in raw.get("rehearsal_marks", []):
        key = (m["tick"], plain_text(m["text"]))
        if key not in seen:
            seen.add(key)
            out.append({"measure": m["number"], "text": key[1]} | ({"title": True} if m.get("title") else {}))
    return out


MARKER_NAMES = {"SEGNO": "segno", "CODA": "coda", "FINE": "fine", "TOCODA": "to_coda", "TOCODASYM": "to_coda"}


def format_repeats(raw: dict) -> dict:
    """Repeat barlines, endings, markers and jumps by measure number; {} when there are none."""
    r = raw.get("repeats")
    if not r:
        return {}

    def unique(items: list[dict]) -> list[dict]:
        out: list[dict] = []  # system-object staves carry copies
        for i in items:
            if i not in out:
                out.append(i)
        return out

    out: dict = {}
    if r["starts"]:
        out["starts"] = [s["number"] for s in r["starts"]]
    if r["ends"]:
        # With endings, "times" is what MuseScore stores: times back + 1.
        out["ends"] = [{"measure": e["number"], "times": e["count"]} for e in r["ends"]]
    if r["voltas"]:
        out["endings"] = unique([{"start_measure": v["start_number"], "end_measure": v["end_number"], "passes": v["passes"],
                                  "text": plain_text(v["text"])} for v in sorted(r["voltas"], key=lambda v: v["start"] or 0)])
    elif r["voltas"] is None and (r["starts"] or r["ends"]):
        out["endings"] = "can't be read on MuseScore 4.6"
    if r["signs"]:
        out["marks"] = unique([{"measure": s["number"], "type": MARKER_NAMES.get(s["marker"], s["marker"].lower())}
                               if s.get("marker") else {"measure": s["number"], "type": "jump", "text": plain_text(s["text"])}
                               for s in r["signs"]])
    return out


def format_score_info(raw: dict) -> dict:
    division = raw["division"]
    mm = MeasureMap(raw["measures"], division)
    measures = raw["measures"]

    time_sigs = []
    prev = None
    for m in measures:
        ts = f"{m['timesig']['n']}/{m['timesig']['d']}" if m.get("timesig") else None
        if ts != prev:
            time_sigs.append({"measure": m["number"], "time": ts})
            prev = ts

    keys = []
    prev_key = None
    raw_keys = raw.get("key_signatures", [])
    if raw_keys and measures and raw_keys[0]["tick"] > measures[0]["tick"]:
        # A part that opens with a multi-measure rest: C major's empty key
        # signature belongs to that rest, other keys stay on their bar (D37).
        raw_keys = [{"tick": measures[0]["tick"], "concert_key": 0}, *raw_keys]
    for k in raw_keys:
        if k["concert_key"] == prev_key:
            continue
        measure, offset = mm.position(k["tick"])
        keys.append({"measure": measure, "concert_key": key_name(k["concert_key"]), "fifths": k["concert_key"]})
        prev_key = k["concert_key"]

    tempos = []
    for t in raw.get("tempos", []):
        measure, offset = mm.position(t["tick"])
        tempos.append({"measure": measure, "offset": frac_str(offset), "bpm": round(t["tempo_bps"] * 60, 2), "text": plain_text(t["text"])})

    irregular = [m["number"] for m in measures if m.get("irregular")]
    numbers = [m["number"] for m in measures]
    duplicates = sorted({n for n in numbers if numbers.count(n) > 1})

    out = {
        "title": raw.get("title") or None,
        "name": raw.get("name") or None,
        "concert_pitch_shown": raw.get("concert_pitch"),
        "measure_count": len(measures),
        "measures": f"{numbers[0]}..{numbers[-1]}" if numbers else None,
        "pickup": bool(measures) and measures[0]["number"] == 0,
        "staves": [staff_out(s) for s in raw["staves"]],
        "key_signatures": keys,
        "time_signatures": time_sigs,
        "tempo_marks": tempos,
        "barlines": [{"measure": b["number"], "type": b["type"].lower()} for b in raw.get("barlines", [])
                     if b["type"]],  # none: a bar inside a part's multi-measure rest
        "rehearsal_marks": rehearsal_marks(raw),
        "linked_parts": raw.get("linked_parts", 0),
        "falls_writable": bool(raw.get("chord_lines_writable", False)),
    }
    repeats = format_repeats(raw)
    if repeats:
        out["repeats"] = repeats
    if raw.get("duration") is not None:
        out["playing_time_seconds"] = raw["duration"]  # repeats and jumps played
    if irregular:
        out["excluded_from_count"] = irregular
    if duplicates:
        out["warnings"] = [f"measure numbers used twice: {duplicates}; ranges include every measure with that number"]
    return out


def format_selection(raw: dict) -> dict:
    kind = raw.get("kind")
    if kind == "none":
        return {"kind": "none"}
    if kind == "range":
        division = raw["division"]
        out = {
            "kind": "range",
            "staves": [staff_out(s) for s in raw["staves"]],
            "start_measure": raw["start_measure"]["number"] if raw.get("start_measure") else None,
            "end_measure": raw["end_measure"]["number"] if raw.get("end_measure") else None,
        }
        sm, em = raw.get("start_measure"), raw.get("end_measure")
        if sm and raw["start_tick"] != sm["tick"]:
            out["start_offset"] = frac_str(ticks_to_whole(raw["start_tick"] - sm["tick"], division))
        if em and raw["end_tick"] != em["tick"] + em["len"]:
            out["end_offset"] = frac_str(ticks_to_whole(raw["end_tick"] - em["tick"], division))
        return out
    return {
        "kind": "list",
        "count": raw.get("count"),
        "elements": [
            {k: v for k, v in (("name", e.get("name")), ("staff", e.get("staff")), ("measure", e.get("measure"))) if v is not None}
            for e in raw.get("elements", [])
        ],
    }
