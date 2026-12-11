"""Pages of the conductor's score (M33)."""

from musescore_bridge import conductor, layout

CFG = layout.load_config()


def sections(*lengths):
    out, at = [], 0
    for n in lengths:
        out.append(layout.Section(at, at + n - 1, f"S{len(out)}"))
        at += n
    return at, out


def lengths(pages):
    return [b - a + 1 for a, b in pages]


def turns(pages):
    """Last bars of the right-hand pages (3, 5...), except the last page."""
    return [b for k, (_, b) in enumerate(pages[:-1]) if k % 2]


def test_sections_of_16_bars_fill_one_opening_each():
    n, s = sections(16, 16, 16)
    assert lengths(conductor.plan_pages(n, s, CFG)) == [8] * 6


def test_pages_cover_every_bar_once():
    n, s = sections(5, 12, 7, 33, 1, 18)
    pages = conductor.plan_pages(n, s, CFG)
    assert [i for a, b in pages for i in range(a, b + 1)] == list(range(n))
    assert max(lengths(pages)) <= CFG["conductor"]["max_bars_per_page"]


def test_18_and_20_bars_stay_on_one_opening():
    n, s = sections(16, 18, 20)
    pages = conductor.plan_pages(n, s, CFG)
    assert len(pages) == 6
    assert turns(pages) == [15, 33]


def test_21_bars_stay_on_one_opening():
    n, s = sections(16, 21)
    pages = conductor.plan_pages(n, s, CFG)
    assert len(pages) == 4
    assert turns(pages) == [15]


def test_turns_are_at_section_ends_or_every_4_bars():
    n, s = sections(8, 16, 16, 8, 32, 12)
    for end in turns(conductor.plan_pages(n, s, CFG)):
        assert conductor.end_cost(s, n - 1, end) <= 3


def test_a_run_too_wide_for_a_page_is_split():
    n, s = sections(16)
    pages = conductor.plan_pages(n, s, CFG, {(0, 7)})
    assert not any(a <= 0 and b >= 7 for a, b in pages)
    assert sum(lengths(pages)) == 16


def test_pickup_goes_with_the_first_section():
    s = [layout.Section(1, 8, "A"), layout.Section(9, 16, "B")]
    assert conductor.plan_pages(17, s, CFG) == [(0, 8), (9, 16)]


def test_landscape_in_inches():
    st = conductor.page_style(CFG)
    assert st["pageWidth"] > st["pageHeight"]
    assert round(st["pageWidth"] - st["pagePrintableWidth"], 4) == round(2 * st["pageOddLeftMargin"], 4)


def test_report_names_turns_inside_a_section():
    bars = [layout.Bar(i, i + 1, i * 10, i * 10 + 10, 1, 0, 0, 0, {}) for i in range(32)]
    r = conductor.report([(0, 7), (8, 15), (16, 23), (24, 31)], bars, [layout.Section(0, 31, "A")])
    assert r["pages"] == 5
    assert [o["pages"] for o in r["openings"]] == ["2-3", "4-5"]
    assert r["turns_inside_a_section"] == [{"after_page": 3, "after_measure": 16, "section": "A", "bars_into_it": 16}]


def test_numbers_also_on_the_first_piano_staff():
    bars = [layout.Bar(i, i, i * 10, i * 10 + 10, 1, 0, 0, 0, {}) for i in range(3)]  # bar 0 is a pickup
    staves = [{"instrument_id": i} for i in ("alto-saxophone", "trumpet", "piano", "piano", None)]
    assert conductor.staff_numbers(staves, bars, CFG) == [{"staff": 2, "tick": 10, "text": "1"},
                                                          {"staff": 2, "tick": 20, "text": "2"}]
    assert conductor.staff_numbers(staves[:2], bars, CFG) == []


def test_problems_compare_the_score_with_the_plan():
    bars = [layout.Bar(i, i + 1, i * 10, i * 10 + 10, 1, 0, 0, 0, {}) for i in range(4)]
    state = {"style": conductor.page_style(CFG), "title_page": True, "fits": True, "staff_numbers": [], "numbers_on_chords": [], "numbers_off": [], "pages": [
        {"systems": []}, {"systems": [{"start_tick": 0, "end_tick": 20}]}, {"systems": [{"start_tick": 20, "end_tick": 40}]}]}
    assert conductor.problems(state, [(0, 1), (2, 3)], bars, [], CFG) == []
    assert conductor.problems(state, [(0, 3)], bars, [], CFG) == ["pages"]
    assert conductor.split_pages([(0, 3)], bars, state) == {(0, 3)}
    assert conductor.problems({**state, "title_page": False}, [(0, 1), (2, 3)], bars, [], CFG) == ["no title page"]
    off = conductor.problems({**state, "numbers_off": [10]}, [(0, 1), (2, 3)], bars, [], CFG)
    assert off == ["bar numbers above the piano not at the start of their bar: bars 2"]
    on_chord = conductor.problems({**state, "numbers_on_chords": [20]}, [(0, 1), (2, 3)], bars, [], CFG)
    assert on_chord == ["bar numbers on or above the piano's chord symbols: bars 3"]


def test_a3_unless_a4_is_asked_for():
    assert CFG["conductor"]["paper"] == "A3"
    assert round(conductor.page_style(CFG)["pageWidth"], 2) == 16.54
    a4 = {**CFG, "conductor": {**CFG["conductor"], "paper": "A4"}}
    assert round(conductor.page_style(a4)["pageWidth"], 2) == 11.69


def test_a_part_whose_numbers_go_back_in_place_is_the_same():
    def part(**n):
        return {"title": "Piano", "section_marks": [], "numbers": [{"tick": 0, "text": "1", **n}]}

    drifted, right = part(off=-0.24, placed=False), part(off=0, placed=True)
    assert conductor.same_part(drifted, right)
    assert not conductor.same_part(right, drifted)
    assert not conductor.same_part(right, {**right, "numbers": []})


def test_a_reset_minimum_distance_is_not_a_change_in_a_part():
    def p(md, pulled):
        t = {"tick": 0, "staff": 0, "text": "Walking in 4", "visible": True, "system": False}
        if md is not None:
            t["min_distance"] = md
        return {"title": "Bass", "content": {"texts": [t], "bars": []}, "section_marks": [], "numbers": [],
                "player_texts": [{"tick": 0, "text": "Walking in 4", "system": False, "above": False, "pulled": pulled}]}
    assert conductor.same_part(p(-3.7, True), p(None, False))
    b = p(None, False)
    b["content"]["texts"][0]["text"] = "Walking"
    assert not conductor.same_part(p(-3.7, True), b)


def test_relaid_part_only_lines_moved():
    a = {"title": "Bass", "content": {"texts": [], "bars": []}, "section_marks": [], "numbers": [], "player_texts": [],
         "layout": {"pages": [1, 2]}}
    b = {**a, "layout": {"pages": [1, 2, 3]}}
    assert not conductor.same_part(a, b) and conductor.relaid(a, b)
    assert not conductor.relaid(a, {**b, "content": {"texts": [{"text": "x"}], "bars": []}})
