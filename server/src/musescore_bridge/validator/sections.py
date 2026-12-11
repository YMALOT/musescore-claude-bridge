"""Several sections in one proposal (M20, DECISIONS.md D34): who belongs to
which section, who has the lead, and the checks between sections.

Voices are indexes into the proposal's `voices`; a row is the parsed pitches
of one slice, None for a rest.
"""

from typing import Any

from musescore_bridge.validator.config import Config
from musescore_bridge.validator.harmony import ChordProfile

# A family needs this many voices to count as a section of its own when the
# proposal names none: a trumpet, an alto and a trombone are one voicing.
AUTO_SECTION_VOICES = 3
DYNAMICS = ["pppp", "ppp", "pp", "p", "mp", "mf", "f", "ff", "fff", "ffff"]


def assign_sections(voices: list[dict], cfg: Config) -> dict[str, list[int]]:
    """Section name -> voice indexes, in the order given. One section unless
    voices carry `section`, or two families have enough voices each."""
    family = [(cfg.ranges.get(v.get("instrument")) or {}).get("section") or "others" for v in voices]
    if not any(v.get("section") for v in voices):
        big = [f for f in set(family) if f != "others" and family.count(f) >= AUTO_SECTION_VOICES]
        if len(big) < 2:
            return {"all": list(range(len(voices)))}
    out: dict[str, list[int]] = {}
    for k, v in enumerate(voices):
        out.setdefault(str(v.get("section") or family[k]), []).append(k)
    return out


def find_lead(voices: list[dict], names: list[str], sections: dict[str, list[int]], lead: Any, cfg: Config) -> int | None:
    """The voice named by `lead`, else the lead trumpet, else the top trumpet
    (several sections), else the first voice. None for an unknown name."""
    if lead is not None:
        return names.index(lead) if lead in names else None
    for k, v in enumerate(voices):
        if v.get("instrument") == "lead_trumpet":
            return k
    if len(sections) > 1:
        for k, v in enumerate(voices):
            if (cfg.ranges.get(v.get("instrument")) or {}).get("section") == "trumpets":
                return k
    return 0


def for_section(value: Any, section: str) -> str | None:
    """`technique` and `dynamic` are one value for all, or {section: value}."""
    if isinstance(value, dict):
        value = value.get(section)
    return str(value or "").strip().lower() or None


def is_line_doubled(parsed: list[list], i: int, a: int, b: int, min_slices: int, octaves: bool) -> bool:
    """Do voices a and b double each other around slice i? For `min_slices`
    slices in a row, or all the slices they share; and the line must move: a
    note held over several slices is still one note."""
    def same(row: list) -> bool:
        x, y = row[a], row[b]  # both sound in the shared slices
        return (x.midi - y.midi) % 12 == 0 if octaves else x.midi == y.midi

    shared = [j for j, row in enumerate(parsed) if row[a] is not None and row[b] is not None]
    at = shared.index(i)
    lo = hi = at
    while lo > 0 and same(parsed[shared[lo - 1]]):
        lo -= 1
    while hi + 1 < len(shared) and same(parsed[shared[hi + 1]]):
        hi += 1
    run = shared[lo:hi + 1]
    moves = len({parsed[j][a].midi for j in run}) > 1
    return moves and (len(run) >= min_slices or len(run) == len(shared))


def doubled_sections(parsed: list[list], i: int, sections: dict[str, list[int]], cfg: Config) -> set[str]:
    """Sections doubled on purpose: most of their notes are also played, at
    the same pitch, by the rest of the band, in slice i or over the whole
    proposal. A lone voice is a line, not a section."""
    out = set()
    for name, ks in sections.items():
        def count(rows: list[list]) -> tuple[int, int]:
            notes = [(row[k].midi, {n.midi for j, n in enumerate(row) if n is not None and j not in ks})
                     for row in rows for k in ks if row[k] is not None]
            return sum(midi in others for midi, others in notes), len(notes)

        for doubled, total in (count([parsed[i]]), count(parsed)):
            if len(ks) > 1 and total > 1 and doubled / total > cfg.doubled_section_share:
                out.add(name)
    return out


def isolated_unisons(parsed: list[list], i: int, sections: dict[str, list[int]], cfg: Config) -> list[tuple[int, int]]:
    """Pairs of voices of two sections on the same note by accident: not a
    doubled line, not a section doubled on purpose, not the bottom voices of
    two sections (bari and bass trombone on the bass note)."""
    row = parsed[i]
    on_purpose = doubled_sections(parsed, i, sections, cfg)
    groups = [[k for k in ks if row[k] is not None] for name, ks in sections.items() if name not in on_purpose]
    bottom = {min(g, key=lambda k: row[k].midi) for g in groups if len(g) > 1}
    return [(a, b) for x, first in enumerate(groups) for second in groups[x + 1:] for a in first for b in second
            if row[a].midi == row[b].midi and not {a, b} <= bottom
            and not is_line_doubled(parsed, i, a, b, cfg.doubled_line_slices, octaves=False)]


def above_lead(row: list, lead: int) -> list[int]:
    """Voices higher than the lead, except those on the melody an octave up."""
    if row[lead] is None:
        return []
    return [k for k, n in enumerate(row) if n is not None and n.midi > row[lead].midi and (n.midi - row[lead].midi) % 12]


def is_softer(dynamic: Any, section: str, lead_section: str) -> bool:
    """Is the section marked softer than the lead's? Only known with a dynamic per section."""
    a, b = for_section(dynamic, section), for_section(dynamic, lead_section)
    return a in DYNAMICS and b in DYNAMICS and DYNAMICS.index(a) < DYNAMICS.index(b)


def low_doubled_tensions(parsed: list[list], i: int, sections: dict[str, list[int]], lead: int, prof: ChordProfile,
                         cfg: Config) -> list[tuple[int, int]]:
    """(low voice, voice it doubles) for tensions doubled in octaves between
    sections with the lower note in the low register. The register is what
    matters: half steps and doublings higher up are normal."""
    row = parsed[i]
    section_of = {k: name for name, ks in sections.items() for k in ks}
    out = []
    for k, n in enumerate(row):
        if n is None or n.midi >= cfg.low_tension_below:
            continue
        rel = (n.midi - prof.root) % 12
        if rel in prof.basic or rel == prof.bass or prof.category(rel) not in ("tone", "tension"):
            continue
        above = [j for j, m in enumerate(row) if m is not None and section_of[j] != section_of[k]
                 and m.midi > n.midi and (m.midi - n.midi) % 12 == 0]
        if not above:
            continue
        # A voice following the lead, or the top of its own section, in
        # octaves (bari under alto 1) is a doubled line.
        tops = {lead, sections[section_of[k]][0]} - {k}
        if any(row[t] is not None and (row[t].midi - n.midi) % 12 == 0
               and is_line_doubled(parsed, i, t, k, cfg.doubled_line_slices, octaves=True) for t in tops):
            continue
        out.append((k, above[0]))
    return out
