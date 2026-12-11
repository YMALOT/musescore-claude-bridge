"""Staff index -> ranges.yaml instrument in get_score_info and validate_voicings (M22, D38)."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import server, validator

C4 = {"diatonic": 0, "chromatic": 0}


def staff(i, iid, name):
    return {"index": i, "part_name": name, "long_name": name, "instrument_id": iid, "transposition": C4,
            "staff_in_part": 0, "staves_in_part": 1, "visible": True}


STAVES = [staff(0, "soprano-saxophone", "Saxophone Soprano"), staff(1, "bb-trumpet", "Trumpet in B♭ 1"),
          staff(2, "bb-trumpet", "Trumpet in B♭ 2"), staff(3, "alto-saxophone", "Alto Sax 2"),
          staff(4, "trombone", "Trombone 4"), staff(5, "drumset", "Drum Kit")]
SCORE = {"division": 480, "staves": STAVES, "measures": [
    {"index": 0, "number": 1, "tick": 0, "len": 1920, "irregular": False, "timesig": {"n": 4, "d": 4}}]}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    async def call(command, params=None):
        seen.append(command)
        return SCORE

    monkeypatch.setattr(server, "_call", call)
    return seen


def proposal(voices, pitches, **more):
    return {"voices": voices, "slices": [{"measure": 1, "offset": "0", "duration": "1/2", "chord": "Dm7",
                                          "pitches": pitches}], **more}


async def test_score_info_names_the_range_instrument(calls):
    out = await server.get_score_info()
    assert [s.get("range_instrument") for s in out["staves"]] == [
        None, "lead_trumpet", "trumpet", "alto_sax", "bass_trombone", None]


async def test_staves_give_the_same_result_as_instruments(calls):
    pitches = ["F5", "C5", "A4", "D2"]
    by_staff = await server.validate_voicings(proposal([{"staff": k} for k in (1, 2, 3, 4)], pitches))
    names = ["Trumpet in B♭ 1", "Trumpet in B♭ 2", "Alto Sax 2", "Trombone 4"]
    kinds = ["lead_trumpet", "trumpet", "alto_sax", "bass_trombone"]
    by_name = validator.validate(proposal([{"name": n, "instrument": k} for n, k in zip(names, kinds)], pitches))
    voices = by_staff.pop("voices")
    assert by_staff == by_name
    assert voices == [{"staff": s, "name": n, "instrument": k} for s, n, k in zip((1, 2, 3, 4), names, kinds)]


async def test_no_staff_no_musescore(calls):
    out = await server.validate_voicings(proposal([{"name": "a", "instrument": "alto_sax"}], ["A4"]))
    assert calls == [] and "voices" not in out


async def test_unknown_instrument_is_said(calls):
    out = await server.validate_voicings(proposal([{"staff": 0}, {"staff": 3}], ["F5", "A4"]))
    assert any("soprano-saxophone" in i["message"] and i["severity"] == "info" for i in out["issues"])


async def test_own_fields_win_and_divisi_names_differ(calls):
    out = await server.validate_voicings(proposal(
        [{"staff": 2, "instrument": "flugelhorn"}, {"staff": 3}, {"staff": 3}], ["F5", "C5", "A4"]))
    assert [(v["name"], v["instrument"]) for v in out["voices"]] == [
        ("Trumpet in B♭ 2", "flugelhorn"), ("Alto Sax 2", "alto_sax"), ("Alto Sax 2 (2)", "alto_sax")]


async def test_lead_by_staff(calls):
    voices = [{"staff": 1}, {"staff": 3}]
    by_index = await server.validate_voicings(proposal(voices, ["F5", "A4"], lead=3))
    by_name = await server.validate_voicings(proposal(voices, ["F5", "A4"], lead="Alto Sax 2"))
    assert by_index == by_name and any(i["check"] == "above_lead" for i in by_index["issues"])


@pytest.mark.parametrize("voices, more", [([{"staff": 6}], {}), ([{"staff": -1}], {}), ([{"staff": "1"}], {}),
                                          ([{"staff": 1}], {"lead": 3})])
async def test_bad_staff(calls, voices, more):
    with pytest.raises(ToolError, match="bad_staff"):
        await server.validate_voicings(proposal(voices, ["F5"], **more))
