"""Part layout: checks (M18) and fixes (M19). D21, rules in SPECS.md.

Pure Python on the plugin's getPartLayout reply: no MuseScore needed. Bars
are handled by index (0-based, same in the main score and the parts);
findings show measure numbers. Nothing here writes to the score: the plan_*
functions list what the plugin should change.
"""

import html
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import yaml

from musescore_bridge import meter, notation, rests
from musescore_bridge.reading import MeasureMap, concert_chord_text, frac_str, plain_text, ticks_to_whole
from musescore_bridge.structure import default_label
from musescore_bridge.validator.config import DEFAULT_CONFIG_DIR

# Barlines after which a multi-measure rest always restarts.
SPLIT_BARLINES = {"DOUBLE", "START_REPEAT", "LEFT_REPEAT", "END_REPEAT", "RIGHT_REPEAT",
                  "END_START_REPEAT", "LEFT_RIGHT_REPEAT", "END", "FINAL"}
NUMBER = re.compile(r"^\(?(\d+)\)?$")
CHORD = re.compile(r"^([A-G][b#♭♯]*)(.*?)(?:/([A-G][b#♭♯]*))?$")
BIG = 10 ** 9
OFF_CENTER = 0.25  # spatiums: a section bar number further than this from its place is reported


def load_config(config_dir: Path | None = None) -> dict[str, Any]:
    """config/layout.yaml, with the user's preferences laid over it (M38)."""
    from musescore_bridge import preferences  # it doesn't use this module

    cfg = yaml.safe_load((Path(config_dir or DEFAULT_CONFIG_DIR) / "layout.yaml").read_text(encoding="utf-8"))
    return preferences.apply_layout(cfg)


def family(instrument_id: str | None, cfg: dict) -> str:
    iid = instrument_id or ""
    if re.search(cfg["winds"], iid, re.I):
        return "winds"
    return "rhythm" if re.search(cfg["rhythm"], iid, re.I) else "other"


@dataclass
class Bar:
    index: int
    number: int
    tick: int
    end: int
    notes: int
    slashes: int
    rests: int
    repeats: int
    raw: dict

    @property
    def silent(self) -> bool:
        return not (self.notes or self.slashes or self.repeats) and self.rests > 0

    @property
    def repeated(self) -> bool:
        """Measure repeat or slashes, hits included (a bar with no element is inside a repeat)."""
        return bool(self.slashes or self.repeats) or not (self.notes or self.silent)


def make_bars(content: dict, staves: list[int] | None = None) -> list[Bar]:
    """Bars of one player: the given staves of a score taken together."""
    out = []
    for i, b in enumerate(content["bars"]):
        st = [s for k, s in enumerate(b["staves"]) if staves is None or k in staves]
        out.append(Bar(i, b["number"], b["tick"], b["tick"] + b["len"],
                       sum(s["notes"] for s in st), sum(s["slashes"] for s in st),
                       max(s["rests"] for s in st), sum(s["repeats"] for s in st), b))
    return out


def bar_at(bars: list[Bar], tick: int) -> Bar:
    return next((b for b in reversed(bars) if b.tick <= tick), bars[0])


@dataclass
class Section:
    start: int
    end: int  # inclusive
    label: str

    @property
    def length(self) -> int:
        return self.end - self.start + 1


def section_marks(content: dict) -> dict[int, tuple[str, str | None]]:
    """{tick: (boxed mark, title beside it or None)}, in order."""
    out: dict[int, tuple[str, str | None]] = {}
    for r in sorted(content["rehearsal_marks"], key=lambda r: r["tick"]):
        letter, title = out.get(r["tick"], ("", None))
        text = plain_text(r["text"])
        out[r["tick"]] = (letter, text) if r.get("title") else (text, title)
    return out


def find_sections(main: dict) -> list[Section]:
    """Sections start at rehearsal marks and after double barlines."""
    bars = make_bars(main)
    starts = {0: ""}
    for b in bars[:-1]:
        if b.raw["barline"] == "DOUBLE":
            starts.setdefault(b.index + 1, "")
    for tick, (letter, title) in section_marks(main).items():
        starts[bar_at(bars, tick).index] = f"{letter} {title or ''}".strip()
    # An opening pickup belongs to the first section but is not one of its bars.
    if len(bars) > 1 and bars[0].number == 0:
        starts[1] = starts.get(1) or starts[0]
        del starts[0]
    order = sorted(starts)
    ends = [s - 1 for s in order[1:]] + [len(bars) - 1]
    return [Section(s, e, starts[s] or f"bar {bars[s].number}") for s, e in zip(order, ends)]


def reference(raw: dict) -> dict | None:
    """The main score, or a part when the main score was not read (a part's tab
    is in front): bars, barlines and rehearsal marks are the same in all."""
    return raw["main"] or (raw["parts"][0]["content"] if raw["parts"] else None)


def score_sections(raw: dict) -> list[Section]:
    ref = reference(raw)
    return find_sections(ref) if ref else []


def same_main(before: dict, after: dict) -> bool:
    """False when the main score was read both times and differs."""
    return not (before["main"] and after["main"]) or before["main"] == after["main"]


