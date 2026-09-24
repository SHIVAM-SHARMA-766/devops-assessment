"""Drive a lab terminal the way the browser does: through the API's WebSocket
proxy, speaking ttyd's protocol. Nothing here uses `docker exec`, because
`docker exec` re-injects the container's configured environment and would show
a flag that a real shell never sees."""
from __future__ import annotations

import asyncio
import json
import os

import websockets

WS_BASE = os.environ.get("WS_BASE", "ws://127.0.0.1:8001") + "/api/v1/terminal"

INPUT = "0"
RESIZE = "1"
OUTPUT = b"0"


async def _session(session_id: int, cookie: str, commands: list[str], settle: float) -> str:
    url = f"{WS_BASE}/{session_id}"
    async with websockets.connect(
        url, subprotocols=["tty"], additional_headers={"Cookie": f"assessment_session={cookie}"},
        open_timeout=20, max_size=None,
    ) as ws:
        await ws.send(json.dumps({"AuthToken": ""}))
        await ws.send(RESIZE + json.dumps({"columns": 120, "rows": 40}))
        await asyncio.sleep(1.5)

        for command in commands:
            await ws.send(INPUT + command + "\n")
            await asyncio.sleep(settle)

        chunks: list[str] = []
        try:
            while True:
                frame = await asyncio.wait_for(ws.recv(), timeout=2.0)
                if isinstance(frame, str):
                    frame = frame.encode()
                if frame[:1] == OUTPUT:
                    chunks.append(frame[1:].decode("utf-8", errors="replace"))
        except (asyncio.TimeoutError, websockets.exceptions.ConnectionClosed):
            pass
        return "".join(chunks)


def run(session_id: int, cookie: str, commands: list[str], settle: float = 2.0) -> str:
    return asyncio.run(_session(session_id, cookie, commands, settle))


def expect_rejected(session_id: int, cookie: str | None) -> bool:
    """True when the proxy refuses the connection."""
    async def go():
        headers = {"Cookie": f"assessment_session={cookie}"} if cookie else {}
        try:
            async with websockets.connect(
                f"{WS_BASE}/{session_id}", subprotocols=["tty"],
                additional_headers=headers, open_timeout=15,
            ) as ws:
                await ws.send(json.dumps({"AuthToken": ""}))
                await asyncio.wait_for(ws.recv(), timeout=5)
                return False
        except Exception:
            return True
    return asyncio.run(go())
