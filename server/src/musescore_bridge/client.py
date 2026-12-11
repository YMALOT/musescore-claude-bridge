"""WebSocket client for the MuseScore Bridge plugin (plugin/musescore-bridge.qml).

One connection per request: MuseScore can be restarted or the plugin window
closed between calls, and a fresh connection on localhost costs nothing.
"""

import asyncio
import itertools
import json
import logging
from typing import Any

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from musescore_bridge.token import ensure_token

log = logging.getLogger("musescore_bridge.client")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_TIMEOUT = 10.0


class BridgeError(Exception):
    """The bridge could not be reached, or the plugin reported an error."""

    def __init__(self, message: str, code: str = "bridge_error"):
        super().__init__(message)
        self.code = code


class BridgeClient:
    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_TIMEOUT,
        token: str | None = None,
    ):
        self.host = host
        self.port = port
        self.timeout = timeout
        self._token = token
        self._ids = itertools.count(1)

    @property
    def token(self) -> str:
        # Read lazily so a token file created or replaced later is picked up.
        return self._token or ensure_token()

    @property
    def uri(self) -> str:
        return f"ws://{self.host}:{self.port}"

    async def request(self, command: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
        """Send one command and return its result, or raise BridgeError.

        `timeout`: seconds to wait for the reply, for commands known to be slow.
        """
        wait = timeout or self.timeout
        request_id = next(self._ids)
        message = json.dumps({"id": request_id, "token": self.token, "command": command, "params": params or {}})

        # A timeout while connecting means "not connected" (Windows takes ~2 s
        # to refuse a closed port); a timeout while waiting means no reply.
        # TimeoutError subclasses OSError, so each phase is caught separately.
        try:
            ws = await connect(self.uri, open_timeout=self.timeout, max_size=None)
        except (OSError, WebSocketException) as e:
            raise BridgeError(
                f"Cannot reach the MuseScore bridge at {self.uri} ({e or type(e).__name__}). "
                "Is MuseScore open with Plugins > MuseScore Bridge running?",
                code="not_connected",
            ) from e

        try:
            log.debug("-> %s", message.replace(self.token, "<token>"))
            await ws.send(message)
            raw = await asyncio.wait_for(ws.recv(), timeout=wait)
            log.debug("<- %s", raw)
        except TimeoutError as e:
            raise BridgeError(
                f"No reply from the MuseScore bridge within {wait:g} s (command '{command}').",
                code="timeout",
            ) from e
        except WebSocketException as e:
            raise BridgeError(f"Connection to the MuseScore bridge lost ({e}).", code="not_connected") from e
        finally:
            await ws.close()

        try:
            reply = json.loads(raw)
        except json.JSONDecodeError as e:
            raise BridgeError(f"Plugin sent invalid JSON: {raw!r}", code="invalid_reply") from e

        if not isinstance(reply, dict) or reply.get("id") != request_id:
            raise BridgeError(f"Unexpected reply to request {request_id}: {raw!r}", code="invalid_reply")
        if "error" in reply:
            error = reply["error"] or {}
            raise BridgeError(error.get("message", "Unknown plugin error"), code=error.get("code", "plugin_error"))
        if "result" not in reply:
            raise BridgeError(f"Reply has neither result nor error: {raw!r}", code="invalid_reply")
        return reply["result"]
