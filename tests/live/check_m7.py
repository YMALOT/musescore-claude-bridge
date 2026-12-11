"""Live M7 check: articulations and fermatas written with the notes, one undo step.

Needs MuseScore 4.6 with the bridge (plugin 0.5.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (trumpet 2 may
hold anything: it is replaced, then restored by undo). Writes trumpet 2 with marks, reads them back, rewrites m.2
without them (the fermata must go), then undoes both writes. With --keep
it stops after the first write so the marks can be looked at (one Ctrl+Z
removes them).
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m7.py [--keep]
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
    {"measure": 1, "offset": 0, "duration": "1/4", "pitches": ["G4"], "articulations": ["accent"]},
    {"measure": 1, "offset": "1/4", "duration": "1/4", "pitches": ["Bb4"], "articulations": ["staccato"]},
    {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": ["Bb4"], "articulations": ["tenuto", "accent"]},
    {"measure": 2, "offset": 0, "duration": "1/4", "pitches": ["A4"], "articulations": ["marcato", "staccato"]},
    {"measure": 2, "offset": "1/4", "duration": "1/4", "pitches": ["G4"], "articulations": ["staccatissimo"]},
    {"measure": 2, "offset": "1/2", "duration": "1/2", "pitches": ["G4"], "fermata": True},
]


async def main(keep: bool):
    before = await server.read_passage(1, 1, 2, voice=1)
    shape = lambda p: [(e["measure"], e["offset"], e["pitches"], e.get("articulations"), e.get("fermata"))
                       for e in p["events"]]

    out = await server.write_passage(1, 1, 2, EVENTS, mode="replace")
    check("notes + articulations + fermata written and verified", out["verified"], str(out.get("mismatches")))
    for e in out["written"]:
        marks = e.get("articulations", []) + (["fermata"] if e.get("fermata") else [])
        print(f"     m.{e['measure']} {e['offset']}: {e['pitches']} {marks}")
    if keep:
        print("\n--keep: left in the score; one Ctrl+Z removes notes and marks.")
    else:
        plain = [{k: v for k, v in e.items() if k not in ("articulations", "fermata")} for e in EVENTS[3:]]
        out = await server.write_passage(1, 2, 2, plain, mode="replace")
        check("m.2 rewritten without marks (old fermata removed)", out["verified"], str(out.get("mismatches")))
        await server.undo()
        m2 = await server.read_passage(1, 2, 2, voice=1)
        check("undo brings the m.2 marks back", any(e.get("fermata") for e in m2["events"]), str(m2["events"]))
        await server.undo()
        after = await server.read_passage(1, 1, 2, voice=1)
        check("second undo restores trumpet 2 as it was", shape(after) == shape(before), str(shape(after)))

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M7 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
