"""The M5 drop 2 harmonization of m5_e2e.musicxml, approved by ear on 2026-10-29.

Concert pitch, top to bottom: tpt1 (lead, already in the score) / tpt2 /
tpt3 / tpt4. Used by tests/test_validator.py (must stay clean) and
tests/live/check_m5.py (end-to-end replay).
"""

VOICES = [
    {"name": "tpt1", "instrument": "lead_trumpet"},
    {"name": "tpt2", "instrument": "trumpet"},
    {"name": "tpt3", "instrument": "trumpet"},
    {"name": "tpt4", "instrument": "trumpet"},
]

# (measure, offset, duration, chord or None to keep the previous, pitches, role)
PLAN = [
    (1, "0", "1/4", "Cm7", ["D5", "G4", "Eb4", "Bb3"], None),
    (1, "1/4", "1/4", None, ["Eb5", "Bb4", "G4", "C4"], None),
    (1, "1/2", "1/2", None, ["F5", "Bb4", "G4", "Eb4"], None),
    (2, "0", "3/8", "F7", ["Eb5", "A4", "G4", "D4"], None),
    (2, "3/8", "1/8", None, ["D5", "G4", "Eb4", "A3"], None),
    (2, "1/2", "1/2", None, ["C5", "G4", "Eb4", "A3"], None),
    (3, "0", "1/2", "Bbmaj7", ["D5", "A4", "F4", "C4"], None),
    (3, "1/2", "1/4", None, ["C5", "F4", "D4", "A3"], None),
    (3, "3/4", "1/4", None, ["C#5", "G4", "E4", "A#3"], "chromatic approach"),
    (4, "0", "1", "G7b9", ["D5", "Ab4", "F4", "B3"], None),
]


def proposal() -> dict:
    slices = []
    for measure, offset, duration, chord, pitches, role in PLAN:
        s = {"measure": measure, "offset": offset, "duration": duration, "pitches": pitches}
        if chord:
            s["chord"] = chord
        if role:
            s["role"] = role
        slices.append(s)
    return {"voices": VOICES, "slices": slices}


def events_for(voice_index: int) -> list[dict]:
    """write_passage events for one voice (1 = tpt2 ... 3 = tpt4)."""
    return [
        {"measure": m, "offset": o, "duration": d, "pitches": [p[voice_index]]}
        for m, o, d, _, p, _ in PLAN
    ]
