"""Voicing validator (M3). Pure Python, no MuseScore. Policy: DECISIONS.md D11;
several sections together: D34 (sections.py).

Input (a sequence of vertical slices with stable voices, top to bottom in
each section):

    {
      "voices": [{"name": "tpt1", "instrument": "lead_trumpet"}, ...],
      "slices": [
        {"measure": 1, "offset": "0", "duration": "1/4", "chord": "Dm7",
         "pitches": ["F5", "C5", "A4", "E4"],   # concert pitch; null = voice rests
         "role": null,                           # e.g. "chromatic approach"
         "technique": null},                     # e.g. "drop2", "spread"
        ...
      ]
    }

A slice without "chord" keeps the previous chord in effect. Voices may carry
"section"; the proposal may name its "lead" voice; with several sections,
"technique" and "dynamic" may be given per section ({"saxes": "spread"}).
"""

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from musescore_bridge.pitch import PitchError, interval_name, midi_tpc_to_pitch, pitch_to_midi_tpc, spelled, transpose_tpc
from musescore_bridge.validator.config import Config, load_config
from musescore_bridge.validator.harmony import ChordProfile, chord_profile
from musescore_bridge.validator.sections import (
    above_lead,
    assign_sections,
    find_lead,
    for_section,
    is_softer,
    isolated_unisons,
    low_doubled_tensions,
)

APPROACH_ROLES = {"chromatic approach", "diatonic approach", "dominant approach", "parallel approach",
                  "passing", "neighbor", "approach", "appoggiatura"}
UNISON_ROLES = {"unison", "octaves"}
# Declared structural techniques: the structure is the point, so harmonic
# findings become info (rules: quartal voicings, planing, constant structures).
STRUCTURE_TECHNIQUES = {"quartal", "so what", "planing", "diatonic planing", "chromatic planing",
                        "constant structure"}
PLANING_TECHNIQUES = {"planing", "diatonic planing", "chromatic planing", "constant structure"}
HARMONIC_CHECKS = {"avoid_note", "foreign_note", "minor_ninth", "doubling", "section_unison", "low_tension_doubling"}
SOFT_DYNAMICS = {"ppp", "pp", "p"}
# Spelled intervals that read badly in a part. Chromatic half steps (A1) and
# the tritone (A4 / d5) are normal in jazz lines and are allowed.
_OK_ALTERED = {"A1", "A4", "d5"}


@dataclass
class Note:
    name: str
    midi: int


class Collector:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.issues: list[dict] = []

    def add(self, check: str, where: str, voices: list[str], message: str, downgrade: str | None = None):
        severity = self.cfg.severity.get(check, "warning")
        if downgrade and check in HARMONIC_CHECKS:
            severity = "info"
            message = f"{message} ({downgrade})"
        self.issues.append({"severity": severity, "check": check, "where": where, "voices": voices, "message": message})


def _where(s: dict, i: int) -> str:
    if "measure" in s:
        return f"m.{s['measure']} offset {s.get('offset', '0')}"
    return f"slice {i + 1}"


def written_name(concert: str, transposition: tuple[int, int]) -> str:
    """Concert pitch name -> written pitch name for a transposing instrument."""
    diatonic, chromatic = transposition
    if not chromatic:
        return concert
    midi, tpc = pitch_to_midi_tpc(concert)
    try:
        return midi_tpc_to_pitch(midi + chromatic, transpose_tpc(tpc, diatonic, chromatic))
    except PitchError:
        return f"midi {midi + chromatic}"


def zone_severity(zone: dict, soft: bool, is_lead: bool, is_bottom: bool) -> str:
    """Base severity, then overrides: soft dynamic, lead (top) voice, bottom voice."""
    sev = zone.get("severity", "info")
    if soft and "soft" in zone:
        sev = zone["soft"]
    if is_lead and "lead" in zone:
        sev = zone["lead"]
    if is_bottom and "bottom" in zone:
        sev = zone["bottom"]
    return sev


