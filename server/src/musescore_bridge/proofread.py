"""Proofreading (M30, DECISIONS.md D39): likely mistakes in the written winds.

Pure Python on the plugin's replies: getScoreInfo, the main score's content
(getPartLayout) and readPassage for each wind staff. Only reports. Everything
is compared by tick; a finding must be worth a look, so a note is reported
only when nothing explains it, and the same remark is made once.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

import yaml

from musescore_bridge import layout
from musescore_bridge.copying import staff_instrument
from musescore_bridge.pitch import PitchError, midi_tpc_to_pitch
from musescore_bridge.reading import (
    HAIRPIN_TYPES, articulation_names, concert_chord_text, dynamic_name, frac_str, plain_text, staff_out)
from musescore_bridge.texts import BRASS, technique_of
from musescore_bridge.validator.config import DEFAULT_CONFIG_DIR, Config
from musescore_bridge.validator.harmony import ChordProfile, chord_profile

SECTION_IDS = (("saxes", "sax"), ("trumpets", "trumpet|flugelhorn|cornet"), ("trombones", "trombone"))
ORDER = {"warning": 0, "info": 1}
WAH = re.compile(r"other: .*(open|closed)", re.I)
# Commented at every note, up to comment_places; the others at their first place only.
NOTE_CHECKS = ("unison_break", "doubling_break", "suspect_note", "range_extreme", "range_practical")


class ProofreadError(Exception):
    pass


def load_config(config_dir: Path | None = None) -> dict[str, Any]:
    return yaml.safe_load((Path(config_dir or DEFAULT_CONFIG_DIR) / "proofread.yaml").read_text(encoding="utf-8"))


@dataclass
class Attack:
    tick: int
    end: int  # ties included
    notes: dict[int, str]  # midi -> concert name
    marks: frozenset[str]

    @property
    def pcs(self) -> set[int]:
        return {m % 12 for m in self.notes}


@dataclass
class Player:
    staff: int
    name: str
    instrument: str | None
    section: str | None
    attacks: list[Attack] = field(default_factory=list)
    dynamics: list[tuple[int, str]] = field(default_factory=list)
    hairpins: list[tuple[int, int, str]] = field(default_factory=list)
    slurs: set[tuple[int, int]] = field(default_factory=set)
    texts: list[tuple[int, str]] = field(default_factory=list)
    solo: list[tuple[int, int]] = field(default_factory=list)  # slashes: improvised

    def __post_init__(self):
        self.at: dict[int, Attack] = {}

    def index(self) -> None:
        self.attacks.sort(key=lambda a: a.tick)
        self.at = {a.tick: a for a in self.attacks}

    def ticks(self, a: int, b: int) -> list[int]:
        """Attacks from a to b, both included."""
        return [x.tick for x in self.attacks if a <= x.tick <= b]

    def dynamic_at(self, tick: int) -> str | None:
        return next((d for t, d in reversed(self.dynamics) if t <= tick), None)


def section_of(info: dict, instrument: str | None, cfg: Config) -> str | None:
    if instrument in cfg.ranges:
        return cfg.ranges[instrument]["section"]
    return next((s for s, rx in SECTION_IDS if re.search(rx, info.get("instrument_id") or "")), None)


def make_player(info: dict, raw: dict, main: dict, imap: dict, cfg: Config) -> Player:
    """One wind staff, all voices together, without its slashes."""
    k, whole = info["index"], 4 * raw["division"]
    instrument = staff_instrument(info, imap)
    p = Player(k, staff_out(info)["name"], instrument, section_of(info, instrument, cfg))
    for b in main["bars"]:
        s = b["staves"][k]
        if s["slashes"]:
            p.solo.append((s.get("first_slash", b["tick"]), b["tick"] + b["len"]))
    merged: dict[int, Attack] = {}
    for v in raw["voices"]:
        open_ties: dict[int, Attack] = {}
        events = v["events"]
        for i, e in enumerate(events):
            length = Fraction(e["duration"]["n"], e["duration"]["d"])
            if e.get("tuplet"):
                length = length * e["tuplet"]["normal"] / e["tuplet"]["actual"]
            end = e["tick"] + int(length * whole)
            if i + 1 < len(events):
                end = min(end, events[i + 1]["tick"])
            ties, open_ties = open_ties, {}
            if e.get("kind") != "chord" or any(a <= e["tick"] < b for a, b in p.solo):
                continue
            marks = frozenset(articulation_names(e.get("artics") or [], "", [], e.get("lines")))
            fresh = {}
            for n in e["notes"]:
                held = ties.get(n["pitch"]) if n["tie_back"] else None
                if held:
                    held.end = max(held.end, end)
                    # A mark on the last tied note (a fall) belongs to the whole note.
                    held.marks |= marks
                    if n["tie_forward"]:
                        open_ties[n["pitch"]] = held
                    continue
                try:
                    fresh[n["pitch"]] = midi_tpc_to_pitch(n["pitch"], n["tpc1"])
                except PitchError:
                    fresh[n["pitch"]] = f"midi:{n['pitch']}"
            if fresh:
                a = merged.get(e["tick"])
                if a:  # another voice attacks at the same time
                    a.notes |= fresh
                    a.end, a.marks = max(a.end, end), a.marks | marks
                else:
                    a = merged[e["tick"]] = Attack(e["tick"], end, fresh, marks)
                open_ties |= {n["pitch"]: a for n in e["notes"] if n["tie_forward"] and n["pitch"] in fresh}
    p.attacks = list(merged.values())
    p.index()
    p.dynamics = sorted((d["tick"], dynamic_name(d.get("dynamic_type"), d.get("text")) or "?") for d in raw["dynamics"])
    p.hairpins = sorted((h["tick"], h["end_tick"], HAIRPIN_TYPES.get(h.get("type"), ("hairpin", False))[0])
                        for h in raw["hairpins"])
    p.slurs = {(s["tick"], s["end_tick"]) for s in raw["slurs"] if s["end_tick"] > s["tick"]}
    p.texts = sorted((t["tick"], plain_text(t["text"])) for t in raw["texts"] if t["kind"] != "system")
    return p


class Proof:
    def __init__(self, info: dict, main: dict, players: list[Player], rules: dict, cfg: Config):
        self.rules, self.cfg, self.players = rules, cfg, players
        self.whole = 4 * info["division"]
        self.bars = layout.make_bars(main)
        self.tempos = sorted((t["tick"], t["tempo_bps"]) for t in info.get("tempos", []) if t.get("tempo_bps"))
        self.division = info["division"]
        self.chords = self.read_chords(main)
        self.sections = {s: [p for p in players if p.section == s] for s, _ in SECTION_IDS}
        self.concert = "" if main["concert_pitch"] else " (concert)"
        self.found: list[dict] = []

    # ── positions ──

    def length(self, key: str) -> int:
        return int(Fraction(str(self.rules[key])) * self.whole)

    def where(self, tick: int) -> str:
        b = layout.bar_at(self.bars, tick)
        beat = Fraction(tick - b.tick, self.whole) * (b.raw["timesig"] or {"d": 4})["d"]
        n, rest = divmod(beat, 1)
        return f"m.{b.number} beat {n + 1}" + (f"+{frac_str(rest)}" if rest else "")

    def seconds(self, a: int, b: int) -> float:
        """Playing time from tick a to b, repeats ignored."""
        marks = [(0, 2.0), *self.tempos]
        total = 0.0
        for i, (t, bps) in enumerate(marks):
            stop = marks[i + 1][0] if i + 1 < len(marks) else max(b, t)
            lo, hi = max(a, t), min(b, stop)
            if hi > lo:
                total += (hi - lo) / self.division / bps
        return total

    def add(self, check: str, tick: int, players: list[Player], message: str, comment: str,
            together: bool = False) -> None:
        """comment: the short text for the score; together: one for all the players, on the top staff."""
        severity = self.rules["severity"].get(check, "info")
        if severity not in ORDER:  # off; YAML reads a bare off as False
            return
        self.found.append({"check": check, "severity": severity, "tick": tick, "message": message,
                           "comment": comment, "together": together, "players": sorted(players, key=lambda p: p.staff)})

    # ── harmony ──

    def read_chords(self, main: dict) -> list[tuple[int, str, list[ChordProfile]]]:
        staves = {s["index"]: s for s in main["staves"]}
        at: dict[int, list[str]] = {}
        for h in main["harmonies"]:
            shown = plain_text(h["text"])
            text = concert_chord_text(shown, staves.get(h["staff"]), main["concert_pitch"])[0] if shown else ""
            if text not in at.setdefault(h["tick"], []):
                at[h["tick"]].append(text)
        out = []
        for tick, texts in sorted(at.items()):
            profiles = [chord_profile(t) for t in texts]
            # One symbol that can't be read: nothing is judged until the next chord.
            out.append((tick, " or ".join(texts), [] if None in profiles else profiles))
        return out

    def chords_for(self, a: Attack) -> list[tuple[str, list[ChordProfile]]]:
        """The chords a note may belong to: those it sounds over, and the next one when it anticipates it."""
        early = a.tick + self.length("anticipation")
        out = []
        for i, (tick, text, profiles) in enumerate(self.chords):
            end = self.chords[i + 1][0] if i + 1 < len(self.chords) else 10 ** 12
            if tick < a.end and end > a.tick or a.tick < tick <= early:
                out.append((text, profiles))
        return out

    def foreign(self, a: Attack) -> dict[int, str]:
        """{midi: name} for the notes that fit none of their chords."""
        chords = self.chords_for(a)
        if not chords or any(not p for _, p in chords):
            return {}
        return {m: name for m, name in a.notes.items()
                if not any(self.fits(c, (m - c.root) % 12) for _, profiles in chords for c in profiles)}

    def fits(self, c: ChordProfile, rel: int) -> bool:
        if c.category(rel) in ("tone", "tension"):
            return True
        third = {r for r in (3, 4) if c.category(r) == "tone"}
        kind = "minor" if third == {3} and c.category(7) == "tone" else "sus" if not third and c.category(5) == "tone" else None
        return rel in self.rules["also_fits"].get(kind, [])

    def explained(self, p: Player, a: Attack, midi: int) -> bool:
        """Short, and the line reaches or leaves it by step: passing, neighbour, approach."""
        if a.end - a.tick < self.length("min_length"):
            return True
        if a.end - a.tick > self.length("passing_max"):
            return False
        i = p.attacks.index(a)
        step = self.rules["step_semitones"]
        near = []
        if i and a.tick - p.attacks[i - 1].end < self.length("passing_max"):
            near.append(p.attacks[i - 1])
        if i + 1 < len(p.attacks) and p.attacks[i + 1].tick - a.end < self.length("passing_max"):
            near.append(p.attacks[i + 1])
        return any(1 <= abs(midi - m) <= step for n in near for m in n.notes)

    def planing(self, tick: int, group: list[Player]) -> bool:
        """The whole section slides in parallel by step, to or from this chord."""
        for way in (-1, 1):
            moves = set()
            for p in group:
                i = p.attacks.index(p.at[tick]) + way
                if not 0 <= i < len(p.attacks) or len(p.attacks[i].notes) != len(p.at[tick].notes):
                    break
                gap = p.attacks[i].tick - p.at[tick].end if way > 0 else tick - p.attacks[i].end
                if gap >= self.whole // 4:
                    break
                moves |= {a - b for a, b in zip(sorted(p.attacks[i].notes), sorted(p.at[tick].notes))}
            else:
                if len(moves) == 1 and 1 <= abs(min(moves)) <= self.rules["step_semitones"]:
                    return True
        return False

    def check_notes(self) -> None:
        """All the winds together: many players off the symbol are one question
        about the symbol, a few are questions about their notes."""
        broken, planed = set(), set()
        for name, players in self.sections.items():
            slices = self.slices(players)
            broken |= self.check_unisons(name, slices)
            # The chord passed through is foreign as a whole; one player off in the chord it leads to is not excused.
            planed |= {(t, p.staff) for t, g in slices if len(g) >= self.rules["min_players"]
                       and 2 * sum(bool(self.foreign(p.at[t])) for p in g) >= len(g) and self.planing(t, g) for p in g}
        broken |= self.check_doublings(broken)
        odd: dict[int, list[tuple[Player, dict[int, str]]]] = {}
        band = self.slices(self.players)
        for tick, group in band:
            for p in group:
                if (tick, p.staff) in broken | planed:
                    continue
                bad = {m: t for m, t in self.foreign(p.at[tick]).items() if not self.explained(p, p.at[tick], m)}
                if bad:
                    odd.setdefault(tick, []).append((p, bad))
        # Where the band as a whole leaves the symbol, per chord symbol in the score.
        other: dict[int, dict[str, Any]] = {}
        for tick, group in band:
            off = odd.get(tick, [])
            if len(off) >= self.rules["min_players"] and len(off) >= self.rules["off_symbol_share"] * len(group):
                c = other.setdefault(self.chord_index(tick), {"tick": tick, "players": [], "notes": []})
                c["players"] += [p for p, _ in off if p not in c["players"]]
                c["notes"] += [n for _, bad in off for n in bad.values() if n not in c["notes"]]
        for i, c in other.items():
            names = sorted({re.sub(r"-?\d+$", "", n) for n in c["notes"]})
            text = self.chords_for(self.players_at(c["tick"])[0].at[c["tick"]])[0][0]
            self.add("band_vs_chord", c["tick"], c["players"],
                     f"several winds play {', '.join(names)} on {text}: check the chord symbol or the passage",
                     f"Winds play {', '.join(names)}: {text}{self.concert}?", together=True)
        for tick, off in odd.items():
            if self.chord_index(tick) in other:
                continue
            by_note: dict[str, list[tuple[Player, int]]] = {}
            for p, bad in off:
                for m, name in bad.items():
                    by_note.setdefault(re.sub(r"-?\d+$", "", name), []).append((p, m))
            for name, who in by_note.items():
                text = self.chords_for(who[0][0].at[tick])[0][0]
                clash = self.clash(tick, who[0][1] % 12)
                reason = f"{name} is foreign to {text} and not a passing or approach note"
                comment = f"Not in {text}{self.concert}?"
                if clash:
                    reason += f"; clashes with {clash[1]} ({clash[0].name})"
                    comment = f"Clash with {clash[1]}{self.concert}, {clash[0].name}?"
                self.add("suspect_note", tick, [p for p, _ in who], reason, comment)

    def players_at(self, tick: int) -> list[Player]:
        return [p for p in self.players if tick in p.at]

    def chord_index(self, tick: int) -> int:
        """The chord in effect, or the one anticipated."""
        early = tick + self.length("anticipation")
        return max((i for i, c in enumerate(self.chords) if c[0] <= early), default=-1)

    def clash(self, tick: int, pc: int) -> tuple[Player, str] | None:
        """Someone sounding a semitone away with a note that does fit the chord."""
        for p in self.players:
            for a in p.attacks:
                if a.tick <= tick < a.end:
                    bad = self.foreign(a)
                    for m, name in a.notes.items():
                        if (m - pc) % 12 in (1, 11) and m not in bad:
                            return p, name
        return None

    def slices(self, players: list[Player]) -> list[tuple[int, list[Player]]]:
        ticks = sorted({a.tick for p in players for a in p.attacks})
        return [(t, [p for p in players if t in p.at]) for t in ticks]

    def check_unisons(self, name: str, slices: list[tuple[int, list[Player]]]) -> set[tuple[int, int]]:
        """One player off in a line the same players have in unison or octaves just before and after."""
        out = set()
        for i in range(1, len(slices) - 1):
            tick, group = slices[i]
            if len(group) < self.rules["min_players"]:
                continue
            around = [slices[i - 1], slices[i + 1]]
            if any(g != group or len(set().union(*(p.at[t].pcs for p in g))) != 1 for t, g in around):
                continue
            count = Counter(pc for p in group for pc in p.at[tick].pcs)
            pc, n = count.most_common(1)[0]
            if len(count) == 2 and n == len(group) - 1:
                odd = next(p for p in group if pc not in p.at[tick].pcs)
                mine = ", ".join(odd.at[tick].notes.values())
                other = next(x for p in group for m, x in p.at[tick].notes.items() if m % 12 == pc)
                self.add("unison_break", tick, [odd], f"{mine} where the other {name} in unison have {other}",
                         f"The others have {other}{self.concert}?")
                out.add((tick, odd.staff))
        return out

    def check_doublings(self, known: set[tuple[int, int]]) -> set[tuple[int, int]]:
        """Two players in unison or octaves before and after a note, a semitone
        apart on it. The wrong one is the one fewer others agree with."""
        around = self.rules["doubling_notes"]
        votes: dict[tuple[int, int], list[tuple[Player, str]]] = {}
        who = {p.staff: p for p in self.players}
        for i, p in enumerate(self.players):
            for q in self.players[i + 1:]:
                shared = [t for t in p.at if t in q.at]
                same = [p.at[t].pcs == q.at[t].pcs for t in shared]
                for k, t in enumerate(shared):
                    a, b = p.at[t], q.at[t]
                    if (same[k] or len(a.pcs) != 1 or len(b.pcs) != 1 or k < around or k + around >= len(shared)
                            or not all(same[k - around:k] + same[k + 1:k + 1 + around])
                            or (min(a.pcs) - min(b.pcs)) % 12 not in (1, 11)):
                        continue
                    votes.setdefault((t, p.staff), []).append((q, next(iter(b.notes.values()))))
                    votes.setdefault((t, q.staff), []).append((p, next(iter(a.notes.values()))))
        out = set()
        for (t, k), others in votes.items():
            p = who[k]

            def weight(x: Player) -> tuple:
                """How wrong a player looks: doublings broken, then foreign to the chord."""
                return len(votes[(t, x.staff)]), bool(self.foreign(x.at[t]))

            if (t, k) in known or any((t, q.staff) in known for q, _ in others):
                continue
            rivals = [weight(q) for q, _ in others]
            if weight(p) < max(rivals) or weight(p) == max(rivals) and any(q.staff < k and weight(q) == weight(p) for q, _ in others):
                continue
            q, name = others[0]
            mine = next(iter(p.at[t].notes.values()))
            self.add("doubling_break", t, [p], f"{mine} against {name} in {q.name}, who doubles this line before and after",
                     f"{q.name} has {name}{self.concert}?")
            out |= {(t, k), *((t, q.staff) for q, _ in others)}
        return out

    def check_ranges(self) -> None:
        for p in self.players:
            r = self.cfg.ranges.get(p.instrument)
            for a in p.attacks if r else []:
                for m, name in a.notes.items():
                    for level in ("extreme", "practical"):
                        lo, hi = r[level]
                        if not lo <= m <= hi:
                            low, high = r["names"][level]
                            self.add(f"range_{level}", a.tick, [p],
                                     f"{name} outside the {level} {p.instrument} range {low}-{high} (concert)",
                                     f"Too {'low' if m < lo else 'high'}?")
                            break

    # ── the same marks in a section ──

    def split(self, values: dict[int, Any], group: list[Player]) -> tuple[Any, list[Player]]:
        """(what most have, the players who differ); (None, everyone) without a clear majority."""
        common, n = Counter(values.values()).most_common(1)[0]
        if n == len(group):
            return common, []
        return (common, [p for p in group if values[p.staff] != common]) if 2 * n > len(group) else (None, group)

    def check_marks(self) -> None:
        for name, players in self.sections.items():
            in_effect: dict[tuple, bool] = {}
            for tick, group in self.slices(players):
                # Players who only meet on this note have another role (a walking bass trombone).
                bar = layout.bar_at(self.bars, tick)
                rhythms = {p.staff: tuple(p.ticks(bar.tick, bar.tick + bar.raw["len"] - 1)) for p in group}
                common = Counter(rhythms.values()).most_common(1)[0][0]
                group = [p for p in group if rhythms[p.staff] == common]
                lengths = Counter(p.at[tick].end for p in group)
                end, n = lengths.most_common(1)[0]
                same = [p for p in group if p.at[tick].end == end]
                if n >= self.rules["min_players"]:
                    self.compare_articulations(name, tick, same)
                if len(group) >= self.rules["min_players"]:
                    self.compare_dynamics(name, tick, group, in_effect)
            self.compare_spans(name, players)

    def compare_articulations(self, name: str, tick: int, group: list[Player]) -> None:
        marks = {p.staff: p.at[tick].marks for p in group}
        # + and o only concern the players who hold a plunger.
        if any(not any(WAH.search(m) for m in v) for v in marks.values()):
            marks = {k: frozenset(m for m in v if not WAH.search(m)) for k, v in marks.items()}
        common, odd = self.split(marks, group)
        if not odd:
            return
        if common is None:
            shown = sorted({words(v) for v in marks.values()})
            self.add("articulation", tick, odd, f"the {name} have different articulations on the same note: {' / '.join(shown)}",
                     f"Articulations differ: {' / '.join(shown)}", together=True)
            return
        by_marks: dict[frozenset, list[Player]] = {}
        for p in odd:
            by_marks.setdefault(marks[p.staff], []).append(p)
        for mine, who in by_marks.items():
            self.add("articulation", tick, who, f"{words(mine)}, the other {name}: {words(common)}",
                     f"Others: {words(common)}")

    def compare_dynamics(self, name: str, tick: int, group: list[Player], told: dict[tuple, bool]) -> None:
        values = {p.staff: p.dynamic_at(tick) for p in group}
        common, odd = self.split(values, group)
        key = tuple(sorted((k, str(v)) for k, v in values.items()))
        if not odd or key in told:
            return
        told[key] = True
        if common is None and len(set(values.values())) > 1:
            shown = " / ".join(f"{v or 'none'}" for v in sorted(set(values.values()), key=str))
            self.add("dynamic", tick, odd, f"the {name} enter together with different dynamics in effect: {shown}",
                     f"Dynamics differ: {shown}", together=True)
            return
        by_value: dict[Any, list[Player]] = {}
        for p in odd:
            by_value.setdefault(values[p.staff], []).append(p)
        for v, who in by_value.items():
            self.add("dynamic", tick, who, f"{v or 'no dynamic'} in effect, the other {name}: {common or 'no dynamic'}",
                     f"{v or 'No dynamic'} here, others: {common or 'no dynamic'}")

    def compare_spans(self, name: str, players: list[Player]) -> None:
        """Hairpins and slurs: compared between players with the same attacks under them."""
        for kind in ("hairpin", "slur"):
            spans = sorted({(a, b, k) for p in players for a, b, k in p.hairpins} if kind == "hairpin"
                           else {(a, b, "slur") for p in players for a, b in p.slurs})
            done: set[tuple] = set()
            for a, b, what in spans:
                last = b if kind == "slur" else b - 1
                owner = next(p for p in players if (a, b, what) in p.hairpins or (what == "slur" and (a, b) in p.slurs))
                rhythm = owner.ticks(a, last)
                group = [p for p in players if rhythm and p.ticks(a, last) == rhythm]
                if len(group) < self.rules["min_players"]:
                    continue

                def has(p: Player) -> bool:
                    if kind == "slur":
                        # Another slur over the same notes is another phrasing, reported from its own side.
                        return (a, b) in p.slurs
                    return any(k == what and x < b and y > a for x, y, k in p.hairpins)

                without = [p for p in group if not has(p)]
                if kind == "slur":  # a repeated note can't be slurred
                    without = [p for p in without if all(p.at[s].notes != p.at[t].notes for s, t in zip(rhythm, rhythm[1:]))]
                have = [p for p in group if has(p)]
                if not without:
                    continue
                key = (what, tuple(rhythm), tuple(p.staff for p in without))
                if key in done:
                    continue
                done.add(key)
                label = what if kind == "slur" else f"{what} hairpin"
                span = f"to {self.where(b)}"
                if len(without) < len(have):
                    self.add(kind, a, without, f"no {label} {span}, the other {name} have it", f"Others: {label}")
                else:
                    self.add(kind, a, have, f"{label} {span}, not in the other {name} with the same rhythm", f"Others: no {label}")

    # ── players' needs ──

    def check_changes(self) -> None:
        doubles = re.compile(rf"(to\s+)?{self.rules['doubles']}", re.I)
        for p in self.players:
            muted: tuple[int, str] | None = None
            for i, (tick, text) in enumerate(p.texts):
                ready = re.match(r"to\s+", text, re.I)
                bare = text[ready.end():] if ready else text
                technique = technique_of(bare) if p.instrument in BRASS else None
                if not technique and not doubles.fullmatch(text):
                    continue
                if technique == "mute" and not ready:
                    if muted and muted[1].lower() == bare.lower():
                        continue  # a reminder
                    muted = (tick, text)
                elif technique == "open":
                    if not muted and not ready:
                        continue  # nothing to take out
                    muted = None if not ready else muted
                if ready and any(t.lower() == bare.lower() for _, t in p.texts[i + 1:]):
                    continue  # checked where the new sound is asked for
                self.change_time(p, tick, text, bare, bool(ready))
            if muted and any(a.tick >= muted[0] for a in p.attacks):
                self.add("mute_not_opened", muted[0], [p], f"\"{muted[1]}\" is never followed by \"Open\"", "No \"Open\" after this?")

    def change_time(self, p: Player, tick: int, text: str, bare: str, ready: bool) -> None:
        # Improvised bars are playing too.
        sounding = sorted([(a.tick, a.end) for a in p.attacks] + p.solo)
        if ready:  # made in the first rest from here on
            ends = [tick, *(e for s, e in sounding if s < tick < e)]
            end = max(ends)
            first = None
            for s, e in sounding:
                if s < tick:
                    continue
                if s > end:
                    first = s
                    break
                end = max(end, e)
        else:
            first = next((s for s, _ in sounding if s >= tick), None)
        if first is None:
            return
        before = [e for s, e in sounding if s < first]
        if not before:
            return  # from the start of the piece
        have = self.seconds(min(max(before), first), first)
        need = next(c["seconds"] for c in self.rules["change_seconds"] if re.search(c["match"], bare, re.I))
        if have < need:
            self.add("change_time", first, [p], f"\"{text}\": {have:.1f} s of rest before this note, {need:g} s needed",
                     f"{have:.1f} s to change: {bare}?")

    def check_breath(self) -> None:
        for p in self.players:
            limit = self.rules["breath_seconds"].get(p.section)
            if not limit or not p.attacks:
                continue
            start, end = p.attacks[0].tick, p.attacks[0].end
            for a in [*p.attacks[1:], None]:
                if a and self.seconds(end, a.tick) < self.rules["breath_rest"]:
                    end = max(end, a.end)
                    continue
                long = self.seconds(start, end)
                if long > limit:
                    self.add("breath", start, [p], f"{long:.0f} s without a rest, to {self.where(end - 1).split(' beat')[0]}",
                             f"{long:.0f} s without a rest", together=True)
                if a:
                    start, end = a.tick, a.end

    # ── report ──

    def report(self, lo: int, hi: int, staves: list[int] | None) -> tuple[list[dict], list[dict]]:
        """Findings that start in bars lo..hi. The same remark at the same place
        is made once for all its players, then once for all its places.
        Also the comments for the score: [{staff, tick, text, severity}]."""
        here: dict[tuple, dict] = {}
        for f in self.found:
            if not lo <= layout.bar_at(self.bars, f["tick"]).number <= hi:
                continue
            g = here.setdefault((f["check"], f["tick"], f["message"]), {**f, "players": []})
            g["players"] += [p for p in f["players"] if p not in g["players"]]
        same: dict[tuple, dict] = {}
        for f in sorted(here.values(), key=lambda f: f["tick"]):
            who = tuple(sorted(p.staff for p in f["players"]))
            if staves is not None and not set(who) & set(staves):
                continue
            g = same.setdefault((f["check"], who, f["message"]), {**f, "ticks": []})
            g["ticks"].append(f["tick"])
        out, comments = [], []
        for (check, who, message), f in same.items():
            names = {p.staff: p.name for p in self.players}
            entry = {"severity": f["severity"], "check": check, "where": self.where(f["ticks"][0]),
                     "staves": [names[k] for k in who], "message": message}
            if len(f["ticks"]) > 1:
                bars = sorted({layout.bar_at(self.bars, t).index for t in f["ticks"]})
                entry |= {"times": len(f["ticks"]), "measures": layout.spans(self.bars, bars)}
            out.append((ORDER[f["severity"]], f["ticks"][0], entry))
            every = check in NOTE_CHECKS and len(f["ticks"]) <= self.rules["comment_places"]
            more = f" (and {len(f['ticks']) - 1} more)" if len(f["ticks"]) > 1 and not every else ""
            asked = [k for k in who if staves is None or k in staves]
            comments += [{"staff": k, "tick": t, "text": f["comment"] + more, "severity": f["severity"]}
                         for t in (f["ticks"] if every else f["ticks"][:1])
                         for k in (asked[:1] if f["together"] else asked)]
        return [e for _, _, e in sorted(out, key=lambda x: x[:2])], sorted(comments, key=lambda c: (c["tick"], c["staff"]))


def words(marks: frozenset[str]) -> str:
    return " + ".join(sorted(m.removeprefix("other: ") for m in marks)) or "no articulation"


def wind_staves(main: dict, layout_cfg: dict) -> list[dict]:
    return [s for s in main["staves"] if layout.family(s["instrument_id"], layout_cfg) == "winds"]


def run(info: dict, main: dict, passages: dict[int, dict], rules: dict, cfg: Config, imap: dict,
        start: int | None = None, end: int | None = None, staves: list[int] | None = None) -> tuple[dict[str, Any], list[dict]]:
    """(report, comments for the score). passages: readPassage replies of every wind staff, whole score."""
    every = layout.make_bars(main)
    lo = every[0].number if start is None else start
    hi = every[-1].number if end is None else end
    if not any(lo <= b.number <= hi for b in every):
        raise ProofreadError(f"no measures numbered {lo}..{hi} (score has {every[0].number}..{every[-1].number})")
    players = [make_player(s, passages[s["index"]], main, imap, cfg) for s in main["staves"] if s["index"] in passages]
    proof = Proof(info, main, players, rules, cfg)
    proof.check_ranges()
    proof.check_notes()
    proof.check_marks()
    proof.check_changes()
    proof.check_breath()
    findings, comments = proof.report(lo, hi, staves)
    out: dict[str, Any] = {
        "measures": f"{max(lo, every[0].number)}..{min(hi, every[-1].number)}",
        "staves_checked": [p.name for p in players if staves is None or p.staff in staves],
        "warnings": sum(f["severity"] == "warning" for f in findings),
        "infos": sum(f["severity"] == "info" for f in findings),
        "by_check": dict(Counter(f["check"] for f in findings).most_common()),
        "findings": findings,
    }
    notes = [f"{p.name}: no range in config/ranges.yaml, not range-checked" for p in players if p.instrument not in cfg.ranges]
    unread = [t for t in proof.chords if not t[2]]
    if not proof.chords:
        notes.append("no chord symbols: notes are not checked against the harmony")
    elif unread:
        notes.append("chord symbols not understood, notes not judged there: "
                     + ", ".join(f"{proof.where(t[0])} {t[1] or '(unreadable)'}" for t in unread[:10]))
    for k, raw in passages.items():
        if raw.get("slurs_unread") or raw.get("hairpins_unread"):
            notes.append(f"staff {k}: slurs and hairpins could not be read")
    if notes:
        out["notes"] = notes
    return out, comments
