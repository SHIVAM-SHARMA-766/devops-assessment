"""Execution worker.

The only process with access to the Docker socket. It drains the job queue,
runs candidate code and starts terminal sandboxes, and sweeps expired attempts.
Run several of these if one cannot keep up; the queue is the coordination point.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.config import settings
from app.core.languages import RUNTIMES as LANGUAGES
from app.core.security import derive_flag
from app.db import SessionLocal
from app.models import (
    AttemptStatus,
    CandidateAnswer,
    Exam,
    ExamAttempt,
    ExecutionJob,
    ExecutionResult,
    JobKind,
    JobStatus,
    Question,
    SandboxSession,
    UploadedFile,
)
from app.services import attempts as attempt_svc
from app.services.evaluation import evaluate, languages_for
from app.services import queue, sandbox, uploads

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("worker")

# Runtime details live in app.core.languages so the API can validate against
# the same list rather than a copy that drifts.
RUNTIMES = {
    key: {"image": r.image, "file": r.filename, "cmd": r.command,
          "memory_mb": r.memory_mb, "extra_seconds": r.extra_seconds}
    for key, r in LANGUAGES.items()
}

SUPPORTED_LANGUAGES = sorted(RUNTIMES)

_running = True


def _stop(*_):
    global _running
    _running = False
    log.info("shutdown requested, finishing current job")


def normalise_output(text: str) -> str:
    """Trailing whitespace should not fail an otherwise correct answer."""
    return "\n".join(line.rstrip() for line in (text or "").strip().splitlines())


def run_tests(question: Question, code: str, language: str, hidden: bool) -> dict:
    runtime = RUNTIMES.get(language)
    if runtime is None:
        return {"error": f"unsupported language {language}", "tests": [],
                "passed": 0, "total": 0, "stdout": "", "stderr": "", "exit_code": -1,
                "duration_ms": 0, "timed_out": False}

    cases = [t for t in question.test_cases if hidden or not t.is_hidden]
    if not cases:
        cases = list(question.test_cases)

    # Compiled languages pay a fixed startup cost that has nothing to do with
    # how hard the question is, so it is added rather than eaten from the budget.
    timeout = (question.time_limit_seconds or settings.run_timeout_seconds) \
        + runtime.get("extra_seconds", 0)

    results, passed, last = [], 0, None
    for case in cases:
        out = sandbox.run_code(
            image=runtime["image"],
            command=runtime["cmd"],
            files={runtime["file"]: code, "stdin.txt": case.stdin},
            timeout=timeout,
            memory_mb=runtime.get("memory_mb"),
        )
        last = out
        ok = (not out.timed_out and out.exit_code == 0
              and normalise_output(out.stdout) == normalise_output(case.expected_stdout))
        passed += 1 if ok else 0
        entry = {
            "name": case.name, "passed": ok, "weight": case.weight,
            "hidden": case.is_hidden, "timed_out": out.timed_out,
            "exit_code": out.exit_code, "duration_ms": out.duration_ms,
        }
        if not case.is_hidden:
            # A hidden case never leaks its input, expectation, or the output
            # the candidate's code produced for it.
            entry |= {"stdin": case.stdin, "expected": case.expected_stdout,
                      "actual": out.stdout, "stderr": out.stderr}
        results.append(entry)

    return {
        "tests": results, "passed": passed, "total": len(cases),
        "stdout": last.stdout if last else "", "stderr": last.stderr if last else "",
        "exit_code": last.exit_code if last else -1,
        "duration_ms": sum(r["duration_ms"] for r in results),
        "timed_out": any(r["timed_out"] for r in results),
    }


def handle_run(db, job: ExecutionJob) -> ExecutionResult:
    question = db.get(Question, job.question_id)
    outcome = run_tests(question, job.payload.get("code", ""),
                        job.payload.get("language") or languages_for(question)[0],
                        hidden=False)
    return ExecutionResult(
        job_id=job.id, stdout=outcome["stdout"], stderr=outcome["stderr"],
        exit_code=outcome["exit_code"], duration_ms=outcome["duration_ms"],
        timed_out=outcome["timed_out"], passed_count=outcome["passed"],
        total_count=outcome["total"], detail={"tests": outcome["tests"]},
    )


def handle_grade(db, job: ExecutionJob) -> ExecutionResult:
    question = db.get(Question, job.question_id)
    outcome = run_tests(question, job.payload.get("code", ""),
                        job.payload.get("language") or languages_for(question)[0],
                        hidden=True)

    # Write the outcome back onto the answer and re-score the attempt. Without
    # this the tests run and the candidate still gets zero.
    answer = db.scalar(
        select(CandidateAnswer).where(
            CandidateAnswer.attempt_id == job.attempt_id,
            CandidateAnswer.question_id == job.question_id,
        )
    )
    if answer is not None:
        summary = [
            {k: v for k, v in t.items() if k in ("name", "passed", "weight", "hidden")}
            for t in outcome["tests"]
        ]
        answer.detail = {**(answer.detail or {}), "test_results": summary}
        attempt_row = db.get(ExamAttempt, job.attempt_id)
        exam_row = db.get(Exam, attempt_row.exam_id) if attempt_row else None
        result = evaluate(question, attempt_svc.eval_payload(answer),
                          answer.max_score, job.attempt_id,
                          negative=exam_row.negative_marking if exam_row else True)
        answer.auto_score = result.score
        answer.is_correct = result.is_correct
        answer.detail = {**answer.detail, **result.detail}
        answer.evaluated_at = datetime.now(timezone.utc)
        if not answer.reviews:
            answer.final_score = result.score
        db.flush()
        attempt = db.get(ExamAttempt, job.attempt_id)
        if attempt is not None:
            attempt_svc.recalculate_total(db, attempt)
        db.commit()

    return ExecutionResult(
        job_id=job.id, stdout="", stderr="", exit_code=outcome["exit_code"],
        duration_ms=outcome["duration_ms"], timed_out=outcome["timed_out"],
        passed_count=outcome["passed"], total_count=outcome["total"],
        detail={"tests": [{k: v for k, v in t.items() if k in
                           ("name", "passed", "weight", "hidden")} for t in outcome["tests"]]},
    )


def handle_sandbox(db, job: ExecutionJob) -> None:
    session = db.get(SandboxSession, job.payload["session_id"])
    if session is None:
        raise RuntimeError("sandbox session vanished")
    question = db.get(Question, job.question_id)
    env = question.environment

    if env is None:
        session.state, session.error = "failed", "no environment configured"
        db.commit()
        return
    if not sandbox.ensure_image(env.image):
        session.state, session.error = "failed", f"image {env.image} is not present on the host"
        db.commit()
        return

    flag = derive_flag(job.attempt_id, job.question_id)
    try:
        container_id = sandbox.start_terminal(
            name=session.container_name, image=env.image, flag=flag,
            memory_mb=env.memory_mb, cpus=env.cpu_limit,
            network_enabled=env.network_enabled,
        )
        session.container_id = container_id
        session.internal_host = session.container_name
        # Ready means "a candidate can use it", not "docker accepted the run".
        if not sandbox.wait_ready(session.container_name, env.boot_timeout_seconds):
            session.state, session.error = "failed", "the machine did not finish starting"
            db.commit()
            return
        session.state = "ready"
        session.error = None
        session.last_seen_at = datetime.now(timezone.utc)
    except Exception as exc:  # noqa: BLE001 - surface any docker failure to the UI
        session.state, session.error = "failed", str(exc)[:500]
    db.commit()


def process(job_id: int) -> None:
    db = SessionLocal()
    try:
        job = db.get(ExecutionJob, job_id)
        if job is None or job.status is not JobStatus.QUEUED:
            return
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        db.commit()

        try:
            if job.kind is JobKind.RUN:
                db.add(handle_run(db, job))
            elif job.kind is JobKind.GRADE:
                db.add(handle_grade(db, job))
            elif job.kind in (JobKind.SANDBOX_START, JobKind.SANDBOX_RESET):
                handle_sandbox(db, job)
            job.status = JobStatus.DONE
        except Exception as exc:  # noqa: BLE001
            log.exception("job %s failed", job_id)
            job.status = JobStatus.FAILED
            job.error = str(exc)[:1000]

        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


def sweep_uploads(db) -> None:
    """Drop documents nobody finished attaching, and files nothing points at.

    A candidate who uploads a CV and then abandons the form leaves bytes on a
    volume with no row that will ever claim them, and deleting an exam takes
    its rows without taking its files. Neither is dangerous, but both are
    somebody's personal data sitting somewhere indefinitely.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=6)
    stale = db.scalars(
        select(UploadedFile).where(UploadedFile.claimed.is_(False),
                                   UploadedFile.created_at < cutoff)
    ).all()
    for record in stale:
        uploads.remove(record.stored_name)
        db.delete(record)
    if stale:
        db.commit()
        log.info("removed %s unclaimed upload(s)", len(stale))

    # Files with no row at all: the row went with its exam, the bytes did not.
    known = {name for (name,) in db.execute(select(UploadedFile.stored_name)).all()}
    orphans = 0
    for path in uploads.root().iterdir():
        if path.is_file() and path.name not in known:
            path.unlink(missing_ok=True)
            orphans += 1
    if orphans:
        log.info("removed %s orphaned upload file(s)", orphans)


