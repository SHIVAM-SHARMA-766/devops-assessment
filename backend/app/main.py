from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import websockets
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api import (admin_bank, admin_exams, admin_forms, admin_results, admin_rows,
                     auth, candidate,
                     execution, public)
from app.config import settings
from app.core.security import decode_access_token, hash_password
from app.db import Base, SessionLocal, engine
from app.models import ExamAttempt, Role, SandboxSession, User
from app.services import attempts as attempt_svc

log = logging.getLogger("app")
TERMINAL_PORT = 7681


# Any stable arbitrary number; it only has to be the same in every worker.
BOOTSTRAP_LOCK = 8_140_233


# Additive schema patches. create_all() creates missing TABLES but never alters
# an existing one, so a new column on a deployed table would silently not exist.
# This is a stopgap and says so: Alembic is the real answer, and is the first
# thing to add before this is deployed a second time. Every statement here is
# additive and idempotent, so it can never destroy data.
COLUMN_PATCHES = [
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS registration_open BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS registration_code VARCHAR(64)",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS hint TEXT",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_rating INTEGER",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_comment TEXT",
    "ALTER TABLE exam_attempts ADD COLUMN IF NOT EXISTS feedback_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS candidate_id VARCHAR(32)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_candidate_id ON users (candidate_id)",
    "ALTER TABLE exam_candidates ADD COLUMN IF NOT EXISTS acknowledged_at TIMESTAMPTZ",
    "ALTER TABLE exam_candidates ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_exams_registration_code "
    "ON exams (registration_code)",
    # module is replaced by tags. The column is left in place and made
    # nullable rather than dropped, so an existing deployment keeps its data
    # while the application stops writing to it.
    "ALTER TABLE questions ALTER COLUMN module DROP NOT NULL",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS pool_counts JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS allowed_languages JSONB "
    "NOT NULL DEFAULT '[]'::jsonb",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS starters JSONB "
    "NOT NULL DEFAULT '{}'::jsonb",
    # Levels renamed to read the way people describe them out loud. The column
    # has to be widened first: SQLAlchemy sizes a non-native Enum to its longest
    # member, and "ADVANCED" does not fit the six characters "MEDIUM" needed.
    "ALTER TABLE questions ALTER COLUMN difficulty TYPE VARCHAR(16)",
    "UPDATE questions SET difficulty = 'BASIC' WHERE difficulty = 'EASY'",
    "UPDATE questions SET difficulty = 'ADVANCED' WHERE difficulty = 'HARD'",
    # Exam codes are matched case-insensitively by folding both sides to upper
    # case, which only works if what is stored is already folded.
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS negative_marking BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS form_id INTEGER",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS freshness_exams INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE exams ADD COLUMN IF NOT EXISTS skip_retaker_seen BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE exam_questions ADD COLUMN IF NOT EXISTS row_id INTEGER",
    # Tags are filtered by containment. As plain json that operator does not
    # exist in Postgres and the bank's tag filter answered every request with
    # a 500; as jsonb it is native and indexable.
    "ALTER TABLE questions ALTER COLUMN tags TYPE JSONB USING tags::jsonb",
    "CREATE INDEX IF NOT EXISTS ix_questions_tags ON questions USING gin (tags)",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS negative_percent DOUBLE PRECISION",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS expected_time_minutes INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS explanation TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS snippet TEXT",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS ignore_trailing_slash BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS max_answer_length INTEGER",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS review_unmatched BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS shuffle_options BOOLEAN NOT NULL DEFAULT TRUE",
    "ALTER TABLE questions ADD COLUMN IF NOT EXISTS pin_last_option BOOLEAN NOT NULL DEFAULT FALSE",
    "UPDATE exams SET registration_code = UPPER(registration_code) "
    "WHERE registration_code IS NOT NULL AND registration_code <> UPPER(registration_code)",
]


def patch_schema(engine_) -> None:
    """Apply each patch in its own transaction.

    One statement failing must not abort the ones after it: Postgres aborts the
    whole transaction on error, so a single bad patch used to silently skip
    every later one. Each runs alone, and a failure is logged loudly rather than
    taking the application down.
    """
    for statement in COLUMN_PATCHES:
        try:
            with engine_.begin() as conn:
                conn.execute(text(statement))
        except Exception as exc:  # noqa: BLE001
            log.error("schema patch failed: %s -- %s", statement, exc)


def bootstrap() -> None:
    """Create tables and ensure exactly one bootstrap administrator exists.

    Serialised with a Postgres advisory lock: uvicorn starts several workers
    and they would otherwise race to CREATE TYPE, which fails noisily.
    """
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:key)"), {"key": BOOTSTRAP_LOCK})
        try:
            Base.metadata.create_all(bind=conn)
            conn.commit()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": BOOTSTRAP_LOCK})
            conn.commit()

    # After create_all and outside its transaction, so a failing patch cannot
    # roll back the schema that was just created.
    patch_schema(engine)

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
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(public.router, prefix=API)
app.include_router(admin_bank.router, prefix=API)
app.include_router(admin_exams.router, prefix=API)
app.include_router(admin_forms.router, prefix=API)
app.include_router(admin_rows.router, prefix=API)
app.include_router(admin_results.router, prefix=API)
app.include_router(candidate.router, prefix=API)
app.include_router(execution.router, prefix=API)


@app.get(f"{API}/health")
def health():
    db = SessionLocal()
    try:
        db.execute(select(1))
        return {"status": "ok"}
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"status": "degraded", "detail": str(exc)}, status_code=503)
    finally:
        db.close()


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
        upstream_url = f"ws://{session.internal_host}:{TERMINAL_PORT}/ws"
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
