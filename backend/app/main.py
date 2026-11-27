from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager

import websockets
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.deps import client_ip
from app.core import rate_limit
from app.api import (admin_analytics, admin_bank, admin_exams, admin_forms,
                     admin_results, admin_rows, admin_settings, admin_subjects,
                     auth, candidate, execution, images, proctor, public)
from app.config import settings
from app.core import metrics
from app.core.observability import (actor, new_request_id, request_id,
                                    setup as setup_logging)
from app.core.security import decode_access_token, hash_password
from app import migrate
from app.db import SessionLocal, engine
from app.models import ExamAttempt, Role, SandboxSession, User
from app.services import attempts as attempt_svc

log = logging.getLogger("app")
TERMINAL_PORT = 7681


def bootstrap() -> None:
    """Migrate the database and ensure exactly one bootstrap administrator.

    The schema comes from Alembic, not from create_all: a table that exists is
    never altered by metadata alone, so a new column on a deployed table would
    silently not be there. `migrate.upgrade` takes its own advisory lock, since
    uvicorn starts several workers and they would otherwise race.
    """
    migrate.upgrade(engine)

    db = SessionLocal()
    try:
        email = settings.admin_email.lower().strip()
        existing = db.scalar(select(User).where(func.lower(User.email) == email))
        if existing is None:
            db.add(User(
                email=email, full_name="Administrator",
                password_hash=hash_password(settings.admin_password), role=Role.ADMIN,
            ))
            try:
                db.commit()
                log.info("created bootstrap administrator %s", email)
            except IntegrityError:
                db.rollback()  # another worker won the race; that is fine
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging(settings.log_level)
    bootstrap()
    yield


app = FastAPI(
    title="DevOps Fresher Assessment Platform",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def observed(request: Request, call_next):
    """Give the request an id, then say what happened to it.

    One line per request carrying who, what, how it ended and how long it took.
    It replaces uvicorn's access log rather than joining it, because the same
    request logged twice is how a log stops being read.
    """
    token = request_id.set(new_request_id(request.headers.get("x-request-id")))
    who = actor.set("")
    started = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id.get()
        return response
    finally:
        took = int((time.perf_counter() - started) * 1000)
        # Health and metrics are polled every few seconds; logging each one
        # would drown the log in traffic nobody reads.
        if request.url.path not in (f"{API}/health", f"{API}/metrics"):
            log.info("%s %s %s", request.method, request.url.path, status_code,
                     extra={"method": request.method, "path": request.url.path,
                            "status": status_code, "duration_ms": took,
                            "ip": client_ip(request)})
        request_id.reset(token)
        actor.reset(who)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # An API response is JSON. Nothing in it should ever be loading anything,
    # so it says so — which also covers the case of a browser being talked into
    # rendering one as a document. The interactive docs are the exception: they
    # are a real page that loads its own assets.
    # Not over one a route has already set. A candidate's document is served
    # with a policy written for that response — it has to allow the browser's
    # own PDF viewer — and replacing it with the blanket one both loosened what
    # it forbids and broke the viewer.
    if ("content-security-policy" not in response.headers
            and not request.url.path.startswith("/api/docs")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    # An invigilated exam needs the camera, microphone and screen; `self` grants
    # them to this origin only, and everything else stays off.
    response.headers["Permissions-Policy"] = (
        "geolocation=(), payment=(), usb=(), "
        "camera=(self), microphone=(self), display-capture=(self)")
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(public.router, prefix=API)
app.include_router(admin_analytics.router, prefix=API)
app.include_router(admin_bank.router, prefix=API)
app.include_router(admin_exams.router, prefix=API)
app.include_router(admin_forms.router, prefix=API)
app.include_router(admin_rows.router, prefix=API)
app.include_router(admin_results.router, prefix=API)
app.include_router(admin_settings.router, prefix=API)
app.include_router(admin_subjects.router, prefix=API)
app.include_router(images.router, prefix=API)
app.include_router(proctor.router, prefix=API)
app.include_router(candidate.router, prefix=API)
app.include_router(execution.router, prefix=API)


@app.get(f"{API}/metrics")
def metrics_endpoint(request: Request):
    """Prometheus scrape target. Reads shared state, holds no counters of its own.

    Protected by a bearer token when one is set, so reaching the edge is not
    enough to read it; a missing or wrong token gets a 404 rather than a 401, so
    the endpoint does not announce that it exists.
    """
    if settings.metrics_token:
        if request.headers.get("authorization", "") != f"Bearer {settings.metrics_token}":
            return PlainTextResponse("Not found", status_code=404)
    db = SessionLocal()
    try:
        return PlainTextResponse(
            metrics.render(db),
            media_type="text/plain; version=0.0.4; charset=utf-8")
    finally:
        db.close()


class ClientError(BaseModel):
    """What a browser is allowed to tell us about an error it hit. Every field
    is length-capped: this is a sink for a signal, not a store for blobs, and it
    ends up in a log line that must stay one line."""
    message: str = Field(default="", max_length=500)
    source: str = Field(default="", max_length=120)
    url: str = Field(default="", max_length=300)
    stack: str = Field(default="", max_length=2000)


@app.post(f"{API}/client-error", status_code=204)
def client_error(err: ClientError, request: Request):
    """Browsers post render and runtime errors here.

    Deliberately unauthenticated: the usual reason a page blew up is that its
    session went bad, and an error reporter that needs a good session would go
    silent exactly when it is needed. So it takes no cookie and no CSRF token,
    and in exchange it does only two cheap, bounded things — write one
    structured log line (already carrying this request's id) and bump a counter
    — behind a hard per-IP rate limit so it can never become a way to flood the
    log. Over the limit, it still answers 204 and simply records nothing, rather
    than announcing the limit to whoever is leaning on it.
    """
    if not rate_limit.hit(f"client-error:{client_ip(request)}", "60/60"):
        return
    message = (err.message or "").strip() or "unknown front-end error"
    log.warning("client error: %s", message, extra={
        "event": "client_error",
        "err_source": err.source,
        "page_url": err.url,
        "stack": err.stack,
    })
    metrics.incr_client_errors()


@app.get(f"{API}/health")
def health():
    db = SessionLocal()
    try:
        db.execute(select(1))
        # Which migration this database is on. "Did the deploy actually migrate?"
        # is otherwise answered by reading logs on the box.
        return {"status": "ok", "schema": migrate.current(engine)}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"status": "degraded", "detail": str(exc)}, status_code=503)
    finally:
        db.close()


