"""Score overview (M23, DECISIONS.md D37): who plays where, in one compact reply.

Pure Python on two plugin replies that already exist: getScoreInfo, and the
main score's bars as getPartLayout counts them (notes, slashes, rests and
measure repeats per staff and bar).
"""

from typing import Any

from musescore_bridge import layout
from musescore_bridge.reading import MeasureMap, concert_chord_text, format_score_info, frac_str, plain_text, staff_out


class OverviewError(Exception):
    pass


def in_effect(changes: list[dict], start: int, end: int) -> list[dict]:
    """The changes inside start..end, after the one already in effect at start."""
    before = [c for c in changes if c["measure"] <= start]
    return before[-1:] + [c for c in changes if start < c["measure"] <= end]


def chords_by_bar(main: dict, division: int, picked: list[layout.Bar]) -> tuple[dict[str, str], list[int], list[int]]:
    """{bar number: "Dm7, G7@1/2"} in concert pitch, the staves that carry
    symbols, and the bars where staves disagree. Hidden symbols count."""
    mm = MeasureMap([b.raw for b in picked], division)
    staves = {s["index"]: s for s in main["staves"]}
    at: dict[int, list[str]] = {}
    carriers: set[int] = set()
    for h in sorted(main["harmonies"], key=lambda h: (h["tick"], h["staff"])):
        if not picked[0].tick <= h["tick"] < picked[-1].end:
            continue
        carriers.add(h["staff"])
        shown = plain_text(h["text"])
        text = concert_chord_text(shown, staves.get(h["staff"]), main["concert_pitch"])[0] if shown else "?"
        here = at.setdefault(h["tick"], [])
        if text not in here:
            here.append(text)
    bars: dict[str, list[str]] = {}
    differ = []
    for tick, texts in at.items():
        number, offset = mm.position(tick)
        bars.setdefault(str(number), []).append(" or ".join(texts) + (f"@{frac_str(offset)}" if offset else ""))
        if len(texts) > 1 and number not in differ:
            differ.append(number)
    return {n: ", ".join(c) for n, c in bars.items()}, sorted(carriers), differ


def merge_parts(parts: list[dict]) -> dict:
    """The parts as one score, for when the main score can't be read.

    Bars are the same in all of them. A staff found in two parts (its own and
    a section's) is kept once: same name, same content. Chord symbols are
    brought to concert pitch here: Concert Pitch is set per part."""
    first = parts[0]["content"]
    bars = [{**b, "staves": []} for b in first["bars"]]
    staves: list[dict] = []
    harmonies: list[dict] = []
    seen: list[tuple] = []
    for part in parts:
        content = part["content"]
        if len(content["bars"]) != len(bars):
            raise OverviewError(f"the part {part['title']!r} has {len(content['bars'])} bars, "
                                f"{parts[0]['title']!r} has {len(bars)}: click the main score's tab")
        for s in content["staves"]:
            counts = [b["staves"][s["index"]] for b in content["bars"]]
            key = (staff_out(s)["name"], counts)
            if key in seen:
                continue
            seen.append(key)
            index = len(staves)
            staves.append({**s, "index": index})
            for bar, count in zip(bars, counts):
                bar["staves"].append(count)
            for h in content["harmonies"]:
                if h["staff"] == s["index"]:
                    shown = plain_text(h["text"])
                    text = concert_chord_text(shown, s, content["concert_pitch"])[0] if shown else ""
                    harmonies.append({**h, "staff": index, "text": text})
    return {**first, "concert_pitch": True, "bars": bars, "staves": staves, "harmonies": harmonies}


def build(info: dict, raw: dict, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    main = raw["main"]
    from_parts = main is None
    if from_parts:
        if not raw["parts"]:
            raise OverviewError("neither the main score nor any part can be read: click the main score's tab")
        main = merge_parts(raw["parts"])
    every = layout.make_bars(main)
    lo = every[0].number if start is None else start
    hi = every[-1].number if end is None else end
    picked = [b for b in every if lo <= b.number <= hi]
    if not picked:
        raise OverviewError(f"no measures numbered {lo}..{hi} (score has {every[0].number}..{every[-1].number})")
    wanted = {b.index for b in picked}
    facts = format_score_info(info)

    staves = []
    plays: dict[int, set[int]] = {}
    for s in main["staves"]:
        bars = [b for b in layout.make_bars(main, [s["index"]]) if b.index in wanted]
        kinds = {"notes": [b.index for b in bars if b.notes], "slashes": [b.index for b in bars if b.slashes],
                 "repeat_signs": [b.index for b in bars if b.repeats]}
        plays[s["index"]] = set().union(*kinds.values())
        empty = [i for i in sorted(wanted) if i not in plays[s["index"]]]
        entry = {"staff": s["index"], "name": staff_out(s)["name"]}
        entry |= {k: layout.spans(every, v) for k, v in kinds.items() if v}
        if empty:
            entry["empty"] = "all" if len(empty) == len(wanted) else layout.spans(every, empty)
        staves.append(entry)

    sections = []
    for sec in layout.find_sections(main):
        inside = [i for i in range(sec.start, sec.end + 1) if i in wanted]
        if inside:
            sections.append({"name": sec.label, "measures": layout.spans(every, inside),
                             "bars": len(inside),
                             "empty_staves": [k for k, p in plays.items() if not p & set(inside)]})

    chords, carriers, differ = chords_by_bar(main, raw["division"], picked)
    out: dict[str, Any] = {
        "measures": f"{picked[0].number}..{picked[-1].number}",
        "sections": sections,
        "staves": staves,
        "chord_symbols": chords,
        "chord_symbol_staves": carriers,
        "time_signatures": in_effect(facts["time_signatures"], picked[0].number, picked[-1].number),
        "key_signatures": in_effect(facts["key_signatures"], picked[0].number, picked[-1].number),
        "tempo_marks": in_effect(facts["tempo_marks"], picked[0].number, picked[-1].number),
    }
    if differ:
        out["chord_symbols_differ_in"] = differ
    if facts.get("warnings"):
        out["warnings"] = facts["warnings"]
    if from_parts:  # these indexes mean nothing to the other tools: names only
        names = {s["staff"]: s["name"] for s in staves}
        for s in staves:
            del s["staff"]
        for sec in sections:
            sec["empty_staves"] = [names[k] for k in sec["empty_staves"]]
        out["chord_symbol_staves"] = [names[k] for k in carriers]
        out["note"] = (f"the part {raw['part_in_front']!r} is in front, so this was read from the parts: an instrument "
                       "without a part is missing, and staves are given by name. To read or write other instruments, "
                       "click the main score's tab")
        if all(s.get("is_drum") for s in info["staves"]):
            del out["key_signatures"]
            out["note"] += ". A drum part has no key signature: the keys are not known from here"
    return out
