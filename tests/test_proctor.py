#!/usr/bin/env python3
"""Watching a candidate, and talking to them, while they sit the exam.

The feature is a live view and a conversation: an invigilator can open a
candidate's camera and screens while the attempt runs, and either of them can
type. **Nothing is recorded** — the pictures and sound go browser to browser and
the server only carries the handshake, so what can be checked here is who is
allowed on the wire, what the wire refuses to carry, and what it writes down.

What it writes down is metadata and only metadata: that a camera stopped, that
somebody started watching. Those are facts an appeal may turn on and they are
not pictures of anybody. Typed messages are the exception, and deliberately so
— a message sent while the other side is away has to wait somewhere, and what
an invigilator told somebody mid-exam is the first thing an appeal asks about.

The other half of this suite is the way out for somebody whose camera will not
open. An exam that demands one would otherwise turn them away at the door with
nobody to appeal to, which protects nobody; so they can ask, an invigilator
decides, and the decision is recorded against that one sitting.
"""
import asyncio
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import websockets
from client import Api, admin
from runner import check, section, run
import fixtures as fx

BASE = "ws://127.0.0.1:8001/api/v1"


def cookies(api: Api) -> str:
    return "; ".join(f"{k}={v}" for k, v in api.http.cookies.items())


async def connect(api: Api, attempt_id: int):
    return await websockets.connect(f"{BASE}/proctor/{attempt_id}",
                                    additional_headers={"Cookie": cookies(api)})


async def refused(api: Api | None, attempt_id: int) -> bool:
    """Did the socket close on us rather than let us in?

    Opening is the test, not hearing something: a channel with nobody else on
    it is silent, and treating silence as a refusal said an invigilator could
    not open an attempt whose candidate had gone home.
    """
    headers = {"Cookie": cookies(api)} if api else {}
    try:
        ws = await websockets.connect(f"{BASE}/proctor/{attempt_id}",
                                      additional_headers=headers)
    except Exception:
        return True
    try:
        # A refusal closes immediately; an accepted socket stays open.
        await asyncio.sleep(0.5)
        return ws.state.name != "OPEN"
    finally:
        await ws.close()


async def waitfor(ws, kind: str, tries: int = 6):
    for _ in range(tries):
        payload = json.loads(await asyncio.wait_for(ws.recv(), timeout=5))
        if payload.get("type") == kind:
            return payload
    return None


