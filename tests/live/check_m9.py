"""Live M9 check: add_measures appends empty measures, one undo step.

Needs MuseScore 4.6 with the bridge (plugin 0.7.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score. Appends 4
measures, checks they are empty in every staff, then undoes. With --keep
the measures stay (one Ctrl+Z removes them).
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m9.py [--keep]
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


async def main(keep: bool):
    info = await server.get_score_info()
    count_before = info["measure_count"]
    staves = [s["index"] for s in info["staves"]]

    out = await server.add_measures(4)
    print("     ", out)
    check("4 measures appended and verified", out["verified"], str(out.get("mismatches")))

    first, last = (int(x) for x in out["new_measures"].split(".."))
    for s in staves:
        p = await server.read_passage(s, first, last, voice=1)
        notes = [e for e in p["events"] if e["pitches"]]
        check(f"staff {s}: new measures hold only rests", not notes, str(notes[:2]))

    if keep:
        print("\n--keep: left in the score; one Ctrl+Z removes the 4 measures.")
    else:
        await server.undo()
        info = await server.get_score_info()
        check("one undo removes all 4 measures", info["measure_count"] == count_before, str(info["measure_count"]))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M9 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
