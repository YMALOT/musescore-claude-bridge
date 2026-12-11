"""Live M30 check: proofreading and red comments (DECISIONS.md D39).

Writes, then undoes. Works on any score with trumpets, main score in front:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m30.py --score tests/fixtures/m19_parts.mscz --parts
"""

import asyncio
import sys

from musescore_bridge import server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""), flush=True)
    if not ok:
        problems.append(label)


async def content():
    """What the other tools see: the score and its parts."""
    raw = await server._call("getPartLayout", {"parts": None, "main_required": False})
    return raw["main"], [(p["title"], p.get("texts"), p.get("wording")) for p in raw["parts"]]


async def main():
    if server.client.port == 8765:
        sys.exit("run this with the harness: it writes in the score")
    info = await server.get_score_info()
    k = next(s["index"] for s in info["staves"] if s.get("range_instrument") == "trumpet")
    first = info["measures"][0]["number"] if isinstance(info["measures"], list) else 1
    before = await content()
    read = await server.read_passage(k, first, first + 1)

    out = await server.proofread_score(comments="none")
    print("    ", out["by_check"], out.get("notes"))
    check("report only leaves the score alone", "comments" not in out and await content() == before)

    one = await server.write_comments([{"staff": k, "measure": first, "offset": "0", "text": "Clash with G & <B>?"}])
    check("comment written and read back", one["verified"] and one["in_score"] == 1, str(one))
    check("no other tool sees it, nor the parts", await content() == before)
    check("read_passage doesn't either", await server.read_passage(k, first, first + 1) == read)
    await server.write_text([k], first, first, [], mode="replace")
    two = await server.write_comments([{"staff": k, "measure": first + 1, "offset": "0", "text": "Second"}])
    check("write_text's replace keeps it", two["in_score"] == 2, str(two))
    await server.undo()
    gone = await server.write_comments([], clear=True)
    check("undo took the second back in one step, clear the first", gone["removed"] == 1 and gone["in_score"] == 0, str(gone))

    a = await server.proofread_score(comments="all")
    b = await server.proofread_score(comments="all")
    check("proofreading twice doesn't pile comments up",
          a["comments"]["verified"] and b["comments"]["in_score"] == a["comments"]["in_score"] == a["comments"]["written"],
          f"{a['comments']} {b['comments']}")
    check("same findings with the comments in the score", a["findings"] == b["findings"])
    await server.write_comments([], clear=True)
    check("score as before", (await content())[1] == before[1])
    print("PROBLEMS: " + ", ".join(problems) if problems else "all good")
    sys.exit(bool(problems))


asyncio.run(main())
