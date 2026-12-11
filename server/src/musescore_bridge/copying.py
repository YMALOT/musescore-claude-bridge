"""copy_passage (M13, DECISIONS.md D26): copy one staff's passage to other
staves, transposed by a spelled interval, as one write_section.

Pure Python: the source is read with read_passage, turned back into write
events (read format in, read format out), transposed with its spelling,
range-checked against each destination instrument, then written through
writing.plan_section like any write_section call.
"""

import re
from pathlib import Path
from typing import Any

import yaml

from musescore_bridge.pitch import TPC_MAX, TPC_MIN, PitchError, midi_tpc_to_pitch, pitch_to_midi_tpc, transpose_tpc
from musescore_bridge.reading import staff_out
from musescore_bridge.validator.config import DEFAULT_CONFIG_DIR, Config
from musescore_bridge.writing import ARTICULATIONS, LINES, WriteError

_INTERVAL_RE = re.compile(r"^\s*([+-]?)\s*(AA|dd|P|M|m|A|d)(\d+)\s*$")
_STEP_SEMITONES = [0, 2, 4, 5, 7, 9, 11]
_PERFECT = {0, 3, 4}  # unison, 4th, 5th (0-based steps within the octave)
_QUALITY = {
    True: {"P": 0, "A": 1, "d": -1, "AA": 2, "dd": -2},
    False: {"M": 0, "m": -1, "A": 1, "d": -2, "AA": 2, "dd": -3},
}