def _duration(s: dict) -> Fraction | None:
    try:
        return Fraction(str(s["duration"])) if s.get("duration") is not None else None
    except (ValueError, ZeroDivisionError):
        return None


def _structure(row: list, ks: list[int]) -> list[int]:
    """Intervals between the sounding voices `ks` of a slice, top to bottom."""
    midis = [row[k].midi for k in ks if row[k] is not None]
    return [a - b for a, b in zip(midis, midis[1:])]


def detect_technique(midis: list[int]) -> str:
    """Name the voicing type (top to bottom): quartal / So What (3+ voices),
    close / drop2 / drop3 / drop2+4 (4 voices, or 4 + lead doubled 8vb), spread."""
    gaps = [a - b for a, b in zip(midis, midis[1:])]
    # Stacked 4ths: perfect 4ths, tritones allowed (diatonic stacks), mostly perfect.
    # Checked first: a stack of 4ths would otherwise also read as a drop 2.
    if len(midis) >= 3 and all(g in (5, 6) for g in gaps) and gaps.count(5) > len(gaps) / 2:
        return "quartal"
    if len(midis) >= 4 and gaps[0] == 4 and all(g == 5 for g in gaps[1:]):
        return "so what"
    if len(midis) == 5 and (midis[0] - midis[4]) % 12 == 0 and midis[0] != midis[4]:
        inner = detect_technique(midis[:4])
        return f"{inner} + lead 8vb" if inner != "other" else "other"
    if len(midis) != 4:
        return "other"
    v1, v2, v3, v4 = midis

    def is_close(c):
        return all(a > b for a, b in zip(c, c[1:])) and c[0] - c[-1] < 12

    if is_close([v1, v2, v3, v4]):
        return "close"
    if is_close([v1, v4 + 12, v2, v3]):
        return "drop2"
    if is_close([v1, v2, v4 + 12, v3]):
        return "drop3"
    if is_close([v1, v3 + 12, v2, v4 + 12]):
        return "drop2+4"
    if v1 - v4 > 24 or any(a - b > 12 for a, b in zip(midis, midis[1:])):
        return "spread"
    return "other"


