"""What each pitch class is against a chord symbol: chord tone, available
tension, avoid note, or foreign. Jazz conventions, deliberately simple and
editable; the categories feed warnings, never errors (DECISIONS.md D11).

Pitch classes are semitones above the root (0-11).
"""

from dataclasses import dataclass, field

from musescore_bridge.chords import parse_chord
from musescore_bridge.pitch import PitchError, name_to_tpc

_ALTERATION_PC = {"b5": 6, "#5": 8, "b9": 1, "#9": 3, "#11": 6, "b13": 8}
_EXTENSION_PC = {9: 2, 11: 5, 13: 9}
_ADD_PC = {"2": 2, "9": 2, "b9": 1, "#9": 3, "4": 5, "11": 5, "#11": 6, "6": 9, "13": 9, "b13": 8}


def _pc(name: str) -> int:
    tpc = name_to_tpc(name)
    # tpc 14 = C; each fifth up adds 7 semitones
    return (7 * (tpc - 14)) % 12


@dataclass
class ChordProfile:
    text: str
    quality: str
    root: int  # pitch class of the root, 0 = C
    bass: int | None = None  # slash bass, semitones above the root
    tones: set[int] = field(default_factory=set)
    basic: set[int] = field(default_factory=set)  # root, 3rd/sus, 5th, 7th/6th: no extensions
    tensions: set[int] = field(default_factory=set)
    avoid: set[int] = field(default_factory=set)
    dominant: bool = False
    sus: str | None = None
    seventh: str | None = None
    check_harmony: bool = True

    def category(self, rel: int) -> str:
        """'tone', 'tension', 'avoid' or 'foreign' for a pc relative to the root."""
        if not self.check_harmony:
            return "tone"
        if rel in self.tones:
            return "tone"
        if rel in self.avoid:
            return "avoid"
        if rel in self.tensions:
            return "tension"
        return "foreign"

    def label(self, rel: int) -> str:
        """Degree label for reports: R, 3, b7, 9, #11, 13, ..."""
        q = self.quality
        if rel == 3:
            return "m3" if q in ("minor", "minor-major", "half-diminished", "diminished") else "#9"
        if rel == 4:
            return "3"
        if rel == 5:
            return "4" if self.sus == "4" else "11"
        if rel == 6:
            return "b5" if q in ("half-diminished", "diminished") else "#11"
        if rel == 8:
            return "#5" if q in ("augmented", "augmented-dominant") else "b13"
        if rel == 9:
            if q == "diminished" and self.seventh == "dim7":
                return "bb7"
            return "6" if self.seventh == "6" else "13"
        return {0: "R", 1: "b9", 2: "9", 7: "5", 10: "b7", 11: "maj7"}[rel]


def chord_profile(text: str | None) -> ChordProfile | None:
    """Profile of a chord symbol, or None if missing/unparseable."""
    if not text:
        return None
    p = parse_chord(text)
    if "parse_error" in p or p.get("no_chord"):
        return None
    try:
        root = _pc(p["root"])
        bass = _pc(p["bass"]) if p.get("bass") else None
    except PitchError:
        return None

    q, seventh, sus = p["quality"], p["seventh"], p["sus"]
    prof = ChordProfile(text=text, quality=q, root=root, sus=sus, seventh=seventh)

    if q == "power":
        prof.tones, prof.check_harmony = {0, 7}, False
    elif q == "major":
        prof.tones = {0, 4, 7} | ({11} if seventh == "maj7" else set()) | ({9} if seventh == "6" else set())
        prof.tensions = {2, 6, 9}
        prof.avoid = {5}
    elif q == "dominant":
        prof.dominant = True
        prof.tones = {0, 4, 7, 10}
        prof.tensions = {1, 2, 3, 6, 8, 9}
        prof.avoid = {5}
    elif q == "augmented-dominant":
        prof.dominant = True
        prof.tones = {0, 4, 8, 10}
        prof.tensions = {1, 2, 3, 6}
        prof.avoid = {5}
    elif q == "augmented":
        prof.tones = {0, 4, 8} | ({11} if seventh == "maj7" else set())
        prof.tensions = {2, 6}
    elif q == "minor":
        prof.tones = {0, 3, 7} | ({10} if seventh == "7" else set()) | ({9} if seventh == "6" else set())
        prof.tensions = {2, 5} | ({9} if seventh == "7" else set())  # 13 on m7 (dorian)
        prof.avoid = {1, 8}
    elif q == "minor-major":
        prof.tones = {0, 3, 7, 11}
        prof.tensions = {2, 5, 9}
        prof.avoid = {1, 8}
    elif q == "half-diminished":
        prof.tones = {0, 3, 6, 10}
        prof.tensions = {2, 5, 8}
        prof.avoid = {1}
    elif q == "diminished":
        prof.tones = {0, 3, 6} | ({9} if seventh == "dim7" else set())
        prof.tensions = {2, 5, 8, 11}  # a whole step above each chord tone
    else:
        prof.tones, prof.check_harmony = {0}, False

    if sus:
        # The suspension replaces the 3rd, which becomes the note to avoid.
        sus_pc = 5 if sus == "4" else 2
        prof.tones = (prof.tones - {3, 4}) | {sus_pc}
        prof.avoid = (prof.avoid - {5}) | {4}
        prof.tensions -= {sus_pc}

    prof.basic = set(prof.tones)
    alts = set(p.get("alterations") or [])
    if p.get("alt"):
        prof.tensions = {1, 3, 6, 8}
        prof.tones.discard(7)
    for a in alts:
        prof.tones.add(_ALTERATION_PC[a])
    if alts & {"b9", "#9"}:
        prof.tensions.discard(2)  # natural 9 clashes with an altered 9
    if alts & {"b13", "#5"}:
        prof.tensions.discard(9)
    if "b5" in alts:
        prof.tones.discard(7)
    for e in p.get("extensions") or []:
        pc = _EXTENSION_PC[e]
        if e == 9 and alts & {"b9", "#9"}:
            continue
        if e == 13 and alts & {"b13"}:
            continue
        if e == 11 and not (q in ("minor", "minor-major", "half-diminished") or sus):
            continue  # "G11" style symbols: don't legitimise a natural 11 over a 3rd
        prof.tones.add(pc)
    for a in p.get("add") or []:
        if a in _ADD_PC:
            prof.tones.add(_ADD_PC[a])
    if bass is not None:
        prof.bass = (bass - root) % 12
        prof.tones.add(prof.bass)
    prof.avoid -= prof.tones
    prof.tensions -= prof.tones
    return prof
