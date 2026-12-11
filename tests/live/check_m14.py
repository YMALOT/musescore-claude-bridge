"""Live M14 check: slurs (DECISIONS.md D28).

Needs MuseScore 4.6/4.7 with the bridge running and
tests/fixtures/m5_e2e.musicxml open as the active score (lead trumpet on
staff 0, empty trumpets on staves 1-3, bars 1-4). Checks, in order:
  1. staff 1, bars 1-3 written with slurs (over a barline, into a triplet,
     from a tie, nested): read back equal;
  2. reading bar 2 alone reports the slurs that enter and leave it;
  3. bar 2 rewritten without slurs: the slurs with an end in it go, with a
     warning for those crossing its edges, the others stay; one undo
     restores them all;
  4. a slur ending on a rest is refused, nothing changes;
  5. copy_passage staff 1 -> staves 2 and 3 takes the slurs; one undo
     removes both copies;
  6. write_section on staves 2 and 3, different slurs per part; one undo;
  7. a last undo empties staff 1, slurs included.
With --keep the step 5 copies stay (one Ctrl+Z removes them).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m14.py [--keep]
"""

import asyncio
import sys

from musescore_bridge import server
from musescore_bridge.writing import slur_key

problems: list[str] = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def n(m, off, dur, *pitches, **kw):
    return {"measure": m, "offset": off, "duration": dur, "pitches": list(pitches), **kw}


def slur(m, off, em, eoff):
    return {"measure": m, "offset": off, "end_measure": em, "end_offset": eoff}


LINE = [
    n(1, "0", "1/4", "C5"), n(1, "1/4", "1/4", "D5"), n(1, "1/2", "1/2", "Eb5"),
    n(2, "0", "1/4", "F5"),
    n(2, "1/4", "1/8", "G5", tuplet="3:2"), n(2, "1/3", "1/8", "F5", tuplet="3:2"),
    n(2, "5/12", "1/8", "Eb5", tuplet="3:2"), n(2, "1/2", "1/2", "D5", tied_to_next=True),
    n(3, "0", "1/4", "D5"), n(3, "1/4", "1/4", "C5"), n(3, "1/2", "1/4", "Bb4", articulations=["accent"]),
]
SLURS = [
    slur(1, "0", 1, "1/4"),      # inside bar 1
    slur(1, "1/2", 2, "0"),      # ends on the downbeat of bar 2
    slur(2, "1/4", 2, "1/2"),    # the triplet, to the note after it
    slur(2, "1/2", 3, "1/4"),    # from a tied note, over the barline
    slur(3, "0", 3, "1/2"),      # overlaps the previous one
]


def keys(slurs):
    return sorted(slur_key(s) for s in slurs)


async def slurs_of(staff, start=1, end=4):
    return keys((await server.read_passage(staff, start, end))["slurs"])


async def notes_in(staff):
    return [e for e in (await server.read_passage(staff, 1, 4))["events"] if e["pitches"]]


async def main(keep: bool):
    await server.ping()
    for s in (1, 2, 3):
        check(f"staff {s} empty before", not await notes_in(s) and not await slurs_of(s), "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)

    # 1. Write and read back.
    out = await server.write_passage(1, 1, 3, LINE, slurs=SLURS)
    check("line with slurs written", out["verified"], str(out.get("mismatches")))
    check("slurs read back", await slurs_of(1) == keys(SLURS), str(await slurs_of(1)))

    # 2. One bar: slurs entering and leaving it are reported.
    check("bar 2 alone: slurs touching it", await slurs_of(1, 2, 2) == keys(SLURS[1:4]), str(await slurs_of(1, 2, 2)))

    # 3. Rewrite bar 2 without slurs.
    out = await server.write_passage(1, 2, 2, [n(2, "0", "1", "F5")], mode="replace")
    check("bar 2 replaced", out["verified"], str(out.get("mismatches")))
    check("two crossing slurs reported", sum("crossed the edge" in w for w in out.get("warnings", [])) == 2,
          str(out.get("warnings")))
    check("only the slurs of bars 1 and 3 left", await slurs_of(1) == keys([SLURS[0], SLURS[4]]), str(await slurs_of(1)))
    await server.undo()
    check("one undo restores every slur", await slurs_of(1) == keys(SLURS), str(await slurs_of(1)))

    # 4. Refused.
    try:
        await server.write_passage(1, 3, 3, [n(3, "0", "1/2", "C5")], mode="replace", slurs=[slur(3, "0", 3, "1/2")])
        check("slur to a rest refused", False)
    except Exception as e:  # ToolError
        check("slur to a rest refused", "bad_slur" in str(e), str(e))
    check("staff 1 unchanged after the refusal", await slurs_of(1) == keys(SLURS) and len(await notes_in(1)) == len(LINE))

    # 5. Copies take the slurs.
    out = await server.copy_passage(1, [2, 3], 1, 3, "-M3")
    check("copy verified", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
    for s in (2, 3):
        check(f"staff {s} has the source's slurs", await slurs_of(s) == keys(SLURS), str(await slurs_of(s)))

    if keep:
        print("\n--keep: line on staff 1, copies on staves 2-3; one Ctrl+Z removes both copies.")
    else:
        await server.undo()
        check("one undo removed both copies", not any([await notes_in(2), await notes_in(3),
                                                       await slurs_of(2), await slurs_of(3)]))
        check("source still there", await slurs_of(1) == keys(SLURS))

        # 6. write_section with slurs per part.
        out = await server.write_section(1, 2, [
            {"staff": 2, "events": LINE[:3], "slurs": [slur(1, "0", 1, "1/2")]},
            {"staff": 3, "events": LINE[:3], "slurs": [slur(1, "1/4", 1, "1/2")]}])
        check("write_section verified", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
        check("each part has its own slur", await slurs_of(2) == keys([slur(1, "0", 1, "1/2")])
              and await slurs_of(3) == keys([slur(1, "1/4", 1, "1/2")]))
        await server.undo()
        check("one undo removed both parts", not any([await notes_in(2), await notes_in(3),
                                                      await slurs_of(2), await slurs_of(3)]))

        # 7. Back to empty.
        await server.undo()
        check("last undo emptied staff 1", not await notes_in(1) and not await slurs_of(1))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M14 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