def parse_interval(text: Any) -> tuple[int, int]:
    """'+M3' / 'M3' -> (2, 4); '-P8' -> (-7, -12); 'P1' -> (0, 0).

    Returns (diatonic steps, semitones), signed. No sign = up.
    """
    m = _INTERVAL_RE.match(str(text))
    if not m:
        raise WriteError("bad_interval", f"interval must look like \"P1\", \"-P8\", \"+M3\", \"m6\", got {text!r}")
    sign, quality, size = m.group(1), m.group(2), int(m.group(3))
    if size < 1 or size > 22:
        raise WriteError("bad_interval", f"interval size {size} out of 1..22")
    steps = size - 1
    perfect = steps % 7 in _PERFECT
    if quality not in _QUALITY[perfect]:
        kind = "perfect (P, A, d)" if perfect else "major/minor (M, m, A, d)"
        raise WriteError("bad_interval", f"{quality}{size}: a {size} takes a {kind} quality")
    semis = _STEP_SEMITONES[steps % 7] + 12 * (steps // 7) + _QUALITY[perfect][quality]
    if semis < 0:
        raise WriteError("bad_interval", f"{text!r} is not a usable interval")
    if sign == "-":
        return -steps, -semis
    return steps, semis


def transpose_pitch(pitch: str, diatonic: int, chromatic: int, warnings: list[str], where: str) -> str:
    """Transpose a spelled pitch, keeping the spelling ('F#4' + M3 = 'A#4')."""
    midi, tpc = pitch_to_midi_tpc(pitch)
    new_midi, new_tpc = midi + chromatic, transpose_tpc(tpc, diatonic, chromatic)
    if not TPC_MIN <= new_tpc <= TPC_MAX:
        # Beyond double sharps/flats: respell enharmonically (12 fifths = same pitch).
        while new_tpc > TPC_MAX:
            new_tpc -= 12
        while new_tpc < TPC_MIN:
            new_tpc += 12
        warnings.append(f"{where}: {pitch} transposed needs a triple accidental; respelled")
    if not 0 <= new_midi <= 127:
        raise WriteError("bad_pitch", f"{where}: {pitch} transposed leaves the MIDI range")
    return midi_tpc_to_pitch(new_midi, new_tpc)


def load_instrument_map(config_dir: Path | None = None) -> dict:
    path = Path(config_dir or DEFAULT_CONFIG_DIR) / "instruments.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def staff_instrument(staff: dict, imap: dict) -> str | None:
    """ranges.yaml instrument for a raw plugin staff (instrument_id, names)."""
    base = (imap.get("ids") or {}).get(staff.get("instrument_id") or "")
    if base is None:
        return None
    name = (staff.get("long_name") or staff.get("part_name") or "").strip()
    for rule in imap.get("staff_names") or []:
        if base in (rule.get("for") or []) and re.search(rule["match"], name, re.IGNORECASE):
            return rule["instrument"]
    return base


def voices_from_staves(proposal: dict, staves: list[dict], imap: dict) -> dict:
    """A validate_voicings proposal whose voices give `staff` (M22, D38), with
    the name and the ranges.yaml instrument filled in. What the voice gives
    itself wins. `lead` may be a staff index too."""
    voices: list[dict] = []
    used: list[str] = []
    of_staff: dict[int, str] = {}
    for i, v in enumerate(proposal["voices"]):
        v = dict(v)
        k = v.get("staff")
        if k is not None:
            if not isinstance(k, int) or isinstance(k, bool) or not 0 <= k < len(staves):
                raise WriteError("bad_staff", f"voice {i + 1}: staff {k!r} out of range 0..{len(staves) - 1}")
            # An unknown instrument keeps MuseScore's id: the validator then says it has no range for it.
            v["instrument"] = v.get("instrument") or staff_instrument(staves[k], imap) or staves[k].get("instrument_id")
            if not v.get("name"):
                base = staff_out(staves[k])["name"] or f"staff {k}"
                n = 1
                while (name := base if n == 1 else f"{base} ({n})") in used:
                    n += 1
                v["name"] = name
            of_staff.setdefault(k, v["name"])
        used.append(v.get("name") or f"voice {i + 1}")
        voices.append(v)
    out = {**proposal, "voices": voices}
    lead = proposal.get("lead")
    if isinstance(lead, int) and not isinstance(lead, bool):
        if lead not in of_staff:
            raise WriteError("bad_staff", f"lead: staff {lead} is not one of the voices' staves {sorted(of_staff)}")
        out["lead"] = of_staff[lead]
    return out


def source_events(readback: dict, voice: int, diatonic: int, chromatic: int,
                  warnings: list[str]) -> list[dict]:
    """read_passage events of one voice -> transposed write_passage events.

    Plain rests are dropped (write_passage fills gaps with rests); rests
    inside tuplets are kept, they belong to the tuplet. A tie into the
    first note or out of the last one is dropped with a warning (ties must
    stay inside the range). Marks the bridge can't write are dropped with a
    warning; refuses what it can't copy faithfully.
    """
    evs = [e for e in readback.get("events", []) if e.get("voice", 1) == voice]
    out: list[dict] = []
    for e in evs:
        where = f"m.{e['measure']} offset {e['offset']}"
        if e.get("measure_repeat"):
            raise WriteError("cannot_copy", f"{where}: measure repeat sign; write the bar out first")
        if e.get("other"):
            raise WriteError("cannot_copy", f"{where}: unsupported element {e['other']!r}")
        pitches = e.get("pitches") or []
        if not pitches and not e.get("tuplet"):
            continue
        if any(p.startswith("midi:") for p in pitches):
            raise WriteError("cannot_copy", f"{where}: a note has no readable spelling ({pitches})")
        new = {"measure": e["measure"], "offset": e["offset"], "duration": e["duration"]}
        try:
            mapping = {p: transpose_pitch(p, diatonic, chromatic, warnings, where) for p in pitches}
        except PitchError as err:
            raise WriteError("bad_pitch", f"{where}: {err}") from err
        new["pitches"] = [mapping[p] for p in pitches]
        if e.get("tuplet"):
            new["tuplet"] = e["tuplet"]
        tie = e.get("tied_to_next")
        if tie:
            new["tied_to_next"] = True if tie is True else [mapping[p] for p in tie]
        if e.get("grace_notes_before"):
            warnings.append(f"{where}: {e['grace_notes_before']} grace note(s) not copied")
        artics = []
        for a in e.get("articulations") or []:
            if a in ARTICULATIONS or a in LINES:
                artics.append(a)
            else:
                warnings.append(f"{where}: {a!r} not copied (the bridge can't write it); add it by hand")
        if artics:
            new["articulations"] = artics
        fermata = e.get("fermata")
        if fermata:
            new["fermata"] = True
            if fermata is not True:
                warnings.append(f"{where}: {fermata} fermata copied as a normal fermata")
        new["_tied_from_previous"] = bool(e.get("tied_from_previous"))
        out.append(new)

    if out and out[0].get("_tied_from_previous"):
        warnings.append(f"m.{out[0]['measure']} offset {out[0]['offset']}: tie from before the range not copied")
    if out and out[-1].get("tied_to_next"):
        # Its tied note is after the range: a tie can't be written out of it.
        last = out[-1]
        warnings.append(f"m.{last['measure']} offset {last['offset']}: tie out of the range not copied")
        del last["tied_to_next"]
    for e in out:
        e.pop("_tied_from_previous", None)
    return out


def source_slurs(readback: dict, voice: int, events: list[dict], warnings: list[str]) -> list[dict]:
    """The source voice's slurs (M14), without those that leave the range or
    the voice, or don't start and end on a copied note (warnings)."""
    inside = {m["measure"] for m in readback.get("measures", [])}
    notes = {(e["measure"], e["offset"]) for e in events if e["pitches"]}
    out = []
    for s in readback.get("slurs", []):
        if s.get("voice", 1) != voice or not ({s["measure"], s["end_measure"]} & inside):
            continue
        start, end = (s["measure"], s["offset"]), (s["end_measure"], s["end_offset"])
        why = None
        if not {s["measure"], s["end_measure"]} <= inside:
            why = "it leaves the range"
        elif "end_voice" in s or "end_staff" in s:
            why = "it ends in another voice or staff"
        elif start not in notes or end not in notes:
            why = "it doesn't start and end on a note"
        if why:
            warnings.append(f"slur from m.{start[0]} offset {start[1]} to m.{end[0]} offset {end[1]} not copied: {why}")
        else:
            out.append({"measure": start[0], "offset": start[1], "end_measure": end[0], "end_offset": end[1]})
    return out


def range_issues(events: list[dict], instrument: str, cfg: Config) -> tuple[list[str], list[str]]:
    """(errors, warnings): notes outside the instrument's extreme / practical range."""
    r = cfg.ranges[instrument]
    errors, warnings = [], []
    for e in events:
        for p in e["pitches"]:
            midi = pitch_to_midi_tpc(p)[0]
            where = f"m.{e['measure']} offset {e['offset']} {p}"
            if not r["extreme"][0] <= midi <= r["extreme"][1]:
                errors.append(f"{where} outside the {instrument} range {r['names']['extreme']}")
            elif not r["practical"][0] <= midi <= r["practical"][1]:
                warnings.append(f"{where} outside the practical {instrument} range {r['names']['practical']}")
    return errors, warnings


def plan_copy(
    score: dict,
    src_staff: int,
    dst_staves: list[int],
    readback: dict,
    voice: int,
    interval: str,
    cfg: Config,
    imap: dict,
    range_check: str = "refuse",
) -> tuple[list[dict], dict]:
    """Return (write_section parts, report {interval, instruments, warnings})."""
    if range_check not in ("refuse", "warn"):
        raise WriteError("bad_request", f"range_check must be 'refuse' or 'warn', got {range_check!r}")
    n = len(score["staves"])
    if not 0 <= src_staff < n:
        raise WriteError("bad_staff", f"source staff {src_staff} out of range 0..{n - 1}")
    if not isinstance(dst_staves, list) or not dst_staves:
        raise WriteError("bad_request", "dst_staves must be a non-empty list of staff indexes")
    for s in dst_staves:
        if not isinstance(s, int) or not 0 <= s < n:
            raise WriteError("bad_staff", f"destination staff {s!r} out of range 0..{n - 1}")
    if len(set(dst_staves)) != len(dst_staves):
        raise WriteError("duplicate_part", f"a destination staff appears twice in {dst_staves}")
    if src_staff in dst_staves:
        raise WriteError("bad_request", "the source staff can't be a destination")

    diatonic, chromatic = parse_interval(interval)
    warnings: list[str] = []
    events = source_events(readback, voice, diatonic, chromatic, warnings)
    if not events:
        raise WriteError("nothing_to_copy", f"staff {src_staff} voice {voice} has no notes in this range")

    slurs = source_slurs(readback, voice, events, warnings)

    instruments: dict[int, str | None] = {}
    errors: list[str] = []
    for s in dst_staves:
        inst = staff_instrument(score["staves"][s], imap)
        instruments[s] = inst
        if inst is None or inst not in cfg.ranges:
            warnings.append(f"staff {s}: instrument {score['staves'][s].get('instrument_id')!r} not in "
                            f"config/instruments.yaml, not range-checked")
            continue
        errs, warns = range_issues(events, inst, cfg)
        errors += [f"staff {s}: {x}" for x in errs]
        warnings += [f"staff {s}: {x}" for x in warns]
    if errors:
        if range_check == "refuse":
            more = f" (+{len(errors) - 8} more)" if len(errors) > 8 else ""
            raise WriteError("out_of_range", "; ".join(errors[:8]) + more +
                             ". Choose another interval, or range_check='warn' to write anyway")
        warnings = errors + warnings

    parts = [{"staff": s, "voice": voice, "events": [dict(e) for e in events],
              **({"slurs": [dict(x) for x in slurs]} if slurs else {})} for s in dst_staves]
    return parts, {"interval": interval, "instruments": instruments, "warnings": warnings}
