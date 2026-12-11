"""Live M35 check: written keys of transposing instruments (DECISIONS.md D42).

Needs MuseScore with the bridge running, tests/fixtures/m35_keys.mscx open with
its parts created, and the main score's tab in front:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m35.py \\
        --score tests/fixtures/m35_keys.mscx --parts
"""

import asyncio
import sys

from musescore_bridge import keys, server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


async def main():
    info = await server.get_score_info()
    start = await server._call("getSpelling")
    print([(s["name"], [(keys.key_name(k["concert"]), keys.key_name(k["written"])) for k in keys.Staff(s).keys])
           for s in start["staves"]])
    passage = [await server.read_passage(s, 1, 6) for s in range(4)]
    verdict = (await server.get_part_layout())["export"]["blocking"]
    check("the verdict names the problems", sum("simplify_keys" in b for b in verdict) >= 2
          and any("Tenor Sax, from bar 6: written in C#" in b for b in verdict), str(verdict))
    out = await server.simplify_keys()
    for n in out["notes"] + out["chords"] + out.get("keys", []):
        print("    ", n)
    check("verified", out["verified"], str(out))
    trumpet = {n["measure"]: n["now"] for n in out["notes"] if n["name"] == "Trumpet"}
    check("trumpet", trumpet == {2: "A B C G#", 3: "G#", 4: "G"}, str(trumpet))
    check("chord symbol in the part", [(c["was"], c["now"]) for c in out["chords"] if c["part"] == "Trumpet"]
          == [("Fbm7/Cb", "Em7/B")], str(out["chords"]))
    after = await server._call("getSpelling")
    check("chord symbols of the main score unchanged", after["harmonies"] == start["harmonies"])
    check("concert pitch unchanged", [await server.read_passage(s, 1, 6) for s in range(4)] == passage)
    check("keys unchanged", await server.get_score_info() == info)
    again = await server.simplify_keys()
    check("second call changes nothing", "undo" not in again, str(again))
    verdict = (await server.get_part_layout())["export"]["blocking"]
    check("only the setting is left", not any("simplify_keys" in b for b in verdict)
          and any("written in C#" in b for b in verdict), str(verdict))
    layout = await server.get_part_layout()
    print("     left:", layout["export"])
    check("the respelled chord is no difference", not layout.get("chord_mismatches"), str(layout.get("chord_mismatches")))
    unified = await server.unify_notation()
    check("unify_notation after it", unified["verified"], str(unified))
    third = await server.simplify_keys()
    print("    ", third["chords"])
    check("simplify_keys after that", third["verified"], str(third))
    texts = [h["text"] for h in (await server._call("getSpelling"))["parts"][0]["harmonies"]]
    check("written C-7 style and simple root", "E-7/B" in texts, str(texts))
    for _ in range(("undo" in third) + ("undo" in unified)):
        await server.undo()
    await server.undo()
    back = await server._call("getSpelling")
    check("one undo", back == start, str([(a, b) for k in ("notes", "harmonies", "staves", "parts")
                                          for a, b in zip(start[k], back[k]) if a != b])[:3000])
    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
