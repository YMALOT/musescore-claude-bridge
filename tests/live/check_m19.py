"""Live M19 check: section bar numbers and part breaks (DECISIONS.md D21).

Needs MuseScore with the bridge running, tests/fixtures/m19_parts.mscz open
with its parts created, and the main score's tab in front. Checks:
  1. number_section_bars numbers slashes, 1-bar and 2-bar repeats, restarting
     at each section, centered, in the parts only; a second call changes
     nothing; one undo;
  2. a number typed by hand is kept and reported when wrong;
  3. apply_part_layout "auto" on each part: no warning left, the main score
     and the other parts unchanged, the numbers still centered, one undo step
     per part (the trials leave none);
     title_sections: letters and titles, in the score and the parts;
     remove_repeated_texts: rewritten or hidden in the score and the parts;
     unify_notation: texts, chord symbols and stacked +/o signs, in the score and the parts;
     use_common_time: C for 4/4 in the score and the parts, suggested first;
     use_fonts: the score and the parts, a text with its own font; a missing font is refused;
     hide_texts_on_rests: system texts over rests, not at section starts; rests regroup;
     texts_below_staff: all parts, in the drum kit system texts only; main score unchanged;
     number_measures: section starts, every 4 bars, entries; parts only;
  4. given breaks: "keep" adds, "replace" removes the others; bad requests
     change nothing;
  5. everything undone, the parts are back to the start.
Run from the repo root:
    server/.venv/bin/python tests/live/harness.py run tests/live/check_m19.py \\
        --score tests/fixtures/m19_parts.mscz --parts
"""

import asyncio
import json
import sys

from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import server

problems: list[str] = []


