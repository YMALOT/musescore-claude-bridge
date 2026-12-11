"""Live M13 check: copy_passage (DECISIONS.md D26).

Needs MuseScore 4.6/4.7 with the bridge running and
tests/fixtures/m5_e2e.musicxml open as the active score (lead trumpet on
staff 0, empty trumpets on staves 1-3, bars 1-4). Checks, in order:
  1. a source line is written on staff 1 (triplet with an accent, a tie
     over the barline, a fall, a fermata; the fall goes to add_by_hand
     where falls aren't writable, D27);
  2. copy_passage staff 1 -> staves 2 and 3 a major 3rd down: read back
     equal to the source transposed (spelling, tuplets, ties, marks);
  3. a copy an octave up into staff 2 is refused (out of the trumpet
     range) and changes nothing;
  4. one undo removes both copies, staff 1 stays; a second empties it;
  5. the lead (staff 0) copied an octave down into staff 3, then undone.
With --keep the step 2 copies stay (one Ctrl+Z removes them).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m13.py [--keep]
"""

import asyncio
import sys

from musescore_bridge import server
from musescore_bridge.copying import parse_interval, transpose_pitch

problems: list[str] = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


SOURCE = [
    {"measure": 1, "offset": "0", "duration": "1/4", "pitches": ["C5"]},
    {"measure": 1, "offset": "1/4", "duration": "1/8", "pitches": ["D5"], "tuplet": "3:2", "articulations": ["accent"]},
    {"measure": 1, "offset": "1/3", "duration": "1/8", "pitches": ["Eb5"], "tuplet": "3:2"},
    {"measure": 1, "offset": "5/12", "duration": "1/8", "pitches": ["F#5"], "tuplet": "3:2"},
    {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["G5", "Eb5"], "tied_to_next": ["G5"]},
    {"measure": 2, "offset": "0", "duration": "1/4", "pitches": ["G5", "D5"]},
    {"measure": 2, "offset": "1/4", "duration": "1/4", "pitches": ["Bb4"], "articulations": ["fall"]},
    {"measure": 2, "offset": "1/2", "duration": "1/2", "pitches": ["A4"], "fermata": True},
]


def shape(evs, interval="P1"):
    d, c = parse_interval(interval)
    out = []
    for e in evs:
        if not e["pitches"] and not e.get("tuplet"):
            continue
        tie = e.get("tied_to_next")
        out.append((e["measure"], e["offset"], e["duration"], e.get("tuplet"),
                    [transpose_pitch(p, d, c, [], "") for p in e["pitches"]],
                    tie if tie in (True, False, None) else [transpose_pitch(p, d, c, [], "") for p in tie],
                    tuple(e.get("articulations") or []), bool(e.get("fermata"))))
    return out


async def events(staff, end=2):
    return (await server.read_passage(staff, 1, end, voice=1))["events"]


async def notes_in(staff, end=2):
    return [e for e in await events(staff, end) if e["pitches"]]


async def main(keep: bool):
    await server.ping()
    for s in (1, 2, 3):
        check(f"staff {s} empty before", not await notes_in(s, 4), "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)

    # 1. Source.
    out = await server.write_passage(1, 1, 2, SOURCE)
    check("source written", out["verified"], str(out.get("mismatches")))
    if not (await server.get_score_info()).get("falls_writable"):
        check("fall listed to add by hand (D27)", [x["marks"] for x in out.get("add_by_hand", [])] == [["fall"]],
              str(out.get("add_by_hand")))
    src = await events(1)

    # 2. Copy a major 3rd down to two staves.
    out = await server.copy_passage(1, [2, 3], 1, 2, "-M3")
    check("copy verified", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
    check("checked against trumpet", out["checked_against"] == {"2": "trumpet", "3": "trumpet"}, str(out["checked_against"]))
    for s in (2, 3):
        got, want = shape(await events(s)), shape(src, "-M3")
        check(f"staff {s} = source a M3 down (spelling, tuplets, ties, marks)", got == want,
              f"\n  got  {got}\n  want {want}")
    check("Eb5 - M3 spelled Cb5", any(e["pitches"] == ["Cb5"] for e in await events(2)))

    # 3. Out of range: refused, nothing changed.
    before = shape(await events(2))
    try:
        await server.copy_passage(1, [2], 1, 2, "+P8", mode="replace")
        check("octave up into trumpet 2 refused", False)
    except Exception as e:  # ToolError
        check("octave up into trumpet 2 refused", "out_of_range" in str(e), str(e))
    check("staff 2 unchanged after the refusal", shape(await events(2)) == before)

    if keep:
        print("\n--keep: source on staff 1, copies on staves 2-3; one Ctrl+Z removes both copies.")
    else:
        # 4. Undo steps.
        await server.undo()
        check("one undo removed both copies", not await notes_in(2) and not await notes_in(3))
        check("source still there", shape(await events(1)) == shape(src))
        await server.undo()
        check("second undo emptied staff 1", not await notes_in(1))

        # 5. Lead an octave down.
        out = await server.copy_passage(0, [3], 1, 4, "-P8")
        check("lead copied 8vb into trumpet 4", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
        lead = await server.read_passage(0, 1, 4, voice=1)
        got = shape((await server.read_passage(3, 1, 4, voice=1))["events"])
        check("trumpet 4 = lead 8vb", got == shape(lead["events"], "-P8"))
        await server.undo()
        check("undo emptied trumpet 4", not await notes_in(3, 4))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M13 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
