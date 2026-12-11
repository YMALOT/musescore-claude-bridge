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
    unknown = set(prefs) - {"fonts", "chord_style", "conductor_chords", "conductor_paper", "style"}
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
    return out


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
            "conductor_paper": {p: p for p in PAPERS}}
