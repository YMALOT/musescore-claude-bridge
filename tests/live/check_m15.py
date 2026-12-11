"""Live M15 check: staff, technique and system text (DECISIONS.md D29).

Needs MuseScore 4.6/4.7 with the bridge running and
tests/fixtures/m5_e2e.musicxml open as the active score (four Bb trumpets).
Checks, in order:
  1. mutes and plain texts on trumpets 2-4 in one write (one on a beat
     without a note, one with "&"): read back, "Cup"/"Open" as techniques;
  2. the same write again doesn't duplicate; "Harmon" replaces "Cup" at the
     same place and leaves "Soli" there;
  3. system text: read from every staff, once;
  4. replace clears one bar of one staff only, not the system text;
  5. a refused write changes nothing;
  6. one undo per write, back to the start.
With --keep the texts of steps 1-3 stay.
Run from the repo root:
    server/.venv/bin/python tests/live/check_m15.py [--keep]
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


def t(text, m, off="0"):
    return {"measure": m, "offset": off, "text": text}


MARKS = [t("Soli", 1), t("Cup", 1), t("Tpt & Tbn", 2, "3/8"), t("Open", 3), t("To Flgn.", 4, "1/2")]


async def texts(staff):
    return (await server.read_passage(staff, 1, 4))["texts"]


async def names(staff):
    return sorted((x["measure"], x["offset"], x["text"], x["kind"], x.get("technique")) for x in await texts(staff))


WRITTEN = sorted([(1, "0", "Soli", "staff", None), (1, "0", "Cup", "technique", "mute"),
                  (2, "3/8", "Tpt & Tbn", "staff", None), (3, "0", "Open", "technique", "open"),
                  (4, "1/2", "To Flgn.", "staff", None)])


async def main(keep: bool):
    await server.ping()
    before = [await names(s) for s in range(4)]
    check("trumpets 2-4 have no text before", not any(before[1:]), "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)

    # 1. Write.
    out = await server.write_text([1, 2, 3], 1, 4, MARKS)
    check("texts written on 3 staves", out["verified"], str(out.get("mismatches")))
    for s in (1, 2, 3):
        check(f"staff {s} reads back", await names(s) == WRITTEN, str(await names(s)))
    check("trumpet 1 untouched", await names(0) == before[0])

    # 2. Merge.
    out = await server.write_text([1, 2, 3], 1, 4, MARKS)
    check("written again: no duplicates", out["verified"] and await names(2) == WRITTEN and out["removed"] == 15, str(out))
    out = await server.write_text([1], 1, 1, [t("Harmon", 1)])
    harmon = sorted([(1, "0", "Harmon", "technique", "mute") if x[2] == "Cup" else x for x in WRITTEN])
    check("Harmon replaced Cup, Soli kept", out["verified"] and await names(1) == harmon, str(await names(1)))

    # 3. System text.
    out = await server.write_text([], 1, 4, [t("Swing", 1), t("Straight 8ths", 3)], system=True)
    check("system text written", out["verified"], str(out.get("mismatches")))
    check("swing warning given", len(out.get("warnings", [])) == 2, str(out.get("warnings")))
    sys_texts = [[x["text"] for x in await texts(s) if x["kind"] == "system"] for s in range(4)]
    check("seen once from every staff", sys_texts == [["Swing", "Straight 8ths"]] * 4, str(sys_texts))

    if keep:
        print("\n--keep: texts left in the score.")
    else:
        # 4. Replace.
        out = await server.write_text([1], 1, 1, [], mode="replace")
        left = [x for x in await names(1) if x[0] == 1]
        check("bar 1 of trumpet 2 cleared, system text kept", out["verified"] and left == [(1, "0", "Swing", "system", None)], str(left))
        check("other bars and staves kept", len(await names(1)) == 5 and len(await names(2)) == 7,
              f"{len(await names(1))} {len(await names(2))}")

        # 5. Refused.
        state = [await names(s) for s in range(4)]
        try:
            await server.write_text([1], 1, 1, [t("Cup", 1), t("Open", 1)])
            check("Cup and Open together refused", False)
        except Exception as e:  # ToolError
            check("Cup and Open together refused", "bad_text" in str(e), str(e))
        check("nothing changed", [await names(s) for s in range(4)] == state)

        # 6. Undo: replace, system, Harmon, second write, first write.
        for _ in range(3):
            await server.undo()
        check("three undos: back to step 2", [await names(s) for s in range(4)] == [before[0]] + [WRITTEN] * 3)
        await server.undo()
        check("undo of the repeated write", [await names(s) for s in range(4)] == [before[0]] + [WRITTEN] * 3)
        await server.undo()
        check("last undo removed all three staves' texts", [await names(s) for s in range(4)] == before)

    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M15 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
