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
pictures of anybody. Typed messages are kept too, for the reasons on
`ProctorMessage`: a message sent while the other side is away has to wait
somewhere, and what an invigilator told somebody mid-exam is the first thing an
appeal asks about.

**The candidate is not shown when somebody is looking.** They agree up front
that their camera can be viewed live — that part is not negotiable and happens
before the exam opens — but a light that says "being watched right now" tells a
candidate exactly when it is safe not to be, which is the opposite of what
invigilation is for. One honest limit: WebRTC is peer to peer, so the
candidate's own browser has to act when a view opens, and somebody reading
their network traffic could infer it. Nothing in the interface says so, and the
exam already curtains itself when developer tools are open.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

import redis.asyncio as aioredis
from fastapi import (APIRouter, Depends, HTTPException, Request, WebSocket,
                     WebSocketDisconnect, status)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, get_db
from app.config import settings
from app.core.security import decode_access_token
from app.db import SessionLocal
from app.models import (AttemptStatus, ExamAttempt, ExamEvent, ProctorMessage,
                        Role, User)
from app.services import attempts as attempt_svc

# What an exam can ask a candidate to share, and therefore what can be waived.
SHAREABLE = ("camera", "mic", "screen")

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


def _keep(attempt_id: int, role: str, author_id: int | None, text: str) -> None:
    """Write down what somebody said, so it survives the other side being away."""
    body = (text or "").strip()[:2000]
    if not body:
        return
    db = SessionLocal()
    try:
        db.add(ProctorMessage(attempt_id=attempt_id, from_role=role,
                              author_id=author_id, body=body))
        db.commit()
    except Exception:                                   # noqa: BLE001
        log.exception("could not keep a proctor message")
    finally:
        db.close()


