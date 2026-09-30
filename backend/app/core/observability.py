"""One line of JSON per event, and an id that ties them together.

The question worth being able to answer on exam morning is "what happened to
this candidate at 10:42?". Until now that meant reading uvicorn's access log,
which says a path and a status and nothing about who, and correlating it by hand
with the worker's log, which says a job id and nothing about which request
created it.

So: every request gets an id, the id and the signed-in user travel with it
through context variables, and every log line carries both. The id also comes
back as `X-Request-ID`, which means an error a candidate reports can be quoted
straight into a search rather than described.

The format is JSON on stdout, which is what a container log is for. It is
slightly worse to read by eye than a sentence and far better to search, and the
places that would be read by eye — the worker's job lines — keep a readable
`message` field.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from contextvars import ContextVar

# Carried across the await points of one request, and inherited by anything it
# spawns. A plain global would be shared by every request the worker is handling.
request_id: ContextVar[str] = ContextVar("request_id", default="")
actor: ContextVar[str] = ContextVar("actor", default="")

# Fields logging puts on every record; anything else was passed by the caller
# and belongs in the output.
_STANDARD = {
    "args", "asctime", "created", "exc_info", "exc_text", "filename", "funcName",
    "levelname", "levelno", "lineno", "module", "msecs", "message", "msg", "name",
    "pathname", "process", "processName", "relativeCreated", "stack_info",
    "thread", "threadName", "taskName",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
                  + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id.get():
            payload["request_id"] = request_id.get()
        if actor.get():
            payload["actor"] = actor.get()
        for key, value in record.__dict__.items():
            if key not in _STANDARD and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        # default=str so a datetime or an ORM object in an extra never turns a
        # log line into an exception of its own.
        return json.dumps(payload, default=str)


def setup(level: str = "INFO") -> None:
    """Point every logger at one JSON handler, including uvicorn's.

    uvicorn installs its own handlers when it starts, so this runs after and
    replaces them. Its access log is turned off rather than reformatted: the
    middleware emits a richer line for the same request, and two lines per
    request is how a log stops being read.
    """
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    for name in ("uvicorn", "uvicorn.error", "alembic", "alembic.runtime.migration"):
        logger = logging.getLogger(name)
        logger.handlers = [handler]
        logger.propagate = False
    access = logging.getLogger("uvicorn.access")
    access.handlers = []
    access.propagate = False


def new_request_id(supplied: str | None = None) -> str:
    """Use the caller's id when it looks like one, otherwise make one.

    Accepting a header means a reverse proxy or a load balancer can set it and
    the whole hop is one id. It is bounded and filtered because it ends up in
    log lines: an unchecked header is a way to write newlines into them.
    """
    if supplied:
        cleaned = "".join(c for c in supplied if c.isalnum() or c in "-_")[:64]
        if len(cleaned) >= 8:
            return cleaned
    return uuid.uuid4().hex[:16]
