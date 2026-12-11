"""Live M22 check, and the overview from a part's tab (M23). Reads only.

Needs tests/fixtures/m19_parts.mscz with its parts open, main score in front
(DECISIONS.md D37, D38). Clicks the parts' tabs, so only with the harness:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m22.py --score tests/fixtures/m19_parts.mscz --parts
"""

import asyncio
import os
import subprocess
import sys

from musescore_bridge import server

DISPLAY = os.environ.get("MUSESCORE_LIVE_DISPLAY", ":87")
problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        problems.append(label)


def comparable(out, names=None):
    """Sections and staves by name, whatever their order."""
    def name(s):
        return names[s] if names else s
    return ({s["name"]: {k: v for k, v in s.items() if k != "staff"} for s in out["staves"]},
            [(s["name"], s["measures"], sorted(map(name, s["empty_staves"]))) for s in out["sections"]],
            out["chord_symbols"], out["time_signatures"], out["tempo_marks"],
            out.get("key_signatures"))  # None from a drum part


async def main():
    if server.client.port == 8765:
        sys.exit("run this with the harness: it clicks in MuseScore")
    info = await server.get_score_info()
    found = {s["name"]: s.get("range_instrument") for s in info["staves"]}
    print("    ", found)
    check("trumpet and trombone have a range, the others none",
          [found.get("Trumpet"), found.get("Trombone"), found.get("Drumset")] == ["trumpet", "trombone", None])
    out = await server.validate_voicings({"voices": [{"staff": 0}, {"staff": 1}], "lead": 0, "slices": [
        {"measure": 1, "offset": "0", "duration": "1/2", "chord": "F7", "pitches": ["C7", "A3"]}]})
    check("validated by staff index", [v["instrument"] for v in out["voices"]] == ["trumpet", "trombone"], str(out))
    check("C7 is out of the trumpet's range", any(i["check"] == "range_extreme" for i in out["issues"]), str(out["issues"]))

    whole = await server.get_score_overview()
    want = comparable(whole, {s["staff"]: s["name"] for s in whole["staves"]})
    fronts = set()
    for x in range(420, 1140, 60):  # along the tab bar, left of the close buttons or on the names
        before = (await server.get_score_overview()).get("note")
        subprocess.run(["xdotool", "mousemove", str(x), "121", "click", "1"], env={**os.environ, "DISPLAY": DISPLAY})
        await asyncio.sleep(1)
        out = await server.get_score_overview()
        if "note" in out and out["note"] != before:
            front = out["note"].split("'")[1]
            fronts.add(front)
            got = comparable(out)
            same = got == want or (front == "Drumset" and got == (*want[:-1], None))
            check(f"from the part {front!r}: same overview", same,
                  str([(a, b) for a, b in zip(got, want) if a != b])[:900])
    check("at least two parts were in front", len(fronts) >= 2, str(fronts))
    if problems:
        print("\nPROBLEMS:", problems)
        sys.exit(1)
    print("\nAll M22 checks passed.")


if __name__ == "__main__":
    asyncio.run(main())
