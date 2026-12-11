"""Part layout checker (M18) on hand-built layouts."""

import pytest

from musescore_bridge import layout as L

BAR = 1920
# Double-sided, to test the page turn rules; SINGLE is the config as shipped.
SINGLE = L.load_config()
CFG = {**SINGLE, "turn_after": "odd", "min_lines_per_page": 2}
KINDS = {  # notes, slashes, rests, repeats
    "n": (4, 0, 0, 0), "w": (1, 0, 0, 0), "s": (0, 4, 0, 0), "r": (0, 0, 1, 0), "R": (0, 0, 2, 0), "%": (0, 0, 0, 1)}


def content(kinds, instrument="trumpet", marks=(), chords=(), texts=(), name="P", double=(), breaks=None,
            tr=(0, 0), concert=True, pickup=False):
    bars = []
    for i, k in enumerate(kinds):
        n, s, r, p = KINDS[k]
        bars.append({"index": i, "number": i if pickup else i + 1, "tick": i * BAR, "len": BAR,
                     "irregular": False, "timesig": {"n": 4, "d": 4}, "barline": "DOUBLE" if i in double else "NORMAL",
                     "break_mmr": False, "breaks": (breaks or {}).get(i, []),
                     "staves": [{"notes": n, "slashes": s, "rests": r, "repeats": p}]})
    return {"concert_pitch": concert, "bars": bars, "marks": [],
            "staves": [{"index": 0, "part_name": name, "instrument_id": instrument, "staff_in_part": 0,
                        "transposition": {"diatonic": tr[0], "chromatic": tr[1]}}],
            "harmonies": [{"tick": i * BAR, "staff": 0, "text": t, "visible": v} for i, t, v in chords],
            "texts": [{"tick": i * BAR, "staff": 0, "text": t, "visible": True} for i, t in texts],
            "rehearsal_marks": [{"tick": i * BAR, "text": t} for i, t in marks]}


def part(c, pages, mm=None):
    """pages: [[bars in line, ...], ...]; mm: [(first, last)], default = the silent runs."""
    at, out = 0, []
    for p in pages:
        systems = []
        for n in p:
            systems.append({"start_tick": at * BAR, "end_tick": (at + n) * BAR, "locked": False})
            at += n
        out.append({"systems": systems})
    if mm is None:
        mm = L.silent_runs(L.make_bars(c))
    return {"title": c["staves"][0]["part_name"], "content": c,
            "layout": {"pages": out, "mmrests": [{"tick": a * BAR, "len": (b - a + 1) * BAR} for a, b in mm]}}


def run(c, pages, mm=None):
    return L.check_part(part(c, pages, mm), L.find_sections(c), CFG)


def rules(out):
    return {f["rule"]: f for f in out["findings"]}


def test_families():
    for iid, fam in [("bass-trombone", "winds"), ("baritone-saxophone", "winds"), ("electric-bass", "rhythm"),
                     ("drumset", "rhythm"), ("voice", "other"), (None, "other")]:
        assert L.family(iid, CFG) == fam


def test_sections_from_marks_and_double_barlines():
    c = content("n" * 24, marks=[(0, "A"), (8, "<b></b>B")], double=[7, 15])
    assert [(s.start, s.end, s.label) for s in L.find_sections(c)] == [(0, 7, "A"), (8, 15, "B"), (16, 23, "bar 17")]


def test_pickup_is_not_a_bar_of_the_first_section():
    s = L.find_sections(content("n" * 9, pickup=True, marks=[(0, "A")]))
    assert [(x.start, x.length, x.label) for x in s] == [(1, 8, "A")]


def test_clean_part_has_no_findings():
    out = run(content("n" * 16, marks=[(0, "A"), (8, "B")]), [[4, 4, 4, 4]])
    assert out["findings"] == [] and "proposed" not in out


@pytest.mark.parametrize("first", [7, 6, 5])
def test_two_bars_left_is_allowed(first):
    # section B starts at bar 9 (index 8); line 2 ends so that 2+ bars are left
    out = run(content("n" * 16, marks=[(0, "A"), (8, "B")]), [[first, 10 - first, 6]])
    assert "section_start" not in rules(out)


def test_section_with_one_bar_left_is_a_warning_and_fixed():
    out = run(content("n" * 16, marks=[(0, "A"), (8, "B")]), [[5, 4, 7]])
    assert rules(out)["section_start"]["severity"] == "warning"
    assert out["proposed"]["line_breaks_after"] == [4, 8, 12]


def test_nine_bar_section():
    c = content("n" * 17, marks=[(0, "A"), (9, "B")])
    assert "bars_per_line" not in rules(run(c, [[5, 4, 4, 4]]))
    assert "bars_per_line" in rules(run(c, [[4, 5, 4, 4]]))
    assert run(c, [[4, 5, 4, 4]])["proposed"]["line_breaks_after"] == [5, 9, 13]
    light = content("w" * 17, marks=[(0, "A"), (9, "B")])
    assert "bars_per_line" not in rules(run(light, [[9, 4, 4]]))


def test_pickup_line():
    c = content("n" * 9, pickup=True, marks=[(1, "A")])
    out = run(c, [[5, 4]])
    assert out["findings"] == []


def test_rest_counts_its_real_bars():
    c = content("r" * 8 + "n" * 4, marks=[(0, "A"), (8, "B")])
    out = run(c, [[12]])
    assert "bars_per_line" not in rules(out) and out["multi_measure_rests"] == ["1-8"]


def test_lone_rest_shares_the_line():
    c = content("r" * 8 + "n" * 8, marks=[(0, "A"), (8, "B")])
    assert run(c, [[9, 7]])["proposed"]["pages"] == [["1-12", "13-16"]]


