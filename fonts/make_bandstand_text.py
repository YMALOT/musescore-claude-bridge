"""Make BandstandText.otf from Steinberg's PetalumaText.otf (DECISIONS.md D21).

MuseScore draws the circles of chord symbols (diminished, half-diminished) at
half size in its standard chord style (chords_std.xml, "sc:0.5"): here they are
twice as big. The triangle, flats and sharps are a little bigger, the minus sign is higher
and thicker. Everything else is unchanged.

The SIL Open Font License allows this under another name ("Petaluma" is
reserved); the result stays under the same license, which is in the font's
license field. Needs fontTools:

    python fonts/make_bandstand_text.py PetalumaText.otf fonts/BandstandText.otf
"""

import sys

from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

NAME = "Bandstand Text"
# SMuFL code: x scale, y scale, up (after scaling, in 1/1000 em)
CHANGES = {
    0xE870: (2.0, 2.0, -150),   # csymDiminished
    0xE871: (2.0, 2.0, -150),   # csymHalfDiminished
    0xE873: (1.3, 1.3, 0),      # csymMajorSeventh
    0xE874: (1.0, 1.35, 90),    # csymMinus
    0xED60: (1.3, 1.25, 0),     # csymAccidentalFlat
    0xED62: (1.15, 1.15, 0),    # csymAccidentalSharp
    0xED64: (1.3, 1.25, 0),     # csymAccidentalDoubleFlat
}


def main(source: str, target: str) -> None:
    font = TTFont(source)
    glyphs, cmap, cff = font.getGlyphSet(), font.getBestCmap(), font["CFF "].cff
    top = cff.topDictIndex[0]
    drawn = {}
    for code, (sx, sy, up) in CHANGES.items():
        name = cmap[code]
        width = round(glyphs[name].width * sx)
        pen = T2CharStringPen(width, glyphs)
        glyphs[name].draw(TransformPen(pen, (sx, 0, 0, sy, 0, up)))
        drawn[name] = (width, pen)
    for name, (width, pen) in drawn.items():
        old = top.CharStrings[name]
        top.CharStrings[name] = pen.getCharString(private=old.private, globalSubrs=old.globalSubrs)
        font["hmtx"][name] = (width, font["hmtx"][name][1])
    ps = NAME.replace(" ", "")
    for record in list(font["name"].names):
        if record.nameID in (1, 16):
            record.string = NAME
        elif record.nameID == 4:
            record.string = NAME + " Regular"
        elif record.nameID in (3, 6):
            record.string = ps
        elif record.nameID not in (0, 2, 5, 13, 14, 17):
            font["name"].names.remove(record)
    font["name"].setName("Petaluma Text (Steinberg) with bigger chord symbol signs, under the same license, for "
                         "MuseScore Bridge.", 10, 3, 1, 0x409)
    cff.fontNames = [ps]
    top.FullName = top.FamilyName = NAME
    if "DSIG" in font:  # the signature of the original
        del font["DSIG"]
    font.save(target)


if __name__ == "__main__":
    main(*sys.argv[1:])
