"""Live M2 check: write into the M1 fixture, verify, undo, verify restored.

Needs MuseScore 4.6 with the bridge plugin (0.3.0+) running and
tests/fixtures/m1_read.musicxml open as the active score. It writes to the
ALTO staff (index 1, transposing, Eb), measures 1-2, then undoes it.
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m2.py
"""

import asyncio
import sys

from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import server

STAFF, START, END = 1, 1, 2

EVENTS = [
    # m.1: spelling (Gb4 vs F#4), a dotted note, a chord, a gap filled by a rest
    {"measure": 1, "offset": "0", "duration": "3/8", "pitches": ["Gb4"]},
    {"measure": 1, "offset": "3/8", "duration": "1/8", "pitches": ["F#4"]},
    {"measure": 1, "offset": "1/2", "duration": "1/4", "pitches": ["Bb4", "D5"]},
    # beat 4 left empty -> quarter rest
    # m.2: a tie inside the measure, then a tie across... (inside the range only)
    {"measure": 2, "offset": "0", "duration": "1/2", "pitches": ["Cb5"], "tied_to_next": True},
    {"measure": 2, "offset": "1/2", "duration": "1/2", "pitches": ["Cb5"]},
]

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


async def read():
    return await server.read_passage(STAFF, START, END, voice=1)


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console: print ♩, ♭


async def main():
    before = await read()
    print("before:", [(e["measure"], e["offset"], e["pitches"]) for e in before["events"]])

    # 1. Default mode must refuse: the alto already has notes there.
    try:
        await server.write_passage(STAFF, START, END, EVENTS)
        check("fail_if_not_empty refuses a non-empty range", False, "it wrote!")
    except ToolError as e:
        check("fail_if_not_empty refuses a non-empty range", "not_empty" in str(e), str(e))

    # 2. Replace.
    out = await server.write_passage(STAFF, START, END, EVENTS, mode="replace")
    check("write verified by read-back", out["verified"], str(out.get("mismatches")))
    print("written:", [(e["measure"], e["offset"], e["duration"], e["pitches"], e.get("tied_to_next")) for e in out["written"]])
    check("spelling kept (Gb4, F#4, Cb5)",
          [e["pitches"] for e in out["written"] if e["pitches"]][:2] == [["Gb4"], ["F#4"]]
          and out["written"][4]["pitches"] == ["Cb5"], str(out["written"]))
    check("one tie written", out["ties"] == 1, str(out["ties"]))

    # 3. Single undo restores the original.
    await server.undo()
    after = await read()
    check("one undo restores the original", after["events"] == before["events"],
          f"\n  before {before['events']}\n  after  {after['events']}")

    # 4. Refused requests leave the score untouched.
    try:
        await server.write_passage(STAFF, START, END, [{"measure": 1, "offset": "3/4", "duration": "1/2", "pitches": ["C5"]}], mode="replace")
        check("barline-crossing event refused", False, "it wrote!")
    except ToolError as e:
        check("barline-crossing event refused", "crosses_barline" in str(e), str(e))
    check("score unchanged after refusal", (await read())["events"] == before["events"])

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M2 checks passed. In MuseScore, check the alto m.1-2 look as before.")


if __name__ == "__main__":
    asyncio.run(main())