def test_chorus_split_across_pages():
    c = content("n" * 8 + "s" * 16 + "n" * 8, instrument="trombone", marks=[(0, "A"), (8, "B"), (24, "C")],
                texts=[(8, "Tb chorus")], chords=[(i, "C7", True) for i in range(8, 24)])
    out = run(c, [[4, 4, 4, 4], [4, 4, 4, 4]])
    assert out["choruses"] == ["9-24"]
    assert rules(out)["chorus_on_one_page"]["measures"] == "9-24"
    ends = out["proposed"]["page_breaks_after"]
    assert not any(9 <= e < 24 for e in ends)


def test_chorus_beats_a_good_page_turn():
    # The only rests are inside the chorus's page range; it still stays whole.
    c = content("n" * 12 + "s" * 12 + "n" * 4, instrument="trombone", marks=[(0, "A"), (12, "B"), (24, "C")],
                chords=[(12, "C7", True)])
    p = L.make_part(part(c, [[4] * 5, [4] * 2]), L.find_sections(c), CFG)
    assert not any(13 <= e < 24 for e in L.propose(p, CFG)["page_breaks_after"])


def test_rhythm_slashes_are_a_chorus_only_when_named():
    c = content("s" * 24, instrument="guitar-steel", marks=[(0, "A"), (8, "B"), (16, "C")],
                chords=[(0, "C7", True)], texts=[(8, "Tb chorus")])
    assert run(c, [[4] * 6])["choruses"] == ["9-16"]


def test_page_turn_needs_rests():
    c = content("n" * 12 + "rr" + "n" * 10, marks=[(0, "A")])
    out = run(c, [[4, 4], [4, 4, 4, 4]])
    assert rules(out)["page_turn"]["measures"] == "8-9"
    ok = run(content("n" * 7 + "rr" + "n" * 15, marks=[(0, "A")]), [[4, 4], [4, 4, 4, 4]])
    assert "page_turn" not in rules(ok)


def test_no_turn_after_even_pages():
    out = run(content("n" * 7 + "rr" + "n" * 15, marks=[(0, "A")]), [[4, 4], [4], [4, 4, 4]])
    assert "page_turn" not in rules(out)


def test_existing_breaks_are_kept_in_the_proposal():
    c = content("n" * 16, marks=[(0, "A"), (8, "B")], breaks={2: ["line"]})
    assert 3 in run(c, [[3, 6, 7]])["proposed"]["line_breaks_after"]


def test_rest_bars_that_do_not_regroup():
    out = run(content("rrRrr" + "n" * 3), [[8]], mm=[(0, 1), (3, 4)])
    f = rules(out)["rest_bars"]
    assert f["measures"] == "3" and "several rests" in f["message"]


def test_rests_split_at_a_section_are_fine():
    out = run(content("r" * 8 + "n" * 4, marks=[(0, "A"), (4, "B")]), [[8, 4]], mm=[(0, 3), (4, 7)])
    assert "rest_bars" not in rules(out)


def test_multi_measure_rests_off():
    assert "are off" in rules(run(content("rrrrnnnn"), [[4, 4]], mm=[]))["rest_bars"]["message"]


def test_rhythm_keeps_chords_over_four_bars_not_five():
    for n, hidden in [(4, False), (5, True)]:
        c = content("s" * 4 + "r" * n, instrument="piano", chords=[(i, "C7", True) for i in range(4 + n)])
        plan = L.plan_hidden_chords({"main": c, "parts": []}, CFG)
        assert len(plan["items"]) == (n if hidden else 0)
        # bars kept visible may stay ungrouped without a finding
        assert ("rest_bars" in rules(run(c, [[4 + n]], mm=[(i, i) for i in range(4, 4 + n)]))) is hidden


def test_winds_hide_over_any_silent_bar_but_not_slashes():
    c = content("nrs", chords=[(i, "C7", True) for i in range(3)])
    assert L.plan_hidden_chords({"main": c}, CFG)["items"] == [{"staff": 0, "tick": BAR}]


def test_range_uses_the_whole_rest():
    c = content("r" * 8, instrument="piano", chords=[(i, "C7", True) for i in range(8)])
    assert len(L.plan_hidden_chords({"main": c}, CFG, start=3, end=4)["items"]) == 2


def test_hidden_over_music_and_other_instruments_are_reported():
    c = content("sr", chords=[(0, "C7", False)])
    assert L.plan_hidden_chords({"main": c}, CFG)["hidden_over_music"][0]["measure"] == 1
    # A wind doesn't need them over written notes (place_chord_symbols).
    assert not L.plan_hidden_chords({"main": content("nr", chords=[(0, "C7", False)])}, CFG)["hidden_over_music"]
    v = content("nr", instrument="voice", chords=[(1, "C7", True)])
    plan = L.plan_hidden_chords({"main": v}, CFG)
    assert plan["items"] == [] and plan["left_alone"][0]["measures"] == "2"


def test_bar_numbers():
    c = content("s%ns" + "ssss", instrument="drumset", marks=[(0, "A"), (4, "B")],
                texts=[(0, "1"), (1, "2"), (3, "4"), (4, "1"), (5, "3")])
    found = [(f["measures"], f["message"]) for f in run(c, [[4, 4]])["findings"] if f["rule"] == "bar_numbers"]
    assert [m for m, _ in found] == ["7-8", "6"]  # missing, then wrong; written-out bar 3 needs none


def agree(a, b, sections=None):
    raw = {"division": 480, "main": a, "parts": [part(b, [[len(b["bars"])]])]}
    return L.check_chords_agree(raw, sections or L.find_sections(a), CFG)


def test_chords_agree_and_differ():
    a = content("ssss", instrument="piano", name="Piano", chords=[(0, "D-7", True), (2, "G7", True)])
    assert agree(a, a) == []
    b = content("ssss", instrument="piano", name="Gtr", chords=[(0, "Dm7", True)])
    out = agree(a, b)
    assert [f["measures"] for f in out] == ["1", "3"]
    assert "D-7 in Piano (score)" in out[0]["message"] and "(none) in Gtr (part)" in out[1]["message"]


