"""Jazz chord-symbol parsing: root + quality + seventh + extensions.

Covers the symbols found in big band charts ("Dm7", "G7(b9)", "Cmaj7#11",
"Bbm7b5", "Eø", "E07", "F#°7", "C7alt", "Bb13sus", "Ab6/9", "D7/F#"). Anything it
can't read comes back with `parse_error` and the raw text, never guessed.
"""

import re

from musescore_bridge.pitch import PitchError, name_to_tpc, tpc_to_name, transpose_tpc

_ROOT_RE = re.compile(r"^([A-G])(bb|b|##|#|♭|♯)?")
_ACC = {"♭": "b", "♯": "#"}

# Quality prefixes, longest first. Value: (quality, implied seventh or None).
_QUALITY_PREFIXES = [
    ("mMaj", ("minor-major", "maj7")),
    ("mmaj", ("minor-major", "maj7")),
    ("minMaj", ("minor-major", "maj7")),
    ("min", ("minor", None)),
    ("maj", ("major", "maj7")),
    ("Maj", ("major", "maj7")),
    ("ma", ("major", "maj7")),
    ("mi", ("minor", None)),
    ("dim", ("diminished", None)),
    ("aug", ("augmented", None)),
    ("sus", ("suspended", None)),
    ("Δ", ("major", "maj7")),
    ("^", ("major", "maj7")),
    ("M", ("major", "maj7")),
    ("m", ("minor", None)),
    ("-", ("minor", None)),
    ("ø", ("half-diminished", "7")),
    ("0", ("half-diminished", "7")),  # MuseScore draws it as ø
    ("°", ("diminished", None)),
    ("o", ("diminished", None)),
    ("+", ("augmented", None)),
]

_ALTERATION_RE = re.compile(r"(b|#|♭|♯)(5|9|11|13)")
_ADD_RE = re.compile(r"add(b|#)?(2|4|6|9|11|13)")
_SUS_RE = re.compile(r"sus(2|4)?")
_NUMBER_RE = re.compile(r"^(13|11|9|7|6|5|2|4)")


def _norm(s: str) -> str:
    for k, v in _ACC.items():
        s = s.replace(k, v)
    return s


def parse_chord(text: str) -> dict:
    """Parse a chord symbol. Returns a dict that always contains 'raw'."""
    raw = text
    s = text.strip().replace(" ", "")
    if s in ("N.C.", "NC", "N.C"):
        return {"raw": raw, "no_chord": True}

    # Slash bass: last "/X" where X is a note name (not "6/9").
    bass = None
    m = re.search(r"/([A-G](?:bb|b|##|#|♭|♯)?)$", s)
    if m:
        bass = _norm(m.group(1))
        s = s[: m.start()]

    m = _ROOT_RE.match(s)
    if not m:
        return {"raw": raw, "parse_error": "no root"}
    root = m.group(1) + _norm(m.group(2) or "")
    rest = s[m.end():]

    # Strip parentheses and commas: "7(b9,#11)" -> "7b9#11".
    body = re.sub(r"[(),]", "", rest)

    quality, seventh = "major", None
    for prefix, (q, sev) in _QUALITY_PREFIXES:
        if body.startswith(prefix) and not (prefix == "m" and body.startswith("maj")):
            # "sus" is handled below as a modifier on a dominant/major chord.
            if prefix == "sus":
                break
            quality, seventh = q, sev
            body = body[len(prefix):]
            break

    result: dict = {"raw": raw, "root": root, "bass": bass}

    # "alt": altered dominant.
    alt = False
    if "alt" in body:
        alt = True
        body = body.replace("alt", "")

    sus = None
    m = _SUS_RE.search(body)
    if m:
        sus = m.group(1) or "4"
        body = body[: m.start()] + body[m.end():]

    adds = []
    for m in _ADD_RE.finditer(body):
        adds.append((m.group(1) or "") + m.group(2))
    body = _ADD_RE.sub("", body)

    six_nine = False
    if body.startswith("6/9") or body.startswith("69"):
        six_nine = True
        body = body[3:] if body.startswith("6/9") else body[2:]

    # Leading number: 6, 7, 9, 11, 13 (highest extension).
    highest = None
    m = _NUMBER_RE.match(body)
    if m:
        highest = int(m.group(1))
        body = body[m.end():]
        # "maj9" etc.: number after "maj" keeps the maj7 seventh.

    alterations = [_norm(a + n) for a, n in _ALTERATION_RE.findall(body)]
    body = _ALTERATION_RE.sub("", body)

    # Some symbols write the maj7 after the number on minor chords: "m(maj7)".
    if quality == "minor" and body.startswith("maj7"):
        quality, seventh = "minor-major", "maj7"
        body = body[4:]
    if quality == "minor" and highest == 7 and "b5" in alterations:
        quality = "half-diminished"
        alterations.remove("b5")

    if body:
        result["parse_error"] = f"unparsed: {body!r}"
        return result

    extensions: list[int] = []
    if six_nine:
        seventh, extensions = "6", [9]
    elif highest == 6:
        seventh = "6"
    elif highest in (7, 9, 11, 13):
        if seventh is None:
            if quality == "diminished":
                seventh = "dim7"
            else:
                seventh = "7"
                quality = {"major": "dominant", "augmented": "augmented-dominant"}.get(quality, quality)
        extensions = [e for e in (9, 11, 13) if e <= highest]
    elif highest == 2:
        adds.append("2")
    elif highest == 4 and sus is None:
        sus = "4"
    elif highest == 5:
        quality = "power"

    result.update(
        {
            "quality": quality,
            "seventh": seventh,
            "extensions": extensions,
            "alterations": alterations,
            "sus": sus,
            "add": adds,
            "alt": alt,
        }
    )
    return result


def transpose_chord_text(text: str, diatonic: int, chromatic: int) -> str:
    """Transpose the root and slash bass of a chord symbol, keeping the suffix."""
    s = text.strip()
    m = _ROOT_RE.match(s)
    if not m:
        return text

    def move(name: str) -> str:
        try:
            return tpc_to_name(transpose_tpc(name_to_tpc(_norm(name)), diatonic, chromatic))
        except PitchError:
            return name

    out = move(m.group(0)) + s[m.end():]
    b = re.search(r"/([A-G](?:bb|b|##|#|♭|♯)?)$", out)
    if b:
        out = out[: b.start()] + "/" + move(b.group(1))
    return out