def check(label, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + label + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        problems.append(label)


def part(raw, title):
    return next(p for p in raw["parts"] if p["title"] == title)


def numbers(raw, title):
    p = part(raw, title)
    bar = {b["tick"]: b["number"] for b in p["content"]["bars"]}
    return {bar[n["tick"]]: int(n["text"]) for n in p["numbers"]}


def centered(raw, title):
    return all(abs(n["off"]) <= 0.05 for n in part(raw, title)["numbers"])


async def refused(label, *args, **kw):
    before = await server._part_layout(None)
    try:
        await server.apply_part_layout(*args, **kw)
        check(label, False, "accepted")
    except ToolError:
        check(label, await server._part_layout(None) == before)


async def main():
    start = await server._part_layout(None)
    tpt, tbn, pno, drm = start["part_titles"]

    out = await server.number_section_bars()
    check("numbered and verified", out["verified"] and [c["part"] for c in out["changed"]] == [pno, drm], str(out))
    raw = await server._part_layout(None)
    starts = [1, 9, 18, 50, 82]
    place = {n: n - max(s for s in starts if s <= n) + 1 for n in range(1, 114)}
    check("piano: every slash bar", numbers(raw, pno) == place, str(numbers(raw, pno)))
    check("drums: repeats only, 2-bar repeats included",
          numbers(raw, drm) == {n: p for n, p in place.items() if n not in (*starts, 83)}, str(numbers(raw, drm)))
    check("centered", centered(raw, pno) and centered(raw, drm))
    check("just above the staff", all(n["above"] and n["placed"] for t in (pno, drm) for n in part(raw, t)["numbers"]))
    check("main score and winds unchanged", raw["main"] == start["main"]
          and part(raw, tpt) == part(start, tpt) and part(raw, tbn) == part(start, tbn))
    again = await server.number_section_bars()
    check("second call changes nothing", again == {"verified": True, "changed": []}, str(again))
    await server.undo()
    check("one undo removes them all", await server._part_layout(None) == start)

    await server.write_text([4], 3, 4, [{"measure": 3, "text": "3"}, {"measure": 4, "text": "7"}])
    out = await server.number_section_bars([drm])
    raw = await server._part_layout([drm])
    check("typed numbers kept, the wrong one reported",
          out["verified"] and out.get("typed_by_hand_and_wrong") == [{"part": drm, "measures": "4"}]
          and not {3, 4} & set(numbers(raw, drm)), str(out))
    await server.undo()
    await server.undo()
    check("back to the start", await server._part_layout(None) == start)

    out = await server.number_measures()
    raw = await server._part_layout(None)
    bar = {b["tick"]: b["number"] for b in raw["main"]["bars"]}
    shown = {p["title"]: [bar[m["tick"]] for m in p["measure_numbers"] if m["shown"]] for p in raw["parts"]}
    check("measure numbers verified in every part", out["verified"] and len(out["changed"]) == 4, str(out))
    grid = [n for n, p in place.items() if p % 4 == 1]
    check("drums: section starts and every 4 bars", shown[drm] == grid, str(shown[drm]))
    # The trombone rests in 1-8 and every 8th bar outside its chorus; bar 89 is an entry off the grid.
    check("trombone: long rest, grid and entries", shown[tbn][:5] == [1, 9, 13, 17, 18] and 89 in shown[tbn]
          and 89 not in grid, str(shown[tbn]))
    check("main score unchanged", raw["main"] == start["main"])
    check("second call changes nothing", (await server.number_measures())["changed"] == [])
    await server.undo()
    check("one undo", await server._part_layout(None) == start)

    out = await server.title_sections([{"measure": 18, "title": "Trombone & rhythm"}, {"measure": 50, "title": "Shout"}])
    raw = await server._part_layout(None)
    marks = [(r["text"].replace("<b/>", ""), r["title"]) for r in raw["main"]["rehearsal_marks"]]
    check("titles beside their letters, in every part", out["verified"] and marks == [
        ("A", False), ("B", False), ("C", False), ("Trombone &amp; rhythm", True), ("D", False), ("Shout", True),
        ("E", False)], f"{out} {marks}")
    check("second call changes nothing", (await server.title_sections())["changed"] == 0)
    await server.title_sections([{"measure": 50, "title": ""}])
    raw = await server._part_layout(None)
    check("a title removed", [r["text"] for r in raw["main"]["rehearsal_marks"] if r["title"]] == ["Trombone &amp; rhythm"])
    await server.undo()
    await server.undo()
    check("two undos", await server._part_layout(None) == start)

    await server.write_text([], 9, 9, [{"measure": 9, "text": "Swing, laid back"}], system=True)
    await server.write_text([4], 9, 9, [{"measure": 9, "text": "Swing, brushes"}])
    await server.write_text([0], 9, 9, [{"measure": 9, "text": "Swing"}])
    before = await server._part_layout(None)
    out = await server.remove_repeated_texts()
    raw = await server._part_layout(None)
    seen = lambda t: sorted(x["text"] for x in part(raw, t)["player_texts"] if x["tick"] == 8 * 1920)
    check("repeats gone in the score and the parts", out["verified"] and {c["now"] for c in out["changed"]} == {
        "(hidden)", "brushes"} and set(seen(drm)) == {"Swing, laid back", "brushes"}
        and set(seen(tpt)) == {"Swing, laid back"}, f"{out} {seen(drm)} {seen(tpt)}")
    check("second call changes nothing", (await server.remove_repeated_texts())["changed"] == [])
    await server.undo()
    check("one undo", await server._part_layout(None) == before)
    for _ in range(3):
        await server.undo()
    check("back to the start", await server._part_layout(None) == start)

    # The trombone rests in bars 1-8 (section A); the piano and the drums play.
    await server.write_text([], 1, 5, [{"measure": 1, "text": "Swing"}, {"measure": 5, "text": "to Latin"}], system=True)
    before = await server._part_layout(None)
    rests = lambda r: [(m["tick"] // 1920 + 1, m["len"] // 1920) for m in part(r, tbn)["layout"]["mmrests"]][:2]
    seen = lambda r, t: {(x["tick"] // 1920 + 1, x["text"]) for x in part(r, t)["player_texts"] if x["system"]}
    check("a system text splits the rest", rests(before) == [(1, 4), (5, 4)], str(rests(before)))
    out = await server.hide_texts_on_rests()
    raw = await server._part_layout(None)
    check("hidden in the trombone only", out["verified"] and out["hidden"] == [
        {"part": tbn, "texts": [{"measure": 5, "text": "to Latin"}]}], str(out))
    check("reported: no style text before its entry", [m["part"] for m in out.get("missed", [])] == [tbn], str(out))
    check("the rest regroups, the section start keeps its text", rests(raw)[0] == (1, 8)
          and seen(raw, tbn) == {(1, "Swing")}, f"{rests(raw)} {seen(raw, tbn)}")
    check("main score and other parts unchanged", raw["main"] == before["main"]
          and all(part(raw, t) == part(before, t) for t in (tpt, pno, drm)))
    check("second call changes nothing", (await server.hide_texts_on_rests())["hidden"] == [])
    await server.undo()
    check("one undo", await server._part_layout(None) == before)
    await server.undo()
    check("back to the start", await server._part_layout(None) == start)

    out = await server.texts_below_staff()
    raw = await server._part_layout(None)
    check("texts below in the parts", out["verified"] and out["changed"]
          and not any(t["above"] for p in raw["parts"] for t in p["player_texts"] if p["title"] != drm or t["system"]), str(out))
    check("main score unchanged", raw["main"] == start["main"])
    check("second call changes nothing", (await server.texts_below_staff())["changed"] == [])
    await server.undo()
    check("one undo", await server._part_layout(None) == start)

    await server.texts_below_staff()
    await server.number_measures()
    await server.number_section_bars()
    await server.piano_staves()  # M34; 4.6 can't hide the staff, so the piano keeps a warning there
    last = await server._part_layout(None)
    for title in (tpt, tbn, pno, drm):
        out = await server.apply_part_layout(title)
        left = [f for f in out["findings"] if f["severity"] != "info"]
        check(f"{title}: layout written ({out.get('trials')} trials), no warning left",
              out["changed"] and out["verified"] and not left, str(left))
        raw = await server._part_layout(None)
        check(f"{title}: nothing else changed", raw["main"] == last["main"]
              and all(part(raw, t) == part(last, t) for t in raw["part_titles"] if t != title))
        check(f"{title}: numbers centered", centered(raw, title))
        await server.undo()
        check(f"{title}: one undo", await server._part_layout(None) == last)
        await server.apply_part_layout(title)
        last = await server._part_layout(None)
    check("measure numbers hold after the breaks", (await server.number_measures())["changed"] == [])
    out = await server.apply_part_layout(tbn)
    check("nothing to improve: nothing written", not out["changed"], str(out))
    info = await server.get_part_layout()
    chorus = [{int(n) for s in p for n in s.split("-")} for p in info["parts"][1]["pages"]]
    check("chorus on one page", any(min(p) <= 18 and max(p) >= 49 for p in chorus), str(info["parts"][1]["pages"]))
    check("ready for export", info["export"]["ready"], str(info["export"]))
    for _ in range(8):
        await server.undo()
    back = await server._part_layout(None)
    # A style change makes MuseScore drop empty tags ("<b/>A" becomes "A"), and undo doesn't bring them back.
    untagged = lambda r: json.dumps(r).replace("<b/>", "")
    check("eight undos take it all back", untagged(back) == untagged(start))
    start = back

    out = await server.apply_part_layout(tpt, {"line_breaks_after": [4, 8], "page_breaks_after": [17]})
    check("given breaks", out["verified"] and out["breaks"] == [
        {"after": 4, "type": "line"}, {"after": 8, "type": "line"}, {"after": 17, "type": "page"}], str(out["breaks"]))
    out = await server.apply_part_layout(tpt, {"line_breaks_after": [12, 17]})
    check("keep: adds, a page break stays", [b["after"] for b in out["breaks"]] == [4, 8, 12, 17]
          and out["breaks"][-1]["type"] == "page", str(out["breaks"]))
    out = await server.apply_part_layout(tpt, {"line_breaks_after": [8, 17]}, mode="replace")
    check("replace: only the given ones", out["verified"] and out["breaks"] == [
        {"after": 8, "type": "line"}, {"after": 17, "type": "line"}], str(out["breaks"]))
    before_locks = await server._part_layout(None)
    await server.apply_part_layout(pno, mode="replace")
    first = await server._part_layout(None)
    lines = [s for p in part(first, pno)["layout"]["pages"] for s in p["systems"]]
    check("piano: slashes 8 to a line, some lines locked", any(s["locked"] for s in lines)
          and sum(s["end_tick"] - s["start_tick"] == 8 * 1920 for s in lines) > len(lines) / 2, str(lines))
    out = await server.apply_part_layout(pno, {"line_breaks_after": [4]}, mode="replace")
    left = [s for p in part(await server._part_layout([pno]), pno)["layout"]["pages"] for s in p["systems"] if s["locked"]]
    check("replace removes the locks, the last line's too", out["verified"] and not left, str(left))
    await server.undo()
    check("one undo brings the locks back", await server._part_layout(None) == first)
    await server.undo()
    check("one undo removes them", await server._part_layout(None) == before_locks)
    await refused("unknown part refused", "Nobody")
    await refused("unknown bar refused", tpt, {"line_breaks_after": [999]})
    await refused("unknown mode refused", tpt, "auto", mode="clear")
    for _ in range(3):
        await server.undo()
    check("score back to the start", await server._part_layout(None) == start)

    score = await server._call("getScoreInfo")
    where = (score, 0, 2, 2, 1, [{"measure": 2, "offset": "0", "duration": "1/2", "pitches": ["C5"]},
                                 {"measure": 2, "offset": "1/2", "duration": "1/2", "pitches": ["D5"]}])
    params = server.writing.plan_write(*where, {}, "replace")[0]
    params["events"][0]["artics"] = ["brassMuteClosed", "brassMuteOpen"]
    params["events"][1]["artics"] = ["stringsHarmonic", "brassMuteClosed"]
    await server._call("writePassage", params)
    await server.write_text([0], 2, 2, [{"measure": 2, "text": "harmon."}])
    await server.write_text([1], 17, 17, [{"measure": 17, "text": "Harmon mute"}])
    await server._call("writeChordSymbols", {"staff": 0, "start_tick": 1920, "end_tick": 3840, "mode": "replace",
                                             "symbols": [{"tick": 1920, "text": "C-7(b5)"}, {"tick": 2880, "text": "Cdim7"},
                                                         {"tick": 3360, "text": "G7b9sus4"}]})
    before = await server._part_layout(None)
    out = await server.unify_notation()
    raw = await server._part_layout(None)
    t = part(raw, tpt)["content"]
    check("notation verified", out["verified"], str(out))
    check("stacked signs joined, bottom first", [s["text"] for s in t["mute_pairs"]] == ["+/o", "o/+"]
          and not t["mute_stacks"], f"{t['mute_pairs']} {t['mute_stacks']}")
    check("same mute name in both parts", {x["text"] for p in (tpt, tbn) for x in part(raw, p)["content"]["wording"]
                                           if "armon" in x["text"]} == {"Harmon"})
    check("half-diminished, diminished, alterations in parentheses",
          [h["text"] for h in t["harmonies"] if 1920 <= h["tick"] < 3840] == ["C07", "Co7", "G7sus4(b9)"], str(t["harmonies"][:4]))
    check("sus with alterations not stacked, score and part",
          [h["unstacked"] for c in (raw["main"], t) for h in c["harmonies"] if h["tick"] == 3360 and h["staff"] == 0] == [True, True],
          str([h for h in raw["main"]["harmonies"] if h["tick"] == 3360]))
    check("second call changes nothing", (await server.unify_notation())["changed"] == [])
    await server.undo()
    check("one undo", await server._part_layout(None) == before)
    for _ in range(4):
        await server.undo()
    check("back to the start", await server._part_layout(None) == start)

    raw0 = start["main"]
    silent = next(i for i, b in enumerate(raw0["bars"]) if b["number"] > 0 and server.layout.make_bars(raw0, [0])[i].silent)
    n = raw0["bars"][silent]["number"]
    await server.write_text([0], n, n, [{"measure": n, "text": "fill"}])
    before = await server._part_layout(None)
    # Once drawn, bars inside a multi-measure rest list their ordinary barline.
    plain = lambda r: json.loads(json.dumps(r).replace('"barline": null', '"barline": "NORMAL"'))
    check("fill blocks the export", any("write_fills" in b for b in (await server.get_part_layout())["export"]["blocking"]))
    out = await server.write_fills()
    raw = await server._part_layout(None)
    check("fill written", out["verified"] and out["fills"][0]["slashes"] == 4, str(out))
    check("slashes and a visible symbol in the score and the part", all(
        c["bars"][silent]["staves"][0]["slashes"] == 4 and any(
            h["visible"] and h["staff"] == 0 and h["tick"] == raw0["bars"][silent]["tick"] for h in c["harmonies"])
        for c in (raw["main"], part(raw, tpt)["content"])))
    sections = server.layout.score_sections(raw)
    cfg = server.layout.load_config()
    agree = lambda r: len(server.layout.check_chords_agree(r, sections, cfg))
    check("no new chord difference", agree(raw) <= agree(before),
          str(server.layout.check_chords_agree(raw, sections, cfg)))
    check("second call changes nothing", (await server.write_fills())["fills"] == [])
    await server.undo()
    check("one undo", plain(await server._part_layout(None)) == plain(before))
    await server.undo()

    load0, cfg0 = server.layout.load_config, server.layout.load_config()
    try:
        server.layout.load_config = lambda: {**cfg0, "sections_alike": {"brass": "trumpet|trombone"}, "alike_tolerance": 20}
        sections = server.layout.score_sections(start)
        shape = lambda r: [server.layout.make_part(part(r, t), sections, cfg0) for t in (tpt, tbn)]
        before = await server._part_layout(None)
        out = await server.match_section_pages()
        raw = await server._part_layout(None)
        a, b = server.layout.total_unlike(shape(before)), server.layout.total_unlike(shape(raw))
        check(f"a section looks more alike ({a} -> {b})", out["verified"] and (b < a if out["changed"] else b == a), str(out))
        check("the other parts are unchanged", part(raw, pno) == part(before, pno) and part(raw, drm) == part(before, drm))
        for _ in range(out["undos"]):
            await server.undo()
        check("undone", plain(await server._part_layout(None)) == plain(before))
    finally:
        server.layout.load_config = load0

    for name in ("Long title over a rest", "Verse"):
        await server.title_sections([{"measure": n, "title": name} for n in (18, 50)])
        before = await server._part_layout(None)
        crooked = [p["title"] for p in before["parts"] if server.layout.section_lines(p)]
        out = await server.align_sections()
        raw = await server._part_layout(None)
        left = [x for p in raw["parts"] for x in server.layout.section_lines(p)]
        check(f"letters level or title reported ({name}; {len(crooked)} parts before)", out["verified"]
              and all(x["too_long"] for x in left) and bool(left) == bool(out.get("too_long")), str(out))
        check("same lines and pages", [p["layout"] for p in raw["parts"]] == [p["layout"] for p in before["parts"]])
        if "undo" in out:
            await server.undo()
            check("one undo", plain(await server._part_layout(None)) == plain(before))
        await server.undo()

    names = server.notation.name_changes
    try:
        server.notation.name_changes = lambda parts, c: names(parts, {"part_names": {r"\w+": "Sax."}})[:1] if any(
            "Sax." != p["name_text"] for p in parts[:1]) else []
        old = (await server._part_layout(None))["parts"][0]["name_text"]
        out = await server.unify_notation()
        raw = await server._part_layout(None)
        check("instrument name at the top of the part", old and out["verified"] and "Sax." in raw["parts"][0]["name_text"]
              and raw["main"]["staves"] == start["main"]["staves"], f"{old} {out}")
    finally:
        server.notation.name_changes = names
    await server.undo()
    check("one undo, name", (await server._part_layout(None))["parts"][0]["name_text"] == old)

    check("C suggested for 4/4", [s["could_be"] for s in (await server.get_part_layout()).get("suggestions", [])] == ["C"])
    out = await server.use_common_time()
    raw = await server._part_layout(None)
    check("C in the score and every part", out["verified"] and all(
        s["type"] == 1 for c in [raw["main"]] + [p["content"] for p in raw["parts"]] for s in c["timesigs"]), str(out))
    check("no longer suggested", "suggestions" not in await server.get_part_layout())
    await server.undo()
    check("one undo", plain(await server._part_layout(None)) == plain(start))

    # The MuseJazz set comes with MuseScore; the Petaluma set may not be installed.
    load, cfg = server.layout.load_config, server.layout.load_config()
    jazz = {"music": "MuseJazz", "music_text": "MuseJazz Text", "text": "MuseJazz Text", "chords": "MuseJazz Text"}
    ask = {"keys": [k for k, _ in server.fonts.wanted(jazz)], "text": jazz["text"]}
    await server.write_text([0], 9, 9, [{"measure": 9, "text": '<font face="FreeSans"/>Solo'}])
    before, fonts_before = await server._part_layout(None), await server._call("getFonts", ask)
    try:
        server.layout.load_config = lambda: {**cfg, "fonts": {**jazz, "text": "No Such Font"}}
        try:
            await server.use_fonts()
            check("a missing font is refused", False)
        except ToolError as e:
            check("a missing font is refused", "font_missing" in str(e) and "No Such Font" in str(e), str(e))
        check("nothing changed", await server._call("getFonts", ask) == fonts_before)
        server.layout.load_config = lambda: {**cfg, "fonts": jazz}
        out = await server.use_fonts()
        check("fonts verified in the score and every part", out["verified"] and len(out["changed"]) == 5, str(out))
        check("second call changes nothing", (await server.use_fonts())["changed"] == [])
    finally:
        server.layout.load_config = load
    await server.undo()
    check("one undo, fonts", await server._call("getFonts", ask) == fonts_before)
    # A style change makes MuseScore drop empty tags ("<b></b>A" in the fixture): same look.
    same = lambda r: [server.layout.without_fonts(c) for c in [r["main"]] + [p["content"] for p in r["parts"]]]
    check("one undo, content", same(await server._part_layout(None)) == same(before))
    await server.undo()

    signs = lambda r: [[s["text"] for s in c["mute_pairs"]] for c in (r["main"], part(r, tpt)["content"])]
    await server._call("writePassage", params)
    await server.unify_notation()
    try:
        server.layout.load_config = lambda: {**cfg, "fonts": jazz}
        await server.use_fonts()
    finally:
        server.layout.load_config = load
    raw = await server._part_layout(None)
    check("signs still found after the fonts", signs(raw) == [["+/o", "o/+"]] * 2, str(signs(raw)))
    out = await server.unify_notation("+/o")
    raw = await server._part_layout(None)
    check("one order for all the signs, score and part", out["verified"] and signs(raw) == [["+/o", "+/o"]] * 2,
          f"{out} {signs(raw)}")
    await server.undo()
    check("one undo turns them back", signs(await server._part_layout(None)) == [["+/o", "o/+"]] * 2)
    for _ in range(3):
        await server.undo()

    print("\nPASSED" if not problems else f"\nFAILED: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