def sweep() -> None:
    """Expire overdue attempts and remove sandboxes for finished attempts."""
    db = SessionLocal()
    try:
        try:
            sweep_uploads(db)
        except Exception:  # noqa: BLE001 - never let tidying stop the worker
            log.exception("upload sweep failed")
            db.rollback()
        closed = attempt_svc.expire_overdue(db)
        if closed:
            log.info("expired %s attempt(s)", closed)

        live_ids = {
            a.id for a in db.scalars(
                select(ExamAttempt).where(ExamAttempt.status == AttemptStatus.IN_PROGRESS)
            ).all()
        }
        active_names = {
            s.container_name for s in db.scalars(select(SandboxSession)).all()
            if s.attempt_id in live_ids
        }
        removed = sandbox.reap_idle(active_names)
        if removed:
            log.info("reaped %s sandbox container(s)", removed)
    except Exception:
        log.exception("sweep failed")
    finally:
        db.close()


def drain(lane: str) -> None:
    """Consume one lane until the worker is told to stop."""
    while _running:
        try:
            job_id = queue.dequeue(timeout=3, lane=lane)
            if job_id is not None:
                process(job_id)
        except Exception:
            log.exception("worker loop error on lane %s", lane)
            time.sleep(2)


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log.info("worker started")

    # Sandbox starts get their own consumer. They are docker API calls that
    # finish in a fraction of a second, and making one queue behind a Java
    # compile is why opening a terminal could sit on "connecting" for half a
    # minute while three other people submitted code.
    threading.Thread(target=drain, args=("sandbox",), daemon=True,
                     name="sandbox-lane").start()

    last_sweep = 0.0
    while _running:
        try:
            job_id = queue.dequeue(timeout=3)
            if job_id is not None:
                process(job_id)
            if time.time() - last_sweep > 10:
                sweep()
                last_sweep = time.time()
        except Exception:
            log.exception("worker loop error")
            time.sleep(2)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
