"""Spelled pitch names <-> MuseScore MIDI pitch + TPC (tonal pitch class).

TPC numbers pitch classes along the line of fifths, as in MuseScore
(src/engraving/dom/pitchspelling.h): Fbb = -1, Cbb = 0, ..., C = 14, G = 15,
..., B## = 33. So tpc = 14 + (fifths from C), and each sharp adds 7.
"""

import re

TPC_MIN = -1
TPC_MAX = 33

# Letters in line-of-fifths order, starting at F (tpc 13 = F natural).
_FIFTHS_ORDER = "FCGDAEB"
_LETTER_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_ACCIDENTALS = {"bb": -2, "b": -1, "": 0, "#": 1, "##": 2, "x": 2}
_ACCIDENTAL_TEXT = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}

_PITCH_RE = re.compile(r"^([A-Ga-g])(bb|b|##|#|x|♭♭|♭|♯♯|♯|𝄫|𝄪)?(-?\d+)$")
_NAME_RE = re.compile(r"^([A-Ga-g])(bb|b|##|#|x|♭♭|♭|♯♯|♯|𝄫|𝄪)?$")
_UNICODE = {"♭♭": "bb", "♭": "b", "♯♯": "##", "♯": "#", "𝄫": "bb", "𝄪": "##"}


class PitchError(ValueError):
    pass


def _norm_acc(acc: str | None) -> int:
    acc = acc or ""
    acc = _UNICODE.get(acc, acc)
    return _ACCIDENTALS[acc]


def tpc_to_step_alter(tpc: int) -> tuple[str, int]:
    """TPC -> (letter, alteration in semitones)."""
    if not TPC_MIN <= tpc <= TPC_MAX:
        raise PitchError(f"TPC out of range: {tpc}")
    return _FIFTHS_ORDER[(tpc + 1) % 7], (tpc + 1) // 7 - 2


def step_alter_to_tpc(letter: str, alter: int) -> int:
    tpc = _FIFTHS_ORDER.index(letter.upper()) - 1 + 7 * (alter + 2)
    if not TPC_MIN <= tpc <= TPC_MAX:
        raise PitchError(f"Unsupported alteration {alter} on {letter}")
    return tpc


def tpc_to_name(tpc: int) -> str:
    """TPC -> pitch-class name, e.g. 12 -> 'Bb'."""
    letter, alter = tpc_to_step_alter(tpc)
    return letter + _ACCIDENTAL_TEXT[alter]


def name_to_tpc(name: str) -> int:
    """Pitch-class name -> TPC, e.g. 'Bb' -> 12. Accepts ♭/♯."""
    m = _NAME_RE.match(name.strip())
    if not m:
        raise PitchError(f"Not a pitch-class name: {name!r}")
    return step_alter_to_tpc(m.group(1), _norm_acc(m.group(2)))


def midi_tpc_to_pitch(midi: int, tpc: int) -> str:
    """MIDI pitch + TPC -> scientific pitch name, e.g. (70, 12) -> 'Bb4'.

    The octave belongs to the letter: Cb4 is MIDI 59, B#3 is MIDI 60.
    """
    letter, alter = tpc_to_step_alter(tpc)
    base = midi - alter - _LETTER_SEMITONES[letter]
    if base % 12 != 0:
        raise PitchError(f"MIDI {midi} is not spelled {tpc_to_name(tpc)}")
    return f"{letter}{_ACCIDENTAL_TEXT[alter]}{base // 12 - 1}"


def pitch_to_midi_tpc(pitch: str) -> tuple[int, int]:
    """Scientific pitch name -> (MIDI, TPC), e.g. 'Bb4' -> (70, 12)."""
    m = _PITCH_RE.match(pitch.strip())
    if not m:
        raise PitchError(f"Not a pitch like 'Bb4': {pitch!r}")
    letter = m.group(1).upper()
    alter = _norm_acc(m.group(2))
    octave = int(m.group(3))
    midi = (octave + 1) * 12 + _LETTER_SEMITONES[letter] + alter
    if not 0 <= midi <= 127:
        raise PitchError(f"Pitch out of MIDI range: {pitch!r}")
    return midi, step_alter_to_tpc(letter, alter)


def spelled(pitch: str) -> tuple[str, int, int, int]:
    """'Bb4' -> (letter 'B', alteration -1, octave 4, MIDI 70)."""
    m = _PITCH_RE.match(pitch.strip())
    if not m:
        raise PitchError(f"Not a pitch like 'Bb4': {pitch!r}")
    midi, _ = pitch_to_midi_tpc(pitch)
    return m.group(1).upper(), _norm_acc(m.group(2)), int(m.group(3)), midi


_STEP_SEMITONES = [0, 2, 4, 5, 7, 9, 11]
_PERFECT_STEPS = {0, 3, 4}  # unison, 4th, 5th (0-based diatonic steps)


def interval_name(lower: str, upper: str) -> tuple[str, int]:
    """Spelled interval from `lower` to `upper` (either direction).

    Returns (name, semitones), e.g. ('M3', 4), ('d4', 4), ('A1', 1), ('P8', 12).
    Names: P/M/m/A/d + size (compound sizes kept: 'M9', 'P11').
    """
    l_letter, _, l_oct, l_midi = spelled(lower)
    u_letter, _, u_oct, u_midi = spelled(upper)
    letters = "CDEFGAB"
    steps = (u_oct * 7 + letters.index(u_letter)) - (l_oct * 7 + letters.index(l_letter))
    semis = u_midi - l_midi
    if steps < 0 or (steps == 0 and semis < 0):
        steps, semis = -steps, -semis
    simple = steps % 7
    expected = _STEP_SEMITONES[simple] + 12 * (steps // 7)
    diff = semis - expected
    if simple in _PERFECT_STEPS:
        quality = {0: "P", 1: "A", -1: "d", 2: "AA", -2: "dd"}.get(diff, "?")
    else:
        quality = {0: "M", -1: "m", 1: "A", -2: "d", 2: "AA", -3: "dd"}.get(diff, "?")
    return f"{quality}{steps + 1}", semis


def transpose_tpc(tpc: int, diatonic: int, chromatic: int) -> int:
    """Transpose a TPC by an interval (diatonic steps, semitones).

    One diatonic step + c semitones moves 7c - 12d fifths: e.g. a major
    second (1, 2) is +2 fifths, a minor second (1, 1) is -5.
    """
    return tpc + 7 * chromatic - 12 * diatonic
