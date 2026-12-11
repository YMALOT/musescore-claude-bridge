"""One font family for the music, the texts and the chord symbols (M19, DECISIONS.md D21).

Style names from MuseScore's styledef.cpp (4.7.7; 4.6.5 has no whammyBar). Left
alone: Roman numerals and figured bass (special fonts), tablature and fretboard
digits.

Stacked alterations and the lowered bass note of slash chords are styles too
(both since 4.6, off by default).
"""

from __future__ import annotations

from typing import Any

TEXT_STYLES = (
    "articulation bend composer copyright default dynamics expression fingering footer frame glissando "
    "hairpin hammerOnPullOffTapping harpPedalDiagram harpPedalTextDiagram header instrumentChange letRing "
    "lhGuitarFingering longInstrument lyricist lyricsEven lyricsOdd measureNumberAlternate measureNumber "
    "metronome mmRestRange nashvilleNumber noteLine ottava pageNumber palmMute partInstrument pedal "
    "rehearsalMark repeatLeft repeatPlayCount repeatRight rhGuitarFingering shortInstrument staffText "
    "sticking stringNumber subTitle systemText systemTextLine tempoChange tempo textLine title translator "
    "tuplet user10 user11 user12 user1 user2 user3 user4 user5 user6 user7 user8 user9 volta whammyBar"
).split()
JAZZ = "MuseJazz Text"


def wanted(fonts: dict[str, str]) -> list[list[Any]]:
    """[style key, value], in the order to write them.

    MuseScore reloads the chord symbols' fonts when musicalTextFont or
    chordDescriptionFile changes, not when chordStyle does
    (changeStyleValue): chordStyle goes between the two, so that they reload
    after it both when written and when undone. The "jazz" chord style (1)
    always uses MuseJazz Text (chords_jazz.xml); the standard one (0) uses
    the chord symbol text style.
    """
    jazz = fonts["chords"] == JAZZ
    return [["musicalSymbolFont", fonts["music"]], ["musicalTextFont", fonts["music_text"]],
            ["chordStyle", 1 if jazz else 0], ["verticallyStackModifiers", bool(fonts.get("stack_alterations", True))],
            ["chordBassNoteStagger", bool(fonts.get("offset_bass", True))], ["chordDescriptionFile", "chords_jazz.xml" if jazz else "chords_std.xml"],
            ["chordSymbolAFontFace", fonts["chords"]], ["chordSymbolBFontFace", fonts["chords"]],
            *[[f"{s}FontFace", fonts["text"]] for s in TEXT_STYLES]]


def differences(raw: dict, fonts: dict[str, str]) -> list[dict[str, Any]]:
    """Per score, what is not in the wanted fonts. `raw`: the plugin's getFonts."""
    out = []
    for s in raw["scores"]:
        styles = {k: s["values"][k] for k, v in wanted(fonts) if s["values"].get(k) is not None and s["values"][k] != v}
        if styles or s["own_fonts"]:
            out.append({"score": s["title"] or "main score", "styles": styles, "texts_with_their_own_font": s["own_fonts"]})
    return out


def missing(raw: dict, fonts: dict[str, str]) -> list[str]:
    return sorted({v for v in fonts.values() if isinstance(v, str)} - set(raw["installed"]))