def terminal_upstream(node_id: str, internal_host: str) -> str | None:
    """Where this node connects to reach a lab's ttyd.

    For a container on this node, straight to it over the sandbox bridge, as it
    always has been. For one another node created, to that node's terminal
    forwarder — contract {edge}/ws/{internal_host} — so "which host holds this
    lab" is followed, not assumed. None when no edge is configured for that node,
    which the caller turns into a clear close rather than a silent hang. With one
    node (node_id "local") only the first branch is ever taken. See docs/adr-0001.
    """
    if node_id == settings.node_id:
        return f"ws://{internal_host}:{TERMINAL_PORT}/ws"
    edge = settings.node_terminal_edges.get(node_id)
    if not edge:
        return None
    return f"{edge.rstrip('/')}/ws/{internal_host}"


@app.websocket(f"{API}/terminal/{{session_id}}")
async def terminal(ws: WebSocket, session_id: int):
    """Authenticated proxy between the candidate's browser and ttyd.

    The sandbox publishes no host port. The only way in is through here, and
    only for the candidate who owns the attempt, while it is still running.
    """
    token = ws.cookies.get(settings.cookie_name)
    claims = decode_access_token(token) if token else None
    if not claims:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    db = SessionLocal()
    try:
        session = db.get(SandboxSession, session_id)
        if session is None or session.state != "ready" or not session.internal_host:
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        attempt = db.get(ExamAttempt, session.attempt_id)
        if attempt is None or str(attempt.user_id) != claims["sub"]:
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        if attempt.status.value != "in_progress" or attempt_svc.is_expired(attempt):
            await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        upstream_url = terminal_upstream(session.node_id, session.internal_host)
        if upstream_url is None:
            # The lab is on a node this one has no route to. Better a clear error
            # than a browser spinning on a connection that can never land.
            log.error("terminal: no edge configured for node %s",
                      session.node_id, extra={"session": session_id,
                                              "node": session.node_id})
            await ws.close(code=status.WS_1011_INTERNAL_ERROR)
            return
    finally:
        db.close()

    await ws.accept(subprotocol="tty")

    try:
        async with websockets.connect(
            upstream_url, subprotocols=["tty"], open_timeout=10, max_size=None
        ) as upstream:

            async def to_upstream():
                while True:
                    message = await ws.receive()
                    if message["type"] == "websocket.disconnect":
                        raise WebSocketDisconnect
                    data = message.get("bytes")
                    if data is None and message.get("text") is not None:
                        data = message["text"]
                    if data is not None:
                        await upstream.send(data)

            async def to_client():
                async for frame in upstream:
                    if isinstance(frame, bytes):
                        await ws.send_bytes(frame)
                    else:
                        await ws.send_text(frame)

            done, pending = await asyncio.wait(
                [asyncio.create_task(to_upstream()), asyncio.create_task(to_client())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except (WebSocketDisconnect, ConnectionError, OSError, asyncio.TimeoutError):
        pass
    except Exception:  # noqa: BLE001
        log.exception("terminal proxy failed for session %s", session_id)
    finally:
        try:
            await ws.close()
        except RuntimeError:
            pass
