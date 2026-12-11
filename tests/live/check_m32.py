"""Live M32 check: falls, doits, plops, scoops on MuseScore 4.7 (DECISIONS.md D36).

Needs plugin 0.26.0 and a fresh tests/fixtures/m5_e2e.musicxml, with or
without parts. Writes trumpets 2-4, then undoes (--keep leaves the section).
In a separate MuseScore (Linux):
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m32.py --parts
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        problems.append(label)


def ev(m, offset, duration, pitches, *marks, **more):
    return {"measure": m, "offset": offset, "duration": duration, "pitches": pitches, "articulations": list(marks), **more}


# Tied notes with lines at both ends, a triplet, two lines on one note, flats and sharps.
MIXED = [
    ev(1, "0", "1/4", ["Bb4"], "scoop", tied_to_next=True),
    ev(1, "1/4", "1/4", ["Bb4"], "fall"),
    ev(1, "1/2", "1/8", ["G#4"], "plop", tuplet="3:2"),
    ev(1, "7/12", "1/8", ["A4"], tuplet="3:2"),
    ev(1, "2/3", "1/8", ["Cb5"], "accent", "doit", tuplet="3:2"),
    ev(1, "3/4", "1/4", ["F#4"], "staccato", "slide out down"),
    ev(2, "0", "1/2", ["Eb5"], "scoop", "fall"),
    ev(2, "1/2", "1/2", ["D5"], "slide in below (rough)", "slide out up (rough)"),
]
# Only chords: the source chord is written again. The top of one is inside the other.
CHORDS = [
    ev(1, "0", "1/2", ["Eb4", "Gb4", "Bb4"], "fall"),
    ev(1, "1/2", "1/2", ["Bb4", "D5"], "marcato", "doit", tied_to_next=True),
    ev(2, "0", "1/1", ["Bb4", "D5"], "fall"),
]
# The only line is on a note tied from the previous one.
TIED = [
    ev(1, "0", "1/1", ["Ab4"], tied_to_next=True),
    ev(2, "0", "1/2", ["Ab4"], "fall"),
]
SLURS = [{"measure": 1, "offset": "1/2", "end_measure": 2, "end_offset": "0"}]
PARTS = [{"staff": 1, "events": MIXED, "slurs": SLURS}, {"staff": 2, "events": CHORDS}, {"staff": 3, "events": TIED}]


async def snap():
    return [(await server.read_passage(s, 1, 4))["events"] for s in range(4)]


async def main(keep: bool):
    info = await server.get_score_info()
    print(f"     {info['linked_parts']} linked part(s)")
    check("falls are writable", info["falls_writable"])
    before = await snap()

    out = await server.write_section(1, 2, PARTS)
    check("section verified (notes, spelling, ties, tuplets, marks, slurs)", out["verified"],
          str([p.get("mismatches") for p in out["parts"]]))
    check("nothing to add by hand", "add_by_hand" not in out, str(out.get("add_by_hand")))
    after = await snap()
    check("the lead is untouched", after[0] == before[0])
    await server.undo()
    check("one undo removes the section", await snap() == before)

    for i in range(10):
        out = await server.write_section(1, 2, PARTS)
        same = out["verified"] and await snap() == after
        await server.undo()
        if not (same and await snap() == before):
            check(f"write and undo again, round {i + 1}", False)
            break
    else:
        check("write and undo, 10 more rounds", True)

    out = await server.write_passage(1, 1, 2, MIXED, voice=2)
    check("voice 2 verified", out["verified"] and "add_by_hand" not in out, str(out))
    await server.undo()
    check("one undo removes voice 2", await snap() == before)

    await server.write_section(1, 2, PARTS)
    out = await server.copy_passage(1, [3], 1, 2, "-M3", mode="replace")
    check("copy_passage copies the lines", out["verified"] and "add_by_hand" not in out, str(out))
    await server.undo()
    out = await server.write_passage(1, 1, 2, MIXED[:2], mode="replace")
    check("replacing notes that have lines", out["verified"], str(out.get("mismatches")))
    await server.undo()
    check("back to the section", await snap() == after)
    if keep:
        print("\n--keep: the section stays on trumpets 2-4; one Ctrl+Z removes it.")
    else:
        await server.undo()
        check("back to the start", await snap() == before)

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M32 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
