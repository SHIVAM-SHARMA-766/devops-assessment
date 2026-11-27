"""A /metrics endpoint in Prometheus text format, built from shared state.

No client library and no multiprocess registry. Every value is read from
Postgres or Valkey at the moment of the scrape, so the numbers are the same
whichever API worker answers, and they do not depend on in-process counters that
a second uvicorn worker or the separate background worker would each hold their
own copy of. The library's multiprocess mode exists to paper over exactly that
split; reading shared state sidesteps it.

The signals are the ones this platform is actually paced by: how deep each work
lane is, how many candidates are waiting for a lab machine, the capacity cap
they are waiting against, the unfinished-job backlog, and how many people are
sitting an exam right now. The one number the API cannot see for itself — how
many lab containers are live, which only the Docker-connected worker knows — the
worker publishes to Valkey on its sweep, and this reads back.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (AttemptStatus, Exam, ExamAttempt, ExamStatus,
                        ExecutionJob, JobStatus, SandboxSession)
from app.services import queue

# Where the worker leaves its live lab-container count for the API to read. The
# key carries a TTL so a worker that has died does not leave its last number
# standing as though it were still true.
SANDBOX_ACTIVE_KEY = "assessment:metrics:sandbox_active"
SANDBOX_ACTIVE_TTL = 30

# Front-end errors a browser reported. A running total in Valkey rather than a
# per-process counter, so it is the same whichever API worker answers the scrape
# and the number a browser just bumped is the number Prometheus reads. No TTL:
# it is a cumulative counter, and a Valkey flush resetting it to zero is a
# counter reset Prometheus already understands.
CLIENT_ERRORS_KEY = "assessment:metrics:client_errors_total"


def publish_sandbox_active(count: int) -> None:
    """Called by the worker (the only process that can see Docker) each sweep."""
    try:
        queue.client().set(SANDBOX_ACTIVE_KEY, int(count), ex=SANDBOX_ACTIVE_TTL)
    except Exception:
        # Metrics must never be the reason a sweep fails.
        pass


def _read_sandbox_active() -> int | None:
    try:
        raw = queue.client().get(SANDBOX_ACTIVE_KEY)
        return int(raw) if raw is not None else None
    except Exception:
        return None


# Spare lab containers booted ahead of demand, waiting to be claimed. Same
# publish-from-the-worker, read-from-the-API shape as the active count, and the
# same TTL so a dead worker's last number does not linger.
SANDBOX_WARM_KEY = "assessment:metrics:sandbox_warm"
SANDBOX_WARM_TTL = 30


def publish_sandbox_warm(count: int) -> None:
    try:
        queue.client().set(SANDBOX_WARM_KEY, int(count), ex=SANDBOX_WARM_TTL)
    except Exception:
        pass


def _read_sandbox_warm() -> int | None:
    try:
        raw = queue.client().get(SANDBOX_WARM_KEY)
        return int(raw) if raw is not None else None
    except Exception:
        return None


def incr_client_errors(n: int = 1) -> None:
    """Called by the client-error endpoint when a browser reports one."""
    try:
        queue.client().incrby(CLIENT_ERRORS_KEY, n)
    except Exception:
        # A dropped count must never turn one browser error into two.
        pass


def _read_client_errors() -> int:
    try:
        raw = queue.client().get(CLIENT_ERRORS_KEY)
        return int(raw) if raw is not None else 0
    except Exception:
        return 0


def render(db: Session) -> str:
    out: list[str] = []

    def metric(name: str, typ: str, help_: str, samples) -> None:
        out.append(f"# HELP {name} {help_}")
        out.append(f"# TYPE {name} {typ}")
        for labels, value in samples:
            if labels:
                lbl = ",".join(f'{k}="{v}"' for k, v in labels.items())
                out.append(f"{name}{{{lbl}}} {value}")
            else:
                out.append(f"{name} {value}")

    # Work lanes (Valkey). The sandbox lane backing up means lab starts are
    # arriving faster than they finish; the default lane means grading is.
    metric("assessment_queue_depth", "gauge",
           "Jobs waiting in each worker lane.",
           [({"lane": lane}, queue.depth(lane)) for lane in ("default", "sandbox")])

    # Candidates held by the capacity cap. This is the backpressure made visible:
    # non-zero means the host is full and people are waiting for a machine.
    queued = db.scalar(
        select(func.count()).select_from(SandboxSession)
        .where(SandboxSession.state == "queued")) or 0
    metric("assessment_sandbox_queued", "gauge",
           "Candidates whose lab is waiting for a free machine.",
           [(None, queued)])

    metric("assessment_sandbox_capacity", "gauge",
           "Maximum concurrent lab containers allowed (0 means unlimited).",
           [(None, settings.sandbox_max_concurrent)])

    active = _read_sandbox_active()
    if active is not None:
        metric("assessment_sandbox_active", "gauge",
               "Lab containers alive now (live + warm), as last reported by the worker.",
               [(None, active)])

    warm = _read_sandbox_warm()
    if warm is not None:
        metric("assessment_sandbox_warm", "gauge",
               "Spare lab containers booted and waiting in the pool.",
               [(None, warm)])

    # Unfinished jobs only. Finished rows accumulate and would make a gauge
    # climb forever; what matters live is the backlog that has not cleared.
    rows = db.execute(
        select(ExecutionJob.status, func.count())
        .where(ExecutionJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
        .group_by(ExecutionJob.status)).all()
    counts = {status: count for status, count in rows}
    metric("assessment_jobs", "gauge",
           "Execution jobs not yet finished, by status.",
           [({"status": st.value}, counts.get(st, 0))
            for st in (JobStatus.QUEUED, JobStatus.RUNNING)])

    in_progress = db.scalar(
        select(func.count()).select_from(ExamAttempt)
        .where(ExamAttempt.status == AttemptStatus.IN_PROGRESS)) or 0
    metric("assessment_attempts_in_progress", "gauge",
           "Candidates sitting an exam right now.",
           [(None, in_progress)])

    live = db.scalar(
        select(func.count()).select_from(Exam)
        .where(Exam.status == ExamStatus.LIVE)) or 0
    metric("assessment_exams_live", "gauge",
           "Exams currently open.",
           [(None, live)])

    # Front-end errors. A gentle slope is the background rate of odd browsers;
    # a step is a release that broke a page for everyone on it. rate() on this
    # is what the dashboard watches.
    metric("assessment_client_errors_total", "counter",
           "Front-end errors reported by browsers since the counter last reset.",
           [(None, _read_client_errors())])

    metric("assessment_up", "gauge", "1 while the API is answering scrapes.",
           [(None, 1)])

    return "\n".join(out) + "\n"
