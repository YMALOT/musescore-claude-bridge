"""Live M11 check: write_section writes several staves as ONE undo step.

Needs MuseScore 4.6/4.7 with the bridge (plugin 0.9.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (lead trumpet on
staff 0, empty trumpets on staves 1-3, bars 1-4). Writes a tied drop-2
voicing into staves 1-3 over bars 1-2, checks the read-back, then undoes
once and checks all three staves are empty again. With --keep the notes
stay (one Ctrl+Z removes them).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m11.py [--keep]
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


def line(p1, p2):
    # half note tied over the half bar, then a half note in bar 2 with a staccato quarter
    return [
        {"measure": 1, "offset": "0", "duration": "1/2", "pitches": [p1], "tied_to_next": True},
        {"measure": 1, "offset": "1/2", "duration": "1/2", "pitches": [p1]},
        {"measure": 2, "offset": "0", "duration": "1/4", "pitches": [p2], "articulations": ["staccato"]},
    ]


async def notes_in(staff):
    p = await server.read_passage(staff, 1, 2, voice=1)
    return [e for e in p["events"] if e["pitches"]]


async def main(keep: bool):
    ping = await server.ping()
    version = tuple(int(x) for x in str(ping.get("plugin_version") or "0").split("."))
    check("plugin is 0.9.0 or later", version >= (0, 9, 0), ping.get("plugin_version"))
    for s in (1, 2, 3):
        check(f"staff {s} empty before", not await notes_in(s), "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)

    parts = [{"staff": 1, "events": line("C5", "B4")},
             {"staff": 2, "events": line("A4", "G4")},
             {"staff": 3, "events": line("E4", "D4")}]
    out = await server.write_section(1, 2, parts, mode="fail_if_not_empty")
    check("write_section verified", out["verified"], str([p.get("mismatches") for p in out["parts"]]))
    check("one tie per part", [p["ties"] for p in out["parts"]] == [1, 1, 1], str([p["ties"] for p in out["parts"]]))

    try:
        await server.write_section(1, 2, parts)
        check("second write refused (not empty)", False)
    except Exception as e:  # ToolError
        check("second write refused (not empty)", "not_empty" in str(e), str(e))

    try:
        await server.write_section(1, 2, [{"staff": 1, "events": line("C5", "B4")}, {"staff": 1, "events": line("C5", "B4")}],
                                   mode="replace")
        check("duplicate staff refused", False)
    except Exception as e:
        check("duplicate staff refused", "duplicate_part" in str(e), str(e))

    if keep:
        print("\n--keep: left in the score; one Ctrl+Z removes all three staves.")
    else:
        await server.undo()
        for s in (1, 2, 3):
            check(f"one undo emptied staff {s}", not await notes_in(s))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M11 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
