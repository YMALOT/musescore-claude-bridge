"""Live M8 check: falls, doits, plops and scoops written with the notes, one undo step.

Needs MuseScore 4.6 with the bridge (plugin 0.6.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (trumpet 2 may
hold anything: it is replaced, then restored by undo). With --keep the
result stays in the score (one Ctrl+Z removes it).
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m8.py [--keep]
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


EVENTS = [
    {"measure": 1, "offset": 0, "duration": "1/4", "pitches": ["G4"], "articulations": ["scoop"]},
    {"measure": 1, "offset": "1/4", "duration": "1/4", "pitches": ["Bb4"], "articulations": ["accent", "fall"]},
    {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["Bb4"], "articulations": ["doit"]},
    {"measure": 2, "offset": 0, "duration": "1/4", "pitches": ["A4"], "articulations": ["plop", "staccato"]},
    {"measure": 2, "offset": "1/4", "duration": "1/4", "pitches": ["G4"], "articulations": ["slide out down"]},
    {"measure": 2, "offset": "1/2", "duration": "1/2", "pitches": ["G4"],
     "articulations": ["slide in below (rough)", "slide out up (rough)"]},
]


def shape(p):
    return [(e["measure"], e["offset"], e["pitches"], e.get("articulations"), e.get("fermata")) for e in p["events"]]


async def main(keep: bool):
    before = await server.read_passage(1, 1, 2, voice=1)

    writable = (await server.get_score_info()).get("falls_writable", False)
    out = await server.write_passage(1, 1, 2, EVENTS, mode="replace")
    check("notes + falls/doits/plops/scoops written and verified", out["verified"], str(out.get("mismatches")))
    lines_wanted = sum(1 for e in EVENTS for a in e["articulations"] if a not in ("accent", "staccato"))
    if not writable:
        # D27: falls etc. crash MuseScore here (4.7, or 4.6 with parts): left out, listed to add by hand.
        print("     falls not writable on this MuseScore/score: lines go to add_by_hand (D27)")
        got = sum(len(x["marks"]) for x in out.get("add_by_hand", []))
        check("every line listed in add_by_hand", got == lines_wanted, str(out.get("add_by_hand")))
    else:
        check("no add_by_hand where falls are writable", not out.get("add_by_hand"), str(out.get("add_by_hand")))
    for e in out["written"]:
        print(f"     m.{e['measure']} {e['offset']}: {e['pitches']} {e.get('articulations', [])}")
    if out.get("warnings"):
        print("     warnings:", out["warnings"])

    if keep:
        print("\n--keep: left in the score; one Ctrl+Z removes notes and lines.")
    else:
        await server.undo()
        after = await server.read_passage(1, 1, 2, voice=1)
        check("one undo restores trumpet 2 as it was", shape(after) == shape(before), str(shape(after)))

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M8 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
