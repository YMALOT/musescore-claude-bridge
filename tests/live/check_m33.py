"""Live M33 check: the conductor's score (DECISIONS.md D40).

Needs MuseScore with the bridge running, tests/fixtures/m19_parts.mscz open with
its parts created, and the main score's tab in front:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m33.py \\
        --score tests/fixtures/m19_parts.mscz --parts
"""

import asyncio
import sys

from musescore_bridge import conductor, server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


async def main():
    cfg = server.layout.load_config()
    ask = {"style": conductor.page_style(cfg)}
    await server.title_sections()
    await server.align_sections()
    start, pages = await server._part_layout(None), await server._call("getConductor", ask)
    out = await server.prepare_conductor()
    check("laid out and verified", out["verified"] and out["changed"], str(out))
    state, raw = await server._call("getConductor", ask), await server._part_layout(None)
    check("landscape", state["style"]["pageWidth"] > state["style"]["pageHeight"])
    check("the title on page 1, then one system per page",
          [len(p["systems"]) for p in state["pages"]] == [0] + [1] * (out["pages"] - 1), str(state["pages"])[:300])
    check("the parts are the same", all(conductor.same_part(a, b) for a, b in zip(start["parts"], raw["parts"])))
    piano = [s["index"] for s in raw["main"]["staves"] if "piano" in (s["instrument_id"] or "")]
    check("every bar numbered above the piano", not piano or
          [n["text"] for n in state["staff_numbers"]] == [str(b["number"]) for b in raw["main"]["bars"] if b["number"]])
    check("no number on or above a chord symbol", state["numbers_on_chords"] == [], str(state["numbers_on_chords"]))
    check("numbers at the start of their bars in continuous view", state["numbers_off"] == [], str(state["numbers_off"]))
    check("second call changes nothing", not (await server.prepare_conductor())["changed"])
    a4 = await server.prepare_conductor("A4")
    check("A4 on request", a4["verified"] and a4["changed"] and a4["paper"] == "A4"
          and a4["staff_space"] <= out["staff_space"], str(a4))
    await server.undo()
    check("back to A3", not (await server.prepare_conductor())["changed"])
    await server.undo()
    check("one undo, pages", await server._call("getConductor", ask) == pages)
    back = await server._part_layout(None)
    # A style change makes MuseScore drop empty tags ("<b/>A" in the fixture): same look.
    same = server.layout.without_fonts
    check("one undo, score", same(back["main"]) == same(start["main"]) and back["main"]["bars"] == start["main"]["bars"])
    for a, b in zip(start["parts"], back["parts"]):
        check(f"one undo, {a['title']}", conductor.same_part(a, b),
              str([(k, a[k], b[k]) for k in a if a[k] != b[k]])[:1500])

    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
