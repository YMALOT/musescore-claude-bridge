"""Live M16 check: repeats, endings, markers and jumps (DECISIONS.md D31).

Needs MuseScore 4.7 with the bridge (plugin 0.13.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (no repeats yet,
music within the first 4 measures). Each structure is read back, and the
playing time MuseScore computes must match the bars that should be heard.
  1. endings [[1], [2]], a section without repeat, a section played 3 times;
  2. segno, To Coda in mid-section, D.S. al Coda, coda: replaces 1;
  3. endings [[1, 2], [3]] of 2 and 1 bars, then [[1, 3], [2, 4]];
  4. D.C. al Fine;
  5. a structure without repeat fields leaves the repeats alone;
  6. "repeat": false clears everything;
  7. a refused structure changes nothing;
  8. one undo per structure, back to the start.
On 4.6 only step 1 and a refusal are checked (existing voltas can't be found).
With --keep, structure 2 stays in the score (one Ctrl+Z removes it).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m16.py [--keep]
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ENDINGS = {"endings": [[1], [2]]}
ONE = [{"name": "A", "bars": 9, "repeat": ENDINGS}, {"name": "B", "bars": 8},
       {"name": "C", "bars": 4, "repeat": {"times": 3}}]
TWO = [{"name": "Intro", "bars": 4}, {"name": "A", "bars": 9, "repeat": ENDINGS, "marks": ["segno"]},
       {"name": "B", "bars": 8, "marks": [{"type": "to_coda", "bar": 6}]},
       {"name": "C", "bars": 4, "marks": ["ds_al_coda"]}, {"name": "Coda", "bars": 4, "marks": ["coda"]}]
THREE = [{"bars": 7, "repeat": {"endings": [[1, 2], [3]], "ending_bars": [2, 1]}}, {"bars": 4}]
FOUR = [{"bars": 6, "repeat": {"endings": [[1, 3], [2, 4]]}}, {"bars": 4}]
FINE = [{"bars": 8, "marks": ["fine"]}, {"bars": 8, "marks": ["dc_al_fine"]}]


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


async def state():
    info = await server.get_score_info()
    return {k: info.get(k) for k in ("measure_count", "barlines", "rehearsal_marks", "repeats", "playing_time_seconds")}


async def main(keep: bool):
    ping = await server.ping()
    old = str(ping.get("musescore_version", "")).startswith("4.6")
    start = await state()
    print("      before:", start)
    check("no repeats before", not start["repeats"], "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)
    undos = 0

    # Seconds per bar, on a structure without repeats.
    await server.apply_structure([{"bars": 40}])
    bar = (await state())["playing_time_seconds"] / 40
    await server.undo()
    print(f"      {bar} s per bar")

    async def apply(label, sections, heard):
        nonlocal undos
        out = await server.apply_structure(sections)
        undos += 1
        print("     ", out.get("repeats"))
        check(f"{label}: verified", out["verified"], str(out.get("mismatches")))
        s = await state()
        played = s["playing_time_seconds"] / bar
        check(f"{label}: {heard} bars heard", abs(played - heard) < 0.5, f"{played:.2f}")
        return out, s

    async def refused(label, sections, code):
        before = await state()
        try:
            await server.apply_structure(sections)
            check(label, False, "accepted")
        except Exception as e:
            check(label, code in str(e), str(e))
        check(f"{label}: nothing changed", await state() == before)

    await apply("endings", ONE, 8 + 8 + 8 + 3 * 4)
    if old:
        await refused("4.6: replacing repeats refused", TWO, "repeats_present")
    else:
        # Intro, A twice, B, C; back to A (2nd ending), B up to bar 6, Coda
        await apply("D.S. al Coda", TWO, 4 + 16 + 8 + 4 + 8 + 6 + 4)
        await apply("endings 1-2 / 3", THREE, 6 + 6 + 5 + 4)
        await apply("endings 1, 3 / 2, 4", FOUR, 4 * 5 + 4)
        out, _ = await apply("D.C. al Fine", FINE, 16 + 8)
        check("D.C. al Fine: old repeats gone", set(out["repeats"]) == {"marks"}, str(out["repeats"]))

        _, with_rep = await apply("before leaving alone", TWO, 50)
        out, s = await apply("left alone", [{"name": x["name"], "bars": x["bars"]} for x in TWO], 50)
        check("left alone: same repeats", s["repeats"] == with_rep["repeats"] and out.get("repeats_left_alone") is True)
        check("left alone: same barlines", s["barlines"] == with_rep["barlines"], f"{s['barlines']} / {with_rep['barlines']}")
        out, s = await apply("clear", [{"bars": 10, "repeat": False}, {"bars": 10}], 20)
        check("clear: nothing left", not s["repeats"], str(s["repeats"]))
        check("clear: plain barlines", [b["type"] for b in s["barlines"]] == ["double", "end"], str(s["barlines"]))
    await refused("D.S. al Coda without coda refused", [{"bars": 20, "marks": ["segno", "to_coda", "ds_al_coda"]}], "bad_mark")

    for _ in range(undos):
        await server.undo()
    end = await state()
    check(f"{undos} undos restore the score", end == start, f"{end}")
    if keep:
        await server.apply_structure(ONE if old else TWO)
        print("\n--keep: left in the score; one Ctrl+Z removes it.")

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M16 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
