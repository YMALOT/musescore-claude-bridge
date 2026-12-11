"""Generate tests/fixtures/m1_read.musicxml, the M1 reading test score.

Everything below is written in CONCERT pitch; music21 writes the transposing
parts (trumpet in Bb, alto sax in Eb) at written pitch in the MusicXML.
The expected concert-pitch reading of this score is in m1_read_expected.json,
also produced by this script, so the two never drift apart.

Run from the repo root:
    server\\.venv\\Scripts\\python tests\\fixtures\\make_m1_read.py
"""

import json
from fractions import Fraction
from pathlib import Path

from music21 import chord, clef, duration, harmony, instrument, key, layout, meter, metadata, note, stream, tempo
from music21 import tie as m21tie

HERE = Path(__file__).parent


def n(name, ql, tie=None):
    x = note.Note(name, quarterLength=ql)
    if tie:
        x.tie = m21tie.Tie(tie)
    return x


def r(ql):
    return note.Rest(quarterLength=ql)


def triplet_eighths(names):
    out = []
    for name in names:
        x = note.Note(name)
        x.duration = duration.Duration(0.5)
        x.duration.appendTuplet(duration.Tuplet(3, 2, "eighth"))
        out.append(x)
    return out


def cs(text, offset):
    """Chord symbol as a jazz musician writes it; music21 wants '-' for flat roots."""
    figure = text[0] + text[1:].replace("b", "-", 1) if len(text) > 1 and text[1] == "b" else text
    h = harmony.ChordSymbol(figure)
    h.writeAsChord = False
    h.jazzText = text
    return offset, h


# Measures: pickup (number 0, 1 beat) then 1..6.
# m1-4: 4/4 concert F major; m5: key change to concert Bb major; m6: 3/4.
TRUMPET = {  # concert pitch
    0: [n("C5", 0.5), n("D5", 0.5)],
    1: [n("F5", 1.5), n("E5", 0.5), n("D5", 2)],
    2: [n("C5", 1)] + triplet_eighths(["B-4", "A4", "G4"]) + [n("F4", 2)],
    3: [r(2), n("A-4", 2, "start")],
    4: [n("A-4", 2, "stop"), r(2)],
    5: [n("D5", 1), n("E-5", 1), n("F5", 2)],
    6: [n("D5", 3)],
}
CHORDS = {  # on the trumpet staff, (offset in quarters, figure)
    1: [cs("Gm7", 0), cs("C7", 2)],
    2: [cs("Fmaj7", 0)],
    3: [cs("Bbm7", 0), cs("Eb7", 2)],
    4: [cs("Abmaj7", 0)],
    5: [cs("Cm7", 0), cs("F7b9", 2)],
    6: [cs("Bbmaj7#11", 0)],
}
# Same chord symbols on the piano (non-transposing) staff.
CHORD_TEXTS = {m: [(off, h.jazzText) for off, h in lst] for m, lst in CHORDS.items()}

ALTO = {  # concert pitch; spelling checks: F#4 vs Gb4, Cb5
    0: [r(1)],
    1: [n("B-4", 2), n("F#4", 2)],
    2: [n("G-4", 2), n("C-5", 2)],
    3: [n("D-5", 4)],
    4: [n("C5", 4)],
    5: [n("B-4", 4)],
    6: [n("A4", 3)],
}


def piano_rh(m):
    """Two voices: voice 1 chords, voice 2 a moving line."""
    v1 = {
        0: [r(1)],
        1: [chord.Chord(["F4", "A4", "C5"], quarterLength=2), chord.Chord(["E4", "G4", "B-4"], quarterLength=2)],
        2: [chord.Chord(["F4", "A4", "C5", "E5"], quarterLength=4)],
        3: [chord.Chord(["D-4", "F4", "A-4"], quarterLength=4)],
        4: [chord.Chord(["C4", "E-4", "G4"], quarterLength=4)],
        5: [chord.Chord(["E-4", "G4", "B-4"], quarterLength=4)],
        6: [chord.Chord(["D4", "F4", "A4"], quarterLength=3)],
    }[m]
    v2 = {
        0: [r(1)],
        1: [n("D4", 1), n("C4", 1), n("B-3", 2)],
        2: [n("A3", 4)],
        3: [r(4)],
        4: [r(4)],
        5: [r(4)],
        6: [r(3)],
    }[m]
    return v1, v2


BASS = {  # piano left hand, concert
    0: [r(1)],
    1: [n("G2", 2), n("C3", 2)],
    2: [n("F2", 4)],
    3: [n("B-2", 2), n("E-2", 2)],
    4: [n("A-2", 4)],
    5: [n("C3", 2), n("F2", 2)],
    6: [n("B-2", 3)],
}

TIMESIG = {0: (4, 4), 6: (3, 4)}  # the pickup is a short 4/4 measure
KEYS = {0: -1, 5: -2}  # concert fifths
TEMPO = (160, "Medium Swing")


