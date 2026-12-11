import pytest

from musescore_bridge.pitch import (
    PitchError,
    midi_tpc_to_pitch,
    name_to_tpc,
    pitch_to_midi_tpc,
    tpc_to_name,
    transpose_tpc,
)

# (name, MIDI, TPC). TPC values from MuseScore's pitchspelling.h (C = 14).
CASES = [
    ("C4", 60, 14),
    ("Bb4", 70, 12),
    ("F#3", 54, 20),
    ("Ebb5", 74, 4),
    ("Cb4", 59, 7),    # octave follows the letter
    ("B#3", 60, 26),   # octave follows the letter
    ("E#4", 65, 25),
    ("Fb4", 64, 6),
    ("G##2", 45, 29),
    ("Fbb0", 15, -1),  # lowest TPC
    ("B##7", 109, 33), # highest TPC
    ("A0", 21, 17),
    ("C8", 108, 14),
]


@pytest.mark.parametrize("name,midi,tpc", CASES)
def test_name_to_midi_tpc(name, midi, tpc):
    assert pitch_to_midi_tpc(name) == (midi, tpc)


@pytest.mark.parametrize("name,midi,tpc", CASES)
def test_midi_tpc_to_name(name, midi, tpc):
    assert midi_tpc_to_pitch(midi, tpc) == name


def test_roundtrip_all_tpcs_over_range():
    for tpc in range(-1, 34):
        for midi in range(12, 120):
            try:
                name = midi_tpc_to_pitch(midi, tpc)
            except PitchError:
                continue
            assert pitch_to_midi_tpc(name) == (midi, tpc)


def test_unicode_and_lowercase_input():
    assert pitch_to_midi_tpc("B♭4") == (70, 12)
    assert pitch_to_midi_tpc("f♯3") == (54, 20)
    assert pitch_to_midi_tpc("Fx4") == pitch_to_midi_tpc("F##4")


@pytest.mark.parametrize("bad", ["H4", "Bb", "B$4", "C-1x", "", "Cbbb4"])
def test_rejects_bad_names(bad):
    with pytest.raises(PitchError):
        pitch_to_midi_tpc(bad)


def test_rejects_inconsistent_midi_tpc():
    with pytest.raises(PitchError):
        midi_tpc_to_pitch(61, 14)  # C# is not spelled C


def test_pitch_class_names():
    assert tpc_to_name(12) == "Bb"
    assert tpc_to_name(20) == "F#"
    assert name_to_tpc("Eb") == 11
    assert name_to_tpc("E♭") == 11


@pytest.mark.parametrize(
    "start,diatonic,chromatic,expected",
    [
        ("C", 1, 2, "D"),      # major second up
        ("C", 1, 1, "Db"),     # minor second up
        ("Gm", 0, 0, "G"),
        ("A", -1, -2, "G"),    # Bb trumpet written -> concert
        ("F#", -5, -9, "A"),   # Eb alto written F# -> concert A
        ("Bb", 1, 2, "C"),
        ("E", -1, -2, "D"),
    ],
)
def test_transpose_tpc(start, diatonic, chromatic, expected):
    root = start.rstrip("m")
    assert tpc_to_name(transpose_tpc(name_to_tpc(root), diatonic, chromatic)) == expected
