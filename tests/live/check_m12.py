"""Live M12 check: tuplets in write_passage / write_section (DECISIONS.md D25).

Needs MuseScore 4.6/4.7 with the bridge (plugin 0.10.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (lead trumpet on
staff 0, empty trumpets on staves 1-3, bars 1-4). Checks, in order:
  1. write_passage on staff 1, bars 1-2: an eighth triplet with an accent,
     a quarter triplet with a rest inside whose last note is tied over the
     barline, a 16th quintuplet; read back exactly (offsets, written
     durations, "3:2" / "5:4").
  2. replace mode over those tuplets with plain notes: the old tuplets go,
     the read-back has none.
  3. one undo brings the tuplets back, a second one empties the staff.
  4. write_section: the same triplet rhythm in staves 1-3 at once, one undo
     empties all three.
With --keep the step 4 result stays in the score (one Ctrl+Z removes it).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m12.py [--keep]
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def t(measure, offset, dur, pitches, ratio="3:2", **kw):
    return {"measure": measure, "offset": offset, "duration": dur, "pitches": pitches, "tuplet": ratio, **kw}


# Bar 1: quarter C5 | eighth triplet D5 E5 F5 (accent on D5) | quarter triplet
# G5, rest, A5 tied into bar 2. Bar 2: A5 quarter | 16th quintuplet | rest.
PASSAGE = [
    {"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"]},
    t(1, "1/4", "1/8", ["D5"], articulations=["accent"]),
    t(1, "1/3", "1/8", ["E5"]),
    t(1, "5/12", "1/8", ["F5"]),
    t(1, "1/2", "1/4", ["G5"]),
    t(1, "2/3", "1/4", []),
    t(1, "5/6", "1/4", ["A5"], tied_to_next=True),
    {"measure": 2, "offset": "0", "duration": "1/4", "pitches": ["A5"]},
] + [t(2, f"{5 + i}/20", "1/16", [p], ratio="5:4") for i, p in enumerate(["G5", "F5", "E5", "D5", "C5"])]


def triplet_line(p1, p2, p3):
    return [t(1, "0", "1/8", [p1]), t(1, "1/12", "1/8", [p2]), t(1, "1/6", "1/8", [p3]),
            {"measure": 1, "offset": "1/4", "duration": "3/4", "pitches": [p3]}]


async def events(staff, end=2):
    return (await server.read_passage(staff, 1, end, voice=1))["events"]


async def notes_in(staff, end=2):
    return [e for e in await events(staff, end) if e["pitches"]]


def tuplets_in(evs):
    return [e for e in evs if e.get("tuplet")]


async def main(keep: bool):
    ping = await server.ping()
    version = tuple(int(x) for x in str(ping.get("plugin_version") or "0").split("."))
    check("plugin is 0.10.0 or later", version >= (0, 10, 0), ping.get("plugin_version"))
    for s in (1, 2, 3):
        check(f"staff {s} empty before", not await notes_in(s), "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)

    # 1. Tuplets written and read back.
    out = await server.write_passage(1, 1, 2, PASSAGE)
    check("write_passage with tuplets verified", out["verified"], str(out.get("mismatches")))
    check("one tie (out of the quarter triplet)", out["ties"] == 1, str(out["ties"]))
    evs = await events(1)
    tup = tuplets_in(evs)
    check("11 tuplet events read back", len(tup) == 11, str(len(tup)))
    got = [(e["measure"], e["offset"], e["duration"], e["tuplet"]) for e in tup[:3]]
    check("eighth triplet positions", got == [(1, "1/4", "1/8", "3:2"), (1, "1/3", "1/8", "3:2"), (1, "5/12", "1/8", "3:2")],
          str(got))
    check("accent kept inside the triplet", tup[0].get("articulations") == ["accent"], str(tup[0].get("articulations")))
    check("rest inside the quarter triplet", tup[4]["pitches"] == [] and tup[4]["offset"] == "2/3", str(tup[4]))
    check("tie from the triplet over the barline", tup[5].get("tied_to_next") is True, str(tup[5]))
    check("quintuplet read back", [e["tuplet"] for e in tup[6:]] == ["5:4"] * 5
          and tup[6]["offset"] == "1/4" and tup[-1]["offset"] == "9/20", str(tup[6:]))

    # 2. Replace over the tuplets.
    plain = [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["C5"]},
             {"measure": 2, "offset": "0", "duration": "1", "pitches": ["D5"]}]
    out = await server.write_passage(1, 1, 2, plain, mode="replace")
    check("replace over tuplets verified", out["verified"], str(out.get("mismatches")))
    check("no tuplet left", not tuplets_in(await events(1)))

    # 3. Undo steps.
    await server.undo()
    check("one undo brings the tuplets back", len(tuplets_in(await events(1))) == 11)
    await server.undo()
    check("second undo empties staff 1", not await notes_in(1))

    # 4. write_section with triplets.
    parts = [{"staff": 1, "events": triplet_line("E5", "F5", "G5")},
             {"staff": 2, "events": triplet_line("C5", "D5", "E5")},
             {"staff": 3, "events": triplet_line("G4", "A4", "Bb4")}]
    out = await server.write_section(1, 1, parts)
    check("write_section with triplets verified", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
    for s in (1, 2, 3):
        check(f"staff {s} has its triplet", len(tuplets_in(await events(s, 1))) == 3)
    if keep:
        print("\n--keep: triplets left in trumpets 2-4, bar 1; one Ctrl+Z removes all three.")
    else:
        await server.undo()
        for s in (1, 2, 3):
            check(f"one undo emptied staff {s}", not await notes_in(s))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M12 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
