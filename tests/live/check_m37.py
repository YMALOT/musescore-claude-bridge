"""Live M37 check: where chord symbols are shown (DECISIONS.md D44).

Needs MuseScore with the bridge running, tests/fixtures/m19_parts.mscz open with
its parts created, and the main score's tab in front:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m37.py \\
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


def seen(content):
    return sorted((h["staff"], h["tick"]) for h in content["harmonies"] if h["visible"])


def diff(a, b, at=""):
    """The first places where two readings differ."""
    if type(a) is not type(b) or (isinstance(a, list) and len(a) != len(b)):
        return [f"{at}: {str(a)[:150]} != {str(b)[:150]}"]
    if isinstance(a, dict):
        return [d for k in a for d in diff(a[k], b.get(k), f"{at}.{k}")][:6]
    if isinstance(a, list):
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{at}[{i}]")][:6]
    return [] if a == b else [f"{at}: {a!r} != {b!r}"]


def same(a, b):
    # An undone removal comes back last among the symbols at its tick: same score.
    for raw in (a, b):
        for c in [raw["main"]] + [p["content"] for p in raw["parts"]]:
            c["harmonies"].sort(key=lambda h: (h["tick"], h["staff"]))
    return a == b, str(diff(a, b))


async def main():
    start = await server._part_layout(None)
    main0 = start["main"]
    ids = [s["instrument_id"] for s in main0["staves"]]
    print("     staves", ids, "symbols", {k: sum(h["staff"] == k for h in main0["harmonies"]) for k in range(len(ids))})
    bars = server.layout.make_bars(main0, [0])
    notes = next(b for b in bars if b.number > 0 and b.notes and not b.slashes)
    await server._call("writeChordSymbols", {"staff": 0, "start_tick": notes.tick, "end_tick": notes.end, "mode": "replace",
                                             "symbols": [{"tick": notes.tick, "text": "Eb7"}]})
    load, cfg = server.layout.load_config, server.layout.load_config()
    rhythm = next(k for k, i in enumerate(ids) if server.layout.family(i, cfg) == "rhythm"
                  and any(h["staff"] == k and h["visible"] for h in main0["harmonies"]))
    before = await server._part_layout(None)
    check("the verdict names them", any("place_chord_symbols" in b for b in (await server.get_part_layout())["export"]["blocking"]))
    for label, kinds in (("rhythm staff kept", [ids[rhythm]]), ("lead wind kept", [ids[0]])):
        server.layout.load_config = lambda kinds=kinds: {**cfg, "conductor": {**cfg["conductor"], "chords_on": kinds}}
        try:
            keep = server.symbols.conductor_staves(main0, server.layout.load_config())
            plan = server.symbols.plan(before, server.layout.load_config())
            out = await server.place_chord_symbols()
            after = await server._part_layout(None)
            check(f"{label}: verified", out["verified"] and "undo" in out, str(out))
            check(f"{label}: no other staff in the score", {s for s, _ in seen(after["main"])} == set(keep), str(seen(after["main"])))
            check(f"{label}: each part shows its own", all(
                seen(p["content"]) == sorted((x["staff"], x["tick"]) for j in plan["parts"] if j["title"] == p["title"]
                                             for x in j["shown"]) for p in after["parts"]))
            check(f"{label}: not over written notes", (0, notes.tick) not in seen(after["parts"][0]["content"]))
            check(f"{label}: second call changes nothing", "undo" not in await server.place_chord_symbols())
            # A rewritten symbol keeps what each part shows.
            staff = next(s for s in range(len(ids)) if s not in keep and any(h["staff"] == s for h in main0["harmonies"]))
            h = next(h for h in after["main"]["harmonies"] if h["staff"] == staff)
            await server._call("unifyNotation", {"texts": [], "names": [], "signs": [], "chords": [
                {"staff": staff, "tick": h["tick"], "text": h["text"], "new_text": "Bb13"}]})
            new = await server._part_layout(None)
            check(f"{label}: a rewritten symbol is shown as before", seen(new["main"]) == seen(after["main"]) and [
                seen(p["content"]) for p in new["parts"]] == [seen(p["content"]) for p in after["parts"]])
            await server.undo()
            check(f"{label}: undo of the rewriting", *same(await server._part_layout(None), after))
        finally:
            server.layout.load_config = load
        await server.undo()
        check(f"{label}: one undo", *same(await server._part_layout(None), before))
    await server.undo()
    check("score back to the start", *same(await server._part_layout(None), start))
    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