def _seat(db: Session, user: User, attempt_id: int) -> ExamAttempt:
    """The attempt, if this person is allowed anywhere near it.

    An invigilator may reach any attempt; a candidate only their own. The same
    rule as the socket, in the form the REST handlers need.
    """
    attempt = db.get(ExamAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    if user.role is not Role.ADMIN and attempt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    return attempt


async def _tell(attempt_id: int, payload: dict) -> None:
    """Say something on the channel from outside the socket.

    The REST handlers publish as well as write, so a side that *is* connected
    sees it at once rather than on its next poll.
    """
    try:
        redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        await redis.publish(channel(attempt_id), json.dumps(payload))
        await redis.aclose()
    except Exception:                                   # noqa: BLE001
        log.exception("could not publish %s", payload.get("type"))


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


class Said(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class CannotShare(BaseModel):
    """What a candidate says they are unable to share, and why."""
    missing: list[str] = Field(default_factory=list)
    note: str = Field(default="", max_length=500)


class Waiver(BaseModel):
    """What an invigilator allows this one candidate to sit without."""
    allow: list[str] = Field(default_factory=list)
    note: str = Field(default="", max_length=500)


def _messages(db: Session, attempt_id: int) -> list[dict]:
    rows = db.scalars(
        select(ProctorMessage).where(ProctorMessage.attempt_id == attempt_id)
        .order_by(ProctorMessage.id)
    ).all()
    return [{"id": m.id, "from": m.from_role, "text": m.body,
             "at": m.created_at.isoformat(), "read": m.read_at is not None}
            for m in rows]


@router.get("/proctor/{attempt_id}/state")
def proctor_state(attempt_id: int, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Everything about this attempt's invigilation that is not a picture.

    Both sides read it: the candidate to restore their conversation after a
    reload, the invigilator to see what is waiting without opening a live view.
    Reading it marks the other side's messages as seen, which is what drives
    the unread count on the monitor.
    """
    attempt = _seat(db, user, attempt_id)
    mine = "admin" if user.role is Role.ADMIN else "candidate"

    theirs = db.scalars(
        select(ProctorMessage).where(ProctorMessage.attempt_id == attempt_id,
                                     ProctorMessage.from_role != mine,
                                     ProctorMessage.read_at.is_(None))
    ).all()
    for message in theirs:
        message.read_at = datetime.now(timezone.utc)
    if theirs:
        db.commit()

    return {
        "attempt_id": attempt.id,
        "status": attempt.status.value,
        # What this person still has to share, after anything allowed.
        "waived": list(attempt.proctor_waived or []),
        "request": attempt.proctor_request,
        "messages": _messages(db, attempt_id),
    }


@router.post("/proctor/{attempt_id}/messages", status_code=status.HTTP_201_CREATED)
async def proctor_say(attempt_id: int, body: Said, db: Session = Depends(get_db),
                      user: User = Depends(current_user)):
    """Say something to the other side, connected or not.

    Kept first and published second: a message that only existed on a socket
    would be lost exactly when it mattered, which is when the person it was for
    had just reloaded or lost their connection.
    """
    attempt = _seat(db, user, attempt_id)
    role = "admin" if user.role is Role.ADMIN else "candidate"
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "An empty message says nothing")

    message = ProctorMessage(attempt_id=attempt.id, from_role=role,
                             author_id=user.id, body=text[:2000])
    db.add(message)
    db.commit()
    db.refresh(message)
    await _tell(attempt_id, {"type": "message", "from": role, "text": text,
                             "id": message.id})
    return {"id": message.id, "from": role, "text": text,
            "at": message.created_at.isoformat()}


@router.post("/proctor/{attempt_id}/help")
async def proctor_help(attempt_id: int, body: CannotShare, db: Session = Depends(get_db),
                       user: User = Depends(current_user)):
    """"I cannot share my camera." Asked by the candidate, answered by a person.

    An exam that demands a camera will otherwise stop somebody at the door with
    a broken webcam and no way past it, which is a worse outcome than the one
    the camera was there to prevent. So the door has a bell.
    """
    attempt = _seat(db, user, attempt_id)
    if user.role is Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "An invigilator does not ask themselves for permission")
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt is not running")

    missing = [k for k in body.missing if k in SHAREABLE]
    if not missing:
        raise HTTPException(422, "Say which of the camera, microphone or screen you cannot share")

    attempt.proctor_request = missing
    db.add(ExamEvent(attempt_id=attempt.id, type="PROCTOR_HELP_REQUESTED",
                     payload={"missing": missing, "note": body.note[:500]}))
    if body.note.strip():
        db.add(ProctorMessage(attempt_id=attempt.id, from_role="candidate",
                              author_id=user.id, body=body.note.strip()[:2000]))
    db.commit()
    await _tell(attempt_id, {"type": "help", "from": "candidate", "missing": missing,
                             "note": body.note[:500]})
    return {"request": missing}


@router.post("/proctor/{attempt_id}/waive")
async def proctor_waive(attempt_id: int, body: Waiver, db: Session = Depends(get_db),
                        user: User = Depends(current_user)):
    """An invigilator deciding one candidate may sit without something.

    Recorded on the attempt rather than applied to the exam: everyone else is
    still asked for a camera, and an appeal three weeks later can see that this
    person was allowed to sit without one and who allowed it. An empty `allow`
    is a refusal, which also clears the request so the candidate is not left
    waiting on an answer that already came.
    """
    attempt = _seat(db, user, attempt_id)
    if user.role is not Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Only an invigilator can allow this")

    allow = [k for k in body.allow if k in SHAREABLE]
    attempt.proctor_waived = allow
    attempt.proctor_request = None
    db.add(ExamEvent(attempt_id=attempt.id,
                     type="PROCTOR_WAIVED" if allow else "PROCTOR_REFUSED",
                     payload={"allow": allow, "by": user.id, "note": body.note[:500]}))
    if body.note.strip():
        db.add(ProctorMessage(attempt_id=attempt.id, from_role="admin",
                              author_id=user.id, body=body.note.strip()[:2000]))
    db.commit()
    await _tell(attempt_id, {"type": "waiver", "from": "admin", "allow": allow,
                             "note": body.note[:500]})
    return {"waived": allow}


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

            # A candidate cannot start a call, ask to be watched, or decide
            # their own exemption. They can answer a call and they can type; an
            # exam is not a place where somebody can dial the invigilator at
            # will, and a waiver somebody grants themselves is not a waiver.
            if role == "candidate" and kind in ("call-offer", "watch-start",
                                                "watch-stop", "waiver"):
                continue

            # Said on the socket rather than through the REST handler — keep it
            # anyway, so the record of a conversation does not depend on which
            # path a client happened to use.
            if kind == "message":
                _keep(attempt_id, role, user_id, str(payload.get("text") or ""))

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
