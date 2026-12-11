"""Fixture for the part layout fixes (M19): 113 bars of 4/4, several pages.

Sections: A 8, B 9, C 32 (trombone chorus), D 32, E 32. Trumpet plays with a
few rests; trombone has "Tb chorus" in slashes over C; piano (two staves) has
slashes and chord symbols (two in bars 3 and 52); drums have one written bar per section, then
measure repeats (E: two written bars, then 2-bar repeats). Writes MusicXML; m19_parts.mscz is that file converted by
MuseScore 4.7.7, as for make_m18_parts.py.
    python tests/fixtures/make_m19_parts.py out.musicxml
"""
import sys

SECTIONS = [("A", 1, 8), ("B", 9, 9), ("C", 18, 32), ("D", 50, 32), ("E", 82, 32)]
LAST = 113
TWO_CHORDS = (3, 52)
START = {s: n for n, s, _ in SECTIONS}
ENDS = {s + k - 1 for _, s, k in SECTIONS}


def rest(staff=1, voice=1):
    return f'<note><rest measure="yes"/><duration>8</duration><voice>{voice}</voice><staff>{staff}</staff></note>'


def notes(count, step="B", octave=4, staff=1, slash=False):
    """count notes, quarters or eighths (4 and 8 fill a bar)."""
    typ, length = ("eighth", 1) if count == 8 else ("quarter", 2)
    head = "<notehead>slash</notehead>" if slash else ""
    one = (f"<note><pitch><step>{step}</step><octave>{octave}</octave></pitch><duration>{length}</duration>"
           f"<voice>1</voice><type>{typ}</type>{head}<staff>{staff}</staff></note>")
    return one * count


def harmony(n):
    return f'<harmony><root><root-step>{"CFDG"[n % 4]}</root-step></root><kind>dominant</kind></harmony>'


def direction(tag, text):
    return f'<direction placement="above"><direction-type><{tag}>{text}</{tag}></direction-type></direction>'


def bar(part, n):
    if part == 1:
        return rest() if n % 16 in (0, 1) else notes(8, "C", 5)
    if part == 2:
        if 18 <= n <= 49:
            return (direction("words", "Tb chorus") if n == 18 else "") + harmony(n) + notes(4, slash=True)
        return rest() if n < 9 or n % 8 == 0 else notes(4, "G", 4)
    if part == 3:
        slashes = notes(2, slash=True) + harmony(n + 1) + notes(2, slash=True) if n in TWO_CHORDS else notes(4, slash=True)
        return harmony(n) + slashes + "<backup><duration>8</duration></backup>" + rest(2, 5)
    return notes(4, "C", 5) if n in START or n == 83 else rest()


def measure(part, n):
    x = ""
    if n == 1:
        x += ("<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats>"
              "<beat-type>4</beat-type></time>" + ("<staves>2</staves>" if part == 3 else "")
              + '<clef number="1"><sign>G</sign><line>2</line></clef>'
              + ('<clef number="2"><sign>F</sign><line>4</line></clef>' if part == 3 else "") + "</attributes>")
    if part == 4 and (n == 84 or (n - 1 in START and n != 83)):
        size = 2 if n == 84 else 1
        x += (f'<attributes><measure-style><measure-repeat type="start" slashes="{size}">{size}</measure-repeat>'
              "</measure-style></attributes>")
    if part == 4 and n in START and n > 1:
        x += '<attributes><measure-style><measure-repeat type="stop"/></measure-style></attributes>'
    if part == 1 and n in START:
        x += direction("rehearsal", START[n])
    x += bar(part, n)
    if n in ENDS and n != LAST:
        x += '<barline location="right"><bar-style>light-light</bar-style></barline>'
    return f'<measure number="{n}">{x}</measure>'


NAMES = ["Trumpet", "Trombone", "Piano", "Drumset"]
with open(sys.argv[1], "w") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><work><work-title>M19 parts'
            "</work-title></work><part-list>"
            + "".join(f'<score-part id="P{i}"><part-name>{n}</part-name></score-part>' for i, n in enumerate(NAMES, 1))
            + "</part-list>" + "".join(f'<part id="P{i}">' + "".join(measure(i, n) for n in range(1, LAST + 1))
                                       + "</part>" for i in range(1, 5)) + "</score-partwise>")
