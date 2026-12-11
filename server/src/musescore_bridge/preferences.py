"""Personal preferences, set once with the setup skill (M38, D48).

Stored outside the repository, next to the token, so that updating the tool
never overwrites them: ~/.musescore-bridge/preferences.yaml (Windows:
%USERPROFILE%\\.musescore-bridge\\preferences.yaml), or the file named by
MUSESCORE_BRIDGE_PREFERENCES. They are laid over config/layout.yaml, which
stays the default for everything not chosen here. The file is plain YAML:
it can be edited by hand.
"""

import copy
import os
from pathlib import Path
from typing import Any

import yaml

# Fonts (use_fonts): the music font, the font for music signs inside texts and
# chord symbols, and the text and chord-symbol fonts. Petaluma Script and
# Bandstand Text are installed by hand (README.md, "Fonts"); the others come
# with MuseScore 4.
FONTS: dict[str, dict[str, Any]] = {
    "petaluma": {"label": "Petaluma: handwritten, jazz look (two fonts to install)",
                 "music": "Petaluma", "music_text": "Bandstand Text", "text": "Petaluma Script",
                 "chords": "Petaluma Script"},
    "musejazz": {"label": "MuseJazz: handwritten, comes with MuseScore",
                 "music": "MuseJazz", "music_text": "MuseJazz Text", "text": "MuseJazz Text",
                 "chords": "MuseJazz Text"},
    "leland": {"label": "Leland and Edwin: engraved, MuseScore's own default",
               "music": "Leland", "music_text": "Leland Text", "text": "Edwin", "chords": "Edwin"},
}

# Chord symbols (unify_notation, and the symbols Claude writes): the `chords`
# rules of config/layout.yaml. null leaves that kind as typed.
CHORDS: dict[str, dict[str, Any]] = {
    "jazz": {"label": "Jazz: C-7, C^, C07, Co7 (triangle and circles drawn by MuseScore)",
             "minor": "-", "major": "^", "half_diminished": "07", "diminished": "o"},
    "standard": {"label": "Standard: Cm7, Cmaj7, Cm7(b5), Cdim7",
                 "minor": "m", "major": "maj", "half_diminished": "m7(b5)", "diminished": "dim"},
    "as_typed": {"label": "As typed: chord spellings are left alone (alterations still in order)",
                 "minor": None, "major": None, "half_diminished": None, "diminished": None},
}

# Staves that show chord symbols in the conductor's score (place_chord_symbols):
# the first staff whose instrument matches each expression.
CONDUCTOR_CHORDS: dict[str, dict[str, Any]] = {
    "piano_and_lead_sax": {"label": "Piano and lead sax", "chords_on": ["piano|keyboard|organ", "sax"]},
    "piano": {"label": "Piano only", "chords_on": ["piano|keyboard|organ"]},
    "piano_and_guitar": {"label": "Piano and guitar", "chords_on": ["piano|keyboard|organ", "guitar"]},
}

PAPERS = ("A3", "A4")
MEASURE_NUMBERS_EVERY = (2, 4, 8)
CONDUCTOR_BARS = range(4, 13)

# Steps of the export skill that the user may switch off (`steps_off`). The
# others (rests, titles, notation, keys, fonts, numbers, breaks, the conductor's
# score) make the parts readable and are always run.
OPTIONAL_STEPS: dict[str, str] = {
    "write_fills": "slashes and chord symbols written over \"fill\" in wind parts",
    "place_chord_symbols": "chord symbols only where they are read (the rules above); off: as written",
    "announce_mutes": "\"To cup\", \"To Harmon\"... on the rests before a muted entry",
    "texts_below_staff": "style, mute and technique texts below the staff in the parts",
    "number_section_bars": "repeated and slash bars numbered within their section, rhythm section parts",
    "piano_staves": "piano parts on one treble staff where the left hand has nothing written",
}