def test_transposed_part_is_not_a_difference():
    a = content("s", instrument="piano", chords=[(0, "Gb7", True)])
    # Alto sax, concert pitch off: written Eb7 sounds Gb7
    b = content("s", instrument="alto-saxophone", chords=[(0, "Eb7", True)], tr=(-5, -9), concert=False)
    assert agree(a, b) == []


def test_enharmonic_spelling_counts_only_without_transposition():
    assert L.same_symbol("F#7/A#", "Gb7/Bb", True)
    assert not L.same_symbol("F#7", "Gb7", False)
    assert not L.same_symbol("F#7", "Gbmaj7", True)


def test_symbols_hidden_over_rests_are_not_a_difference():
    a = content("ssss", instrument="piano", chords=[(i, "C7", True) for i in range(4)])
    b = content("ssrr", chords=[(0, "C7", True), (1, "C7", True), (2, "C7", False), (3, "C7", False)])
    assert agree(a, b) == []


def test_unreadable_symbols_are_reported():
    a = content("s", instrument="piano", chords=[(0, "", True)])
    assert "no readable text" in agree(a, a)[0]["message"]


def test_no_parts_yet():
    c = content("nnnn")
    out = L.check({"division": 480, "main": c, "parts": [], "part_titles": []}, CFG)
    assert "no parts yet" in out["note"] and out["export"]["ready"] is False


def test_export_verdict():
    def verdict(c, pages):
        return L.check({"division": 480, "main": c, "parts": [part(c, pages)], "part_titles": ["P"]}, CFG)["export"]
    c = content("n" * 16, marks=[(0, "A"), (8, "B")])
    assert verdict(c, [[4, 4, 4, 4]]) == {"ready": True, "checked": ["P"], "blocking": []}
    assert verdict(c, [[6, 6, 4]])["ready"]            # lines of 6: info only
    bad = verdict(c, [[5, 4, 7]])                      # B starts with one bar left
    assert not bad["ready"] and "section B" in bad["blocking"][0]


# ── M19: section bar numbers ─────────────────────────────────────────

def numbering(c, own=(), **kw):
    p = part(c, [[len(c["bars"])]])
    p["numbers"] = [{"tick": i * BAR, "text": t, "off": off} for i, t, off in own]
    c["texts"] += [{"tick": i * BAR, "staff": 0, "text": t, "visible": True} for i, t, _ in own]
    return L.plan_numbers({"main": c, "parts": [p]}, CFG, **kw)