def main():
    """Who may watch, what the wire refuses, and what it records"""
    a = admin()

    section("an exam says whether it watches anybody")
    plain = fx.make_exam(a, [])
    settings = a.get(f"/admin/exams/{plain}").json()
    check("an exam watches nothing unless it is asked to",
          [settings["require_camera"], settings["require_screen"], settings["require_mic"]],
          [False, False, False])

    ids = fx.make_questions(a)
    exam = fx.make_exam(a, [ids["mcq"]], require_camera=True, require_screen=True,
                        require_mic=True)
    fx.publish(a, exam)
    watched = a.get(f"/admin/exams/{exam}").json()
    check("and says so when it is",
          [watched["require_camera"], watched["require_screen"], watched["require_mic"]],
          [True, True, True])

    cand, uid, _ = fx.make_candidate(a, exam)
    attempt = fx.start(cand, exam)
    paper = cand.get(f"/candidate/attempts/{attempt}").json()
    check("the candidate's own page is told what is watched",
          [paper["exam"]["require_camera"], paper["exam"]["require_screen"],
           paper["exam"]["require_mic"]], [True, True, True])

    section("what a browser needs to reach the other browser")
    config = a.get("/proctor/config").json()
    check("the ice servers are served rather than built in",
          isinstance(config["ice_servers"], list), True)

    section("who is allowed on the wire")
    stranger = Api()
    other, _, _ = fx.make_candidate(a, exam)
    check("nobody signed in is refused", asyncio.run(refused(stranger, attempt)), True)
    check("another candidate is refused", asyncio.run(refused(other, attempt)), True)
    check("an attempt that does not exist is refused",
          asyncio.run(refused(a, 99999999)), True)
    stranger.close()

    section("the two sides reach each other")

    async def conversation():
        async with await connect(cand, attempt) as c, await connect(a, attempt) as adm:
            await adm.send(json.dumps({"type": "watch-start"}))
            start = await waitfor(c, "watch-start")

            await c.send(json.dumps({"type": "offer", "sdp": {"type": "offer", "sdp": "v=0"},
                                     "labels": {"s1": "screen 1"}}))
            offer = await waitfor(adm, "offer")

            await c.send(json.dumps({"type": "message", "text": "my screen froze"}))
            theirs = await waitfor(adm, "message")

            await adm.send(json.dumps({"type": "message", "text": "stay where you are"}))
            mine = await waitfor(c, "message")

            # A candidate cannot ring the invigilator. They can answer and they
            # can type; an exam is not a place to dial out at will.
            await c.send(json.dumps({"type": "call-offer"}))
            await c.send(json.dumps({"type": "message", "text": "after"}))
            after = await waitfor(adm, "message")

            await adm.send(json.dumps({"type": "call-offer"}))
            ring = await waitfor(c, "call-offer")
            return start, offer, theirs, mine, after, ring

    start, offer, theirs, mine, after, ring = asyncio.run(conversation())
    check("the invigilator's request reaches the candidate", bool(start), True)
    check("the handshake is carried, labels and all",
          (offer or {}).get("labels"), {"s1": "screen 1"})
    check("and it is marked as coming from the other side",
          (offer or {}).get("from"), "candidate")
    check("the candidate can say something", (theirs or {}).get("text"), "my screen froze")
    check("and be answered", (mine or {}).get("text"), "stay where you are")
    check("a candidate's attempt to start a call is dropped",
          (after or {}).get("text"), "after")
    check("while the invigilator may ring them", bool(ring), True)

    section("what is written down is metadata, never media")
    async def report():
        async with await connect(cand, attempt) as c:
            await c.send(json.dumps({"type": "camera-stopped"}))
            await asyncio.sleep(0.6)
    asyncio.run(report())

    events = a.get(f"/admin/attempts/{attempt}").json().get("events", [])
    kinds = [e["type"] for e in events]
    check("a camera being switched off is recorded",
          "PROCTOR_CAMERA_STOPPED" in kinds, True)
    check("and so is somebody starting to watch",
          "PROCTOR_WATCH_STARTED" in kinds, True)
    check("nothing recorded is media",
          all("frame" not in json.dumps(e).lower() and "sdp" not in json.dumps(e).lower()
              for e in events), True)

    section("the wire closes with the attempt")
    cand.post(f"/candidate/attempts/{attempt}/submit")
    check("a submitted attempt is no longer watchable by its candidate",
          asyncio.run(refused(cand, attempt)), True)
    # The invigilator may still open it: an attempt that has just been handed
    # in is one somebody may still have a question about.
    check("though an invigilator may still open the channel",
          asyncio.run(refused(a, attempt)), False)

    section("a candidate who cannot share can ask a person")
    # The point of the whole section: an exam that asks for a camera must not
    # be an exam that a broken webcam makes impossible to sit.
    stuck_ids = fx.make_questions(a)
    stuck_exam = fx.make_exam(a, [stuck_ids["mcq"]], require_camera=True, require_mic=True)
    fx.publish(a, stuck_exam)
    stuck, stuck_id, stuck_email = fx.make_candidate(a, stuck_exam)
    sitting = fx.start(stuck, stuck_exam)

    asked = stuck.post(f"/proctor/{sitting}/help",
                       json={"missing": ["camera"], "note": "No webcam on this laptop."})
    check("they can say what they cannot share", asked.status_code, 200)
    check("and it is on the attempt", asked.json()["request"], ["camera"])
    check("nonsense is not a request",
          stuck.post(f"/proctor/{sitting}/help", json={"missing": ["gpu"]}).status_code, 422)

    row = next(c for c in a.get(f"/admin/exams/{stuck_exam}/monitor").json()["candidates"]
               if c["attempt_id"] == sitting)
    check("the monitor says who is waiting", row["proctor_request"], ["camera"])
    check("and what they said is unread", row["unread"], 1)
    check("the summary counts them",
          a.get(f"/admin/exams/{stuck_exam}/monitor").json()["summary"]["waiting"], 1)

    check("a candidate cannot excuse themselves",
          stuck.post(f"/proctor/{sitting}/waive", json={"allow": ["camera"]}).status_code, 403)
    check("nor can one ask on somebody else's behalf",
          other.post(f"/proctor/{sitting}/help", json={"missing": ["camera"]}).status_code, 404)

    allowed = a.post(f"/proctor/{sitting}/waive",
                     json={"allow": ["camera"], "note": "Verified, carry on."})
    check("an invigilator can allow it", allowed.json()["waived"], ["camera"])
    state = stuck.get(f"/proctor/{sitting}/state").json()
    check("the candidate is told", state["waived"], ["camera"])
    check("and is no longer waiting on an answer", state["request"], None)
    check("their own exam payload agrees",
          stuck.get(f"/candidate/attempts/{sitting}").json()["proctor"]["waived"], ["camera"])
    check("but only theirs — the exam still asks everybody else",
          a.get(f"/admin/exams/{stuck_exam}").json()["require_camera"], True)

    kinds = [e["type"] for e in a.get(f"/admin/attempts/{sitting}").json()["events"]]
    check("asking is recorded", "PROCTOR_HELP_REQUESTED" in kinds, True)
    check("and so is the decision", "PROCTOR_WAIVED" in kinds, True)

    refusal = a.post(f"/proctor/{sitting}/waive", json={"allow": [], "note": "Use your phone."})
    check("a refusal is also an answer", refusal.json()["waived"], [])
    check("and it is recorded as one",
          "PROCTOR_REFUSED" in [e["type"] for e in
                                a.get(f"/admin/attempts/{sitting}").json()["events"]], True)

    section("what was said survives nobody being connected")
    # The reason messages are kept at all: an invigilator types while the
    # candidate's laptop is asleep, and the candidate must still get it.
    a.post(f"/proctor/{sitting}/messages", json={"text": "Ten minutes left."})
    stuck.post(f"/proctor/{sitting}/messages", json={"text": "Understood."})
    said = [(m["from"], m["text"]) for m in stuck.get(f"/proctor/{sitting}/state").json()["messages"]]
    check("both sides are in one conversation",
          ("admin", "Ten minutes left.") in said and ("candidate", "Understood.") in said, True)
    check("in the order they were said",
          said.index(("admin", "Ten minutes left.")) < said.index(("candidate", "Understood.")), True)
    check("an empty message is refused",
          a.post(f"/proctor/{sitting}/messages", json={"text": "   "}).status_code, 422)
    check("a stranger cannot read the conversation",
          other.get(f"/proctor/{sitting}/state").status_code, 404)

    before = next(c for c in a.get(f"/admin/exams/{stuck_exam}/monitor").json()["candidates"]
                  if c["attempt_id"] == sitting)["unread"]
    a.get(f"/proctor/{sitting}/state")
    after = next(c for c in a.get(f"/admin/exams/{stuck_exam}/monitor").json()["candidates"]
                 if c["attempt_id"] == sitting)["unread"]
    check("unread counts what the invigilator has not opened", before > 0, True)
    check("and clears when they do", after, 0)

    stuck.close()
    other.close()
    cand.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