def build_part(name, inst, content, chords=None, clef_obj=None):
    p = stream.Part()
    p.partName = name
    p.insert(0, inst)
    for m_no in range(0, 7):
        m = stream.Measure(number=m_no)
        if m_no == 0 and clef_obj:
            m.insert(0, clef_obj)
        if m_no in TIMESIG:
            m.insert(0, meter.TimeSignature("%d/%d" % TIMESIG[m_no]))
        if m_no in KEYS:
            m.insert(0, key.KeySignature(KEYS[m_no]))
        if m_no == 1 and name == "Trumpet in Bb":
            m.insert(0, tempo.MetronomeMark(text=TEMPO[1], number=TEMPO[0], referent=1.0))
        for el in content[m_no]:
            m.append(el)
        for off, h in (chords or {}).get(m_no, []):
            m.insert(off, h)
        if m_no == 0:
            m.padAsAnacrusis()  # a method: marks the measure short instead of padding it with rests
        p.append(m)
    return p


def build_piano():
    rh, lh = stream.PartStaff(), stream.PartStaff()
    rh.partName = "Piano"
    rh.insert(0, instrument.Piano())
    for m_no in range(0, 7):
        mr, ml = stream.Measure(number=m_no), stream.Measure(number=m_no)
        if m_no == 0:
            ml.insert(0, clef.BassClef())
            mr.insert(0, clef.TrebleClef())
        if m_no in TIMESIG:
            for mm in (mr, ml):
                mm.insert(0, meter.TimeSignature("%d/%d" % TIMESIG[m_no]))
        if m_no in KEYS:
            for mm in (mr, ml):
                mm.insert(0, key.KeySignature(KEYS[m_no]))
        v1, v2 = piano_rh(m_no)
        s1, s2 = stream.Voice(id="1"), stream.Voice(id="2")
        for el in v1:
            s1.append(el)
        for el in v2:
            s2.append(el)
        mr.insert(0, s1)
        mr.insert(0, s2)
        for off, text in CHORD_TEXTS.get(m_no, []):
            mr.insert(off, cs(text, off)[1])
        for el in BASS[m_no]:
            ml.append(el)
        if m_no == 0:
            mr.padAsAnacrusis()
            ml.padAsAnacrusis()
        rh.append(mr)
        lh.append(ml)
    return rh, lh


def expected():
    """Concert-pitch reading expected from the bridge, per staff and voice."""

    def events(content_by_measure, voice=1):
        out = []
        for m_no in range(0, 7):
            offset = Fraction(0)
            for el in content_by_measure[m_no]:
                ql = Fraction(el.duration.quarterLength).limit_denominator(64)
                if el.isRest:
                    pitches = []
                elif el.isChord:
                    pitches = [p.nameWithOctave.replace("-", "b") for p in sorted(el.pitches, key=lambda p: -p.ps)]
                else:
                    pitches = [el.pitch.nameWithOctave.replace("-", "b")]
                ev = {"measure": m_no, "offset": str(offset / 4), "pitches": pitches, "voice": voice}
                if el.duration.tuplets:
                    t = el.duration.tuplets[0]
                    ev["tuplet"] = f"{t.numberNotesActual}:{t.numberNotesNormal}"
                if getattr(el, "tie", None) is not None and el.tie.type in ("stop", "continue"):
                    ev["tied_from_previous"] = True
                out.append(ev)
                offset += ql
        return out

    rh = {m: piano_rh(m) for m in range(0, 7)}
    return {
        "staves": [
            {"index": 0, "name": "Trumpet in Bb", "transposition_semitones": -2},
            {"index": 1, "name": "Alto Saxophone", "transposition_semitones": -9},
            {"index": 2, "name": "Piano (treble)", "transposition_semitones": 0},
            {"index": 3, "name": "Piano (bass)", "transposition_semitones": 0},
        ],
        "key_signatures": [{"measure": 0, "concert_fifths": -1}, {"measure": 5, "concert_fifths": -2}],
        "time_signatures": [{"measure": 0, "time": "4/4"}, {"measure": 6, "time": "3/4"}],
        "tempo": {"measure": 1, "bpm": TEMPO[0], "text": TEMPO[1]},
        "chord_symbols": [
            {"measure": m, "offset": str(Fraction(off) / 4), "text": h.jazzText, "staves": [0, 2]}
            for m, lst in CHORDS.items() for off, h in lst
        ],
        "events": {
            "0": events(TRUMPET),
            "1": events(ALTO),
            "2": events({m: rh[m][0] for m in rh}, 1) + events({m: rh[m][1] for m in rh}, 2),
            "3": events(BASS),
        },
    }


def main():
    s = stream.Score()
    s.metadata = metadata.Metadata(title="M1 read test")
    s.insert(0, build_part("Trumpet in Bb", instrument.Trumpet(), TRUMPET, CHORDS))
    s.insert(0, build_part("Alto Saxophone", instrument.AltoSaxophone(), ALTO))
    rh, lh = build_piano()
    s.insert(0, rh)
    s.insert(0, lh)
    s.insert(0, layout.StaffGroup([rh, lh], name="Piano", symbol="brace"))
    s.atSoundingPitch = True
    out = HERE / "m1_read.musicxml"
    s.write("musicxml", fp=out)
    # music21 writes the pickup as a regular measure; mark it implicit so
    # MuseScore excludes it from the measure count, like a real anacrusis.
    xml = out.read_text(encoding="utf-8")
    xml = xml.replace('<measure implicit="no" number="0">', '<measure implicit="yes" number="0">')
    out.write_text(xml, encoding="utf-8")
    (HERE / "m1_read_expected.json").write_text(json.dumps(expected(), indent=1), encoding="utf-8")
    print("wrote", HERE / "m1_read.musicxml")


if __name__ == "__main__":
    main()
