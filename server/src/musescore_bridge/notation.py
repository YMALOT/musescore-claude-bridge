"""One way of writing texts, chord symbols and +/o signs (M19, DECISIONS.md D21).

Pure Python; the preferences are in config/layout.yaml (`texts`, `chords`).
"""

from __future__ import annotations

import html
import re
from collections import Counter
from typing import Any

from musescore_bridge.reading import plain_text
from musescore_bridge.texts import _OPEN_RE

_PIECE = re.compile(r"(<sym>.*?</sym>|<[^>]+>|\n)")
# "harmon." and "Harmon mute" are both "Harmon"; "straight 8ths" is not a mute.
_MUTE = re.compile(r"\b(harmon|cup|straight|bucket|plunger|pixie|solotone)(?:\.(?!\w)|\s+mutes?\b\.?)", re.I)
_CHORD = re.compile(r"([A-G](?:bb|b|##|#|♭|♯)?)(.*?)(/[A-G](?:bb|b|##|#|♭|♯)?)?")
_HALF_DIMINISHED = re.compile(r"(?:min|mi|m|-)7(?:\([b♭]5\)|[b♭]5)|[ø0]7?")
_DIMINISHED = re.compile(r"(?:dim|°|o)(?=7|\(|$)")
# With its number: "Cmaj" alone may be a plain major chord.
_MAJOR = re.compile(r"(?:[Mm]aj|[Mm]a|M|Δ|\^)(?:7|(?=9|11|13))|[Δ^](?=\(|$)")
# "b9,b13", "(b9 13)": a degree without an accidental only counts after a comma, a space or "(".
_DEGREES = re.compile(r"(?:(?<=\()(?:5|9|11|13)|[b#♭♯](?:5|9|11|13))(?:[, ]*[b#♭♯](?:5|9|11|13)|[, ]+(?:5|9|11|13))+(?!\d)")
_DEGREE = re.compile(r"([b#♭♯]?)(13|11|9|5)")
_MINOR = re.compile(r"(?:min|mi|m|-)(?!aj|a\d|a$)")
# An altered 9, 11 or 13 outside parentheses ("add#11" and "no9" are not alterations).
_ALTERATION = re.compile(r"(?<!add)(?<!no)[b#♭♯](?:13|11|9)(?!\d)")
# Parentheses that hold only degrees: "(b9)", "(b9, 13)", "(#5b9)".
_DEGREE_GROUP = re.compile(r"\(((?:[ ,]*[b#♭♯]?(?:13|11|9|5))+)[ ,]*\)")


def spell(raw: str, cfg: dict) -> str:
    """A text (MuseScore rich text) by the rules of `texts`: mutes without
    "mute" or a period, fixed spellings, a capital at the start of each line."""
    if _OPEN_RE.fullmatch(raw):
        raw = "Open"
    out, start = [], True
    for piece in _PIECE.split(raw):
        if not piece:
            continue
        if piece == "\n" or _PIECE.fullmatch(piece):
            start = start and not piece.startswith("<sym>") or piece == "\n" or piece.startswith("<br")
            out.append(piece)
            continue
        text = _MUTE.sub(r"\1", html.unescape(piece))
        for word, right in (cfg.get("spelling") or {}).items():
            text = re.sub(rf"(?<!\w){word}(?!\w)", right, text, flags=re.I)
        if start and text.strip():
            start = False
            # One letter ("a tempo", "w/ brushes", "x2") stays as it is.
            m = re.match(r"(\s*)([^\W\d_])(?=[^\W\d_])", text)
            if m and cfg.get("capital"):
                small = re.match(rf"\s*(?:{cfg['small']})(?!\w)", text, re.I) if cfg.get("small") else None
                text = m[1] + (m[2].lower() if small else m[2].upper()) + text[m.end():]
        out.append(html.escape(text, quote=False))
    return "".join(out)


def _key(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"\w+|[&+/#]", text.casefold()))


def spell_all(raws: list[str], cfg: dict) -> list[str]:
    """`spell` on each text, then texts that differ only by case, spaces or
    punctuation ("tacet 3&4", "tacet 3 & 4") all take the most frequent form.
    Formatted texts, and dots that show a length ("fill......"), are left out."""
    new = [spell(r, cfg) for r in raws]
    groups: dict[tuple, Counter] = {}
    for t in new:
        if "<" not in t and "..." not in t and "\n" not in t:
            groups.setdefault(_key(t), Counter())[t] += 1
    return [groups[_key(t)].most_common(1)[0][0] if "<" not in t and "..." not in t and "\n" not in t else t
            for t in new]


def order_alterations(body: str, high_first: bool) -> str:
    """Alterations sorted by degree, b before #. No comma, except before a
    degree without an accidental: a comma would still show once stacked."""
    return _DEGREES.sub(lambda m: _join(_DEGREE.findall(m[0]), high_first), body)


def _join(degrees: list[tuple[str, str]], high_first: bool) -> str:
    degrees = sorted(degrees, key=lambda d: (int(d[1]), {"b": 0, "♭": 0, "": 1}.get(d[0], 2)), reverse=high_first)
    return "".join(("," if i and not acc else "") + acc + n for i, (acc, n) in enumerate(degrees))


