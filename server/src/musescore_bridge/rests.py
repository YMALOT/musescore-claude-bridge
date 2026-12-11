"""How the rests inside a bar are written (M18, DECISIONS.md D21).

The arranger's rule: rests are grouped by beat or by several beats. A rest that
starts off the beat stops at the next beat, so an eighth note is never
followed by a half rest, nor a sixteenth by a quarter rest. After an eighth
on beat 1: eighth rest, then quarter + half (written here) or dotted half
(accepted). Two beats of rest are a half rest on the first or last two beats
of the bar; on beats 2-3 of a 4-beat bar they stay two quarter rests (a half
rest there is accepted in bars of 5 beats or more). In 3/4 both spellings
are accepted. A silent bar is one full-measure rest.

Positions and lengths are fractions of a whole note, counted from the
barline. The beat is the quarter in x/2 and x/4, the dotted quarter in 6/8,
9/8 and 12/8 (and 3/8). Other meters (5/8, 7/8) have no single beat: None.
"""

from fractions import Fraction

QUARTER, HALF = Fraction(1, 4), Fraction(1, 2)
SHORTEST = Fraction(1, 128)


def beat_of(timesig: dict | None) -> Fraction | None:
    if not timesig:
        return None
    n, d = timesig["n"], timesig["d"]
    if d in (1, 2, 4):
        return QUARTER
    if d in (8, 16) and n % 3 == 0:
        return Fraction(3, d)
    return None


def pickup_shift(measure: dict, length: Fraction) -> Fraction:
    """Where an opening pickup bar starts inside a full bar (it ends on the barline)."""
    ts = measure.get("timesig")
    return max(Fraction(0), Fraction(ts["n"], ts["d"]) - length) if ts and measure["number"] == 0 else Fraction(0)


def largest_first(length: Fraction) -> list[Fraction]:
    """Note values that add up to `length`, whole down to 1/128; ValueError if they can't."""
    out, value = [], Fraction(1)
    while length > 0:
        while value > length:
            value /= 2
            if value < SHORTEST:
                raise ValueError(f"gap of {length} can't be filled with rests")
        out.append(value)
        length -= value
    return out


def spell(start: Fraction, end: Fraction, bar: Fraction, timesig: dict | None) -> list[Fraction]:
    """The rests to write from start to end inside one bar."""
    beat = beat_of(timesig)
    if beat is None or (start == 0 and end == bar):
        return largest_first(end - start)
    if beat != QUARTER:
        return _by_beat(start, end, beat)
    out, pos = [], start
    while pos < end:
        left = end - pos
        if left >= HALF and _half_fits(pos, bar):
            value = HALF
        else:
            value = QUARTER
            while value > left or pos % value:
                value /= 2
                if value < SHORTEST:
                    return largest_first(end - start)  # not on the 1/128 grid (next to a tuplet)
        out.append(value)
        pos += value
    return out


def _half_fits(pos: Fraction, bar: Fraction) -> bool:
    """Whether a half rest at `pos` is one of the bar's pairs of beats."""
    if bar % HALF == 0:
        return pos % HALF == 0
    # 5/4, 7/4: pairs from the start, and the last two beats. 3/4: quarter rests.
    return bar > 1 and (pos == bar - HALF or (pos % HALF == 0 and pos + HALF <= bar - HALF))


def _by_beat(start: Fraction, end: Fraction, beat: Fraction) -> list[Fraction]:
    """Compound meters: never across a beat; a whole beat is one dotted rest."""
    out, pos = [], start
    while pos < end:
        stop = min(end, (pos // beat + 1) * beat)
        if stop - pos == beat:
            out.append(beat)
        else:
            part = largest_first(stop - pos)
            out += part if pos % beat == 0 else part[::-1]
        pos = stop
    return out


def problem(rests: list[tuple[Fraction, Fraction]], bar: Fraction, timesig: dict | None) -> str | None:
    """What is wrong with a run of consecutive rests [(position, length)], if anything."""
    beat = beat_of(timesig)
    if not beat or not rests:
        return None
    for pos, length in rests:
        if pos % beat and pos + length > (pos // beat + 1) * beat:
            return f"a {name(length)} rest starts off the beat and runs past the next one"
        if pos % beat == 0 and length > beat and length % beat:
            return f"a {name(length)} rest ends in the middle of a beat"
        if beat == QUARTER and bar == 1 and (pos, length) == (QUARTER, HALF):
            return "a half rest covers beats 2 and 3"
    start, end = rests[0][0], rests[-1][0] + rests[-1][1]
    if len(rests) > len(spell(start, end, bar, timesig)):
        return "more rests than needed"
    return None


def name(length: Fraction) -> str:
    names = {1: "whole", 2: "half", 4: "quarter", 8: "eighth", 16: "sixteenth", 32: "32nd", 64: "64th", 128: "128th"}
    if length.numerator == 1 and length.denominator in names:
        return names[length.denominator]
    if length.numerator == 3 and length.denominator // 2 in names:
        return "dotted " + names[length.denominator // 2]
    return str(length)
