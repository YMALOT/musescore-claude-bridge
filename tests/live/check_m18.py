"""Live M18 check: part layout and chord symbols over rests (DECISIONS.md D21).

Needs MuseScore with the bridge running, tests/fixtures/m18_parts.mscz open
with its parts created, and the main score's tab in front. Checks:
  1. get_part_layout finds the bar of split rests, the chord symbols over
     rests, the missing bar numbers and the trombone chorus, and no
     difference between the chord symbols (the trumpet is in Bb);
  2. hide_chords_on_rests hides them in the score and the parts; rests
     regroup, in parts whose tab is closed too; a second call hides nothing;
  3. one undo shows them all again;
  4. regroup_rests: badly grouped rests (written as such), a split silent
     bar; notes and a chord symbol in the middle of the rests stay; the
     trumpet's 8 bars of rest regroup; one undo;
  5. a different chord symbol on one staff is reported; undo.
Run from the repo root:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m18.py \\
        --score tests/fixtures/m18_parts.mscz --parts
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def found(out, part, rule):
    p = next(x for x in out["parts"] if x["part"] == part)
    return [f["measures"] for f in p["findings"] if f["rule"] == rule]


def rests(out, part):
    return next(x for x in out["parts"] if x["part"] == part)["multi_measure_rests"]


async def main():
    before = await server.get_part_layout()
    check("three parts", len(before["parts"]) == 3, str([p["part"] for p in before["parts"]]))
    tpt, tbn, gtr = [p["part"] for p in before["parts"]]
    check("sections", [s["measures"] for s in before["sections"]] == ["1-8", "9-16", "17-24"], str(before["sections"]))
    check("chord symbols agree", before["chord_symbols"] == [], str(before["chord_symbols"]))
    check("trumpet bar 3 reported", "3" in found(before, tpt, "rest_bars"), str(found(before, tpt, "rest_bars")))
    check("chords over rests reported", found(before, tpt, "chords_on_rests") == ["17-24"]
          and found(before, gtr, "chords_on_rests") == ["9-16"])
    check("bar numbers missing", found(before, gtr, "bar_numbers") == ["1-8, 17-24"], str(found(before, gtr, "bar_numbers")))
    check("trombone chorus", before["parts"][1].get("choruses") == ["9-16"], str(before["parts"][1]))

    out = await server.hide_chords_on_rests()
    check("hidden and verified", out["verified"] and [h["measures"] for h in out["hidden"]] == ["17-24", "9-16"], str(out))
    check("nothing left in the parts", "still_visible_in_parts" not in out, str(out))
    after = await server.get_part_layout()
    check("rests regroup", "17-24" in rests(after, tpt) and rests(after, gtr) == ["9-16"],
          f"{rests(after, tpt)} {rests(after, gtr)}")
    check("hidden symbols are no difference", after["chord_symbols"] == [], str(after["chord_symbols"]))
    again = await server.hide_chords_on_rests()
    check("second call hides nothing", again["hidden"] == [] and "undo" not in again, str(again))
    await server.undo()
    check("one undo restores everything", await server.get_part_layout() == before)

    # An eighth note, then half + quarter + eighth rests: explicit rests are written as given.
    await server.write_passage(0, 9, 10, [
        {"measure": 9, "offset": "0", "duration": "1/8", "pitches": ["C5"]},
        {"measure": 9, "offset": "1/8", "duration": "1/2", "pitches": []},
        {"measure": 9, "offset": "5/8", "duration": "1/4", "pitches": []},
        {"measure": 9, "offset": "7/8", "duration": "1/8", "pitches": []},
        {"measure": 10, "offset": "0", "duration": "1/4", "pitches": []},
        {"measure": 10, "offset": "1/4", "duration": "1/4", "pitches": []},
        {"measure": 10, "offset": "1/2", "duration": "1/2", "pitches": ["D5"]}], mode="replace")
    await server.write_chord_symbols(0, 9, 9, [{"measure": 9, "offset": "5/8", "text": "Cmaj7"}])
    dirty = await server.get_part_layout()
    check("bad rests reported", {f["measures"] for f in dirty["rests_in_bars"]} == {"3", "9", "10"},
          str(dirty["rests_in_bars"]))
    out = await server.regroup_rests()
    check("rests regrouped and verified", out["verified"] and len(out["changed"]) == 3, str(out))
    p = await server.read_passage(0, 9, 10)
    got = [e["duration"] for e in p["events"]]
    check("new rests", got == ["1/8", "1/8", "1/4", "1/2", "1/2", "1/2"], str(got))
    check("chord symbol kept", any(c["measure"] == 9 and c["offset"] == "5/8" for c in p["chord_symbols"]))
    check("8 bars of rest regroup", "1-8" in rests(await server.get_part_layout(), tpt))
    await server.undo()
    check("one undo restores the old rests", await server.get_part_layout() == dirty)
    await server.undo()
    await server.undo()

    await server.write_passage(0, 9, 9, [{"measure": 9, "offset": "0", "duration": "1/8", "pitches": ["C5"]}],
                               mode="replace")
    got = [e["duration"] for e in (await server.read_passage(0, 9, 9))["events"]]
    check("write_passage fills gaps by beat", got == ["1/8", "1/8", "1/4", "1/2"], str(got))
    await server.undo()

    await server.write_chord_symbols(1, 9, 9, [{"measure": 9, "offset": "0", "text": "Fm7"}])
    diff = (await server.get_part_layout())["chord_symbols"]
    check("different symbol reported once", [f["measures"] for f in diff] == ["9"], str(diff))
    await server.undo()
    check("score back to the start", await server.get_part_layout() == before)

    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