def validate(proposal: dict[str, Any], cfg: Config | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    out = Collector(cfg)
    voices = proposal.get("voices") or []
    slices = proposal.get("slices") or []
    names = [v.get("name") or f"voice {i + 1}" for i, v in enumerate(voices)]
    n_voices = len(voices)
    if not voices or not slices:
        return {"ok": False, "errors": 1, "warnings": 0,
                "issues": [{"severity": "error", "check": "input", "where": "-", "voices": [],
                            "message": "proposal needs 'voices' and 'slices'"}], "slices": []}

    for i, v in enumerate(voices):
        if v.get("instrument") not in cfg.ranges:
            out.add("range_practical", "-", [names[i]],
                    f"unknown instrument {v.get('instrument')!r}: range not checked (known: {sorted(cfg.ranges)})")
            out.issues[-1]["severity"] = "info"

    sections = assign_sections(voices, cfg)
    section_of = {k: name for name, ks in sections.items() for k in ks}
    several = len(sections) > 1
    lead = find_lead(voices, names, sections, proposal.get("lead"), cfg)
    if lead is None:
        out.add("input", "-", [], f"lead {proposal['lead']!r} is not one of the voices {names}")
        out.issues[-1]["severity"] = "error"
        lead = 0
    for i, s in enumerate(slices):
        for key in ("technique", "dynamic"):
            unknown = sorted(set(s[key]) - set(sections)) if isinstance(s.get(key), dict) else []
            if unknown:
                out.add("input", _where(s, i), [], f"{key} given for unknown section(s) {unknown}; sections: {list(sections)}")
                out.issues[-1]["severity"] = "error"

    # Parse every slice once.
    parsed: list[list[Note | None]] = []
    profiles: list[ChordProfile | None] = []
    chords: list[str | None] = []
    chord_in_effect = None
    for i, s in enumerate(slices):
        row: list[Note | None] = []
        pitches = list(s.get("pitches") or [])
        if len(pitches) != n_voices:
            out.add("input", _where(s, i), [], f"{len(pitches)} pitches for {n_voices} voices")
            out.issues[-1]["severity"] = "error"
        for k in range(n_voices):
            p = pitches[k] if k < len(pitches) else None
            if p in (None, "", "rest"):
                row.append(None)
                continue
            try:
                row.append(Note(p, spelled(p)[3]))
            except PitchError as e:
                out.add("input", _where(s, i), [names[k]], str(e))
                out.issues[-1]["severity"] = "error"
                row.append(None)
        parsed.append(row)
        if s.get("chord"):
            chord_in_effect = s["chord"]
        chords.append(chord_in_effect)
        profiles.append(chord_profile(chord_in_effect))

    report = []
    for i, s in enumerate(slices):
        row, prof, where = parsed[i], profiles[i], _where(s, i)
        role = (s.get("role") or "").strip().lower() or None
        techniques = {name: for_section(s.get("technique"), name) for name in sections}
        groups = {name: [(k, row[k]) for k in ks if row[k] is not None] for name, ks in sections.items()}
        sounding = [(k, n) for k, n in enumerate(row) if n is not None]
        dur = _duration(s)

        # ── context for harmonic findings (D11) ──
        nxt = parsed[i + 1] if i + 1 < len(parsed) else None
        # The line that approaches and resolves: the lead; when it rests and
        # several sections are given, the first voice playing both slices.
        line = lead
        if several and nxt and (row[lead] is None or nxt[lead] is None):
            line = next((k for k in range(n_voices) if row[k] is not None and nxt[k] is not None), lead)
        downgrade = None
        if role and role not in APPROACH_ROLES | UNISON_ROLES | {"spread"}:
            out.add("approach", where, [], f"unknown role {role!r}; known: {sorted(APPROACH_ROLES | UNISON_ROLES)}")
            out.issues[-1]["severity"] = "info"
        if role in APPROACH_ROLES:
            downgrade = f"declared {role}"
        elif prof and row[line] is not None and prof.check_harmony:
            lead_cat = prof.category((row[line].midi - prof.root) % 12)
            nprof = profiles[i + 1] if i + 1 < len(profiles) else None
            if (lead_cat in ("avoid", "foreign") and dur is not None and dur <= cfg.approach_max_duration
                    and nxt and nxt[line] is not None and 1 <= abs(nxt[line].midi - row[line].midi) <= 2
                    and nprof and nprof.category((nxt[line].midi - nprof.root) % 12) in ("tone", "tension")):
                downgrade = "treated as an approach tone: short, resolves by step"
        if not downgrade and dur is not None and dur <= cfg.short_note:
            downgrade = f"short note ({dur})"
        # Per voice: a declared structure only excuses its own section.
        relaxed = {k: f"declared {techniques[name]}" if techniques[name] in STRUCTURE_TECHNIQUES and role not in APPROACH_ROLES
                   else downgrade for k, name in section_of.items()}

        # ── vertical, physical: range and tone registers ──
        tops = {g[0][0] for g in groups.values() if g} | {lead}
        bottoms = {g[-1][0] for g in groups.values() if len(g) > 1}
        for k, n in sounding:
            r = cfg.ranges.get(voices[k].get("instrument"))
            if not r:
                continue
            instrument = voices[k]["instrument"]
            written = written_name(n.name, r["transposition"])
            shown = n.name if written == n.name else f"{n.name} (written {written})"
            lo, hi = r["extreme"]
            plo, phi = r["practical"]
            if n.midi < lo or n.midi > hi:
                out.add("range_extreme", where, [names[k]],
                        f"{shown} is outside the {instrument} range {r['names']['extreme'][0]}-{r['names']['extreme'][1]}")
                continue
            if n.midi < plo or n.midi > phi:
                out.add("range_practical", where, [names[k]],
                        f"{shown} is outside the practical {instrument} range {r['names']['practical'][0]}-{r['names']['practical'][1]}")
            for z in r["zones"]:
                if z["lo"] <= n.midi <= z["hi"]:
                    soft = for_section(s.get("dynamic"), section_of[k]) in SOFT_DYNAMICS
                    sev = zone_severity(z, soft, k in tops, k in bottoms)
                    if sev != "ignore":
                        out.add("register", where, [names[k]], f"{shown}: {z['character']}")
                        out.issues[-1]["severity"] = sev

        crossed_lead = set()
        for group in groups.values():
            for (ka, a), (kb, b) in zip(group, group[1:]):
                if b.midi > a.midi:
                    out.add("crossing", where, [names[ka], names[kb]], f"{names[kb]} ({b.name}) is above {names[ka]} ({a.name})")
                    if ka == lead:
                        crossed_lead.add(kb)

        # Mud comes from what sounds next to each other, whatever the section.
        stack = sorted(sounding, key=lambda kn: -kn[1].midi) if several else sounding
        for (ka, a), (kb, b) in zip(stack, stack[1:]):
            gap = a.midi - b.midi
            if 1 <= gap <= 11 and gap in cfg.low_limits and b.midi < cfg.low_limits[gap]:
                iv = interval_name(b.name, a.name)[0]
                out.add("low_interval", where, [names[ka], names[kb]],
                        f"{iv} {b.name}-{a.name} is below its low-interval limit ({cfg.low_limit_names[gap]})")

        for name, group in groups.items():
            if techniques[name] == "spread" or role == "spread":
                continue
            for (ka, a), (kb, b) in list(zip(group, group[1:]))[:-1]:  # all but the bottom pair
                if a.midi - b.midi > cfg.max_upper_spacing:
                    out.add("spacing", where, [names[ka], names[kb]],
                            f"{a.midi - b.midi} semitones between {names[ka]} and {names[kb]} (more than an octave, no spread declared)")

        # ── the lead on top ──
        for name in sections:
            over = [k for k in above_lead(row, lead) if section_of[k] == name and k not in crossed_lead]
            if over:
                out.add("above_lead", where, [names[k] for k in over],
                        f"{', '.join(f'{names[k]} ({row[k].name})' for k in over)} above the lead {names[lead]} ({row[lead].name})")
                if is_softer(s.get("dynamic"), name, section_of[lead]):
                    out.issues[-1]["severity"] = "info"
                    out.issues[-1]["message"] += " (marked softer than the lead)"

        # ── vertical, harmonic (warnings at most, relaxed by context) ──
        degrees = []
        if prof:
            for k, n in sounding:
                rel = (n.midi - prof.root) % 12
                degrees.append(prof.label(rel) if prof.check_harmony else "-")
            if prof.check_harmony and role not in APPROACH_ROLES:
                for k, n in sounding:
                    rel = (n.midi - prof.root) % 12
                    cat = prof.category(rel)
                    if cat == "avoid":
                        out.add("avoid_note", where, [names[k]],
                                f"{n.name} is the {prof.label(rel)} of {prof.text}, an avoid note", relaxed[k])
                    elif cat == "foreign":
                        out.add("foreign_note", where, [names[k]],
                                f"{n.name} ({prof.label(rel)}) is not in {prof.text}", relaxed[k])
                # SPECS: "a sounding note a minor 9th above another chord tone":
                # the lower note must be a basic chord tone (R, 3, 5, 7/6); a
                # tension below, like the 9 under the m3 in Dm9 drop 2, is fine.
                seen = set()  # several sections: the same two notes doubled elsewhere, once
                for x in range(len(stack)):
                    for y in range(x + 1, len(stack)):
                        (ku, u), (kl, lo_n) = stack[x], stack[y]
                        if u.midi - lo_n.midi in (13, 25) and (u.midi, lo_n.midi) not in seen:
                            if (lo_n.midi - prof.root) % 12 not in prof.basic:
                                continue
                            if prof.dominant and (lo_n.midi - prof.root) % 12 == 0:
                                continue  # b9 over the root of a dominant: idiomatic
                            if several:
                                seen.add((u.midi, lo_n.midi))
                            out.add("minor_ninth", where, [names[ku], names[kl]],
                                    f"minor 9th between {u.name} and {lo_n.name}", relaxed[ku] or relaxed[kl])
                if several and role not in UNISON_ROLES:
                    for k, j in low_doubled_tensions(parsed, i, sections, lead, prof, cfg):
                        out.add("low_tension_doubling", where, [names[k], names[j]],
                                f"{row[k].name}, the {prof.label((row[k].midi - prof.root) % 12)} of {prof.text}, doubles {names[j]} "
                                f"({row[j].name}) in the low register (below {cfg.low_tension_name})", relaxed[k])
        elif sounding:
            degrees = ["?"] * len(sounding)
            if s.get("chord") or i == 0:
                out.add("foreign_note", where, [], f"no readable chord symbol ({chords[i]!r}): harmonic checks skipped")
                out.issues[-1]["severity"] = "info"

        for name, group in groups.items():
            if role in UNISON_ROLES or techniques[name] in UNISON_ROLES:
                continue
            midis = [n.midi for _, n in group]
            pcs = [m % 12 for m in midis]
            dups = len(pcs) - len(set(pcs))
            inside = f" in the {name}" if several else ""
            excuse = relaxed[sections[name][0]]
            if len(midis) != len(set(midis)):
                out.add("doubling", where, [], f"two voices on the same note (unison){inside}", excuse)
            elif len(pcs) == 4 and dups:
                out.add("doubling", where, [], f"doubled pitch class in a 4-voice texture{inside}", excuse)
            elif len(pcs) == 5 and dups and not (dups == 1 and pcs[0] == pcs[-1]):
                out.add("doubling", where, [], f"doubling in a 5-voice texture other than the lead at the octave{inside}", excuse)

        if several and role not in UNISON_ROLES:
            for ka, kb in isolated_unisons(parsed, i, sections, cfg):
                out.add("section_unison", where, [names[ka], names[kb]],
                        f"{names[ka]} ({section_of[ka]}) and {names[kb]} ({section_of[kb]}) meet on {row[ka].name}, "
                        "an isolated unison between sections", relaxed[ka] or relaxed[kb])

        # ── approach coherence (declared roles) ──
        if role in APPROACH_ROLES:
            if not nxt or row[line] is None or nxt[line] is None:
                out.add("approach", where, [], f"declared {role} has no following slice with a lead note to resolve to")
            else:
                step = abs(nxt[line].midi - row[line].midi)
                if role == "chromatic approach" and step != 1:
                    out.add("approach", where, [names[line]], f"chromatic approach: the lead moves {step} semitones, not 1")
                elif not 1 <= step <= 2:
                    out.add("approach", where, [names[line]], f"{role}: the lead doesn't resolve by step ({step} semitones)")
                if role in ("chromatic approach", "parallel approach"):
                    for name, ks in sections.items():
                        here, there = _structure(row, ks), _structure(nxt, ks)
                        # With several sections, one may rest or drop out.
                        if here != there and not (several and (not groups[name] or all(nxt[k] is None for k in ks))):
                            out.add("approach", where, [], f"{role}: structure {here} differs from the target's {there}"
                                    + (f" in the {name}" if several else ""))
                if role == "dominant approach" and i + 1 < len(profiles) and profiles[i + 1]:
                    dom_root = (profiles[i + 1].root + 7) % 12
                    allowed = {0, 1, 2, 3, 4, 6, 7, 8, 9, 10}  # dominant 7th + tensions, no 11 / maj7
                    off = [n.name for _, n in sounding if (n.midi - dom_root) % 12 not in allowed]
                    if off:
                        out.add("approach", where, [], f"dominant approach: {off} don't belong to the dominant of the target")
                        out.issues[-1]["severity"] = "info"

        entry: dict[str, Any] = {"where": where, "chord": chords[i], "role": role}
        label = {k: d for (k, _), d in zip(sounding, degrees)}
        parts = {name: {
            "technique": techniques[name] or detect_technique([n.midi for _, n in g]),
            "voicing": " / ".join(n.name for _, n in g),
            "degrees": " / ".join(label[k] for k, _ in g if k in label),
        } for name, g in groups.items() if g or not several}
        report.append({**entry, "sections": parts} if several else {**entry, **next(iter(parts.values()))})

    # ── planing coherence: consecutive planed slices keep the structure ──
    # Chromatic planing / constant structure: identical intervals. Diatonic
    # planing: each interval may change by one semitone (the scale adapts it).
    for i in range(len(slices) - 1):
        for name, ks in sections.items():
            t1, t2 = (for_section(slices[j].get("technique"), name) for j in (i, i + 1))
            if t1 not in PLANING_TECHNIQUES or t2 not in PLANING_TECHNIQUES:
                continue
            here, there = _structure(parsed[i], ks), _structure(parsed[i + 1], ks)
            tolerance = 0 if t2 in ("chromatic planing", "constant structure") else 1
            if len(here) != len(there) or any(abs(x - y) > tolerance for x, y in zip(here, there)):
                out.add("planing", _where(slices[i + 1], i + 1), [],
                        f"{t2}: structure {there} doesn't follow {here}" + (f" in the {name}" if several else ""))

    # ── horizontal: each voice as a line ──
    for k in range(n_voices):
        ks = sections[section_of[k]]
        pos = ks.index(k)
        inner = 0 < pos < len(ks) - 1 and k != lead
        below = ks[pos + 1] if pos + 1 < len(ks) else None
        above = ks[pos - 1] if pos > 0 else None
        line = [(i, parsed[i][k]) for i in range(len(parsed))]
        for (i, a), (j, b) in zip(line, line[1:]):
            if a is None or b is None:
                continue
            where = _where(slices[j], j)
            leap = b.midi - a.midi
            iv, _ = interval_name(a.name, b.name)
            if inner and abs(leap) > cfg.inner_leap:
                out.add("leap", where, [names[k]], f"inner-voice leap {a.name}->{b.name} ({iv}, {abs(leap)} semitones)")
            elif abs(leap) > cfg.max_leap:
                out.add("leap", where, [names[k]], f"leap {a.name}->{b.name} ({iv}) larger than an octave")
            if a.midi == b.midi and a.name != b.name:
                out.add("respelling", where, [names[k]], f"same note spelled {a.name} then {b.name}: keep one spelling")
            elif iv[0] in "Ad" and iv.rstrip("0123456789") in ("A", "d", "AA", "dd") and iv not in _OK_ALTERED:
                out.add("awkward_interval", where, [names[k]],
                        f"{a.name}->{b.name} reads as a {iv}: consider respelling")
            # overlap with neighbours: moving past where the neighbour just was
            if below is not None and parsed[i][below] is not None and b.midi < parsed[i][below].midi:
                out.add("overlap", where, [names[k], names[below]],
                        f"{names[k]} moves to {b.name}, below where {names[below]} just was ({parsed[i][below].name})")
            if above is not None and parsed[i][above] is not None and b.midi > parsed[i][above].midi:
                out.add("overlap", where, [names[k], names[above]],
                        f"{names[k]} moves to {b.name}, above where {names[above]} just was ({parsed[i][above].name})")
        for (i, a), (_, b), (j, c) in zip(line, line[1:], line[2:]):
            if a is None or b is None or c is None:
                continue
            d1, d2 = b.midi - a.midi, c.midi - b.midi
            if d1 * d2 > 0 and abs(d1) > 4 and abs(d2) > 4 and abs(d1 + d2) > 12:
                out.add("contour", _where(slices[j], j), [names[k]],
                        f"two leaps the same way {a.name}->{b.name}->{c.name} ({abs(d1 + d2)} semitones)")

    errors = sum(1 for x in out.issues if x["severity"] == "error")
    warnings = sum(1 for x in out.issues if x["severity"] == "warning")
    result = {"ok": errors == 0, "errors": errors, "warnings": warnings, "lead": names[lead], "issues": out.issues, "slices": report}
    if several:
        result["sections"] = {name: [names[k] for k in ks] for name, ks in sections.items()}
    return result
