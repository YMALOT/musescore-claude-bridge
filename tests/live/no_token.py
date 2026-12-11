"""Send a ping WITHOUT the shared secret: the plugin must answer `unauthorized` (D3)."""

import asyncio
import json

from websockets.asyncio.client import connect


async def main():
    async with connect("ws://127.0.0.1:8765") as ws:
        await ws.send(json.dumps({"id": 1, "command": "ping"}))
        print(await ws.recv())


asyncio.run(main())
