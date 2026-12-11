"""Live M5 replay: the approved drop 2 harmonization through the whole pipeline.

Needs MuseScore 4.6 with the bridge running and tests/fixtures/m5_e2e.musicxml
open as the active score, Concert Pitch toggled once (chord symbols readable).
Reads the lead and chords, validates the plan, writes trumpets 2-4, checks the
read-back, then undoes the three writes and checks the staves are empty again
(pass --keep to leave the harmonization in the score).
Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m5.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "fixtures"))

from m5_plan import PLAN, events_for, proposal  # noqa: E402

from musescore_bridge import server  # noqa: E402

problems: list[str] = []

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


async def main(keep: bool):
    lead = await server.read_passage(0, 1, 4, voice=1)
    check("lead matches the plan", [e["pitches"][0] for e in lead["events"]] == [p[0] for *_, p, _ in PLAN],
          str([e["pitches"] for e in lead["events"]]))
    chords = [c.get("text") for c in lead["chord_symbols"]]
    check("chord symbols readable", chords == ["Cm7", "F7", "Bbmaj7", "G7b9"],
          f"{chords} (toggle Concert Pitch once if they are None)")

    v = await server.validate_voicings(proposal())
    check("plan validates with no errors or warnings", v["errors"] == 0 and v["warnings"] == 0, str(v["issues"]))

    for staff in (1, 2, 3):
        out = await server.write_passage(staff, 1, 4, events_for(staff), mode="replace")
        check(f"trumpet {staff + 1} written and verified", out["verified"], str(out.get("mismatches")))

    if keep:
        print("\n--keep: harmonization left in the score.")
    else:
        for _ in range(3):
            await server.undo()
        for staff in (1, 2, 3):
            after = await server.read_passage(staff, 1, 4, voice=1)
            check(f"trumpet {staff + 1} empty again after undo", not any(e["pitches"] for e in after["events"]))

    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M5 checks passed.")


if __name__ == "__main__":
    asyncio.run(main("--keep" in sys.argv))
