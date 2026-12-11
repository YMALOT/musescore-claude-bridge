import pytest

from musescore_bridge.chords import parse_chord, transpose_chord_text


def p(text, **expected):
    out = parse_chord(text)
    assert "parse_error" not in out, out
    for k, v in expected.items():
        assert out[k] == v, (text, k, out)
    return out


@pytest.mark.parametrize(
    "text,root,quality,seventh,extensions,alterations",
    [
        ("C", "C", "major", None, [], []),
        ("Cm", "C", "minor", None, [], []),
        ("Dm7", "D", "minor", "7", [], []),
        ("D-7", "D", "minor", "7", [], []),
        ("Dmi7", "D", "minor", "7", [], []),
        ("Dmin9", "D", "minor", "7", [9], []),
        ("G7", "G", "dominant", "7", [], []),
        ("G7(b9)", "G", "dominant", "7", [], ["b9"]),
        ("G7b9#11", "G", "dominant", "7", [], ["b9", "#11"]),
        ("G13(#11)", "G", "dominant", "7", [9, 11, 13], ["#11"]),
        ("Cmaj7", "C", "major", "maj7", [], []),
        ("CΔ7", "C", "major", "maj7", [], []),
        ("CΔ", "C", "major", "maj7", [], []),
        ("Cma7", "C", "major", "maj7", [], []),
        ("Cmaj9", "C", "major", "maj7", [9], []),
        ("Cmaj7#11", "C", "major", "maj7", [], ["#11"]),
        ("Bbmaj7#11", "Bb", "major", "maj7", [], ["#11"]),
        ("Bbm7b5", "Bb", "half-diminished", "7", [], []),
        ("Bbm7(b5)", "Bb", "half-diminished", "7", [], []),
        ("Eø", "E", "half-diminished", "7", [], []),
        ("Eø7", "E", "half-diminished", "7", [], []),
        ("F#°7", "F#", "diminished", "dim7", [], []),
        ("F#dim7", "F#", "diminished", "dim7", [], []),
        ("F#o", "F#", "diminished", None, [], []),
        ("C+", "C", "augmented", None, [], []),
        ("C+7", "C", "augmented-dominant", "7", [], []),
        ("C7#5", "C", "dominant", "7", [], ["#5"]),
        ("CmMaj7", "C", "minor-major", "maj7", [], []),
        ("Cm(maj7)", "C", "minor-major", "maj7", [], []),
        ("C6", "C", "major", "6", [], []),
        ("Cm6", "C", "minor", "6", [], []),
        ("Ab6/9", "Ab", "major", "6", [9], []),
        ("Ab69", "Ab", "major", "6", [9], []),
        ("E♭7", "Eb", "dominant", "7", [], []),
        ("F♯m7", "F#", "minor", "7", [], []),
    ],
)
def test_qualities(text, root, quality, seventh, extensions, alterations):
    p(text, root=root, quality=quality, seventh=seventh, extensions=extensions, alterations=alterations)


def test_sus_alt_add_bass():
    p("Bb13sus", quality="dominant", seventh="7", sus="4", extensions=[9, 11, 13])
    p("G7sus4", quality="dominant", sus="4")
    p("Csus2", quality="major", sus="2", seventh=None)
    p("C7alt", quality="dominant", alt=True)
    p("Cadd9", quality="major", seventh=None, add=["9"])
    p("C2", add=["2"])
    p("D7/F#", root="D", bass="F#", quality="dominant")
    p("Cmaj7/E", bass="E", seventh="maj7")
    p("Ab6/9", bass=None)


def test_raw_is_kept():
    assert parse_chord("G7(b9)")["raw"] == "G7(b9)"


@pytest.mark.parametrize("bad", ["H7", "", "C7+weird", "x"])
def test_unparseable_symbols_are_flagged(bad):
    out = parse_chord(bad)
    assert "parse_error" in out
    assert out["raw"] == bad


def test_no_chord():
    assert parse_chord("N.C.")["no_chord"] is True


@pytest.mark.parametrize(
    "text,diatonic,chromatic,expected",
    [
        ("Am7", -1, -2, "Gm7"),         # Bb trumpet: written -> concert
        ("Bbmaj7", -1, -2, "Abmaj7"),
        ("F#m7b5", -5, -9, "Am7b5"),    # Eb alto: written -> concert
        ("E7/G#", -1, -2, "D7/F#"),
        ("G7(b9)", 0, 0, "G7(b9)"),
        ("Cmaj7#11", 1, 2, "Dmaj7#11"),
    ],
)
def test_transpose_chord_text(text, diatonic, chromatic, expected):
    assert transpose_chord_text(text, diatonic, chromatic) == expected
