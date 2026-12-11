"""Live M34 check: piano parts on one staff (DECISIONS.md D41).

tests/fixtures/m34_piano.mscz is the M19 score with, in the piano's bass staff:
bars 1-12 the treble's slashes, 34-37 notes, 41-42 slashes under notes.
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m34.py \\
        --score tests/fixtures/m34_piano.mscz --parts
"""

import asyncio
import sys

from musescore_bridge import piano, server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def lines(raw):
    p = next(p for p in raw["parts"] if p["title"] == "Piano")
    bars = server.layout.make_bars(p["content"])
    return [(server.layout.bar_at(bars, s["start_tick"]).number, server.layout.bar_at(bars, s["end_tick"] - 1).number,
             s["staves"]) for pg in p["layout"]["pages"] for s in pg["systems"]]


def right(raw):
    """The treble staff on every line, the bass staff where it has something."""
    return all(0 in st and (1 in st) == any(a <= n <= b for n in (34, 35, 36, 37, 41, 42)) for a, b, st in lines(raw))


async def main():
    cfg = server.layout.load_config()
    start = await server._part_layout(None)
    check("both staves at the start", all(st == [0, 1] for *_, st in lines(start)), str(lines(start)))
    check("the checker asks for it", any("piano_staves" in b for b in (await server.get_part_layout())["export"]["blocking"]))
    out = await server.piano_staves()
    raw = await server._part_layout(None)
    check("verified", out["verified"] and [c["measures"] for c in out["cleared"]] == ["1-12"], str(out))
    check("bass staff only where the left hand is written", right(raw), str(lines(raw)))
    check("notes and slashes under notes are kept",
          [b["number"] for b in raw["main"]["bars"] if b["staves"][3]["notes"] or b["staves"][3]["slashes"]]
          == [34, 35, 36, 37, 41, 42])
    check("the checker is satisfied", not any(
        "piano_staves" in b for b in (await server.get_part_layout())["export"]["blocking"]))
    check("second call changes nothing", "undo" not in await server.piano_staves())
    laid = await server.apply_part_layout("Piano", mode="replace")
    raw = await server._part_layout(None)
    check("still right with other breaks", laid["verified"] and right(raw), str(lines(raw)))
    check("a line starts where the left hand enters", 34 in [a for a, _, _ in lines(raw)], str(lines(raw)))
    await server.undo()
    await server.undo()
    back = await server._part_layout(None)
    check("one undo, score", back["main"] == start["main"] or
          piano.plan(back, cfg) == piano.plan(start, cfg) and back["main"]["harmonies"] == start["main"]["harmonies"],
          str([(a["number"], a["staves"][3], b["staves"][3]) for a, b in zip(start["main"]["bars"], back["main"]["bars"])
               if a != b][:3]))
    check("one undo, part", lines(back) == lines(start), str(lines(back)))

    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
