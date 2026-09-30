"""Drive a lab terminal the way the browser does: through the API's WebSocket
proxy, speaking ttyd's protocol. Nothing here uses `docker exec`, because
`docker exec` re-injects the container's configured environment and would show
a flag that a real shell never sees."""
from __future__ import annotations

import asyncio
import inspect
import json
import os

import websockets

WS_BASE = os.environ.get("WS_BASE", "ws://127.0.0.1:8001") + "/api/v1/terminal"

INPUT = "0"
RESIZE = "1"
OUTPUT = b"0"


# websockets 14 renamed extra_headers to additional_headers, and Ubuntu 24.04
# still ships the older one. The legacy client forwards unknown keywords all the
# way down to the event loop, so this has to be decided before connecting rather
# than caught afterwards.
HEADER_KW = ("additional_headers"
             if "additional_headers" in inspect.signature(websockets.connect).parameters
             else "extra_headers")


async def _session(session_id: int, cookie: str, commands: list[str],
                   marker: str | None, timeout: float) -> str:
    """Send commands and read until the marker appears, or until timeout.

    Deliberately not a fixed sleep: `grep -r /` takes wildly different times on
    a warm laptop and a cold CI box, and a sleep long enough for the worst case
    makes every run slow while still being a guess.
    """
    url = f"{WS_BASE}/{session_id}"
    async with websockets.connect(
        url, subprotocols=["tty"], open_timeout=20, max_size=None,
        **{HEADER_KW: {"Cookie": f"assessment_session={cookie}"}},
    ) as ws:
        await ws.send(json.dumps({"AuthToken": ""}))
        await ws.send(RESIZE + json.dumps({"columns": 200, "rows": 50}))
        await asyncio.sleep(1.0)

        # A sentinel echoed after the command tells us the shell is done,
        # regardless of how long the command itself took.
        done = "__CMD_DONE__"
        for command in commands:
            await ws.send(INPUT + command + f" ; echo {done}\n")

        chunks: list[str] = []
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            try:
                frame = await asyncio.wait_for(ws.recv(), timeout=2.0)
            except asyncio.TimeoutError:
                if chunks and done in "".join(chunks):
                    break
                continue
            except websockets.exceptions.ConnectionClosed:
                break
            if isinstance(frame, str):
                frame = frame.encode()
            if frame[:1] == OUTPUT:
                chunks.append(frame[1:].decode("utf-8", errors="replace"))
            text = "".join(chunks)
            if marker and marker in text:
                break
            # Count completions, not just presence: the echoed command line
            # contains the sentinel too.
            if text.count(done) >= len(commands) + 1:
                break
        return "".join(chunks)


def run(session_id: int, cookie: str, commands: list[str],
        expect: str | None = None, timeout: float = 45.0) -> str:
    return asyncio.run(_session(session_id, cookie, commands, expect, timeout))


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