SETTINGS = ("fonts", "chord_style", "conductor_chords", "conductor_paper", "conductor_bars_per_page",
            "measure_numbers_every", "steps_off", "style", "export_style_confirmed")

HEADER = ("# musescore-bridge preferences, written by the setup skill (set_preferences).\n"
          "# Edit freely; values not set here come from config/layout.yaml.\n")


def path() -> Path:
    override = os.environ.get("MUSESCORE_BRIDGE_PREFERENCES")
    return Path(override) if override else Path.home() / ".musescore-bridge" / "preferences.yaml"


def load() -> dict[str, Any]:
    p = path()
    if not p.exists():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def check(prefs: dict[str, Any]) -> list[str]:
    """What is wrong in a preferences dict, in words."""
    bad = []
    for key, table in (("fonts", FONTS), ("chord_style", CHORDS), ("conductor_chords", CONDUCTOR_CHORDS)):
        if key in prefs and prefs[key] not in table:
            bad.append(f"{key}: {prefs[key]!r} is not one of {', '.join(table)}")
    if "conductor_paper" in prefs and prefs["conductor_paper"] not in PAPERS:
        bad.append(f"conductor_paper: {prefs['conductor_paper']!r} is not one of {', '.join(PAPERS)}")
    if "style" in prefs and not isinstance(prefs["style"], str):
        bad.append("style: a few words, like \"big band swing\"")
    if "measure_numbers_every" in prefs and prefs["measure_numbers_every"] not in MEASURE_NUMBERS_EVERY:
        bad.append(f"measure_numbers_every: one of {', '.join(map(str, MEASURE_NUMBERS_EVERY))}")
    if "conductor_bars_per_page" in prefs and prefs["conductor_bars_per_page"] not in CONDUCTOR_BARS:
        bad.append("conductor_bars_per_page: from 4 to 12")
    if "steps_off" in prefs and (not isinstance(prefs["steps_off"], list)
                                 or set(prefs["steps_off"]) - set(OPTIONAL_STEPS)):
        bad.append(f"steps_off: a list of {', '.join(OPTIONAL_STEPS)}")
    if "export_style_confirmed" in prefs and not isinstance(prefs["export_style_confirmed"], bool):
        bad.append("export_style_confirmed: true or false")
    unknown = set(prefs) - set(SETTINGS)
    if unknown:
        bad.append(f"unknown settings: {', '.join(sorted(unknown))}")
    return bad


def apply_layout(cfg: dict[str, Any], prefs: dict[str, Any] | None = None) -> dict[str, Any]:
    """config/layout.yaml with the preferences laid over it. Invalid values are
    ignored here (get_preferences reports them)."""
    prefs = load() if prefs is None else prefs
    out = copy.deepcopy(cfg)
    if prefs.get("fonts") in FONTS:
        out["fonts"] = {**out.get("fonts", {}), **{k: v for k, v in FONTS[prefs["fonts"]].items() if k != "label"}}
    if prefs.get("chord_style") in CHORDS:
        out["chords"] = {**out.get("chords", {}), **{k: v for k, v in CHORDS[prefs["chord_style"]].items() if k != "label"}}
    if prefs.get("conductor_chords") in CONDUCTOR_CHORDS:
        out.setdefault("conductor", {})["chords_on"] = list(CONDUCTOR_CHORDS[prefs["conductor_chords"]]["chords_on"])
    if prefs.get("conductor_paper") in PAPERS:
        out.setdefault("conductor", {})["paper"] = prefs["conductor_paper"]
    if prefs.get("conductor_bars_per_page") in CONDUCTOR_BARS:
        c = out.setdefault("conductor", {})
        c["bars_per_page"] = prefs["conductor_bars_per_page"]
        c["max_bars_per_page"] = max(c.get("max_bars_per_page", 0), prefs["conductor_bars_per_page"] + 4)
    if prefs.get("measure_numbers_every") in MEASURE_NUMBERS_EVERY:
        out["measure_numbers_every"] = prefs["measure_numbers_every"]
    if isinstance(prefs.get("steps_off"), list):
        out["steps_off"] = [k for k in prefs["steps_off"] if k in OPTIONAL_STEPS]
    return out


