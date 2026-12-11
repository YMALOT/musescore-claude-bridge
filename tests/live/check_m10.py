"""Live M10 check: apply_structure (bars, barlines, rehearsal marks), one undo step.

Needs MuseScore 4.6 or 4.7 with the bridge (plugin 0.8.1) running and a
score open whose music, if any, stays within the first 4 measures (e.g.
tests/fixtures/m5_e2e.musicxml). Applies a 3-section structure that grows
the score, then one that shrinks it, checks the read-back, then undoes
both. With --keep the last structure stays (one Ctrl+Z removes it).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m10.py [--keep]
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
    info0 = await server.get_score_info()
    n0 = info0["measure_count"]
    pickup = 1 if info0["pickup"] else 0

    big = [{"name": "Intro", "bars": 4}, {"name": "Verse 1", "bars": 9}, {"bars": 8}]
    out = await server.apply_structure(big)
    print("     ", out)
    check("grow: structure verified", out["verified"], str(out.get("mismatches")))
    info = await server.get_score_info()
    check("grow: measure count", info["measure_count"] == 21 + pickup, str(info["measure_count"]))
    check("grow: labels Intro / Verse 1 / C",
          [m["text"] for m in info["rehearsal_marks"]] == ["Intro", "Verse 1", "C"], str(info["rehearsal_marks"]))
    print("      barlines:", info["barlines"])

    small = [{"name": "A", "bars": 4}, {"name": "B", "bars": 4}]
    out = await server.apply_structure(small)
    print("     ", out)
    check("shrink: structure verified", out["verified"], str(out.get("mismatches")))
    info = await server.get_score_info()
    check("shrink: measure count", info["measure_count"] == 8 + pickup, str(info["measure_count"]))
    check("shrink: no stray double barline",
          [b for b in info["barlines"] if b["type"] == "double"] == [{"measure": 4, "type": "double"}],
          str(info["barlines"]))

    try:
        await server.apply_structure([{"bars": 1}]) if n0 > 1 + pickup else None
        refused = n0 <= 1 + pickup
    except Exception as e:  # music in measures 2..: must be refused
        refused = "not_empty" in str(e)
        print("      refused as expected:", str(e)[:160])
    check("removing bars with music is refused (or nothing to remove)", refused)

    if keep:
        print("\n--keep: left in the score; one Ctrl+Z removes the last structure.")
    else:
        await server.undo()
        await server.undo()
        info = await server.get_score_info()
        check("two undos restore the original length", info["measure_count"] == n0, str(info["measure_count"]))
        check("two undos restore the rehearsal marks", info["rehearsal_marks"] == info0["rehearsal_marks"],
              str(info["rehearsal_marks"]))

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M10 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
