"""Fixture for the written keys (M35): concert F# major in bars 1-3, then C
major (bars 4-5) and B major (bar 6).

Trumpet (Bb) and Alto Sax (Eb) are written in Ab and Eb over concert F#, so
their notes over Dm7 (bar 2) have double flats. Bar 2 ends with an F# tied into
bar 3. Bar 4 has a written F## for the trumpet, next to E# and D#, which stay.
Tenor Sax has the preference "None" for its key: 7 sharps in bar 6. Trumpet and
Trombone have chord symbols. Writes MuseScore's own format, without tpc2, which
MuseScore then computes itself.
    python tests/fixtures/make_m35_keys.py tests/fixtures/m35_keys.mscx
"""
import sys

from musescore_bridge.pitch import name_to_tpc, pitch_to_midi_tpc

KEYS = {1: 6, 4: 0, 6: 5}
CHORDS = {1: "F#", 2: "Dm7/A", 3: "F#", 4: "B7", 6: "B"}
BARS = {1: ["F#4", "G#4", "A#4", "B4"], 2: ["G4", "A4", "Bb4", "F#4~"], 3: ["~F#4", "C#4", "D#4", "F#4"],
        4: ["E#4", "D#4", "C#4", "B4"], 5: ["Eb4", "D4", "Ab4", "G4"], 6: ["B4", "C#4", "D#4", "E4"]}
PARTS = [("Trumpet", "bb-trumpet", -1, -2, "", True), ("Alto Sax", "alto-saxophone", -5, -9, "", False),
         ("Tenor Sax", "tenor-saxophone", -8, -14, "<preferSharpFlat>none</preferSharpFlat>", False),
         ("Trombone", "trombone", 0, 0, "", True)]


def note(text):
    name = text.strip("~")
    tie = ""
    if text.endswith("~"):
        tie = ('<Spanner type="Tie"><Tie/><next><location><measures>1</measures><fractions>-3/4</fractions>'
               "</location></next></Spanner>")
    if text.startswith("~"):
        tie = ('<Spanner type="Tie"><prev><location><measures>-1</measures><fractions>3/4</fractions>'
               "</location></prev></Spanner>")
    midi, tpc = pitch_to_midi_tpc(name)
    return (f"<Chord><durationType>quarter</durationType><Note>{tie}<pitch>{midi}</pitch><tpc>{tpc}</tpc></Note></Chord>")


def harmony(text):
    root, _, bass = text.partition("/")
    quality = root.lstrip("ABCDEFG").lstrip("#b")
    root = root[:len(root) - len(quality)]
    return (f"<Harmony><harmonyInfo><name>{quality}</name><root>{name_to_tpc(root)}</root>"
            + (f"<bass>{name_to_tpc(bass)}</bass>" if bass else "") + "</harmonyInfo></Harmony>")


def measure(n, chords):
    key = f"<KeySig><concertKey>{KEYS[n]}</concertKey></KeySig>" if n in KEYS else ""
    time = "<TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig>" if n == 1 else ""
    chord = harmony(CHORDS[n]) if chords and n in CHORDS else ""
    # MuseScore adds these before a key change, but only at its first full layout.
    end = "<BarLine><subtype>double</subtype></BarLine>" if n + 1 in KEYS else ""
    return f"<Measure><voice>{key}{time}{chord}{''.join(map(note, BARS[n]))}{end}</voice></Measure>\n"


if __name__ == "__main__":
    x = ('<?xml version="1.0" encoding="UTF-8"?>\n<museScore version="4.60"><Score><Division>480</Division>'
         "<Style><concertPitch>1</concertPitch></Style>\n")
    for i, (name, ident, dia, chrom, prefer, _) in enumerate(PARTS, 1):
        x += (f'<Part id="{i}"><Staff id="{i}"><StaffType group="pitched"><name>stdNormal</name></StaffType></Staff>'
              f'{prefer}<trackName>{name}</trackName><Instrument id="{ident}"><longName>{name}</longName>'
              f"<trackName>{name}</trackName><transposeDiatonic>{dia}</transposeDiatonic>"
              f"<transposeChromatic>{chrom}</transposeChromatic></Instrument></Part>\n")
    for i, p in enumerate(PARTS, 1):
        x += f'<Staff id="{i}">' + "".join(measure(n, p[5]) for n in BARS) + "</Staff>\n"
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        f.write(x + "</Score></museScore>\n")
