"""Plan and verify write_text (M15, DECISIONS.md D29): staff, technique and
system text. Same contract as annotations.py: checked here first, the
plugin gets ticks and ready-made values, the result is read back.

On brass staves a text that is a mute indication ("Cup", "Harmon") or takes
it off ("Open") is written as MuseScore's technique text, which playback
follows until the next one. Everything else is plain text.
"""

import html
import re
from typing import Any

from musescore_bridge.annotations import _check_common, _Range
from musescore_bridge.copying import staff_instrument
from musescore_bridge.writing import WriteError

TECHNIQUES = {"mute": "Mute", "open": "Open"}  # -> PlayingTechniqueType names
BRASS = {"trumpet", "lead_trumpet", "flugelhorn", "trombone", "bass_trombone"}  # ranges.yaml names

# The whole text must match: "Straight" is a mute, "Straight 8ths" isn't, and
# "To cup" only tells the player to get ready.
_MUTE_RE = re.compile(
    r"(with |w/ ?)?(cup|harmon|straight|bucket|plunger|pixie|solotone|practice|whisper)( mute)?"
    r"([ ,(]+(stem (in|out)|no stem)\)?)?|muted?|mute in|(in )?hat|con sord(\.|ino)?", re.IGNORECASE)
_OPEN_RE = re.compile(r"open|mute out|no mute|without mute|senza sord(\.|ino)?", re.IGNORECASE)
_SWING_RE = re.compile(r"swing|swung|shuffle|straight (8|eigh)", re.IGNORECASE)


def technique_of(text: str) -> str | None:
    if _MUTE_RE.fullmatch(text):
        return "mute"
    if _OPEN_RE.fullmatch(text):
        return "open"
    return None


def plan_comments(score: dict, comments: list[dict]) -> list[dict]:
    """[{staff, tick, text}] for write_comments (M30)."""
    items = []
    for i, c in enumerate(comments):
        label = f"comment {i}"
        if not isinstance(c, dict) or not {"staff", "measure", "text"} <= set(c):
            raise WriteError("bad_text", f"{label}: needs staff, measure, offset, text")
        text = str(c["text"]).strip()
        if not text or "\n" in text:
            raise WriteError("bad_text", f"{label}: text must be one non-empty line, got {c['text']!r}")
        _check_common(score, "merge", c["staff"])
        rng = _Range(score, c["measure"], c["measure"])
        items.append({"staff": c["staff"], "tick": rng.tick(c["measure"], c.get("offset", 0), label), "text": text})
    return items


def plan_text(
    score: dict,
    staves: list[int],
    start_measure: int,
    end_measure: int,
    marks: list[dict],
    mode: str,
    system: bool,
    imap: dict,
) -> tuple[dict, dict[int, list[dict]], list[str]]:
    """Return (plugin params, expected texts per staff, warnings).

    For system text the single key of `expected` is staff 0.
    """
    if system and staves:
        raise WriteError("bad_staff", "system text belongs to no staff: give staves=[] with system=true")
    if not system and not staves:
        raise WriteError("bad_staff", "no staves given")
    targets = [0] if system else list(staves)
    if len(set(targets)) != len(targets):
        raise WriteError("bad_staff", f"staff listed twice: {staves}")
    for s in targets:
        _check_common(score, mode, s)
    rng = _Range(score, start_measure, end_measure)
    if not marks and mode != "replace":
        raise WriteError("bad_request", "no texts to write (an empty list only makes sense with mode='replace')")

    brass = {s for s in targets if staff_instrument(score["staves"][s], imap) in BRASS}
    planned: list[tuple[int, str, Any]] = []
    warnings = []
    for i, mark in enumerate(marks):
        label = f"text {i}"
        if not isinstance(mark, dict) or "measure" not in mark or "text" not in mark:
            raise WriteError("bad_text", f"{label}: needs measure, offset, text")
        text = str(mark["text"]).strip()
        if not text or "\n" in text:
            raise WriteError("bad_text", f"{label}: text must be one non-empty line, got {mark['text']!r}")
        tech = mark.get("technique", "auto")
        if tech not in ("auto", None, *TECHNIQUES):
            raise WriteError("bad_text", f"{label}: technique must be 'mute', 'open' or null (plain text), got {tech!r}")
        if system and tech in TECHNIQUES:
            raise WriteError("bad_text", f"{label}: system text can't carry a technique; write it on the staves")
        tick = rng.tick(mark["measure"], mark.get("offset", 0), label)
        if any(t == tick and x == text for t, x, _ in planned):
            raise WriteError("bad_text", f"{label}: {text!r} is listed twice at m.{mark['measure']}")
        planned.append((tick, text, tech))
        if _SWING_RE.match(text):
            warnings.append(f"{text!r} is text only: a plugin can't change MuseScore's swing playback. Set it by hand "
                            "(the text's Properties, or Format > Style > Score)")
    planned.sort(key=lambda p: p[0])

    items = []
    expected: dict[int, list[dict]] = {s: [] for s in targets}
    for s in targets:
        tech_ticks = set()
        for tick, text, tech in planned:
            if system:
                tech = None
            elif tech == "auto":
                tech = technique_of(text) if s in brass else None
            measure, offset = rng.position(tick)
            if tech:
                if tick in tech_ticks:
                    raise WriteError("bad_text", f"two mute/open indications at m.{measure} offset {offset}")
                tech_ticks.add(tick)
            items.append({"staff": s, "tick": tick, "text": html.escape(text, quote=False),
                          "technique": TECHNIQUES[tech] if tech else None})
            want = {"measure": measure, "offset": offset, "text": text,
                    "kind": "system" if system else "technique" if tech else "staff"}
            if tech:
                want["technique"] = tech
            expected[s].append(want)
    params = {"system": system, "staves": [] if system else targets, "start_tick": rng.start_tick,
              "end_tick": rng.end_tick, "mode": mode, "items": items}
    return params, expected, warnings


def verify_text(expected: list[dict], readback: dict, mode: str, system: bool) -> tuple[list[dict], list[str]]:
    """Compare one staff's read_passage output. Returns (its texts, problems)."""
    kinds = ("system",) if system else ("staff", "technique")
    have = [t for t in readback.get("texts", []) if t["kind"] in kinds]
    problems = []
    for want in expected:
        if have.count(want) != 1:
            problems.append(f"m.{want['measure']} offset {want['offset']}: {want['text']!r} ({want['kind']}) read back "
                            f"{have.count(want)} times, expected once")
    if mode == "replace":
        problems += [f"m.{t['measure']} offset {t['offset']}: {t['text']!r} still there after replace"
                     for t in have if t not in expected]
    return have, problems
