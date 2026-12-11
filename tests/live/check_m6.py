"""Live M6 check: chord symbols, dynamics and hairpins, each one undo step.

Needs MuseScore 4.6 with the bridge (plugin 0.4.1) running and
tests/fixtures/m5_e2e.musicxml open as the active score (4 Bb trumpets,
lead on trumpet 1). Run once with Concert Pitch ON and once OFF.
Writes, reads back, undoes, and checks the score is back as it was, so the
score looks unchanged at the end: pass --keep to leave the dynamics and
hairpins in place and look at them.
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m6.py [--keep]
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


def on_staff(passage, staff):
    return [(c["measure"], c["offset"], c.get("text")) for c in passage["chord_symbols"] if staff in c["staves"]]


async def main(keep: bool):
    info = await server.get_score_info()
    print(f"Concert Pitch shown: {info['concert_pitch_shown']}")
    before1 = await server.read_passage(1, 1, 4)
    before = {s: await server.read_passage(s, 1, 4) for s in (1, 2, 3)}

    # 1. Chord symbols on a Bb trumpet staff, one on a beat with no note (offset 3/8).
    out = await server.write_chord_symbols(1, 1, 2, [
        {"measure": 1, "offset": 0, "text": "Bbmaj9(#11)"},
        {"measure": 1, "offset": "3/8", "text": "Gm11"},
        {"measure": 2, "offset": 0, "text": "Bbmaj7/D", "play": False},
    ])
    check("chord symbols written and verified", out["verified"], str(out.get("mismatches")))
    print("     read back:", out["chord_symbols"], out.get("warnings", ""))
    await server.undo()
    after = await server.read_passage(1, 1, 4)
    check("one undo removes the chord symbols", on_staff(after, 1) == on_staff(before1, 1), str(on_staff(after, 1)))

    # 2. Unreadable chord symbol: refused, nothing written.
    try:
        await server.write_chord_symbols(1, 1, 1, [{"measure": 1, "text": "Cfoo"}])
        check("unreadable chord symbol refused", False)
    except Exception as e:
        check("unreadable chord symbol refused", "nothing was written" in str(e), str(e))

    # 3. Dynamics + hairpin on trumpets 2-4 in one step.
    out = await server.write_dynamics([1, 2, 3], 1, 2, [
        {"measure": 1, "offset": 0, "dynamic": "p"},
        {"measure": 1, "offset": "1/2", "hairpin": "cresc", "end_measure": 1, "end_offset": "1"},
        {"measure": 2, "offset": 0, "dynamic": "mf"},
        {"measure": 2, "offset": "1/2", "hairpin": "dim", "end_measure": 2, "end_offset": "1"},
    ])
    check("dynamics and hairpins written on 3 staves, verified", out["verified"], str(out.get("mismatches")))
    print("     staff 1:", out["marks"]["1"], out.get("warnings", ""))

    # 4. Replace mode: only what is in the range goes.
    out = await server.write_dynamics([1], 2, 2, [{"measure": 2, "offset": 0, "dynamic": "f"}], mode="replace")
    check("replace on m.2 verified", out["verified"], str(out.get("mismatches")))
    m1 = (await server.read_passage(1, 1, 1))
    check("replace left m.1 alone", [d["dynamic"] for d in m1["dynamics"]] == ["p"] and len(m1["hairpins"]) == 1,
          str(m1["dynamics"]) + str(m1["hairpins"]))

    if keep:
        print("--keep: dynamics and hairpins left in the score (chord symbols were undone in step 1).")
    else:
        await server.undo()
        await server.undo()
        for s in (1, 2, 3):
            a = await server.read_passage(s, 1, 4)
            check(f"staff {s} marks back to before after two undos",
                  a["dynamics"] == before[s]["dynamics"] and a["hairpins"] == before[s]["hairpins"],
                  str(a["dynamics"]) + str(a["hairpins"]))

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M6 checks passed (now the by-ear/eye checks in TESTING.md).")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
