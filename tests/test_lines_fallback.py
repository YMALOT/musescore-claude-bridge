"""When the plugin can't attach falls (D36), they are listed to add by hand."""

import pytest

from musescore_bridge import reading, server
from tests.test_articulations import SCORE

EVENTS = [{"measure": 1, "offset": "0", "duration": "1/1", "pitches": ["C5"], "articulations": ["accent", "fall"]}]
READ = {"events": [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["C5"], "voice": 1,
                    "articulations": ["accent"]}], "slurs": []}


@pytest.mark.parametrize("failed", [None, "re-pitch mode did not start"])
@pytest.mark.parametrize("tool", ["passage", "section"])
async def test_lines_failed_go_to_add_by_hand(monkeypatch, tool, failed):
    sent = []

    async def call(command, params=None):
        if command == "getScoreInfo":
            return SCORE
        if command.startswith("write"):
            sent.append(params)
            return {"lines_failed": failed, "parts": [{}]}
        return {}

    monkeypatch.setattr(server, "_call", call)
    monkeypatch.setattr(reading, "format_passage", lambda raw: READ)
    if tool == "passage":
        out = await server.write_passage(0, 1, 1, EVENTS, mode="replace")
    else:
        out = await server.write_section(1, 1, [{"staff": 0, "events": EVENTS}], mode="replace")
    assert len(sent) == 1  # the plugin does the second write itself
    if failed:
        assert out["verified"], out
        assert [x["marks"] for x in out["add_by_hand"]] == [["fall"]]
        assert failed in out["add_by_hand_reason"]
    else:  # the fall was expected, the read-back has none
        assert not out["verified"] and "add_by_hand" not in out
