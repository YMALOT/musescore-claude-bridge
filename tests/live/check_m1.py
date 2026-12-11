"""Live M1 check: read tests/fixtures/m1_read.musicxml through the bridge and
compare with m1_read_expected.json.

Needs MuseScore 4.6 running with the bridge plugin started and the fixture
open as the active score. Run from the repo root:
    server\\.venv\\Scripts\\python tests\\live\\check_m1.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from musescore_bridge.chords import parse_chord
from musescore_bridge.client import BridgeClient
from musescore_bridge.reading import format_passage, format_score_info

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
problems: list[str] = []


def check(label, got, want):
    if got != want:
        problems.append(f"{label}\n    got:  {got}\n    want: {want}")
    else:
        print(f"ok   {label}")


def chord_meaning(text):
    p = parse_chord(text)
    return {k: p.get(k) for k in ("root", "bass", "quality", "seventh", "extensions", "alterations", "sus")}


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console: print ♩, ♭


async def main():
    expected = json.loads((FIXTURES / "m1_read_expected.json").read_text(encoding="utf-8"))
    c = BridgeClient(port=int(os.environ.get("MUSESCORE_BRIDGE_PORT", "8765")))  # the test instance under harness.py

    raw_info = await c.request("getScoreInfo")
    info = format_score_info(raw_info)
    check("measure range", info["measures"], "0..6")
    check("pickup", info["pickup"], True)
    for want in expected["staves"]:
        got = info["staves"][want["index"]]
        check(f"staff {want['index']} transposition", got["transposition"]["semitones"], want["transposition_semitones"])
    check("key signatures", [(k["measure"], k["fifths"]) for k in info["key_signatures"]],
          [(k["measure"], k["concert_fifths"]) for k in expected["key_signatures"]])
    check("time signatures", info["time_signatures"], expected["time_signatures"])
    t = info["tempo_marks"][0] if info["tempo_marks"] else {}
    # MuseScore turns the MusicXML metronome mark into "♩ = 160" and drops the
    # separate "Medium Swing" words from this import: compare the BPM only.
    check("tempo", (t.get("measure"), t.get("bpm")), (expected["tempo"]["measure"], float(expected["tempo"]["bpm"])))
    print("     tempo text:", t.get("text"))

    for staff, want_events in expected["events"].items():
        raw = await c.request("readPassage", {"staff": int(staff), "start_measure": 0, "end_measure": 6})
        out = format_passage(raw)
        got = [{k: e[k] for k in ("measure", "offset", "pitches", "voice")} for e in out["events"]]
        want = [{k: e[k] for k in ("measure", "offset", "pitches", "voice")} for e in want_events]
        check(f"staff {staff} events ({len(want)})", got, want)
        got_tup = [(e["measure"], e["offset"], e.get("tuplet")) for e in out["events"] if e.get("tuplet")]
        want_tup = [(e["measure"], e["offset"], e["tuplet"]) for e in want_events if e.get("tuplet")]
        check(f"staff {staff} tuplets", got_tup, want_tup)
        got_ties = [(e["measure"], e["offset"]) for e in out["events"] if e.get("tied_from_previous") is True]
        want_ties = [(e["measure"], e["offset"]) for e in want_events if e.get("tied_from_previous")]
        check(f"staff {staff} ties", got_ties, want_ties)
        if staff == "0":
            cs = out["chord_symbols"]
            if any(x.get("unreadable") for x in cs):
                print("     KNOWN LIMITATION: chord symbols imported from MusicXML have no text for plugins")
                print("     (see TESTING M1 #3b: type them in MuseScore and re-run)")
                continue
            check("chord symbol positions", [(x["measure"], x["offset"]) for x in cs],
                  [(x["measure"], x["offset"]) for x in expected["chord_symbols"]])
            check("chord symbol meaning (concert)", [chord_meaning(x["text"]) for x in cs],
                  [chord_meaning(x["text"]) for x in expected["chord_symbols"]])
            check("chord symbol staves", [x["staves"] for x in cs], [x["staves"] for x in expected["chord_symbols"]])
            print("     raw chord texts:", [(x["text"], x.get("shown_as")) for x in cs])
            print("     concert pitch shown:", raw["concert_pitch"])
            if out.get("warnings"):
                print("     warnings:", out["warnings"])

    if problems:
        print("\nPROBLEMS:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("\nAll M1 checks passed.")


if __name__ == "__main__":
    asyncio.run(main())
