"""Live M36 check: mutes announced on the rests before them (DECISIONS.md D43).

Needs MuseScore with the bridge running, tests/fixtures/m19_parts.mscz open with
its parts created, and the main score's tab in front:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m36.py \\
        --score tests/fixtures/m19_parts.mscz --parts
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def texts(content, staff):
    return [(next(b["number"] for b in reversed(content["bars"]) if b["tick"] <= t["tick"]), t["text"], t["kind"])
            for t in content["wording"] if t["staff"] == staff and "chorus" not in t["text"]]


async def main():
    start = await server._part_layout(None)
    # The trumpet rests in bars 1, 16-17, 32-33...; the trombone in bars 1-8, 16, 56, 64...
    marks = [([0], 18, "Cup"), ([0], 34, "Open"), ([0], 50, "Harmon"), ([0], 60, "Plunger"), ([1], 9, "Straight")]
    for staves, bar, text in marks:
        await server.write_text(staves, bar, bar, [{"measure": bar, "text": text}])
    before = await server._part_layout(None)
    blocking = (await server.get_part_layout())["export"]["blocking"]
    check("the verdict names them", sum("announce_mutes" in b for b in blocking) == 3, str(blocking))
    out = await server.announce_mutes()
    for w in out["written"]:
        print("    ", w)
    check("verified", out["verified"], str(out))
    check("where", [(w["name"], w["text"], w["written_in"], w["measure"]) for w in out["written"]]
          == [("Trumpet", "To cup", 16, 18), ("Trumpet", "To Harmon", 48, 50), ("Trombone", "To straight", 1, 9)],
          str(out["written"]))
    check("no rest before the plunger", [x["measure"] for x in out.get("no_rest", [])] == [60], str(out))
    after = await server._part_layout(None)
    for k in (0, 1):
        new = [t for t in texts(after["main"], k) if t[1].startswith("To ")]
        part = after["parts"][k]
        check(f"plain text in the score and the part of staff {k}", new and all(t[2] == "staff" for t in new)
              and texts(part["content"], 0) == texts(after["main"], k), str(texts(part["content"], 0)))
        rests = [p["layout"]["mmrests"] if "layout" in p else p.get("mmrests") for p in (before["parts"][k], part)]
        check(f"rests of staff {k} still grouped", rests[0] == rests[1], str(rests))
    check("second call changes nothing", "undo" not in await server.announce_mutes())
    check("then nothing left to announce", not any(
        "announce_mutes" in b for b in (await server.get_part_layout())["export"]["blocking"]))
    unified = await server.unify_notation()
    check("unify_notation leaves them", unified["verified"] and not any(
        c["was"].startswith("To ") for c in unified["changed"]), str(unified))
    if "undo" in unified:
        await server.undo()
    await server.undo()
    check("one undo", await server._part_layout(None) == before)
    for _ in marks:
        await server.undo()
    check("score back to the start", await server._part_layout(None) == start)
    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
