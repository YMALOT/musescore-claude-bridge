"""Generate tests/fixtures/m5_e2e.musicxml, the M5 end-to-end test score.

4 trumpets in Bb. Trumpet 1 has a 4-bar lead over a ii-V-I-VI in concert
Bb major (Cm7 | F7 | Bbmaj7 | G7b9); trumpets 2-4 are empty, to be
harmonized in drop 2 through the bridge. Written here in CONCERT pitch;
music21 writes the trumpet parts at written pitch.

The lead (concert): m.1 D5 Eb5 F5 | m.2 Eb5. D5 C5 | m.3 D5 C5 C#5 | m.4 D5
- C#5 at the end of m.3 is a non-chord tone over Bbmaj7: a chromatic
  approach to the D5 of m.4.

Run from the repo root:
    server\\.venv\\Scripts\\python tests\\fixtures\\make_m5_e2e.py
"""

from pathlib import Path

from music21 import harmony, instrument, key, metadata, meter, note, stream, tempo

HERE = Path(__file__).parent

LEAD = {  # concert pitch, quarter lengths
    1: [("D5", 1), ("E-5", 1), ("F5", 2)],
    2: [("E-5", 1.5), ("D5", 0.5), ("C5", 2)],
    3: [("D5", 2), ("C5", 1), ("C#5", 1)],
    4: [("D5", 4)],
}
CHORDS = {1: "Cm7", 2: "F7", 3: "Bbmaj7", 4: "G7b9"}
M21_FIGURE = {"Cm7": "Cm7", "F7": "F7", "Bbmaj7": "B-maj7", "G7b9": "G7b9"}


def trumpet(n):
    t = instrument.Trumpet()
    t.partName = f"Trumpet in Bb {n}"
    return t


def build_part(n):
    p = stream.Part()
    p.partName = f"Trumpet in Bb {n}"
    p.insert(0, trumpet(n))
    for m_no in range(1, 5):
        m = stream.Measure(number=m_no)
        if m_no == 1:
            m.insert(0, meter.TimeSignature("4/4"))
            m.insert(0, key.KeySignature(-2))
            if n == 1:
                m.insert(0, tempo.MetronomeMark(number=120, referent=1.0))
        if n == 1:
            for name, ql in LEAD[m_no]:
                m.append(note.Note(name, quarterLength=ql))
            h = harmony.ChordSymbol(M21_FIGURE[CHORDS[m_no]])
            h.writeAsChord = False
            m.insert(0, h)
        else:
            m.append(note.Rest(quarterLength=4))
        p.append(m)
    return p


def main():
    s = stream.Score()
    s.metadata = metadata.Metadata(title="M5 end-to-end")
    for n in range(1, 5):
        s.insert(0, build_part(n))
    s.atSoundingPitch = True
    out = HERE / "m5_e2e.musicxml"
    s.write("musicxml", fp=out)
    print("wrote", out)


if __name__ == "__main__":
    main()
