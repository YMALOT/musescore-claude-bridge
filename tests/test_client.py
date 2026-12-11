"""Protocol tests for BridgeClient against a mock plugin (no MuseScore needed)."""

import asyncio
import json

import pytest
from websockets.asyncio.server import serve

from musescore_bridge.client import BridgeClient, BridgeError

PING_RESULT = {
    "pong": True,
    "musescore_version": "4.6.5",
    "plugin_version": "0.1.0",
    "score_open": True,
    "score_title": "Test",
    "score_name": "test",
}


def mock_plugin(reply_for):
    """Build a handler that answers each request with reply_for(request) (a raw string or a dict)."""

    async def handler(ws):
        async for text in ws:
            reply = reply_for(json.loads(text))
            if reply is None:
                continue
            await ws.send(reply if isinstance(reply, str) else json.dumps(reply))

    return handler


def plugin_like(request):
    """Behaves like plugin/musescore-bridge.qml for ping and unknown commands."""
    if request["command"] == "ping":
        return {"id": request["id"], "result": PING_RESULT}
    return {"id": request["id"], "error": {"code": "unknown_command", "message": "Unknown command: " + request["command"]}}


async def run_with(reply_for, coro_factory, timeout=2.0):
    async with serve(mock_plugin(reply_for), "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        return await coro_factory(BridgeClient(port=port, timeout=timeout))


async def test_ping_roundtrip():
    result = await run_with(plugin_like, lambda c: c.request("ping"))
    assert result == PING_RESULT


async def test_request_format():
    seen = []

    def record(request):
        seen.append(request)
        return plugin_like(request)

    async def two_pings(c):
        await c.request("ping")
        await c.request("ping", {"x": 1})

    await run_with(record, two_pings)
    token = seen[0]["token"]
    assert len(token) == 64
    assert seen[0] == {"id": 1, "token": token, "command": "ping", "params": {}}
    assert seen[1] == {"id": 2, "token": token, "command": "ping", "params": {"x": 1}}


async def test_plugin_error_is_raised_with_code():
    with pytest.raises(BridgeError) as exc:
        await run_with(plugin_like, lambda c: c.request("nope"))
    assert exc.value.code == "unknown_command"
    assert "nope" in str(exc.value)


async def test_mismatched_id_is_rejected():
    with pytest.raises(BridgeError) as exc:
        await run_with(lambda r: {"id": r["id"] + 1, "result": {}}, lambda c: c.request("ping"))
    assert exc.value.code == "invalid_reply"


async def test_invalid_json_reply_is_rejected():
    with pytest.raises(BridgeError) as exc:
        await run_with(lambda r: "not json", lambda c: c.request("ping"))
    assert exc.value.code == "invalid_reply"


async def test_timeout_when_plugin_does_not_answer():
    with pytest.raises(BridgeError) as exc:
        await run_with(lambda r: None, lambda c: c.request("ping"), timeout=0.3)
    assert exc.value.code == "timeout"


async def test_not_connected_when_nothing_listens():
    # Grab a free port, then close it so nothing listens there.
    async with serve(mock_plugin(plugin_like), "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
    with pytest.raises(BridgeError) as exc:
        await BridgeClient(port=port, timeout=1.0).request("ping")
    assert exc.value.code == "not_connected"
    assert "MuseScore Bridge" in str(exc.value)


async def test_ping_tool_maps_errors_to_tool_error(monkeypatch):
    from mcp.server.mcpserver.exceptions import ToolError

    from musescore_bridge import server

    async def failing(command, params=None):
        raise BridgeError("down", code="not_connected")

    monkeypatch.setattr(server.client, "request", failing)
    with pytest.raises(ToolError, match=r"\[not_connected\] down"):
        await server.ping()


async def test_read_passage_tool_sends_params_and_validates(monkeypatch):
    from mcp.server.mcpserver.exceptions import ToolError

    from musescore_bridge import server

    sent = []

    async def fake(command, params=None):
        sent.append((command, params))
        return {"division": 480, "concert_pitch": True, "measures": [], "voices": [], "harmonies": [],
                "staff": {"index": 1, "part_name": "Alto", "transposition": {"diatonic": -5, "chromatic": -9}}}

    monkeypatch.setattr(server.client, "request", fake)
    out = await server.read_passage(1, 3, 4)
    assert sent == [("readPassage", {"staff": 1, "start_measure": 3, "end_measure": 4})]
    assert out["events"] == [] and out["staff"]["index"] == 1
    await server.read_passage(1, 3, 4, voice=2)
    assert sent[-1][1]["voice"] == 2
    with pytest.raises(ToolError, match="bad_measures"):
        await server.read_passage(1, 5, 4)


def test_token_file_created_once_and_reused(tmp_path, monkeypatch):
    from musescore_bridge.token import ensure_token

    path = tmp_path / "sub" / "token"
    monkeypatch.setenv("MUSESCORE_BRIDGE_TOKEN_FILE", str(path))
    first = ensure_token()
    assert path.read_text(encoding="utf-8") == first
    assert ensure_token() == first
    assert BridgeClient().token == first
    assert BridgeClient(token="explicit").token == "explicit"


async def test_write_passage_tool_flow(monkeypatch):
    """getScoreInfo -> readPassage (pre) -> writePassage -> readPassage (read-back)."""
    from mcp.server.mcpserver.exceptions import ToolError

    from musescore_bridge import server

    D = 480
    score = {"division": D, "concert_pitch": False, "staves": [
        {"index": 0, "part_name": "Tpt", "transposition": {"diatonic": -1, "chromatic": -2}}],
        "measures": [{"index": 0, "number": 1, "tick": 0, "len": 4 * D, "irregular": False, "timesig": {"n": 4, "d": 4}}],
        "key_signatures": [], "tempos": []}
    staff = dict(score["staves"][0], long_name="Tpt", staves_in_part=1)

    def passage(events):
        return {"division": D, "concert_pitch": False, "staff": staff, "measures": score["measures"],
                "voices": [{"voice": 1, "events": events}], "harmonies": []}

    written = [{"tick": 0, "duration": {"n": 1, "d": 1}, "kind": "chord",
                "notes": [{"pitch": 70, "tpc1": 12, "tpc2": 14, "tie_back": False, "tie_forward": False}]}]
    calls = []
    state = {"written": False}

    async def fake(command, params=None):
        calls.append(command)
        if command == "getScoreInfo":
            return score
        if command == "readPassage":
            return passage(written if state["written"] else [{"tick": 0, "duration": {"n": 1, "d": 1}, "kind": "rest"}])
        if command == "writePassage":
            assert params["events"][0]["notes"][0] == {"pitch": 70, "tpc1": 12, "tpc2": 14, "tie": False}
            state["written"] = True
            return {"written_events": 1, "ties": 0}
        raise AssertionError(command)

    monkeypatch.setattr(server.client, "request", fake)
    out = await server.write_passage(0, 1, 1, [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["Bb4"]}])
    assert calls == ["getScoreInfo", "readPassage", "writePassage", "readPassage"]
    assert out["verified"] is True and out["written"][0]["pitches"] == ["Bb4"]

    # Second write without replace: refused, and writePassage is not called.
    calls.clear()
    with pytest.raises(ToolError, match=r"\[not_empty\].*nothing was written"):
        await server.write_passage(0, 1, 1, [{"measure": 1, "offset": "0", "duration": "1", "pitches": ["C5"]}])
    assert "writePassage" not in calls


async def test_validate_voicings_tool():
    from musescore_bridge import server

    out = await server.validate_voicings({
        "voices": [{"name": f"tpt{i}", "instrument": "trumpet"} for i in range(1, 5)],
        "slices": [{"chord": "Dm9", "duration": "1/2", "pitches": ["F5", "C5", "A4", "E4"]}],
    })
    assert out["ok"] is True and out["slices"][0]["technique"] == "drop2"


async def test_arranging_rules_resource_and_harmonize_prompt():
    from musescore_bridge import server

    contents = await server.mcp.read_resource("musescore-bridge://arranging-rules")
    text = contents[0].content if hasattr(contents[0], "content") else str(contents[0])
    assert "Workflow" in text and "validate_voicings" in text
    prompt = server.harmonize("0", "5", "12", "1,2,3", "drop 2, soft")
    assert prompt.startswith("Harmonize the lead on staff 0, measures 5-12, into staves 1,2,3")
    assert "Wishes: drop 2, soft" in prompt and "## 2. Techniques" in prompt
