"""Watching a candidate while they sit the exam, and talking to them.

Two people, one attempt: the candidate sitting it and an invigilator who may
open a live view of their camera, their screens and their microphone. This
module is only the wire between them.

**No media passes through here and none is stored.** The pictures and sound go
browser to browser over WebRTC; the server carries the handshake — an offer, an
answer, some ICE candidates — and the typed messages. Nothing is written to
disk, there is no recorder anywhere in the codebase, and when the attempt ends
the streams end with it. That is a deliberate limit: a recording is a file of
somebody's face that has to be kept somewhere, protected, and eventually
deleted, and none of that was asked for.

The relay goes through Valkey rather than a dictionary in this process, because
uvicorn runs several workers: a candidate on one and an invigilator on another
would otherwise be shouting into different rooms.

What *is* recorded is metadata, through the same `ExamEvent` the rest of the
anti-cheat uses — that a camera stopped, that an invigilator started watching.
Those are facts about the sitting that an appeal may turn on, and they are not
pictures of anybody.
"""

from __future__ import annotations

import asyncio
import json
import logging

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.config import settings
from app.core.security import decode_access_token
from app.db import SessionLocal
from app.models import ExamAttempt, ExamEvent, Role, User
from app.services import attempts as attempt_svc

log = logging.getLogger("proctor")
router = APIRouter(tags=["proctor"])

# Everything one attempt's two sides say to each other.
def channel(attempt_id: int) -> str:
    return f"proctor:{attempt_id}"


# Messages the server acts on rather than passing along. Everything else is
# opaque: the handshake's shape belongs to the browsers, not to us.
RECORDED = {
    "camera-stopped": "PROCTOR_CAMERA_STOPPED",
    "screen-stopped": "PROCTOR_SCREEN_STOPPED",
    "media-ready": "PROCTOR_READY",
    "watch-start": "PROCTOR_WATCH_STARTED",
    "watch-stop": "PROCTOR_WATCH_STOPPED",
}


def _record(attempt_id: int, kind: str, detail: dict) -> None:
    """A fact about the sitting, in the same place as every other one."""
    db = SessionLocal()
    try:
        db.add(ExamEvent(attempt_id=attempt_id, type=kind, payload=detail))
        db.commit()
    except Exception:                                   # noqa: BLE001
        log.exception("could not record %s", kind)
    finally:
        db.close()


def _who(token: str | None, attempt_id: int) -> tuple[str, int] | None:
    """(role, user id) for somebody allowed on this attempt's channel.

    An invigilator may watch any attempt; a candidate may only be on their own,
    and only while it is running. Anybody else is not told which of those they
    failed.
    """
    claims = decode_access_token(token) if token else None
    if not claims:
        return None
    db = SessionLocal()
    try:
        user = db.get(User, int(claims["sub"]))
        attempt = db.get(ExamAttempt, attempt_id)
        if user is None or not user.is_active or attempt is None:
            return None
        if user.role is Role.ADMIN:
            return "admin", user.id
        if attempt.user_id != user.id:
            return None
        if attempt.status.value != "in_progress" or attempt_svc.is_expired(attempt):
            return None
        return "candidate", user.id
    finally:
        db.close()


@router.get("/proctor/config")
def proctor_config():
    """What a browser needs to reach the other browser.

    Served rather than built into the bundle so that an installation with no
    route out can empty it and the two browsers fall back to talking directly,
    which is what a hall on one network does anyway.
    """
    urls = [u.strip() for u in (settings.stun_urls or "").split(",") if u.strip()]
    return {"ice_servers": [{"urls": urls}] if urls else []}


@router.websocket("/proctor/{attempt_id}")
async def proctor(ws: WebSocket, attempt_id: int):
    """The handshake and the conversation. Never the pictures."""
    seat = _who(ws.cookies.get(settings.cookie_name), attempt_id)
    if seat is None:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    role, user_id = seat

    await ws.accept()
    redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel(attempt_id))

    async def forward() -> None:
        """Everything the other side said, to this one."""
        async for raw in pubsub.listen():
            if raw["type"] != "message":
                continue
            try:
                payload = json.loads(raw["data"])
            except ValueError:
                continue
            # A message is for the other side, not an echo of your own.
            if payload.get("from") == role:
                continue
            await ws.send_text(raw["data"])

    pump = asyncio.create_task(forward())
    await redis.publish(channel(attempt_id),
                        json.dumps({"type": "joined", "from": role}))
    try:
        while True:
            raw = await ws.receive_text()
            try:
                payload = json.loads(raw)
            except ValueError:
                continue
            kind = str(payload.get("type") or "")

            # A candidate cannot start a call. They can answer one and they can
            # type; an exam is not a place where somebody can dial the
            # invigilator at will, and the request was explicit about it.
            if role == "candidate" and kind in ("call-offer", "watch-start", "watch-stop"):
                continue

            if kind in RECORDED:
                _record(attempt_id, RECORDED[kind],
                        {"by": role, "user_id": user_id,
                         "detail": payload.get("detail")})

            payload["from"] = role
            await redis.publish(channel(attempt_id), json.dumps(payload))
    except WebSocketDisconnect:
        pass
    except Exception:                                   # noqa: BLE001
        log.exception("proctor socket failed")
    finally:
        pump.cancel()
        await redis.publish(channel(attempt_id),
                            json.dumps({"type": "left", "from": role}))
        try:
            await pubsub.unsubscribe(channel(attempt_id))
            await pubsub.aclose()
            await redis.aclose()
        except Exception:                               # noqa: BLE001
            pass
