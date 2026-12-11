"""Live M23 check: get_score_overview against read_passage (DECISIONS.md D37).

Reads only, works on any open score (main score's tab in front). Every bar
the overview calls empty must have no note in read_passage, and the reverse.
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m23.py --score tests/fixtures/m19_parts.mscz
"""

import asyncio
import json
import sys

from musescore_bridge import server


def numbers(text):
    out = set()
    for piece in filter(None, (text or "").split(", ")):
        a, _, b = piece.partition("-")
        out |= set(range(int(a), int(b or a) + 1))
    return out


async def main():
    out = await server.get_score_overview()
    print(json.dumps(out, ensure_ascii=False)[:1500])
    print(f"     {len(json.dumps(out, ensure_ascii=False))} characters, {len(out['staves'])} staves, m.{out['measures']}")
    first, last = map(int, out["measures"].split(".."))
    bad = []
    chords = None
    for s in out["staves"]:
        read = await server.read_passage(s["staff"], first, last)
        sounding = {e["measure"] for e in read["events"] if e.get("pitches")}
        listed = numbers(s.get("notes")) | numbers(s.get("slashes"))
        if sounding != listed:
            bad.append(f"{s['name']}: read_passage {sorted(sounding ^ listed)} differ")
        chords = chords or {str(c["measure"]) for c in read["chord_symbols"]}
    if chords != set(out["chord_symbols"]):
        bad.append(f"chord symbol bars differ: {sorted(chords ^ set(out['chord_symbols']))}")
    print("PROBLEMS: " + "; ".join(bad) if bad else "All M23 checks passed.")
    sys.exit(bool(bad))


if __name__ == "__main__":
    asyncio.run(main())