def guidelines(cfg: dict[str, Any], prefs: dict[str, Any]) -> dict[str, list[str]]:
    """The style in effect, in words, for the parts and the conductor's score:
    what the export skill shows on its first run (D49)."""
    f, ch, c = cfg["fonts"], cfg["chords"], cfg["conductor"]
    off = set(prefs.get("steps_off") or [])
    style = next((k for k, v in CHORDS.items() if all(ch.get(x) == v[x] for x in ("minor", "major", "half_diminished",
                                                                                      "diminished"))), "custom")
    example = {"jazz": "C-7, C^, C07, Co7", "standard": "Cm7, Cmaj7, Cm7(b5), Cdim7",
               "as_typed": "as typed"}.get(style, "custom spellings (config/layout.yaml)")
    parts = [
        f"Fonts: {f['music']} for the music, {f['text']} for texts and chord symbols.",
        f"Chord symbols spelled {style} ({example}); altered 9ths, 11ths and 13ths in parentheses.",
        "Wind parts: chord symbols only over slashes (solos and fills); rhythm section: everywhere, "
        "hidden over long rests." if "place_chord_symbols" not in off else "Chord symbols: as written in each part.",
        "Rests grouped by the beat; a silent bar gets one whole-bar rest.",
        "Each section: a boxed letter and a title on its first barline.",
        f"Measure numbers at section starts, every {cfg['measure_numbers_every']} bars and at entries after a rest.",
        "Layout: as few pages as possible, sheets change after even pages, 8 slash or repeat bars to a line.",
        "Transposing instruments: the written key with the fewest sharps or flats, no double sharps or flats.",
    ]
    parts += [f"{OPTIONAL_STEPS[k][0].upper()}{OPTIONAL_STEPS[k][1:]}." for k in OPTIONAL_STEPS
              if k not in off and k != "place_chord_symbols"]
    if off:
        parts.append("Switched off: " + ", ".join(sorted(off)) + ".")
    staves = {v["chords_on"] == c["chords_on"]: v["label"] for v in CONDUCTOR_CHORDS.values()}.get(True, "custom")
    conductor = [
        f"{c['paper']} landscape, two-sided, the title alone on page 1.",
        f"One system per page, about {c['bars_per_page']} bars; pages turn at the end of a section where possible.",
        f"Chord symbols only on: {staves.lower()}.",
        "Every bar numbered above the top staff and above the piano.",
        "The largest staff size that fits the page.",
    ]
    return {"parts": parts, "conductor": conductor}


def save(changes: dict[str, Any]) -> dict[str, Any]:
    """Merge changes into the file (None removes a setting) and write it."""
    prefs = load()
    for k, v in changes.items():
        if v is None:
            prefs.pop(k, None)
        else:
            prefs[k] = v.strip() if isinstance(v, str) else v
    bad = check(prefs)
    if bad:
        raise ValueError("; ".join(bad))
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(HEADER + yaml.safe_dump(prefs, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return prefs


def choices() -> dict[str, dict[str, str]]:
    """Every choice with its description, for the setup skill."""
    return {"fonts": {k: v["label"] for k, v in FONTS.items()},
            "chord_style": {k: v["label"] for k, v in CHORDS.items()},
            "conductor_chords": {k: v["label"] for k, v in CONDUCTOR_CHORDS.items()},
            "conductor_paper": {p: p for p in PAPERS},
            "conductor_bars_per_page": {str(n): f"about {n} bars per page" for n in CONDUCTOR_BARS},
            "measure_numbers_every": {str(n): f"every {n} bars" for n in MEASURE_NUMBERS_EVERY},
            "steps_off": dict(OPTIONAL_STEPS)}