def silent_runs(bars: list[Bar]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for b in bars:
        if b.silent:
            if runs and runs[-1][1] == b.index - 1:
                runs[-1] = (runs[-1][0], b.index)
            else:
                runs.append((b.index, b.index))
    return runs


def span(bars: list[Bar], a: int, b: int) -> str:
    return str(bars[a].number) if a == b else f"{bars[a].number}-{bars[b].number}"


def spans(bars: list[Bar], indexes: list[int]) -> str:
    out: list[list[int]] = []
    for i in sorted(indexes):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return ", ".join(span(bars, a, b) for a, b in out)


def finding(severity: str, rule: str, measures: str, message: str) -> dict[str, str]:
    return {"severity": severity, "rule": rule, "measures": measures, "message": message}


# ── Chord symbols over rests ─────────────────────────────────────────

def hidden_by_rule(bars: list[Bar], fam: str, cfg: dict) -> set[int]:
    """Bars where this player must not see chord symbols."""
    least = {"winds": 1, "rhythm": cfg["rhythm_chords_max_rest_bars"] + 1}.get(fam)
    if least is None:
        return set()
    return {i for a, b in silent_runs(bars) if b - a + 1 >= least for i in range(a, b + 1)}


def players(content: dict) -> list[list[dict]]:
    """Staves grouped by instrument (a piano's two staves are one player)."""
    out: list[list[dict]] = []
    for s in content["staves"]:
        if s["staff_in_part"] == 0 or not out:
            out.append([])
        out[-1].append(s)
    return out


def staff_label(s: dict) -> str:
    return s.get("part_name") or s.get("long_name") or f"staff {s['index']}"


def plan_hidden_chords(raw: dict, cfg: dict, staves: list[int] | None = None,
                       start: int | None = None, end: int | None = None) -> dict[str, Any]:
    """Visible symbols to hide in the main score, and hidden ones over music.

    The length of a rest is always the real one, even when only some of its
    bars are in start..end.
    """
    main = raw["main"]
    from musescore_bridge import symbols  # it uses this module

    items, report, over_music, skipped = [], [], [], []
    in_parts = symbols.shown_in_parts(raw)
    for group in players(main):
        idx = [s["index"] for s in group]
        if staves is not None and not set(idx) & set(staves):
            continue
        bars = make_bars(main, idx)
        fam = family(group[0]["instrument_id"], cfg)
        hide = hidden_by_rule(bars, fam, cfg)
        hit, shown = [], []
        for h in main["harmonies"]:
            b = bar_at(bars, h["tick"])
            if h["staff"] not in idx or (start is not None and b.number < start) or (end is not None and b.number > end):
                continue
            if fam == "other":
                if h["visible"] and b.silent:
                    shown.append(b.index)
            elif h["visible"] and b.index in hide:
                items.append({"staff": h["staff"], "tick": h["tick"]})
                hit.append(b.index)
            elif (h["visible"] or (h["staff"], h["tick"]) in in_parts or b.silent
                  or (fam == "winds" and not symbols.improvises(b, h["staff"], h["tick"]))):
                continue  # shown to the player, or hidden by a rule (place_chord_symbols)
            else:
                over_music.append({"staff": h["staff"], "name": staff_label(group[0]), "measure": b.number,
                                   "text": plain_text(h["text"])})
        if hit:
            report.append({"name": staff_label(group[0]), "family": fam, "measures": spans(bars, sorted(set(hit))),
                           "symbols": len(hit)})
        if shown:
            skipped.append({"name": staff_label(group[0]), "measures": spans(bars, sorted(set(shown))),
                            "why": "neither a wind nor a rhythm instrument in config/layout.yaml"})
    return {"items": items, "to_hide": report, "hidden_over_music": over_music, "left_alone": skipped}


# ── Rests inside a bar ───────────────────────────────────────────────

def plan_rests(raw: dict, staves: list[int] | None = None, start: int | None = None,
               end: int | None = None) -> dict[str, Any]:
    """Rests to rewrite in the main score (rests.py): `runs` inside bars with
    notes, `full` = silent bars that are not one full-measure rest.

    Left alone: rests in tuplets, hidden rests, and the rests of an extra
    voice that is silent while the staff plays.
    """
    main, division = raw["main"], raw["division"]
    names = {s["index"]: staff_label(s) for s in main["staves"]}
    groups: dict[tuple[int, int, int], list[dict]] = {}
    for r in main.get("rests", []):
        groups.setdefault((r["staff"], r["bar"], r["voice"]), []).append(r)
    runs, full, report = [], [], []
    for (staff, i, voice), items in sorted(groups.items()):
        bar = main["bars"][i]
        if (staves is not None and staff not in staves) or (start is not None and bar["number"] < start) \
                or (end is not None and bar["number"] > end):
            continue
        length = ticks_to_whole(bar["len"], division)
        shift = rests.pickup_shift(bar, length)
        found: list[list[tuple[Fraction, Fraction]]] = []
        for r in sorted(items, key=lambda r: r["tick"]):
            if r["tuplet"] or not r["visible"]:
                continue
            pos = ticks_to_whole(r["tick"] - bar["tick"], division)
            dur = Fraction(r["duration"]["n"], r["duration"]["d"])
            if found and sum(found[-1][-1]) == pos:
                found[-1].append((pos, dur))
            else:
                found.append([(pos, dur)])
        for run in found:
            a, b = run[0][0], sum(run[-1])
            if a == 0 and b == length:
                st = bar["staves"][staff]
                if not (st["notes"] or st["slashes"] or st["repeats"]) and not items[0]["full"]:
                    full.append({"staff": staff, "voice": voice, "tick": bar["tick"]})
                    report.append({"staff": staff, "name": names[staff], "measure": bar["number"], "offset": "0",
                                   "now": [frac_str(d) for _, d in run], "better": ["full-measure rest"],
                                   "why": "a silent bar without a full-measure rest"})
                continue
            why = rests.problem([(p + shift, d) for p, d in run], length + shift, bar["timesig"])
            if not why:
                continue
            new = rests.spell(a + shift, b + shift, length + shift, bar["timesig"])
            runs.append({"staff": staff, "voice": voice, "tick": bar["tick"] + int(a * 4 * division),
                         "rests": [{"n": v.numerator, "d": v.denominator} for v in new]})
            report.append({"staff": staff, "name": names[staff], "measure": bar["number"], "offset": frac_str(a),
                           "now": [frac_str(d) for _, d in run], "better": [frac_str(v) for v in new], "why": why})
    return {"runs": runs, "full": full, "report": report}


def music_signature(raw: dict) -> list:
    """What rewriting rests must not change."""
    m = raw["main"]
    return [[[(s["notes"], s["slashes"], s["repeats"]) for s in b["staves"]] for b in m["bars"]],
            m["harmonies"], m["texts"], m["marks"]]


def rest_spelling(raw: dict) -> list[dict]:
    """plan_rests as findings, one per staff and reason. Without the main score,
    the parts are checked: `staff` is then the staff within its part."""
    by: dict[tuple[int, str, str], set[int]] = {}
    for content in [raw["main"]] if raw["main"] else [p["content"] for p in raw["parts"]]:
        for r in plan_rests({"main": content, "division": raw["division"]})["report"]:
            by.setdefault((r["staff"], r["name"], r["why"]), set()).add(r["measure"])
    return [{**finding("warning", "rest_spelling", ", ".join(map(str, sorted(ms))), why), "staff": st, "name": nm}
            for (st, nm, why), ms in sorted(by.items())]


# ── Chord symbols agree ──────────────────────────────────────────────

def _pc(name: str) -> int:
    return ("C D EF G A B".index(name[0]) + sum({"b": -1, "♭": -1, "#": 1, "♯": 1}[c] for c in name[1:])) % 12


def same_symbol(a: str, b: str, transposed: bool) -> bool:
    """Same text; roots may differ in spelling only when one was transposed back."""
    if a == b:
        return True
    x, y = CHORD.match(a), CHORD.match(b)
    if not (transposed and x and y):
        return False
    bass = (x[3] is None) == (y[3] is None) and (x[3] is None or _pc(x[3]) == _pc(y[3]))
    return _pc(x[1]) == _pc(y[1]) and x[2] == y[2] and bass


def check_chords_agree(raw: dict, sections: list[Section], cfg: dict) -> list[dict]:
    sources = []
    main = [("score", raw["main"])] if raw["main"] else []
    for where, content in main + [("part", p["content"]) for p in raw["parts"]]:
        for group in players(content):
            idx = [s["index"] for s in group]
            bars = make_bars(content, idx)
            for s in group:
                found = {}
                for h in content["harmonies"]:
                    if h["staff"] == s["index"] and h["visible"]:
                        text, moved = plain_text(h["text"]), False
                        if text:
                            text, moved = concert_chord_text(text, s, content["concert_pitch"])
                        found[h["tick"]] = (text, moved)
                if found:
                    fam = family(s["instrument_id"], cfg)
                    unseen = hidden_by_rule(bars, fam, cfg)
                    # A wind only needs the symbols where it improvises: its slashes.
                    played = {b.index: b.raw["staves"][s["index"]].get("first_slash", b.tick) if b.slashes else b.end
                              for b in bars if b.notes or b.slashes} if fam == "winds" else {}
                    sources.append((f"{staff_label(s)} ({where})", played, unseen, found))
    if not sources:
        return []
    ref = make_bars(reference(raw))
    mm = MeasureMap(reference(raw)["bars"], raw["division"])
    out = []
    unread = sum(1 for _, _, _, f in sources for t, _ in f.values() if not t)
    if unread:
        out.append(finding("warning", "chords_agree", span(ref, 0, len(ref) - 1),
                           f"{unread} chord symbols have no readable text (imported from MusicXML?): not compared. "
                           "Saving and reopening the score, or retyping them, makes them readable"))
    last = ("", False)  # the chord sounding, as most staves show it
    for sec in sections:
        lo, hi = ref[sec.start].tick, ref[sec.end].end
        active = [s for s in sources if any(lo <= t < hi for t in s[3])]
        for tick in sorted({t for s in active for t in s[3] if lo <= t < hi}):
            i = bar_at(ref, tick).index
            groups: list[tuple[str, bool, list[str]]] = []
            for label, played, hidden, found in active:
                if tick not in found and (i in hidden or tick < played.get(i, 0)):
                    continue
                text, moved = found.get(tick, ("(none)", False))
                if not text:
                    continue
                for g in groups:
                    if same_symbol(g[0], text, g[1] or moved):
                        g[2].append(label)
                        break
                else:
                    groups.append((text, moved, [label]))
            shown = [g for g in groups if g[0] != "(none)"]
            if len(groups) == 2 and len(shown) == 1 and same_symbol(
                    shown[0][0], last[0], shown[0][1] or last[1]):
                continue  # the chord already sounding, written again: the start of a fill
            if shown:
                last = max(shown, key=lambda g: len(g[2]))[:2]
            if len(groups) > 1:
                number, offset = mm.position(tick)
                out.append(finding("warning", "chords_agree", str(number),
                                   f"bar {number}, offset {frac_str(offset)}: "
                                   + "; ".join(f"{t} in {', '.join(ls)}" for t, _, ls in groups)))
    return out


# ── One part ─────────────────────────────────────────────────────────

@dataclass
class Part:
    title: str
    family: str
    bars: list[Bar]
    content: dict
    units: list[tuple[int, int]]           # bars, or multi-measure rests, as laid out
    mmr_on: bool
    lines: list[tuple[int, int]]
    page_of_line: list[int]                # 0-based
    sections: list[Section]
    choruses: list[tuple[int, int]] = field(default_factory=list)
    own_numbers: list[dict] = field(default_factory=list)  # written by number_section_bars
    locked: list[tuple[int, int]] = field(default_factory=list)  # lines locked in MuseScore
    two_hands: set[int] | None = None      # piano: bars with something in the bass staff

    def line_of(self, i: int) -> int:
        return next(k for k, (a, b) in enumerate(self.lines) if a <= i <= b)

    def page_of(self, i: int) -> int:
        return self.page_of_line[self.line_of(i)]

    def places(self, a: int, b: int) -> int:
        return sum(1 for x, y in self.units if x >= a and y <= b)


def make_part(raw: dict, sections: list[Section], cfg: dict) -> Part:
    c, lay = raw["content"], raw["layout"]
    bars = make_bars(c)
    covered, units = set(), []
    for m in lay["mmrests"]:
        idx = [b.index for b in bars if m["tick"] <= b.tick < m["tick"] + m["len"]]
        if idx:
            units.append((idx[0], idx[-1]))
            covered.update(idx)
    units = sorted(units + [(b.index, b.index) for b in bars if b.index not in covered])
    lines, pages, locked = [], [], []
    for p, page in enumerate(lay["pages"]):
        for s in page["systems"]:
            idx = [b.index for b in bars if s["start_tick"] <= b.tick < s["end_tick"]]
            if idx:
                lines.append((idx[0], idx[-1]))
                pages.append(p)
                if s["locked"]:
                    locked.append(lines[-1])
    part = Part(raw["title"], family(c["staves"][0]["instrument_id"], cfg), bars, c, units,
                bool(lay["mmrests"]), lines, pages, sections, own_numbers=raw.get("numbers", []), locked=locked)
    part.choruses = find_choruses(part, cfg)
    from musescore_bridge import piano  # it uses this module

    part.two_hands = piano.two_hands(c, cfg)
    return part


def find_choruses(part: Part, cfg: dict) -> list[tuple[int, int]]:
    bars = part.bars
    named = sorted({bar_at(bars, t["tick"]).index for t in part.content["texts"]
                    if re.search(cfg["chorus_text"], plain_text(t["text"]), re.I)})  # hidden too: the title may say it
    with_chords = {bar_at(bars, h["tick"]).index for h in part.content["harmonies"] if h["visible"]}
    out = []
    if part.family == "rhythm":  # slashes everywhere: only a named chorus counts, to the end of its section
        for i in named:
            if bars[i].repeated:
                out.append((i, next(s.end for s in part.sections if i <= s.end)))
        return out
    i = 0
    while i < len(bars):
        j = i
        while j < len(bars) and bars[j].slashes and not bars[j].notes:
            j += 1
        if j > i:
            has_name = any(i <= n < j for n in named)
            if has_name or (j - i >= cfg["chorus_min_slash_bars"] and any(k in with_chords for k in range(i, j))):
                out.append((i, j - 1))
        i = max(j, i + 1)
    return out


def check_rests(part: Part, cfg: dict) -> list[dict]:
    bars, out = part.bars, []
    runs = [(a, b) for a, b in silent_runs(bars) if b > a]
    if runs and not part.mmr_on:
        return [finding("warning", "rest_bars", spans(bars, [i for a, b in runs for i in range(a, b + 1)]),
                        "multi-measure rests are off in this part (Format > Style > Rests, or press M)")]
    unit = {i: u for u in part.units for i in range(u[0], u[1] + 1)}
    starts = {s.start for s in part.sections}
    hide = hidden_by_rule(bars, part.family, cfg)
    shown = {bar_at(bars, h["tick"]).index for h in part.content["harmonies"] if h["visible"]}
    texts = {bar_at(bars, t["tick"]).index for t in part.content["texts"] if t["visible"]}
    marks: dict[int, set[str]] = {}
    for m in part.content["marks"]:
        if m["visible"]:
            marks.setdefault(bar_at(bars, m["tick"]).index, set()).add(m["name"])
    causes: dict[str, list[int]] = {}
    for a, b in runs:
        for i in range(a + 1, b + 1):
            prev = i - 1
            if unit[i] == unit[prev]:
                continue
            split = [k for k in (prev, i) if bars[k].rests > 1]
            if split:
                causes.setdefault("several rests instead of one full-bar rest (regroup_rests fixes this)", []).extend(split)
            elif bars[i].raw["break_mmr"]:
                causes.setdefault('"break multimeasure rest" is set on the bar', []).append(i)
            elif (i in starts or bars[prev].raw["barline"] in SPLIT_BARLINES or bars[i].raw["barline"] == "START_REPEAT"
                  or bars[i].raw["timesig"] != bars[prev].raw["timesig"] or i in texts or prev in texts
                  or marks.get(i, set()) & {"Tempo", "TempoText", "RehearsalMark"}
                  or "Fermata" in marks.get(i, set()) | marks.get(prev, set())):
                continue  # a split the player needs
            elif {i, prev} & shown:
                over = sorted({i, prev} & shown & hide)
                if over:
                    causes.setdefault("visible chord symbols (hide_chords_on_rests fixes this)", []).extend(over)
            else:
                names = sorted(marks.get(i, set()) | marks.get(prev, set()))
                causes.setdefault(f"{', '.join(names)} on the bar" if names else
                                  "cause not found (key or clef change, volta, text line?)", []).append(i)
    for why, idx in causes.items():
        sev = "info" if why.startswith("cause not found") else "warning"
        out.append(finding(sev, "rest_bars", spans(bars, sorted(set(idx))), f"silent bars do not regroup: {why}"))
    return out


def check_numbers(part: Part) -> list[dict]:
    if part.family != "rhythm":
        return []
    have: dict[int, int] = {}
    for t in part.content["texts"]:
        m = NUMBER.match(plain_text(t["text"]))
        if m and t["visible"]:
            have[bar_at(part.bars, t["tick"]).index] = int(m[1])
    missing, wrong = [], []
    for s in part.sections:
        for i in range(s.start, s.end + 1):
            if part.bars[i].repeated:
                if i not in have:
                    missing.append(i)
                elif have[i] != i - s.start + 1:
                    wrong.append(i)
    out = []
    if missing:
        out.append(finding("warning", "bar_numbers", spans(part.bars, missing),
                           "repeated bars without their number within the section"))
    if wrong:
        out.append(finding("warning", "bar_numbers", spans(part.bars, wrong),
                           "the number above the bar is not its place in the section"))
    off = sorted({bar_at(part.bars, n["tick"]).index for n in part.own_numbers if abs(n["off"]) > OFF_CENTER})
    if off:
        out.append(finding("warning", "bar_numbers", spans(part.bars, off),
                           "numbers no longer centered in their bar (number_section_bars fixes this)"))
    high = sorted({bar_at(part.bars, n["tick"]).index for n in part.own_numbers
                   if n.get("above", True) and not n.get("placed", True)})
    if high:
        out.append(finding("warning", "bar_numbers", spans(part.bars, high),
                           "numbers not just above the staff, under the chord symbols (number_section_bars fixes this)"))
    below = sorted({bar_at(part.bars, n["tick"]).index for n in part.own_numbers if not n.get("above", True)})
    if below:
        out.append(finding("warning", "bar_numbers", spans(part.bars, below),
                           "numbers below the staff (number_section_bars fixes this)"))
    return out


def plan_numbers(raw: dict, cfg: dict, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    """Numbers to write and remove in the rhythm section parts of raw.

    A number typed by hand is left alone, and its bar gets no second one.
    """
    jobs, report, typed_wrong, skipped = [], [], [], []
    sections = score_sections(raw)
    for p in raw["parts"]:
        part = make_part(p, sections, cfg)
        if part.family != "rhythm":
            skipped.append(part.title)
            continue
        bars = part.bars
        own: dict[int, list[dict]] = {}
        for n in part.own_numbers:
            own.setdefault(bar_at(bars, n["tick"]).index, []).append(n)
        ours = [(n["tick"], n["text"]) for n in part.own_numbers]
        typed: dict[int, int] = {}
        for t in part.content["texts"]:
            text = plain_text(t["text"])
            if (t["tick"], text) in ours:
                ours.remove((t["tick"], text))
            elif t["visible"] and NUMBER.match(text):
                typed[bar_at(bars, t["tick"]).index] = int(NUMBER.match(text)[1])
        remove, items, numbered, wrong = [], [], [], []
        in_section = {i: i - s.start + 1 for s in sections for i in range(s.start, s.end + 1)}
        for b in bars:
            if (start is not None and b.number < start) or (end is not None and b.number > end):
                continue
            want = str(in_section[b.index]) if b.repeated and b.index in in_section else None
            if want and b.index in typed:
                if typed[b.index] != int(want):
                    wrong.append(b.index)
                want = None
            have = own.get(b.index, [])
            if want:
                numbered.append(b.index)
            # A number below the staff is written again, above.
            if [(n["tick"], n["text"], n.get("above", True)) for n in have] == ([(b.tick, want, True)] if want else []):
                continue
            remove += [n["tick"] for n in have]
            if want:
                items.append({"tick": b.tick, "text": want})
        off = any(abs(n["off"]) > OFF_CENTER or not n.get("placed", True) for n in part.own_numbers)
        if remove or items or off:
            jobs.append({"title": part.title, "remove": remove, "items": items})
            report.append({"part": part.title, "numbered": spans(bars, numbered), "written": len(items),
                           "removed": len(remove)})
        if wrong:
            typed_wrong.append({"part": part.title, "measures": spans(bars, wrong)})
    return {"jobs": jobs, "report": report, "typed_by_hand_and_wrong": typed_wrong, "not_rhythm": skipped}


# ── Measure numbers (every part) ─────────────────────────────────────

def wanted_measure_numbers(part: Part, cfg: dict) -> set[int]:
    """First bars of the bars or multi-measure rests that show their measure
    number: section starts, every 4 bars from there, and entries after a rest."""
    every = cfg["measure_numbers_every"]
    place = {i: i - s.start for s in part.sections for i in range(s.start, s.end + 1)}
    return {a for a, _ in part.units
            if a in place and (place[a] % every == 0
                               or (a > 0 and part.bars[a - 1].silent and not part.bars[a].silent))}


def plan_measure_numbers(raw: dict, cfg: dict) -> dict[str, Any]:
    jobs, report = [], []
    sections = score_sections(raw)
    for p in raw["parts"]:
        part = make_part(p, sections, cfg)
        want = {part.bars[i].tick for i in wanted_measure_numbers(part, cfg)}
        show = [m["tick"] for m in p["measure_numbers"] if m["tick"] in want and m["mode"] != "show"]
        hide = [m["tick"] for m in p["measure_numbers"] if m["tick"] not in want and m["mode"] != "hide"]
        if show or hide:
            jobs.append({"title": part.title, "show": show, "hide": hide})
            report.append({"part": part.title, "numbered": [b.number for b in part.bars if b.tick in want]})
    return {"jobs": jobs, "report": report}


def check_measure_numbers(part: Part, raw: dict, cfg: dict) -> list[dict]:
    if "measure_numbers" not in raw:
        return []
    want = wanted_measure_numbers(part, cfg)
    shown = {bar_at(part.bars, m["tick"]).index for m in raw["measure_numbers"] if m["shown"]}
    out = []
    if want - shown:
        out.append(finding("warning", "measure_numbers", spans(part.bars, sorted(want - shown)),
                           "measure numbers missing (number_measures fixes this)"))
    if shown - want:
        out.append(finding("info", "measure_numbers", spans(part.bars, sorted(shown - want)),
                           "measure numbers shown elsewhere than section starts, every "
                           f"{cfg['measure_numbers_every']} bars and entries after a rest"))
    return out


# ── Section letters and titles ───────────────────────────────────────

LETTER = re.compile(r"[A-Z]{1,2}\d?|\d+")


def named_marks(content: dict) -> list[int]:
    """Ticks where the section's name is in the box, instead of a letter."""
    return [t for t, (mark, title) in section_marks(content).items() if title is None and not LETTER.fullmatch(mark)]


def plan_titles(main: dict, titles: list[dict] | None) -> dict[str, Any]:
    """Letters A, B, C... when a box holds a name (letters already there are
    kept otherwise); the name becomes the title unless `titles` gives another."""
    bars, marks = make_bars(main), section_marks(main)
    by_number = {bar_at(bars, t).number: t for t in marks}
    given: dict[int, str] = {}
    for t in titles or []:
        if not isinstance(t, dict) or set(t) != {"measure", "title"} or not isinstance(t["title"], str):
            raise LayoutError(f'each title must be like {{"measure": 81, "title": "Congas chorus"}}, got {t!r}')
        if t["measure"] not in by_number:
            raise LayoutError(f"no rehearsal mark at measure {t['measure']!r}; there are some at {sorted(by_number)}")
        given[by_number[t["measure"]]] = t["title"].strip()
    names = named_marks(main)
    items, sections = [], []
    for i, (tick, (mark, title)) in enumerate(marks.items()):
        letter = default_label(i) if names and (tick in names or LETTER.fullmatch(mark)) else mark
        # "C1" is as good as a letter, but it means something: kept as the title when letters replace it.
        new = given.get(tick, mark if tick in names or (letter != mark and re.fullmatch(r"[A-Z]+\d", mark) and not title)
                        else title or "")
        sections.append({"measure": bar_at(bars, tick).number, "letter": letter, "title": new})
        if (letter, new) != (mark, title or ""):
            items.append({"tick": tick, "letter": letter, "title": html.escape(new, quote=False)})
    return {"items": items, "sections": sections}


def without_rehearsal_marks(content: dict) -> list:
    """What writing letters and titles must not change."""
    return [content["bars"], content["harmonies"], content["texts"],
            [m for m in content["marks"] if m["name"] != "RehearsalMark"]]


# ── Texts that repeat the style or the title ─────────────────────────

JOIN = r"(?:\s*[,:;]\s*|\s+[–/-]\s+|\s+(?:on|with|w/)\s+)"


def words(text: str) -> list[str]:
    return sorted(re.findall(r"\w+", text.casefold()))


def without_repeats(text: str, styles: list[str], title: str | None) -> str:
    """A staff text without what the system texts (or the title) at the same place already say.
    "Swing, congas" beside "Swing, laid back" -> "congas"; "Swing feel" is left alone."""
    if title and words(text) == words(title):
        return ""
    said = {" ".join(p.casefold().split()) for s in styles for p in [s, *re.split(JOIN, s)]}
    if " ".join(text.casefold().split()) in said:
        return ""
    parts = re.split(f"({JOIN})", text)  # text, join, text, join...
    kept = [k for k in range(0, len(parts), 2) if " ".join(parts[k].casefold().split()) not in said]
    if len(kept) == (len(parts) + 1) // 2:
        return text
    return "".join(parts[k] if n == 0 else parts[k - 1] + parts[k] for n, k in enumerate(kept)).strip()


def plan_repeats(content: dict) -> dict[str, Any]:
    """Staff texts to rewrite, or to hide (new_text None), in one score."""
    bars, marks = make_bars(content), section_marks(content)
    names = {s["index"]: staff_label(s) for s in content["staves"]}
    styles: dict[int, list[str]] = {}
    for t in content["texts"]:
        if t.get("system") and t["visible"]:
            styles.setdefault(t["tick"], []).append(plain_text(t["text"]))
    items, report = [], []
    for t in content["texts"]:
        old = plain_text(t["text"])
        if t.get("system") or not t["visible"] or not old:
            continue
        new = without_repeats(old, styles.get(t["tick"], []), marks.get(t["tick"], ("", None))[1])
        if new == old:
            continue
        # Keep the formatting when it is around the whole text.
        whole = re.fullmatch(r"((?:<[^>/]+/?>)*)([^<]*)((?:</[^>]+>)*)", t["text"])
        raw = None if not new else (whole[1] + html.escape(new, quote=False) + whole[3] if whole
                                    else html.escape(new, quote=False))
        items.append({"staff": t["staff"], "tick": t["tick"], "text": t["text"], "new_text": raw})
        report.append({"staff": t["staff"], "name": names[t["staff"]], "measure": bar_at(bars, t["tick"]).number,
                       "was": old, "now": new or "(hidden)"})
    return {"items": items, "report": report}


def without_fonts(content: dict) -> list:
    """What changing fonts must not change: everything but the fonts named inside texts."""
    return [content["bars"], content["harmonies"], content["marks"],
            [{**t, "text": plain_text(t["text"])} for t in content["texts"] + content["rehearsal_marks"]]]


def notation_changes(content: dict, plan: dict) -> list[dict]:
    """The plan of notation.plan for the report: one line per change, with its staves and bars."""
    bars, names = make_bars(content), {s["index"]: staff_label(s) for s in content["staves"]}
    found: dict[tuple, list] = {}
    for kind in ("texts", "chords", "signs"):
        for it in plan[kind]:
            was = " over ".join(reversed(it["signs"])) if "signs" in it else plain_text(it["text"])
            now = plain_text(it["new_text"])
            if it.get("unstack") and now == was:
                now += ", sus not stacked with the alterations"
            f = found.setdefault((kind, was, now), [set(), set()])
            f[0].add(it["staff"])
            f[1].add(bar_at(bars, it["tick"]).number)
    return [{"kind": k, "was": w, "now": n, "staves": [names[s] for s in sorted(st)],
             "measures": ", ".join(map(str, sorted(ms)))} for (k, w, n), (st, ms) in found.items()]


def without_texts(content: dict) -> list:
    """What removing repeated texts must not change."""
    return [content["bars"], content["harmonies"], [t for t in content["texts"] if t.get("system")], content["marks"],
            content["rehearsal_marks"], len(content["texts"])]


def check_repeats(part: Part) -> list[dict]:
    found = plan_repeats(part.content)["report"]
    return [finding("warning", "repeated_texts", ", ".join(map(str, sorted({r["measure"] for r in found}))),
                    "texts that repeat the style or the title (remove_repeated_texts fixes this)")] if found else []


# ── System texts over rests ──────────────────────────────────────────

def texts_on_rests(raw_part: dict, bars: list[Bar], sections: list[Section]) -> list[dict]:
    """Visible system texts over a silent bar, except on the first bar of a section."""
    starts = {s.start for s in sections}
    return [t for t in raw_part.get("player_texts", []) if t["system"]
            for b in [bar_at(bars, t["tick"])] if b.silent and b.index not in starts]


def plan_texts_on_rests(raw: dict) -> dict[str, Any]:
    """`missed`: hidden texts with no other style text up to the player's next entry.
    `over_music`: system texts hidden in a part where it plays, shown in the main score."""
    sections = score_sections(raw)
    shown = {(t["tick"], t["text"]) for t in (raw["main"] or {"texts": []})["texts"] if t.get("system") and t["visible"]}
    jobs, report, missed, over_music = [], [], [], []
    for p in raw["parts"]:
        bars = make_bars(p["content"])

        def listed(found: set[tuple[int, str]]) -> dict[str, Any]:
            return {"part": p["title"], "texts": [{"measure": bars[i].number, "text": x} for i, x in sorted(found)]}

        over = {(bar_at(bars, t["tick"]).index, plain_text(t["text"])) for t in p["content"]["texts"]
                if t.get("system") and not t["visible"] and (t["tick"], t["text"]) in shown and not bar_at(bars, t["tick"]).silent}
        if over:
            over_music.append(listed(over))
        hide = texts_on_rests(p, bars, sections)
        if not hide:
            continue
        ticks = {t["tick"] for t in hide}
        jobs.append({"title": p["title"], "ticks": sorted(ticks)})
        gone = {(bar_at(bars, t["tick"]).index, plain_text(t["text"])) for t in hide}
        report.append(listed(gone))
        kept = {bar_at(bars, t["tick"]).index for t in p["player_texts"] if t["system"] and t["tick"] not in ticks}
        lost = set()
        for i, x in gone:
            entry = next((b.index for b in bars[i:] if not b.silent), None)
            if entry is not None and not any(i < k <= entry for k in kept | {j for j, _ in gone}):
                lost.add((i, x))
        if lost:
            missed.append(listed(lost))
    return {"jobs": jobs, "report": report, "missed": missed, "over_music": over_music}


def without_text_visibility(raw_part: dict) -> list:
    """part_signature, for a change that hides texts."""
    bars, harmonies, texts, marks = part_signature(raw_part)
    return [bars, harmonies, [{k: v for k, v in t.items() if k != "visible"} for t in texts], marks]


def check_texts_on_rests(part: Part, raw: dict) -> list[dict]:
    idx = sorted({bar_at(part.bars, t["tick"]).index for t in texts_on_rests(raw, part.bars, part.sections)})
    return [finding("warning", "texts_on_rests", spans(part.bars, idx),
                    "system texts over rests (hide_texts_on_rests fixes this)")] if idx else []


# ── Texts below the staff (in the drum kit, system texts only) ───────

def system_texts_only(raw_part: dict, cfg: dict) -> bool:
    """The drum kit: a staff text above may point at a line. System texts can't."""
    iid = raw_part["content"]["staves"][0]["instrument_id"] or ""
    return bool(re.search(cfg["staff_texts_left_alone"], iid, re.I))


def texts_above(raw_part: dict, cfg: dict) -> list[dict]:
    """Texts for the player that are above the staff and should be below, or
    below it but pulled onto the lines by a negative minimum distance (a text
    dragged by hand in the main score, D45). Rehearsal marks, tempo and bar
    numbers are not in player_texts."""
    only = system_texts_only(raw_part, cfg)
    return [t for t in raw_part.get("player_texts", [])
            if (t["above"] or t.get("pulled")) and (t["system"] or not only)]


def plan_texts_below(raw: dict, cfg: dict) -> dict[str, Any]:
    jobs, report = [], []
    for p in raw["parts"]:
        above = texts_above(p, cfg)
        if above:
            bars = make_bars(p["content"])
            # A text on a multi-measure rest is there twice: one line in the report.
            moved = sorted({(bar_at(bars, t["tick"]).index, plain_text(t["text"])) for t in above})
            jobs.append({"title": p["title"], "system_only": system_texts_only(p, cfg)})
            report.append({"part": p["title"], "texts": [{"measure": bars[i].number, "text": x} for i, x in moved]})
    return {"jobs": jobs, "report": report}


def on_staff_message(items: list[dict]) -> str:
    names = sorted({plain_text(t["text"]) for t in items})
    return ("texts drawn across the staff lines: " + ", ".join(f'"{n}"' for n in names[:4])
            + (" ..." if len(names) > 4 else "") + " (move them off the staff)")


def check_on_staff(part: Part, raw: dict) -> list[dict]:
    """Texts drawn across the staff lines, wherever they come from (D47). A
    text dragged there is also under texts_below, which fixes it."""
    items = raw.get("texts_on_staff") or []
    idx = sorted({bar_at(part.bars, t["tick"]).index for t in items})
    return [finding("warning", "texts_on_staff", spans(part.bars, idx), on_staff_message(items))] if idx else []


def check_texts(part: Part, raw: dict, cfg: dict) -> list[dict]:
    idx = sorted({bar_at(part.bars, t["tick"]).index for t in texts_above(raw, cfg)})
    return [finding("warning", "texts_below", spans(part.bars, idx),
                    "texts above the staff, or below it but on the lines (texts_below_staff fixes this)")] if idx else []


def is_turn(page: int, cfg: dict) -> bool:
    """Whether the player turns after this page (0-based)."""
    return {"odd": page % 2 == 0, "even": page % 2 == 1}.get(str(cfg["turn_after"]), False)


def quiet_turn(bars: list[Bar], end: int, cfg: dict) -> bool:
    """Enough silent bars in a row around the end of this bar to turn the page."""
    a = b = end + 1
    while a > 0 and bars[a - 1].silent:
        a -= 1
    while b < len(bars) and bars[b].silent:
        b += 1
    return b - a >= cfg["turn_min_rest_bars"]


def could_turn(bars: list[Bar], lines: list[tuple[int, int]], cfg: dict) -> bool:
    """Whether a page could end on a rest without being nearly empty. lines: all that would fit on it."""
    if len(lines) < cfg["min_lines_per_page"]:
        return False
    last = min(lines[-1][1], len(bars) - 2)
    return any(quiet_turn(bars, i, cfg) for i in range(lines[cfg["min_lines_per_page"] - 1][0], last + 1))


def line_length_ok(part: Part, a: int, b: int, cfg: dict) -> bool:
    """Multiple of 4 bars, or an allowed line of a section of irregular length."""
    n = cfg["bars_per_line_multiple"]
    length = sum(1 for i in range(a, b + 1) if part.bars[i].number != 0)  # a pickup does not count
    if length % n == 0:
        return True
    if swallows_end(part, a, b, cfg):
        return False
    for s in part.sections:
        r = s.length % n
        if r == 0 or s.end < a or s.start > b:
            continue
        if r == 1 and s.length > n:  # 9 bars: one line, or 5 + 4
            if a <= s.start and (b == s.end or b - s.start + 1 == n + 1):
                return True
        elif b == s.end or b == len(part.bars) - 1:  # the odd bars go on the section's last line
            return True
        if a <= s.end < b:  # the next section shares the line
            return True
    return False


def mostly_light(bars: list[Bar], a: int, b: int, cfg: dict) -> bool:
    """At least 3 bars in 4 are light: a pattern, then repeat signs, is fine."""
    return 4 * sum(1 for x in bars[a:b + 1] if x.notes > cfg["light_bar_max_attacks"]) <= b - a + 1


def wide_line(cfg: dict) -> int:
    """How many light bars a line should hold."""
    n = cfg["bars_per_line_multiple"]
    return max(n, cfg["max_light_bars_per_line"] // n * n)


def needs_own_line(part: Part, s: Section, a: int, b: int, cfg: dict) -> bool:
    """Section s starts inside line a-b, after a rest short enough on paper to
    share the line, but should not: the line starts with a second ending, or
    s has light bars and too few of them there to keep the next lines on its
    8-bar phrases."""
    if odd_end(part, a, s.start - 1, cfg):
        return True
    wide, here = wide_line(cfg), b - s.start + 1
    return (a < s.start <= b < s.end and s.length >= wide and here % wide != 0
            and mostly_light(part.bars, s.start, min(s.end, s.start + wide - 1), cfg))


def odd_end(part: Part, a: int, b: int, cfg: dict) -> bool:
    """The last bars of a section of irregular length, after full lines: a
    second ending, for example. A short line of its own is right, but not for
    a single bar (9 bars are 5 + 4)."""
    n = cfg["bars_per_line_multiple"]
    return any(s.end == b and a > s.start and (a - s.start) % n == 0 and 2 <= b - a + 1 < n for s in part.sections)


def swallows_end(part: Part, a: int, b: int, cfg: dict) -> bool:
    """A full line of 8 that also takes such an end."""
    return odd_end(part, a + wide_line(cfg), b, cfg)


def lockable(part: Part, a: int, b: int, cfg: dict) -> bool:
    """Light bars that stay readable when MuseScore squeezes them onto one line."""
    return part.places(a, b) <= cfg["max_light_bars_per_line"] and mostly_light(part.bars, a, b, cfg)


def loose_lines(part: Part, cfg: dict) -> list[tuple[int, int]]:
    """Pairs of lines of light bars, in one section, that could be one line."""
    starts, out = {s.start for s in part.sections}, []
    for (a, b), (c, d) in zip(part.lines, part.lines[1:]):
        if out and out[-1][1] >= a:
            continue
        if c not in starts and part.places(a, d) <= wide_line(cfg) and mostly_light(part.bars, a, d, cfg) \
                and not any(a < s <= d for s in starts):
            out.append((a, d))
    return out


def check_breaks(part: Part, cfg: dict) -> list[dict]:
    bars, out = part.bars, []
    if not part.lines:
        return out
    last_page = part.page_of_line[-1]
    turns = [p for p in range(last_page) if is_turn(p, cfg)]
    cap = max(page_capacity(part, cfg))
    for a, b in part.choruses:
        pa, pb = part.page_of(a), part.page_of(b)
        if pa == pb:
            continue
        if part.line_of(b) - part.line_of(a) + 1 > cap:
            if any(pa <= t < pb for t in turns):
                out.append(finding("warning", "chorus_on_one_page", span(bars, a, b),
                                   "this chorus is too long for one page and has a page turn inside: "
                                   "put it on two facing pages"))
        else:
            out.append(finding("warning", "chorus_on_one_page", span(bars, a, b),
                               f"this chorus is split across pages {pa + 1} and {pb + 1}"))
    for s in part.sections:
        a, b = part.lines[part.line_of(s.start)]
        left = b - s.start + 1
        if s.start > a and left < min(cfg["min_bars_after_section_start"], s.length):
            out.append(finding("warning", "section_start", str(bars[s.start].number),
                               f"section {s.label} starts with {left} bar left in the line"))
        elif s.start > a and bars[s.start - 1].number != 0 and (
                part.places(a, s.start - 1) > cfg["sparse_line_places"] or needs_own_line(part, s, a, b, cfg)):
            out.append(finding("info", "section_mid_line", str(bars[s.start].number),
                               f"section {s.label} starts in the middle of a line"))
    for p in turns:
        end = max(b for (a, b), q in zip(part.lines, part.page_of_line) if q <= p)
        if end + 1 >= len(bars):
            continue
        if not quiet_turn(bars, end, cfg):
            # A short page could also have ended later (page 1 also holds the title).
            at, size = part.page_of_line.index(p), part.page_of_line.count(p)
            room = max(map(part.page_of_line.count, range(last_page + 1))) - (p == 0)
            move = could_turn(bars, part.lines[at:at + max(size, room)], cfg)
            out.append(finding("warning" if move else "info", "page_turn", span(bars, end, end + 1),
                               f"page turn after page {p + 1} without {cfg['turn_min_rest_bars']} bars of rest"
                               + ("" if move else ", and there is no such rest on that page")))
        for s in part.sections:
            lines = part.line_of(s.end) - part.line_of(s.start) + 1
            if s.start <= end < s.end and lines <= cap and not any(a <= end < b for a, b in part.choruses):
                out.append(finding("warning", "section_split", span(bars, s.start, s.end),
                                   f"section {s.label} is split by the page turn after page {p + 1}"))
    odd = [(a, b) for a, b in part.lines if not line_length_ok(part, a, b, cfg)]
    if odd:
        out.append(finding("info", "bars_per_line", ", ".join(span(bars, a, b) for a, b in odd),
                           "lines whose number of bars is not a multiple of "
                           f"{cfg['bars_per_line_multiple']}: " + ", ".join(str(b - a + 1) for a, b in odd)))
    loose = loose_lines(part, cfg)
    if loose:
        out.append(finding("info", "loose_lines", ", ".join(span(bars, a, b) for a, b in loose),
                           "light bars spread over two lines: they fit on one"))
    for p in range(last_page):
        page = [ln for ln, q in zip(part.lines, part.page_of_line) if q == p]
        if page and len(page) < cfg["min_lines_per_page"]:
            out.append(finding("info", "sparse_page", span(bars, page[0][0], page[-1][1]),
                               f"page {p + 1} is nearly empty"))
    if last_page > 0 and part.page_of_line.count(last_page) == 1:
        out.append(finding("info", "short_last_page", span(bars, *part.lines[-1]), "only one line on the last page"))
    sparse = [(a, b) for a, b in part.lines if part.places(a, b) <= cfg["sparse_line_places"]
              and not odd_end(part, a, b, cfg)]
    if sparse and len(part.lines) > 1:
        out.append(finding("info", "sparse_line", ", ".join(span(bars, a, b) for a, b in sparse),
                           "nearly empty lines"))
    return out


# ── Proposed breaks ──────────────────────────────────────────────────
# Two shortest-path searches, costs ordered like the rules: lines first
# (from bars), then pages (from lines). How many bars and lines really fit
# is only known once MuseScore has laid the part out, so this is a proposal.

def page_capacity(part: Part, cfg: dict) -> tuple[int, int]:
    """Systems that fit on page 1 and on the others, from full pages when there are.

    A page ended by a break, like the last one, only shows that its lines fit."""
    n = [part.page_of_line.count(p) for p in range(max(part.page_of_line, default=0) + 1)]
    ends = {p: b for (_, b), p in zip(part.lines, part.page_of_line)}
    full = [p for p in range(len(n) - 1) if p in ends and not {"page", "section"} & set(part.bars[ends[p]].raw["breaks"])]
    first = n[0] if 0 in full else max(n[0], cfg["systems_first_page"])
    other = max(n[1:]) if any(p > 0 for p in full) else max([cfg["systems_per_page"]] + n[1:])
    return first, other


def holds(a: int, b: int, spans_: list[tuple[int, int]]) -> bool:
    return any(a <= x and y <= b for x, y in spans_)


@dataclass
class Limits:
    """What trials in MuseScore showed (auto mode). Spans of bars that do not fit."""
    line: list[tuple[int, int]] = field(default_factory=list)
    page: list[tuple[int, int]] = field(default_factory=list)
    extra_systems: int = 0   # tried beyond the estimated page capacity
    keep_breaks: bool = True
    lock: list[tuple[int, int]] = field(default_factory=list)  # lines that fit only when locked
    line_ends: tuple[int, ...] = ()  # bars where a line must end, whatever its length


def plan_lines(part: Part, cfg: dict, limits: Limits | None = None) -> list[tuple[int, int]]:
    bars, units = part.bars, part.units
    limits = limits or Limits()
    starts = {s.start: s for s in part.sections}
    fixed = {"line", "page", "section"} if limits.keep_breaks else {"section"}
    forced = {b.index for b in bars if set(b.raw["breaks"]) & fixed} | set(limits.line_ends)

    kept = set(part.locked) if limits.keep_breaks else set()
    forced |= {b for _, b in kept} | {a - 1 for a, _ in kept}
    n, wide = cfg["bars_per_line_multiple"], wide_line(cfg)

    best = [0.0] + [float(BIG)] * len(units)
    back = [0] * (len(units) + 1)
    for j in range(1, len(units) + 1):
        if any(x <= units[j - 1][1] < y for x, y in kept):
            continue
        for i in range(j - 1, -1, -1):
            a, b = units[i][0], units[j - 1][1]
            if (a, b) in kept:
                best[j], back[j] = best[i] + 1, i
                break
            if j - i > cfg["max_light_bars_per_line"] and not any(y == b for _, y in kept):
                break
            if any(units[k][1] in forced for k in range(i, j - 1)):
                break
            if bars[b].raw.get("joined") and b not in forced:
                break  # inside a 2- or 4-bar repeat
            if i < j - 1 and holds(a, b, limits.line):
                break
            places = j - i - (1 if bars[a].number == 0 else 0)
            light = mostly_light(bars, a, b, cfg)
            if places > cfg["max_bars_per_line"] and not light:
                continue
            inside = [s for k, s in starts.items() if a < k <= b and bars[k - 1].number != 0]
            goal = wide if light else n
            cost = 1.0 + 0.5 * n / goal * abs(places - goal)
            for s in inside:
                short = b - s.start + 1 < min(cfg["min_bars_after_section_start"], s.length)
                # After a nearly empty stretch (one long rest), sharing the line is right.
                lone = part.places(a, s.start - 1) <= cfg["sparse_line_places"]
                cost += 1000 if short else 1 if lone and not needs_own_line(part, s, a, b, cfg) else 6
            if not line_length_ok(part, a, b, cfg):
                cost += 20
            if part.two_hands:
                # A line shows the bass staff throughout: better to start one where the left hand enters or stops.
                cost += 4 * sum((k in part.two_hands) != (k - 1 in part.two_hands) for k in range(a + 1, b + 1))
            if odd_end(part, a, b, cfg):
                cost = 1.0
            elif places <= cfg["sparse_line_places"]:
                cost += 4
            if best[i] + cost < best[j]:
                best[j], back[j] = best[i] + cost, i
    out, j = [], len(units)
    while j > 0:
        out.append((units[back[j]][0], units[j - 1][1]))
        j = back[j]
    return out[::-1]


def plan_pages(part: Part, lines: list[tuple[int, int]], cfg: dict, limits: Limits | None = None) -> list[int]:
    """Indexes of the lines that end a page (the last line excluded)."""
    limits = limits or Limits()
    first, other = (c + limits.extra_systems for c in page_capacity(part, cfg))
    bars, n = part.bars, len(lines)
    forced = {b.index for b in bars if "page" in b.raw["breaks"]} if limits.keep_breaks else set()

    def room(first_line: int, page: int) -> int:
        """The line after the last one that fits on a page starting with first_line."""
        k = first_line + 1
        while k < min(n, first_line + (first if page == 0 else other)) \
                and not holds(lines[first_line][0], lines[k][1], limits.page):
            k += 1
        return k

    def boundary(first_line: int, k: int, page: int) -> float:
        """Cost of a page from first_line to k."""
        end, cost, turn = lines[k][1], 0.0, is_turn(page, cfg)
        size = k - first_line + 1
        cost += 400 * (size < cfg["min_lines_per_page"]) + max(0, other / 2 - size)
        for a, b in part.choruses:
            if a <= end < b:
                needs = sum(1 for x, y in lines if y >= a and x <= b)
                fits = needs <= other and not holds(a, b, limits.page)
                cost += 100000 if fits or turn else 10
        if turn:
            if not quiet_turn(bars, end, cfg):
                cost += 2000 if could_turn(bars, lines[first_line:room(first_line, page)], cfg) else 40
            # More than a page (60): the checker asks for it.
            cost += 150 * any(s.start <= end < s.end and sum(1 for x, y in lines if y >= s.start and x <= s.end) <= other
                              for s in part.sections)
        elif any(s.start <= end < s.end for s in part.sections):
            cost += 3
        return cost

    # state: (lines placed, pages used)
    best: dict[tuple[int, int], tuple[float, int]] = {(0, 0): (0.0, 0)}
    for done in range(n):
        for page in range(done + 1):
            if (done, page) not in best:
                continue
            base = best[(done, page)][0]
            for k in range(done, min(n, done + (first if page == 0 else other))):
                if k > done and holds(lines[done][0], lines[k][1], limits.page):
                    break
                # One line alone on the last page: worth moving a break, not adding a page.
                last = 40 if page > 0 and k == done else 0
                # The squares make pages evenly filled, all else being equal.
                cost = base + 60 + 0.05 * (k - done + 1) ** 2 + (last if k == n - 1 else boundary(done, k, page))
                key = (k + 1, page + 1)
                if key not in best or cost < best[key][0]:
                    best[key] = (cost, done)
                if lines[k][1] in forced:
                    break
    done, page = min((k for k in best if k[0] == n), key=lambda k: best[k][0])
    ends = []
    while page > 0:
        ends.append(done - 1)
        done, page = best[(done, page)][1], page - 1
    return sorted(ends)[:-1]


def laid_out(part: Part, lines: list[tuple[int, int]], page_ends: list[int]) -> Part:
    """The part as it would be with this plan."""
    return replace(part, lines=lines, page_of_line=[sum(1 for e in page_ends if e < k) for k in range(len(lines))])


def plan(part: Part, cfg: dict, limits: Limits | None = None) -> tuple[list[tuple[int, int]], list[int]]:
    """Lines, and the indexes of those that end a page.

    Page turns come before bars per line in the rules, but lines are planned
    first: when a turn is bad, also try to end a line on each rest of that page.
    """
    limits = limits or Limits()

    def attempt(ends: tuple[int, ...]) -> tuple[tuple, tuple[int, ...], list, list]:
        lim = replace(limits, line_ends=ends)
        lines = plan_lines(part, cfg, lim)
        pages = plan_pages(part, lines, cfg, lim)
        return layout_score(laid_out(part, lines, pages), cfg), ends, lines, pages

    best = attempt(())
    rest_ends = [b for a, b in part.units[:-1] if quiet_turn(part.bars, b, cfg)]
    for _ in range(4):
        _, ends, lines, pages = best
        at, options = 0, []
        for p, e in enumerate(pages):
            a, b = lines[at][0], lines[e][1]
            if is_turn(p, cfg) and not quiet_turn(part.bars, b, cfg):
                later = lines[min(e + 2, len(lines) - 1)][1]
                options += [i for i in rest_ends if a <= i <= later and i not in ends]
            at = e + 1
        tried = min((attempt((*ends, i)) for i in options), key=lambda t: t[0], default=best)
        if tried[0] >= best[0]:
            break
        best = tried
    return best[2], best[3]


def propose(part: Part, cfg: dict) -> dict[str, Any]:
    lines, page_ends = plan(part, cfg)
    pages, at = [], 0
    for e in page_ends + [len(lines) - 1]:
        pages.append([span(part.bars, a, b) for a, b in lines[at:e + 1]])
        at = e + 1
    return {
        "line_breaks_after": [part.bars[b].number for k, (_, b) in enumerate(lines[:-1]) if k not in page_ends],
        "page_breaks_after": [part.bars[lines[e][1]].number for e in page_ends],
        "pages": pages,
    }


# In the order of SPECS.md, "Part layout checker".
LAYOUT_RULES = ("chorus_on_one_page", "section_start", "page_turn", "bars_per_line", "loose_lines", "sparse_page",
                "section_split", "section_mid_line", "sparse_line", "short_last_page")


# ── Writing the breaks ───────────────────────────────────────────────

class LayoutError(Exception):
    pass


def layout_score(part: Part, cfg: dict) -> tuple[int, ...]:
    """How many places break each rule, most important rule first, then pages. Lower is better.

    A bad page turn that no break can avoid (severity info) does not count."""
    count = dict.fromkeys(LAYOUT_RULES, 0)
    for f in check_breaks(part, cfg):
        if f["rule"] != "page_turn" or f["severity"] == "warning":
            count[f["rule"]] += f["measures"].count(",") + 1
    return (*count.values(), max(part.page_of_line, default=0) + 1)


def current_breaks(part: Part) -> dict[int, str]:
    """Line and page breaks by bar index."""
    return {b.index: "page" if "page" in b.raw["breaks"] else "line" for b in part.bars
            if set(b.raw["breaks"]) & {"line", "page"}}


def break_request(part: Part, want: dict[int, str], replace: bool,
                  locks: list[tuple[int, int]] | None = None) -> dict[str, Any]:
    """What setPartBreaks must change. Without replace, existing breaks and
    locks stay; a line break may become a page break, never the reverse.
    locks: lines to lock. A lock ends its line, so it takes no line break."""
    now, locks = current_breaks(part), sorted(set(locks or []))
    if not replace:
        locks = [x for x in locks if x not in part.locked]
    same = replace and locks == sorted(part.locked)
    ends = {b for _, b in locks} | (set() if replace else {b for _, b in part.locked})
    want = {i: t for i, t in want.items() if t == "page" or i not in ends}
    put = {i: t for i, t in want.items() if now.get(i) != t and (replace or now.get(i) != "page")}
    clear = [i for i in now if replace and i not in want]
    return {"set": [{"tick": part.bars[i].tick, "type": t} for i, t in sorted(put.items())],
            "clear": [part.bars[i].tick for i in clear],
            "unlock": bool(replace and part.locked and not same),
            "lock": [] if same else [{"start": part.bars[a].tick, "end": part.bars[b].tick} for a, b in locks]}


def asks_something(request: dict[str, Any]) -> bool:
    return any(request.values())


def squeezed(part: Part, want: dict[int, str], replace: bool, real: Part, cfg: dict) -> list[tuple[int, int]]:
    """With given breaks: the lines between two breaks that MuseScore wrapped
    (real is its layout) and that a lock can hold together."""
    ends = sorted(set(want) | (set() if replace else set(current_breaks(part)) | {b for _, b in part.locked})
                  | {len(part.bars) - 1})
    lines = zip([0] + [e + 1 for e in ends], ends)
    return [(a, b) for a, b in lines if real.lines[real.line_of(a)][1] < b and lockable(part, a, b, cfg)]


def parse_breaks(part: Part, breaks: Any) -> dict[int, str]:
    """{"line_breaks_after": [numbers], "page_breaks_after": [numbers]} by bar index."""
    keys = {"line_breaks_after": "line", "page_breaks_after": "page"}
    if not isinstance(breaks, dict) or not breaks or set(breaks) - {*keys, "pages"}:
        raise LayoutError('breaks must be "auto" or {"line_breaks_after": [...], "page_breaks_after": [...]}')
    out: dict[int, str] = {}
    for key, kind in keys.items():
        for number in breaks.get(key) or []:
            found = [b.index for b in part.bars if b.number == number]
            if len(found) != 1:
                raise LayoutError(f"{len(found)} bars have the number {number!r}")
            if found[0] == len(part.bars) - 1:
                raise LayoutError(f"bar {number} is the last one: no break after it")
            out[found[0]] = kind
    return out


def plan_breaks(part: Part, cfg: dict, limits: Limits) -> tuple[list[tuple[int, int]], list[int], dict[int, str]]:
    lines, ends = plan(part, cfg, limits)
    return lines, ends, {b: "page" if k in ends else "line" for k, (_, b) in enumerate(lines[:-1])}


def learn(limits: Limits, lines: list[tuple[int, int]], page_ends: list[int], real: Part, cfg: dict) -> bool:
    """Compare a plan with the layout MuseScore made of it; True when something did not fit."""
    def new(known: list, span_: tuple[int, int]) -> bool:
        if span_ in known:
            return False
        known.append(span_)
        return True

    found = False
    for a, b in lines:
        end = real.lines[real.line_of(a)][1]
        if end < b and lockable(real, a, b, cfg) and new(limits.lock, (a, b)):
            found = True
        elif end < b:
            found |= new(limits.line, (a, next(y for x, y in real.units if x <= end + 1 <= y)))
    if found:
        return True  # pages mean nothing until the lines hold
    at = 0
    for e in page_ends + [len(lines) - 1]:
        a, b = lines[at][0], lines[e][1]
        page = real.page_of(a)
        if real.page_of(b) != page:
            over = next(ln for ln, p in zip(real.lines, real.page_of_line) if p > page)
            found |= new(limits.page, (a, over[1]))
        at = e + 1
    return found


# ── The same pages in a section ──────────────────────────────────────

# Never made worse to look like the others.
KEPT_RULES = ("chorus_on_one_page", "section_start", "page_turn", "sparse_page")


def alike_groups(parts: list[Part], cfg: dict) -> dict[str, list[Part]]:
    """Parts of the same section, by `sections_alike`."""
    out = {}
    for name, pattern in (cfg.get("sections_alike") or {}).items():
        found = [p for p in parts if re.search(pattern, p.content["staves"][0]["instrument_id"] or "", re.I)]
        if len(found) > 1:
            out[name] = found
    return out


def ends_of(part: Part) -> dict[int, str]:
    """The end of every line but the last, as breaks."""
    pages = part.page_of_line
    return {b: "page" if pages[k + 1] != pages[k] else "line" for k, (_, b) in enumerate(part.lines[:-1])}


def ends_like(part: Part, model: Part, pages: int) -> dict[int, str]:
    """Breaks that give `part` the first `pages` pages of `model`, then its own.
    An end inside one of its multi-measure rests is left out."""
    ends = ends_of(model)
    stops = [b for b, t in ends.items() if t == "page"]
    if pages <= len(stops):
        stop = stops[pages - 1]
        ends = {b: t for b, t in ends.items() if b <= stop} | {b: t for b, t in ends_of(part).items() if b > stop}
    return {e: t for e, t in ends.items() if not any(a <= e < b for a, b in part.units)}


def unlike(a: Part, b: Part) -> tuple[int, int]:
    """Pages, then lines, that start in one part and not in the other."""
    def starts(p: Part, kind: str | None) -> set[int]:
        return {e for e, t in ends_of(p).items() if kind is None or t == kind}
    return len(starts(a, "page") ^ starts(b, "page")), len(starts(a, None) ^ starts(b, None))


def total_unlike(parts: list[Part]) -> tuple[int, int]:
    found = [unlike(a, b) for i, a in enumerate(parts) for b in parts[i + 1:]]
    return sum(p for p, _ in found), sum(n for _, n in found)


def good_enough(new: Part, old: Part, cfg: dict) -> bool:
    """Whether a part may take a layout that looks like the others'."""
    a, b = list(layout_score(new, cfg)), layout_score(old, cfg)
    # A short page is fine when a chorus starts on the next one.
    for end in (e for e, t in ends_of(new).items() if t == "page"):
        page = new.page_of(end)
        if new.page_of_line.count(page) < cfg["min_lines_per_page"] and any(s == end + 1 for s, _ in new.choruses):
            a[LAYOUT_RULES.index("sparse_page")] -= 1
    kept = [LAYOUT_RULES.index(r) for r in KEPT_RULES]
    small = [i for i in range(len(LAYOUT_RULES)) if i not in kept]
    return (a[-1] <= b[-1] and all(a[i] <= b[i] for i in kept)
            and sum(a[i] for i in small) <= sum(b[i] for i in small) + cfg["alike_tolerance"])


def section_lines(raw_part: dict) -> list[dict[str, Any]]:
    """Lines of a part where the section letters and titles are not at one height, and
    the titles that reach the next letter with the share of their length that fits."""
    lines: dict[int, list[dict]] = {}
    for m in raw_part.get("section_marks") or []:
        lines.setdefault(m["line"], []).append(m)
    out = []
    for marks in lines.values():
        long = []
        for m in marks:
            nxt = min((n["x0"] for n in marks if n["tick"] > m["tick"]), default=None)
            if m["title"] and nxt is not None and m["x1"] + 0.3 > nxt:
                long.append({"tick": m["tick"], "title": plain_text(m["text"]),
                             "fits": max(0, round((nxt - 0.5 - m["x0"]) / (m["x1"] - m["x0"]), 2))})
        ys = [m["y"] for m in marks]
        if long or max(ys) - min(ys) > 0.1:
            out.append({"ticks": sorted({m["tick"] for m in marks}), "too_long": long})
    return out


def check_section_heights(part: Part, raw_part: dict) -> list[dict]:
    out = []
    for line in section_lines(raw_part):
        bars = ", ".join(str(bar_at(part.bars, t).number) for t in line["ticks"])
        why = "section letters at different heights on one line (align_sections fixes this)"
        if line["too_long"]:
            why = "titles that run into the next section letter: " + ", ".join(
                f'"{t["title"]}" (room for about {t["fits"]:.0%} of it)' for t in line["too_long"]) + (
                " (align_sections fixes this when the line has room, else a shorter title)")
        out.append(finding("warning", "section_heights", bars, why))
    return out


def part_signature(raw_part: dict) -> list:
    """What writing breaks must not change. A text's minimum distance is left
    out: texts_below_staff resets it in the parts (D45)."""
    c = raw_part["content"]
    texts = [{k: v for k, v in t.items() if k != "min_distance"} for t in c["texts"]]
    return [[{k: v for k, v in b.items() if k != "breaks"} for b in c["bars"]], c["harmonies"], texts, c["marks"]]


def check_piano(part: Part, raw: dict, cfg: dict) -> list[dict]:
    from musescore_bridge import piano  # it uses this module

    out = []
    for kept, severity, why in ((False, "warning", "an empty bass staff (piano_staves fixes this)"),
                                (True, "info", "a bass staff without music, kept by a text or another mark")):
        lines = [span(part.bars, a, b) for a, b, mark in piano.empty_lines(raw, cfg) if mark == kept]
        if lines:
            out.append(finding(severity, "piano_staves", ", ".join(lines), why))
    return out


def check_part(raw: dict, sections: list[Section], cfg: dict) -> dict[str, Any]:
    part = make_part(raw, sections, cfg)
    bars = part.bars
    hide = hidden_by_rule(bars, part.family, cfg)
    over = sorted({i for h in part.content["harmonies"] if h["visible"]
                   for i in [bar_at(bars, h["tick"]).index] if i in hide})
    found = []
    if over:
        found.append(finding("warning", "chords_on_rests", spans(bars, over),
                             "chord symbols visible over rests (hide_chords_on_rests or place_chord_symbols fixes this)"))
    from musescore_bridge import symbols  # it uses this module

    written = symbols.over_notes(part)
    if written:
        found.append(finding("warning", "chords_on_notes", spans(bars, written),
                             "chord symbols over written notes, not a solo (place_chord_symbols fixes this)"))
    found += (check_rests(part, cfg) + check_repeats(part) + check_texts_on_rests(part, raw) + check_texts(part, raw, cfg) + check_on_staff(part, raw) + check_measure_numbers(part, raw, cfg)
              + check_section_heights(part, raw) + check_piano(part, raw, cfg)
              + check_numbers(part) + check_breaks(part, cfg))
    out: dict[str, Any] = {
        "part": part.title,
        "family": part.family,
        "pages": [[span(bars, a, b) for (a, b), q in zip(part.lines, part.page_of_line) if q == p]
                  for p in range(max(part.page_of_line, default=-1) + 1)],
        "multi_measure_rests": [span(bars, a, b) for a, b in part.units if b > a],
        "breaks": [{"after": b.number, "type": t} for b in bars for t in b.raw["breaks"]],
        "findings": found,
    }
    if part.choruses:
        out["choruses"] = [span(bars, a, b) for a, b in part.choruses]
    if any(f["rule"] in LAYOUT_RULES for f in found):
        out["proposed"] = propose(part, cfg)
    return out


def fills_blocking(raw: dict, cfg: dict) -> list[str]:
    """Fills still to write. When only some of the parts were read, in those
    only: the others' chord symbols aren't known, and those hidden in the
    conductor's score alone would look missing."""
    from musescore_bridge import fills, symbols  # they use this module

    some = len(raw.get("parts", [])) < len(raw.get("part_titles", []))
    read = {st for same in symbols.main_staves(raw) for st in same.values()}
    return [f"{f['name']}, bars {f['measures']}: a fill without its slashes or chord symbols (write_fills fixes this)"
            for f in fills.plan(raw, cfg)["report"] if not some or f["staff"] in read]


def dragged_texts(main: dict) -> list[dict]:
    """Staff and system texts of the main score with a negative minimum distance,
    left by a drag: autoplace lets them into the staff (D47). prepare_conductor
    resets them."""
    if not main:
        return []
    bars = make_bars(main)
    return [{"measure": bar_at(bars, t["tick"]).number, "staff": t["staff"],
             "name": "system" if t["system"] else staff_label(main["staves"][t["staff"]]),
             "text": plain_text(t["text"])}
            for t in sorted(main["texts"], key=lambda t: (t["tick"], t["staff"])) if t.get("min_distance", 0) < 0]


# What a step switched off in the preferences (steps_off, D49) no longer
# blocks the export: the part findings it would fix.
OFF_RULES = {"place_chord_symbols": {"chords_on_notes"}, "texts_below_staff": {"texts_below"},
             "number_section_bars": {"bar_numbers"}, "piano_staves": {"piano_staves"}}


def check(raw: dict, cfg: dict) -> dict[str, Any]:
    off = set(cfg.get("steps_off") or [])
    sections = score_sections(raw)
    bars = make_bars(reference(raw)) if reference(raw) else []
    out: dict[str, Any] = {
        "sections": [{"label": s.label, "measures": span(bars, s.start, s.end), "bars": s.length} for s in sections],
        "chord_symbols": check_chords_agree(raw, sections, cfg),
        "rests_in_bars": rest_spelling(raw),
        "parts": [check_part(p, sections, cfg) for p in raw["parts"]],
    }
    skip = set().union(*(OFF_RULES.get(k, set()) for k in off))
    for p in out["parts"]:
        p["findings"] = [f for f in p["findings"] if f["rule"] not in skip]
    blocking = [f"chord symbols: {f['message']}" for f in out["chord_symbols"]]
    named = [bar_at(bars, t).number for t in named_marks(reference(raw))] if bars else []
    if named:
        blocking.append(f"bars {', '.join(map(str, named))}: section names in the rehearsal marks instead of letters "
                        "(title_sections fixes this)")
    where: dict[str, list[int]] = {}
    for n, problem in meter.check_tempos(reference(raw)) + meter.check(reference(raw)) if bars else []:
        where.setdefault(problem, []).append(n)
    blocking += [f"time signature, bars {', '.join(map(str, ns))}: {p}" for p, ns in where.items()]
    if bars and meter.suggestions(reference(raw)):
        out["suggestions"] = meter.suggestions(reference(raw))
    if raw["main"]:
        from musescore_bridge import fills, mutes, piano  # they use this module

        blocking += fills_blocking(raw, cfg) if "write_fills" not in off else []
        on_staff = raw.get("main_texts_on_staff") or []
        if on_staff:
            main_bars = make_bars(raw["main"])
            blocking.append("conductor's score, bars " + ", ".join(sorted({str(bar_at(main_bars, t["tick"]).number)
                                                                          for t in on_staff}, key=int))
                            + ": " + on_staff_message(on_staff))
        dragged = dragged_texts(raw["main"])
        if dragged:
            blocking.append("conductor's score, bars " + ", ".join(sorted({str(d["measure"]) for d in dragged}, key=int))
                            + ": texts dragged by hand that may sit on the staff (prepare_conductor fixes this)")
        if "announce_mutes" not in off:
            blocking += [f"{f['name']}, bar {f['measure']}: \"{f['mute']}\" is not announced on the rests before it "
                         "(announce_mutes fixes this)" for f in mutes.plan(raw, cfg)["report"]]
        if "piano_staves" not in off:
            blocking += [f"{f['name']}, bars {f['measures']}: the same slashes in both staves (piano_staves fixes this)"
                         for f in piano.plan(raw, cfg)["report"]]
    blocking += [f"{n['part']}: the instrument name should be {n['now']} (unify_notation fixes this)"
                 for n in notation.name_changes(raw["parts"], cfg)]
    for c in notation_changes(raw["main"], notation.plan(raw["main"], cfg)) if raw["main"] else []:
        blocking.append(f"{c['was']} should be written {c['now']}, bars {c['measures']} (unify_notation fixes this)")
    blocking += [f"{f['name']}, bars {f['measures']}: {f['message']}" for f in out["rests_in_bars"]]
    blocking += [f"{p['part']}, bars {f['measures']}: {f['message']}" for p in out["parts"] for f in p["findings"]
                 if f["severity"] != "info"]
    if not raw["parts"]:
        blocking.append("no part was checked")
    out["export"] = {"ready": not blocking, "checked": [p["part"] for p in out["parts"]], "blocking": blocking}
    if not raw["main"]:
        out["note"] = ("read from a part's tab: chord symbols and rests were checked in these parts only, not in the "
                       "main score")
    if not raw["part_titles"]:
        out["note"] = ("this score has no parts yet: open the Parts dialog in MuseScore and choose Open all, "
                       "then go back to the main score's tab")
    return out