def parenthesize(body: str, high_first: bool) -> str:
    """Altered 9ths, 11ths and 13ths in one pair of parentheses at the end,
    with what parentheses already held: 7b9sus4 -> 7sus4(b9), 13#11 -> 13(#11),
    7#9(b13) -> 7(b13#9). An altered 5th outside them stays: 7#5b9 -> 7#5(b9)."""
    outside = _ALTERATION.findall(_DEGREE_GROUP.sub("", body))
    if not outside and len(_DEGREE_GROUP.findall(body)) < 2:
        return body
    degrees = [d for g in _DEGREE_GROUP.findall(body) for d in _DEGREE.findall(g)]
    degrees += [_DEGREE.fullmatch(a).groups() for a in outside]  # type: ignore[union-attr]
    rest = re.sub(rf"[ ,]*(?:{_ALTERATION.pattern})", "", _DEGREE_GROUP.sub("", body))
    return f"{rest}({_join(degrees, high_first)})"


def unstacked(text: str) -> bool:
    """A sus chord with alterations is drawn without stacking (the chord's
    "do not stack modifiers"): MuseScore stacks every modifier, so the 4 of
    sus4 would go small, on top of the (b9). The plugin's replaceHarmony
    applies the same rule (D46)."""
    return "sus" in text and "(" in text


def respell_chord(text: str, cfg: dict) -> str:
    """Chord symbol by the rules of `chords`: Cm7(b5) -> C07, Cdim7 -> Co7,
    Cmaj7 -> C^, Cmaj9 -> C^9 (MuseScore draws a barred circle, a circle, a triangle). Altered
    9ths, 11ths and 13ths in parentheses, 7b9 -> 7(b9); several: the highest first,
    7(b9,b13) -> 7(b13b9)."""
    m = _CHORD.fullmatch(text.strip())
    if not m:
        return text
    high_first = bool(cfg.get("highest_alteration_first"))
    body = parenthesize(m[2], high_first) if cfg.get("parenthesize_alterations") else m[2]
    root, body, bass = m[1], order_alterations(body, high_first), m[3] or ""
    if cfg.get("half_diminished") and _HALF_DIMINISHED.fullmatch(body):
        body = cfg["half_diminished"]
    elif cfg.get("diminished") and _DIMINISHED.match(body):
        body = _DIMINISHED.sub(cfg["diminished"], body, count=1)
    elif cfg.get("major") and _MAJOR.match(body):
        # A triangle alone says major seventh; a word ("maj") needs its 7 (Cmaj7), not before a
        # 9, 11 or 13 (Cmaj9)
        found = _MAJOR.match(body)
        seventh = cfg["major"] not in ("^", "Δ") and not body[found.end():][:1].isdigit()
        body = _MAJOR.sub(lambda _: cfg["major"] + ("7" if seventh else ""), body, count=1)
    elif cfg.get("minor") and _MINOR.match(body):
        body = _MINOR.sub(cfg["minor"], body, count=1)
    return root + body + bass


def name_changes(parts: list[dict], cfg: dict) -> list[dict[str, str]]:
    """Instrument names to rewrite at the top of the parts ("Saxophone" -> "Sax.")."""
    out = []
    for p in parts:
        old = new = p.get("name_text") or ""
        for word, short in (cfg.get("part_names") or {}).items():
            new = re.sub(rf"(?<!\w){word}(?!\w)", lambda _: short, new, flags=re.I)
        if new != old:
            out.append({"part": p["title"], "text": old, "new_text": new, "was": plain_text(old), "now": plain_text(new)})
    return out


def in_order(sign: str, order: str | None) -> str:
    """"o/+" as "+/o" when that is the order asked for; longer signs stay."""
    return order if order and sign == order[::-1] else sign


def plan(content: dict, cfg: dict, order: str | None = None) -> dict[str, list[dict[str, Any]]]:
    """What to write in the main score: texts, chords, mute signs (all pairs in `order`, if given)."""
    shown = [t for t in content.get("wording", []) if t["visible"] and plain_text(t["text"])]
    texts = [{**{k: t[k] for k in ("staff", "tick", "kind", "text")}, "new_text": n}
             for t, n in zip(shown, spell_all([t["text"] for t in shown], cfg["texts"])) if n != t["text"]
             and plain_text(n) != plain_text(t["text"])]
    chords = []
    for h in content["harmonies"]:
        new = respell_chord(h["text"], cfg["chords"])
        if new != h["text"] or unstacked(new) and h.get("unstacked") is False:
            chords.append({"staff": h["staff"], "tick": h["tick"], "text": h["text"], "new_text": new,
                           "unstack": unstacked(new)})
    return {"texts": texts, "chords": chords,
            "signs": [{**s, "new_text": in_order("/".join(s["signs"]), order)} for s in content.get("mute_stacks", [])]
            + [{**s, "new_text": in_order(s["text"], order)} for s in content.get("mute_pairs", [])
               if in_order(s["text"], order) != s["text"]]}


def unchanged(content: dict) -> list:
    """What the rewrite must not change."""
    return [content["bars"], content["marks"], content["rehearsal_marks"],
            sorted((h["tick"], h["staff"], h["visible"]) for h in content["harmonies"]),
            [(t["tick"], t["staff"], t["kind"], t["visible"]) for t in content.get("wording", [])]]


def signs(content: dict, order: str | None = None) -> list:
    """(tick, staff, "+/o") of every joined or stacked pair, as written in `order`."""
    return sorted([(s["tick"], s["staff"], in_order("/".join(s["signs"]), order)) for s in content.get("mute_stacks", [])]
                  + [(s["tick"], s["staff"], in_order(s["text"], order)) for s in content.get("mute_pairs", [])])