def written(plan):
    return {i["tick"] // BAR: i["text"] for j in plan["jobs"] for i in j["items"]}


def test_numbers_restart_at_sections_and_skip_written_bars_and_rests():
    out = numbering(content("n%%sr%", "drumset", marks=[(0, "A"), (3, "B")]))
    assert written(out) == {1: "2", 2: "3", 3: "1", 5: "3"}


def test_a_slash_bar_with_hits_is_numbered():
    c = content("ss", "piano")
    c["bars"][1]["staves"][0]["notes"] = 2
    assert written(numbering(c)) == {0: "1", 1: "2"}


def test_winds_are_not_numbered():
    out = numbering(content("ssss", "trombone"))
    assert out["jobs"] == [] and out["not_rhythm"] == ["P"]


def test_numbers_already_right_are_left():
    assert numbering(content("%%", "drumset"), own=[(0, "1", 0), (1, "2", 0.1)])["jobs"] == []


def test_own_numbers_are_corrected_and_stale_ones_removed():
    (job,) = numbering(content("%n", "drumset"), own=[(0, "5", 0), (1, "2", 0)])["jobs"]
    assert job["remove"] == [0, BAR] and job["items"] == [{"tick": 0, "text": "1"}]


def test_numbers_off_center_are_reported_and_moved():
    (job,) = numbering(content("%%", "drumset"), own=[(0, "1", 0), (1, "2", 3.0)])["jobs"]
    assert job["remove"] == [] and job["items"] == []
    p = part(content("%%", "drumset", texts=[(0, "1"), (1, "2")]), [[2]])
    p["numbers"] = [{"tick": BAR, "text": "2", "off": 3.0}]
    assert rules(L.check_part(p, L.find_sections(p["content"]), CFG))["bar_numbers"]["measures"] == "2"


def test_numbers_below_the_staff_are_reported_and_moved():
    c = content("%%", "drumset", texts=[(0, "1"), (1, "2")])
    p = part(c, [[2]])
    p["numbers"] = [{"tick": 0, "text": "1", "off": 0, "above": True}, {"tick": BAR, "text": "2", "off": 0, "above": False}]
    assert L.plan_numbers({"main": c, "parts": [p]}, CFG)["jobs"] == [
        {"title": "P", "remove": [BAR], "items": [{"tick": BAR, "text": "2"}]}]
    assert rules(L.check_part(p, L.find_sections(c), CFG))["bar_numbers"]["measures"] == "2"


def test_numbers_stacked_on_chord_symbols_are_reported_and_moved():
    c = content("%%", "drumset", texts=[(0, "1"), (1, "2")])
    p = part(c, [[2]])
    p["numbers"] = [{"tick": i * BAR, "text": str(i + 1), "off": 0, "above": True, "placed": i == 0} for i in (0, 1)]
    assert L.plan_numbers({"main": c, "parts": [p]}, CFG)["jobs"] == [{"title": "P", "remove": [], "items": []}]
    assert rules(L.check_part(p, L.find_sections(c), CFG))["bar_numbers"]["measures"] == "2"


def test_numbers_typed_by_hand_are_kept():
    out = numbering(content("%%%", "drumset", texts=[(1, "2"), (2, "(9)")]))
    assert written(out) == {0: "1"} and out["jobs"][0]["remove"] == []
    assert out["typed_by_hand_and_wrong"] == [{"part": "P", "measures": "3"}]


def test_numbers_in_a_range_keep_their_place_in_the_section():
    assert written(numbering(content("%%%%", "drumset"), start=3, end=3)) == {2: "3"}


# ── M19: page turns ──────────────────────────────────────────────────

def turn(kinds, pages):
    return rules(run(content(kinds), pages)).get("page_turn")


@pytest.mark.parametrize("kinds", ["n" * 14 + "rr" + "n" * 8, "n" * 16 + "rr" + "n" * 6, "n" * 15 + "rr" + "n" * 7])
def test_two_bars_of_rest_before_after_or_across_the_turn(kinds):
    assert turn(kinds, [[4] * 4, [4, 4]]) is None


def test_bad_turn_is_a_warning_only_when_a_rest_could_take_it():
    assert turn("n" * 12 + "rrnn" + "n" * 8, [[4] * 4, [4, 4]])["severity"] == "warning"
    assert turn("n" * 24, [[4] * 4, [4, 4]])["severity"] == "info"
    # a rest on the first line would leave the page nearly empty
    assert turn("nrrn" + "n" * 20, [[4] * 4, [4, 4]])["severity"] == "info"


def test_a_line_ends_early_to_turn_on_a_rest():
    # Rests in 14-15: no line of 4 ends there. The turn comes before bars per line.
    c = content("n" * 13 + "rr" + "n" * 33)
    cfg = {**CFG, "systems_first_page": 5, "systems_per_page": 10}
    p = L.make_part(part(c, [[4] * 5, [4] * 7]), L.find_sections(c), cfg)
    lines, ends = L.plan(p, cfg)
    assert L.quiet_turn(p.bars, lines[ends[0]][1], cfg)


# ── M19: breaks ──────────────────────────────────────────────────────

def made(c, pages):
    return L.make_part(part(c, pages), L.find_sections(c), CFG)


def test_light_bars_go_eight_to_a_line():
    c = content("n" + "%" * 7 + "n" + "%" * 7, "drumset", marks=[(0, "A"), (8, "B")])
    assert L.plan_lines(made(c, [[4] * 4]), CFG) == [(0, 7), (8, 15)]


def test_no_line_ends_inside_a_two_bar_repeat():
    c = content("%" * 16, "drumset")
    c["bars"][7]["joined"] = True
    assert 7 not in [b for _, b in L.plan_lines(made(c, [[4] * 4]), CFG)]


def test_break_request_keep_and_replace():
    p = made(content("n" * 16, breaks={1: ["line"], 3: ["line"], 7: ["page"]}), [[4] * 4])
    want = {3: "page", 7: "line", 11: "line"}
    assert L.break_request(p, want, False) == {
        "set": [{"tick": 3 * BAR, "type": "page"}, {"tick": 11 * BAR, "type": "line"}], "clear": [],
        "unlock": False, "lock": []}
    assert L.break_request(p, want, True) == {
        "set": [{"tick": 3 * BAR, "type": "page"}, {"tick": 7 * BAR, "type": "line"},
                {"tick": 11 * BAR, "type": "line"}], "clear": [BAR], "unlock": False, "lock": []}


def locked(p, *lines):
    p.locked = list(lines)
    return p


def test_a_lock_takes_no_line_break_and_keeps_a_page_break():
    p = made(content("s" * 24, "electric-bass"), [[6] * 4])
    r = L.break_request(p, {7: "line", 15: "page"}, False, [(0, 7), (8, 15)])
    assert r["set"] == [{"tick": 15 * BAR, "type": "page"}]
    assert r["lock"] == [{"start": 0, "end": 7 * BAR}, {"start": 8 * BAR, "end": 15 * BAR}]


def test_locks_kept_or_replaced():
    p = locked(made(content("s" * 16, "electric-bass"), [[8, 8]]), (0, 7))
    assert not L.asks_something(L.break_request(p, {7: "line"}, False, [(0, 7)]))
    assert not L.asks_something(L.break_request(p, {7: "line"}, True, [(0, 7)]))
    r = L.break_request(p, {7: "line"}, True, [(8, 15)])
    assert r["unlock"] and r["lock"] == [{"start": 8 * BAR, "end": 15 * BAR}] and r["set"]


def test_locked_lines_stay_whole_in_keep_mode():
    p = locked(made(content("n" * 24), [[5, 6, 5, 4, 4]]), (5, 10))
    assert (5, 10) in L.plan_lines(p, SINGLE)
    assert (5, 10) not in L.plan_lines(p, SINGLE, L.Limits(keep_breaks=False))


def test_light_bars_on_two_lines_are_reported():
    marks = [(0, "A"), (8, "B")]
    out = rules(run(content("s" * 16, "electric-bass", marks=marks), [[4, 4, 4, 4]]))
    assert out["loose_lines"]["measures"] == "1-8, 9-16" and out["loose_lines"]["severity"] == "info"
    assert "loose_lines" not in rules(run(content("n" * 16, marks=marks), [[4, 4, 4, 4]]))
    assert "loose_lines" not in rules(run(content("s" * 16, "electric-bass", marks=marks), [[8, 8]]))


def test_given_breaks_lock_light_lines_that_wrap():
    light, full = content("s" * 16, "electric-bass"), content("n" * 16)
    for c, want in [(light, [(0, 7), (8, 15)]), (full, [])]:
        p = made(c, [[6, 2, 6, 2]])
        assert L.squeezed(p, {7: "line"}, True, p, CFG) == want


@pytest.mark.parametrize("bad", [None, {}, {"lines": [4]}, {"line_breaks_after": [99]}, {"line_breaks_after": [16]}])
def test_bad_breaks(bad):
    with pytest.raises(L.LayoutError):
        L.parse_breaks(made(content("n" * 16), [[4] * 4]), bad)


def test_replace_forgets_existing_breaks():
    p = made(content("n" * 16, breaks={2: ["line"]}), [[3, 4, 4, 5]])
    assert 2 in L.plan_breaks(p, CFG, L.Limits())[2]
    assert list(L.plan_breaks(p, CFG, L.Limits(keep_breaks=False))[2]) == [3, 7, 11]


def lay(c, line_max, page_max, breaks, locks=()):
    """A stand-in for MuseScore: breaks and locks obeyed, at most line_max bars and page_max lines."""
    pages, line, page = [], 0, []
    for i in range(len(c["bars"])):
        line += 1
        inside = any(a <= i < b for a, b in locks)
        if i in breaks or (line >= line_max and not inside) or i == len(c["bars"]) - 1:
            page.append(line)
            line = 0
            if breaks.get(i) == "page" or len(page) == page_max:
                pages.append(page)
                page = []
    return made(c, pages + ([page] if page else []))


@pytest.mark.parametrize("line_max, page_max", [(9, 12), (5, 7), (4, 5), (3, 6)])
def test_trials_converge_on_what_fits(line_max, page_max):
    c = content("n" * 9 + "%" * 55, "drumset", marks=[(0, "A"), (9, "B"), (33, "C")])
    now, limits = lay(c, line_max, page_max, {}), L.Limits(extra_systems=CFG["auto_extra_systems"])
    for _ in range(CFG["auto_max_trials"]):
        lines, ends, want = L.plan_breaks(now, CFG, limits)
        real = lay(c, line_max, page_max, want, [x for x in limits.lock if x in lines])
        if not L.learn(limits, lines, ends, real, CFG):
            break
    else:
        pytest.fail("no convergence")
    assert real.lines == lines and all(b - a < line_max or (a, b) in limits.lock for a, b in lines)
    assert L.layout_score(real, CFG) <= L.layout_score(now, CFG)


# ── Measure numbers in every part ────────────────────────────────────

def measure_numbers(kinds, marks, shown=(), **kw):
    c = content(kinds, marks=marks, **kw)
    p = part(c, [[len(kinds)]])
    units = L.make_part(p, L.find_sections(c), CFG).units
    p["measure_numbers"] = [{"tick": a * BAR, "mode": "show" if a in shown else "auto", "shown": a in shown}
                            for a, _ in units]
    return c, p


def test_measure_numbers_at_sections_every_four_bars_and_entries():
    c, p = measure_numbers("n" * 9 + "rrrrrr" + "n" * 5, [(0, "A"), (9, "B")])
    (job,) = L.plan_measure_numbers({"main": c, "parts": [p]}, CFG)["jobs"]
    # A 1, 5, 9; B 10 (the long rest), 16 (entry), 18 (9th bar of B)
    assert [t // BAR + 1 for t in job["show"]] == [1, 5, 9, 10, 16, 18]
    assert 2 * BAR in job["hide"] and not set(job["show"]) & set(job["hide"])


def test_a_pickup_has_no_measure_number():
    c, p = measure_numbers("n" * 9, [(0, "A")], pickup=True)
    (job,) = L.plan_measure_numbers({"main": c, "parts": [p]}, CFG)["jobs"]
    assert [t // BAR for t in job["show"]] == [1, 5]


def test_missing_measure_numbers_block_and_extra_ones_do_not():
    c, p = measure_numbers("n" * 8, [(0, "A")], shown=(0, 2))
    found = [f for f in L.check_part(p, L.find_sections(c), CFG)["findings"] if f["rule"] == "measure_numbers"]
    assert [(f["severity"], f["measures"]) for f in found] == [("warning", "5"), ("info", "3")]


def test_no_single_line_on_the_last_page():
    c = content("n" * 14 + "rr" + "n" * 68, marks=[(i, str(i)) for i in range(0, 84, 4)])
    p = made(c, [[4] * 4, [4] * 10, [4] * 7])
    lines, ends = L.plan(p, CFG, L.Limits(page=[(16, 59)]))
    assert len(lines) - 1 - ends[-1] > 1


# ── Texts below the staff ────────────────────────────────────────────

def with_texts(instrument, texts):
    c = content("n" * 8, instrument)
    p = part(c, [[4, 4]])
    p["player_texts"] = [{"tick": i * BAR, "text": t, "above": a, "system": t in ("Latin", "Swing")}
                         for i, t, a in texts]
    return c, p


def test_texts_above_go_below_and_block():
    # "Latin" twice: the copy on a multi-measure rest
    c, p = with_texts("trumpet", [(0, "Latin", True), (0, "Latin", True), (4, "<b>Harmon</b>", True), (6, "open", False)])
    plan = L.plan_texts_below({"main": c, "parts": [p]}, CFG)
    assert plan == {"jobs": [{"title": "P", "system_only": False}], "report": [{"part": "P", "texts": [
        {"measure": 1, "text": "Latin"}, {"measure": 5, "text": "Harmon"}]}]}
    f = rules(L.check_part(p, L.find_sections(c), CFG))["texts_below"]
    assert (f["severity"], f["measures"]) == ("warning", "1, 5")


def test_text_below_but_pulled_onto_the_lines_is_moved_again():
    # D45: "Walking in 4" dragged by hand in the main score, moved below in the bass part
    c, p = with_texts("contrabass", [(0, "Walking in 4", False), (4, "open", False)])
    p["player_texts"][0]["pulled"] = True
    plan = L.plan_texts_below({"main": c, "parts": [p]}, CFG)
    assert plan["report"] == [{"part": "P", "texts": [{"measure": 1, "text": "Walking in 4"}]}]
    f = rules(L.check_part(p, L.find_sections(c), CFG))["texts_below"]
    assert (f["severity"], f["measures"]) == ("warning", "1")


def test_part_signature_ignores_a_reset_minimum_distance():
    c = content("n" * 4)
    c["texts"] = [{"tick": 0, "staff": 0, "visible": True, "text": "Walking in 4", "system": False, "min_distance": -3.7}]
    a = {"content": c}
    b = {"content": {**c, "texts": [{k: v for k, v in c["texts"][0].items() if k != "min_distance"}]}}
    assert L.part_signature(a) == L.part_signature(b)


def test_dragged_texts_of_the_main_score():
    c = content("nnnn", texts=[(1, "Walking in 4"), (2, "Open")])
    c["texts"][0].update(min_distance=-3.7, system=False)
    c["texts"][1].update(system=False)
    assert L.dragged_texts(c) == [{"measure": 2, "staff": 0, "name": L.staff_label(c["staves"][0]), "text": "Walking in 4"}]
    assert L.dragged_texts(None) == []


def test_texts_drawn_across_the_staff_block():
    c = content("nnnn")
    p = part(c, [[4]])
    assert "texts_on_staff" not in rules(L.check_part(p, L.find_sections(c), CFG))
    p["texts_on_staff"] = [{"tick": 2 * BAR, "staff": 0, "type": "StaffText", "text": "<i>Walking in 4</i>", "overlap": 2.1}]
    f = rules(L.check_part(p, L.find_sections(c), CFG))["texts_on_staff"]
    assert (f["severity"], f["measures"]) == ("warning", "3") and '"Walking in 4"' in f["message"]


@pytest.mark.parametrize("text, style, title, now", [
    ("Swing, congas", "Swing, laid back", None, "congas"), ("Latin on congas", "Latin", None, "congas"),
    ("Swing", "Swing, laid back", None, ""), ("swing", "Swing", None, ""), ("Swing feel", "Swing", None, "Swing feel"),
    ("congas, swing, soft", "Swing", None, "congas, soft"), ("laid-back", "back", None, "laid-back"),
    ("Chorus congas", "Latin", "Congas chorus", ""), ("Chorus 2nd time", "Latin", "Chorus", "Chorus 2nd time"),
    ("Walking in 4", "Swing", "Chorus 1", "Walking in 4")])
def test_without_repeats(text, style, title, now):
    assert L.without_repeats(text, [style], title) == now


def test_repeated_texts_plan_and_finding():
    c = content("nnnn", marks=[(0, "A")])
    c["texts"] = [{"tick": t * BAR, "staff": 0, "text": x, "visible": v, "system": s} for t, x, v, s in [
        (0, "Swing, laid back", True, True), (0, "<b>Swing, congas &amp; bells</b>", True, False),
        (0, "Swing", True, False), (0, "Swing", False, False), (2, "Swing", True, False)]]
    plan = L.plan_repeats(c)
    assert [i["new_text"] for i in plan["items"]] == ["<b>congas &amp; bells</b>", None]
    assert plan["report"][0]["now"] == "congas & bells"
    assert rules(run(c, [[4]]))["repeated_texts"]["measures"] == "1"


def titled(*marks):
    c = content("n" * 12)
    c["rehearsal_marks"] = [{"tick": i * BAR, "text": t, "title": title} for i, t, title in marks]
    return c


def test_names_become_titles_and_letters_follow():
    plan = L.plan_titles(titled((0, "Intro", False), (4, "Chorus - A", False), (8, "C", False)),
                         [{"measure": 5, "title": "Piano & tb"}])
    assert plan["sections"] == [{"measure": 1, "letter": "A", "title": "Intro"},
                                {"measure": 5, "letter": "B", "title": "Piano & tb"},
                                {"measure": 9, "letter": "C", "title": ""}]
    assert [(i["letter"], i["title"]) for i in plan["items"]] == [("A", "Intro"), ("B", "Piano &amp; tb")]


def test_numbered_marks_become_titles_when_letters_replace_them():
    plan = L.plan_titles(titled((0, "Intro", False), (4, "C1", False), (8, "R1", False)), None)
    assert [(s["letter"], s["title"]) for s in plan["sections"]] == [("A", "Intro"), ("B", "C1"), ("C", "R1")]


def test_titles_already_there():
    c = titled((0, "B", False), (0, "Intro", True), (4, "D1", False))
    assert L.plan_titles(c, None)["items"] == []
    assert [s.label for s in L.find_sections(c)] == ["B Intro", "D1"]
    assert L.plan_titles(c, [{"measure": 1, "title": ""}])["items"] == [{"tick": 0, "letter": "B", "title": ""}]
    with pytest.raises(L.LayoutError):
        L.plan_titles(c, [{"measure": 2, "title": "X"}])


def test_a_name_in_the_box_blocks():
    c = titled((0, "Intro", False), (4, "B", False))
    raw = {"division": 480, "main": c, "parts": [part(c, [[12]])], "part_titles": ["P"]}
    assert any("title_sections" in b and "bars 1:" in b for b in L.check(raw, CFG)["export"]["blocking"])


def resting(kinds, marks, texts, main_texts=(), hidden=()):
    c = content(kinds, marks=marks)
    p = part(content(kinds, marks=marks), [[len(kinds)]])
    p["player_texts"] = [{"tick": i * BAR, "text": t, "above": False, "system": s} for i, t, s in texts]
    c["texts"] = [{"tick": i * BAR, "staff": 0, "text": t, "visible": True, "system": True} for i, t in main_texts]
    p["content"]["texts"] = [{"tick": i * BAR, "staff": 0, "text": t, "visible": False, "system": True} for i, t in hidden]
    return {"main": c, "parts": [p], "division": 480}


def test_system_texts_over_rests_are_hidden_except_at_section_starts():
    raw = resting("rrrrrrnn", [(0, "A"), (4, "B")],
                  [(0, "Swing", True), (3, "to Latin", True), (3, "to Latin", True), (4, "Latin", True),
                   (5, "Harmon", False), (7, "Swing", True)])
    plan = L.plan_texts_on_rests(raw)
    assert plan["jobs"] == [{"title": "P", "ticks": [3 * BAR]}]
    assert plan["report"] == [{"part": "P", "texts": [{"measure": 4, "text": "to Latin"}]}]
    assert not plan["missed"] and not plan["over_music"]  # "Latin" comes before the entry
    f = rules(L.check_part(raw["parts"][0], L.find_sections(raw["main"]), CFG))["texts_on_rests"]
    assert (f["severity"], f["measures"]) == ("warning", "4")


def test_a_hidden_style_that_nothing_replaces_is_reported():
    plan = L.plan_texts_on_rests(resting("nrrrnn", [(0, "A")], [(1, "Swing", True), (2, "Latin", True)]))
    assert plan["missed"] == [{"part": "P", "texts": [{"measure": 3, "text": "Latin"}]}]
    assert not L.plan_texts_on_rests(resting("nnrr", [(0, "A")], [(3, "Latin", True)]))["missed"]  # no entry left


def test_a_text_hidden_where_the_part_now_plays_is_reported():
    plan = L.plan_texts_on_rests(resting("nnrr", [(0, "A")], [], [(1, "Latin"), (3, "Swing")], [(1, "Latin"), (3, "Swing")]))
    raw = resting("nn", [(0, "A")], [], [(1, "Latin")], [(1, "Latin")])
    raw["parts"][0]["content"]["texts"][0]["system"] = False  # a staff text hidden because it repeats the style
    assert not L.plan_texts_on_rests(raw)["over_music"]
    assert not plan["jobs"] and plan["over_music"] == [{"part": "P", "texts": [{"measure": 2, "text": "Latin"}]}]


def test_system_texts_move_in_the_drum_kit_too():
    c, p = with_texts("drum-kit-4", [(0, "cowbell", True), (0, "Latin", True)])
    plan = L.plan_texts_below({"main": c, "parts": [p]}, CFG)
    assert plan["jobs"] == [{"title": "P", "system_only": True}]
    assert plan["report"][0]["texts"] == [{"measure": 1, "text": "Latin"}]


@pytest.mark.parametrize("instrument, moved", [("drumset", False), ("drum-kit", False), ("percussion", True),
                                               ("bass-drum", True), ("electric-bass", True)])
def test_only_the_drum_kit_keeps_its_staff_texts(instrument, moved):
    c, p = with_texts(instrument, [(0, "cowbell", True)])
    assert bool(L.plan_texts_below({"main": c, "parts": [p]}, CFG)["jobs"]) == moved
    assert ("texts_below" in rules(L.check_part(p, L.find_sections(c), CFG))) == moved


# ── Read from a part's tab (no main score) ───────────────────────────

def test_check_without_the_main_score():
    a = content("nnnn", name="Gtr", instrument="guitar", marks=[(0, "A")], chords=[(0, "Am7", True)])
    b = content("nnnn", name="Bass", instrument="electric-bass", marks=[(0, "A")], chords=[(0, "A7", True)])
    b["rests"] = [{"staff": 0, "bar": 1, "voice": 0, "tick": BAR + 240, "duration": {"n": 1, "d": 2}, "tuplet": False,
                   "visible": True, "full": False}]
    raw = {"division": 480, "main": None, "parts": [part(a, [[4]]), part(b, [[4]])], "part_titles": ["Gtr", "Bass"]}
    out = L.check(raw, CFG)
    assert [s["label"] for s in out["sections"]] == ["A"]
    assert len(out["chord_symbols"]) == 1 and "(score)" not in str(out["chord_symbols"])
    assert [f["name"] for f in out["rests_in_bars"]] == ["Bass"]
    assert "part's tab" in out["note"] and not out["export"]["ready"]


def test_main_score_compared_only_when_read_twice():
    a, b = {"main": content("nn")}, {"main": content("nr")}
    assert L.same_main(a, a) and not L.same_main(a, b) and L.same_main(a, {"main": None})


# ── Single-sided, two pages on the stand (the config as shipped) ─────

def single(kinds, pages, breaks=None, **kw):
    c = content(kinds, breaks=breaks, **kw)
    return L.make_part(part(c, pages), L.find_sections(c), SINGLE)


def test_sheets_change_after_page_two_only():
    p = single("n" * 60, [[4] * 5] * 3)
    assert [f["measures"] for f in L.check_breaks(p, SINGLE) if f["rule"] == "page_turn"] == ["40-41"]


def test_a_rest_early_on_page_one_does_not_end_it():
    # Trombone 2 of the first chart: an 8-bar rest near the top gave a first page of two lines.
    p = single("n" * 4 + "r" * 8 + "n" * 60, [[12] + [4] * 8, [4] * 7], marks=[(0, "A"), (12, "B"), (44, "C")])
    lines, ends = L.plan(p, SINGLE)
    assert len(ends) == 1 and ends[0] + 1 >= SINGLE["min_lines_per_page"]


def test_a_page_ended_by_a_break_does_not_show_how_much_fits():
    cut = single("n" * 80, [[4, 4], [4] * 9, [4] * 9], breaks={7: ["page"]})
    assert L.page_capacity(cut, SINGLE)[0] == SINGLE["systems_first_page"]
    full = single("n" * 80, [[4] * 6, [4] * 7, [4] * 7])
    assert L.page_capacity(full, SINGLE) == (6, 7)


def test_a_section_after_a_long_rest_keeps_its_eight_bar_lines():
    # Guitar of the first chart: rest in 1-32, then slashes.
    c = content("r" * 32 + "s" * 32, "guitar", marks=[(0, "A"), (16, "V"), (32, "B"), (48, "C")])
    p = L.make_part(part(c, [[36, 6, 6, 6, 6, 4]], mm=[(0, 15), (16, 31)]), L.find_sections(c), SINGLE)
    assert L.plan_lines(p, SINGLE) == [(0, 31), (32, 39), (40, 47), (48, 55), (56, 63)]
    # Eight bars after the rest keep the grid: one line.
    q = single("r" * 16 + "s" * 16, [[24, 8]], instrument="guitar", marks=[(0, "A"), (16, "B")])
    assert L.plan_lines(q, SINGLE) == [(0, 23), (24, 31)]


def test_a_second_ending_has_its_own_line():
    # 18 bars: 16, then a 2-bar second ending, slashes or a rest (Trombone 1 of the first chart)
    for end in ("ss", "rr"):
        p = single("s" * 16 + end + "n" * 8, [[6, 6, 6, 4, 4]], marks=[(0, "A"), (18, "B")])
        assert L.plan_lines(p, SINGLE) == [(0, 7), (8, 15), (16, 17), (18, 21), (22, 25)]
        assert "sparse_line" not in [f["rule"] for f in L.check_breaks(
            single("s" * 16 + end + "n" * 8, [[8, 8, 2, 4, 4]], marks=[(0, "A"), (18, "B")]), SINGLE)]


def test_pages_are_evenly_filled():
    p = single("n" * 68, [[4] * 9, [4] * 8], marks=[(0, "A"), (24, "B"), (32, "C")])
    lines, ends = L.plan(p, SINGLE, L.Limits(extra_systems=2))
    assert [e + 1 for e in ends] == [8]


def test_a_fermata_on_a_silent_bar_stays_visible():
    c = content("nnnnrrrr")
    c["marks"] = [{"tick": 7 * BAR, "staff": 0, "visible": True, "name": "Fermata"}]
    assert L.check_rests(L.make_part(part(c, [[4, 4]], [(4, 6)]), L.find_sections(c), CFG), CFG) == []


def marks(*items):
    return {"section_marks": [{"tick": t * BAR, "line": l, "title": title, "text": x, "x0": a, "x1": b, "y": y}
                              for t, l, title, x, a, b, y in items]}


def test_section_letters_of_a_line_at_one_height():
    level = marks((0, 0, False, "A", 0, 3, 10), (0, 0, True, "Intro", 4, 10, 10), (4, 0, False, "B", 20, 23, 10.05),
                  (8, 1, False, "C", 0, 3, 30))
    assert L.section_lines(level) == []
    uneven = marks((0, 0, False, "A", 0, 3, 10), (4, 0, False, "B", 20, 23, 9))
    assert L.section_lines(uneven) == [{"ticks": [0, 4 * BAR], "too_long": []}]
    long = marks((0, 0, False, "A", 0, 3, 10), (0, 0, True, "Chorus piano / trombone", 4, 24, 10),
                 (4, 0, False, "B", 14.5, 18, 6))
    assert L.section_lines(long)[0]["too_long"] == [{"tick": 0, "title": "Chorus piano / trombone", "fits": 0.5}]
    c = content("nnnnnnnn")
    p = {**part(c, [[8]]), **long}
    found = [f for f in L.check_part(p, L.find_sections(c), CFG)["findings"] if f["rule"] == "section_heights"]
    assert found[0]["severity"] == "warning" and found[0]["measures"] == "1, 5" and "50%" in found[0]["message"]


def laid(kinds, pages, mm=None, name="P", instrument="trombone"):
    c = content(kinds, instrument, name=name)
    return L.make_part(part(c, pages, mm), L.find_sections(c), CFG)


def test_same_pages_in_a_section():
    a, b = laid("n" * 24, [[4, 4, 4], [4, 4, 4]]), laid("n" * 24, [[4, 4], [4, 4, 4, 4]])
    assert L.unlike(a, a) == (0, 0) and L.unlike(a, b) == (2, 0)
    assert L.ends_like(b, a, 2) == L.ends_of(a) == {3: "line", 7: "line", 11: "page", 15: "line", 19: "line"}
    # A soloist with a third page follows the others on the first one only.
    solo = laid("n" * 24, [[4], [4, 4], [4, 4, 4]])
    assert L.ends_like(solo, a, 1) == {3: "line", 7: "line", 11: "page", 15: "line", 19: "line"}
    late = laid("n" * 24, [[4, 4], [4, 4], [4, 4]])
    assert L.ends_like(late, a, 1) == {3: "line", 7: "line", 11: "page", 15: "page", 19: "line"}
    # No break inside a multi-measure rest.
    rest = laid("nnrrrrnn" + "n" * 16, [[8, 4], [4, 4, 4]])
    assert 3 not in L.ends_like(rest, a, 2)
    assert L.good_enough(a, b, CFG) and not L.good_enough(solo, a, CFG)


def test_a_short_page_before_a_chorus_is_fine():
    cfg = {**CFG, "min_lines_per_page": 3, "turn_after": "none"}
    kinds = "n" * 20 + "s" * 8
    old, new = laid(kinds, [[4] * 4, [4] * 3]), laid(kinds, [[4] * 3, [4, 4], [4, 4]])
    two = laid(kinds, [[4] * 3, [4] * 4])
    old3 = laid(kinds, [[4], [4] * 4, [4, 4]])
    for p in (old, new, two, old3):
        p.choruses = [(20, 27)]
    assert not L.good_enough(new, old, cfg)  # one more page
    assert L.good_enough(new, old3, cfg)
    for p in (new, old3):
        p.choruses = []
    assert L.layout_score(new, cfg)[5] == 1


def test_sections_alike():
    parts = [laid("nnnn", [[4]], name=n, instrument=i) for n, i in (
        ("Sop", "soprano-saxophone"), ("Bari", "baritone-saxophone"), ("Tpt", "bb-trumpet"), ("Tb 1", "trombone"),
        ("Tb 4", "bass-trombone"), ("Bass", "double-bass"))]
    assert {k: [p.title for p in v] for k, v in L.alike_groups(parts, CFG).items()} == {
        "saxes": ["Sop", "Bari"], "trombones": ["Tb 1", "Tb 4"]}
