"""Live M17 check: insert_measures (DECISIONS.md D32).

Needs MuseScore 4.6/4.7 with the bridge (plugin 0.15.0) running and
tests/fixtures/m5_e2e.musicxml open as the active score (4 bars, music on
trumpet 1 only). Writes a line on trumpet 2 with a tie into bar 3, a slur
over bars 1-4 and a hairpin over bars 2-3, then:
  1. inserts 2 bars before bar 3: music before and after unchanged, new bars
     empty, the tie gone, slur and hairpin stretched and reported;
  2. inserts 1 bar at the very start;
  3. inserts 2 bars at a section start with a repeat and endings;
  4. refuses a bar past the end;
  5. undoes everything, one step each.
With --keep, step 1 stays (one Ctrl+Z removes the bars).
Run from the repo root:
    server/.venv/bin/python tests/live/check_m17.py [--keep]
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


def n(m, off, d, pitch, **k):
    return {"measure": m, "offset": off, "duration": d, "pitches": [pitch], **k}


LINE = [n(1, "0", "1", "C5"), n(2, "0", "1/2", "D5"), n(2, "1/2", "1/2", "E5", tied_to_next=True),
        n(3, "0", "1", "E5"), n(4, "0", "1", "G5")]
SLUR = [{"measure": 1, "offset": "0", "end_measure": 4, "end_offset": "0"}]


async def music(staff, a, b):
    """Notes of a..b as (bars from a, offset, duration, pitches, ties), and chord symbols."""
    r = await server.read_passage(staff, a, b)
    return ([(e["measure"] - a, e["offset"], e["duration"], tuple(e["pitches"]), e["tied_from_previous"], e.get("tied_to_next"))
             for e in r["events"]],
            [(c["measure"] - a, c["offset"], c.get("symbol", c.get("text"))) for c in r.get("chord_symbols", [])])


def untied(m):
    return [e[:4] for e in m[0]], m[1]


async def whole():
    info = await server.get_score_info()
    last = int(info["measures"].split("..")[1])
    return ({k: v for k, v in info.items()}, [await server.read_passage(s, 1, last) for s in range(4)])


async def main(keep: bool):
    await server.ping()
    start = await whole()
    check("4 bars before", start[0]["measure_count"] == 4, "open a fresh m5_e2e.musicxml")
    if problems:
        sys.exit(1)
    out = await server.write_passage(1, 1, 4, LINE, slurs=SLUR)
    check("line written", out["verified"])
    await server.write_dynamics([1], 1, 4, [{"hairpin": "cresc", "measure": 2, "offset": "0", "end_measure": 3, "end_offset": "1"}])
    ready = await whole()
    old = {s: (await music(s, 1, 2), await music(s, 3, 4)) for s in range(4)}

    # 1. mid-phrase
    out = await server.insert_measures(3, 2)
    print("     ", out)
    check("insert: verified", out["verified"], str(out.get("mismatches")))
    check("insert: new bars 3..4, old 3 is 5", out["new_measures"] == "3..4" and out["old_measure_now"] == {"3": 5})
    for s in range(4):
        new = (await music(s, 1, 2), await music(s, 5, 6))
        check(f"insert: staff {s} music kept", [untied(x) for x in new] == [untied(x) for x in old[s]], f"{new} / {old[s]}")
        empty = await music(s, 3, 4)
        check(f"insert: staff {s} new bars empty", not any(e[3] for e in empty[0]) and not empty[1], str(empty))
    r = await server.read_passage(1, 1, 6)
    check("insert: no tie left", not any(e["tied_from_previous"] or e.get("tied_to_next") for e in r["events"]))
    check("insert: slur stretched to bar 6", [(x["measure"], x["end_measure"]) for x in r["slurs"]] == [(1, 6)], str(r["slurs"]))
    notes = " ".join(out.get("notes", []))
    check("insert: tie, slur and hairpin reported", all(w in notes for w in ("ties over", "slurs now", "hairpins now")), notes)
    if keep:
        print("\n--keep: one Ctrl+Z removes the two bars.")
        sys.exit(1 if problems else 0)
    await server.undo()
    check("one undo restores the line, tie included", await whole() == ready)

    # 2. start of the score
    out = await server.insert_measures(1, 1)
    print("     ", out)
    check("start: verified", out["verified"], str(out.get("mismatches")))
    check("start: music moved to 2..5", await music(1, 2, 5) == snapshot_music(ready, 1))
    info = await server.get_score_info()
    check("start: key and time signature at bar 1",
          [k["measure"] for k in info["key_signatures"]][:1] == [1] and info["time_signatures"] == ready[0]["time_signatures"],
          f"{info['key_signatures']} {info['time_signatures']}")
    await server.undo()
    check("start: undone", await whole() == ready)

    # 3. section start with a repeat
    await server.apply_structure([{"name": "Intro", "bars": 4}, {"name": "A", "bars": 5, "repeat": {"endings": [[1], [2]]}},
                                  {"name": "B", "bars": 4}])
    form = await whole()
    out = await server.insert_measures(5, 2)
    print("     ", out)
    check("section: verified", out["verified"], str(out.get("mismatches")))
    info = await server.get_score_info()
    check("section: repeat starts at the new bar", info["repeats"]["starts"] == [5], str(info["repeats"]))
    check("section: mark A on bar 7", {"measure": 7, "text": "A"} in info["rehearsal_marks"], str(info["rehearsal_marks"]))
    check("section: end repeat on bar 10", [e["measure"] for e in info["repeats"]["ends"]] == [10], str(info["repeats"]))
    if isinstance(info["repeats"]["endings"], list):
        check("section: endings on 10 and 11", [e["start_measure"] for e in info["repeats"]["endings"]] == [10, 11])
    bar = form[0]["playing_time_seconds"] / (4 + 8 + 4)
    check("section: 4 more bars heard", abs(info["playing_time_seconds"] - 20 * bar) < 1, str(info["playing_time_seconds"]))
    check("section: repeat and mark reported", "repeat now starts" in str(out["notes"]) and "'A'" in str(out["notes"]), str(out["notes"]))
    await server.undo()
    check("section: undone", await whole() == form)

    # 4. refused
    try:
        await server.insert_measures(14, 1)
        check("past the end refused", False)
    except Exception as e:
        check("past the end refused", "add_measures" in str(e), str(e))

    for _ in range(3):
        await server.undo()
    check("undos restore the score", await whole() == start)
    if problems:
        print(f"\n{len(problems)} problem(s).")
        sys.exit(1)
    print("\nAll M17 checks passed.")


def snapshot_music(state, staff):
    """music() of the whole staff, from a whole() snapshot."""
    r = state[1][staff]
    return ([(e["measure"] - 1, e["offset"], e["duration"], tuple(e["pitches"]), e["tied_from_previous"], e.get("tied_to_next"))
             for e in r["events"]],
            [(c["measure"] - 1, c["offset"], c.get("symbol", c.get("text"))) for c in r.get("chord_symbols", [])])


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
