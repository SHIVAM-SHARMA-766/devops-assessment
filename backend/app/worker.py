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
from app.core import metrics, observability
from app.core.security import derive_flag
from app.db import SessionLocal
from app.models import (
    AttemptStatus,
    CandidateAnswer,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamStatus,
    ExecutionJob,
    ExecutionResult,
    JobKind,
    JobStatus,
    Question,
    QuestionEnvironment,
    SandboxSession,
    UploadedFile,
)
from app.services import attempts as attempt_svc
from app.services.evaluation import evaluate, languages_for
from app.services import queue, sandbox, uploads

observability.setup(settings.log_level)
log = logging.getLogger("worker")

# Runtime details live in app.core.languages so the API can validate against
# the same list rather than a copy that drifts.
RUNTIMES = {
    key: {"image": r.image, "file": r.filename, "cmd": r.command,
          "compile": r.compile_command, "run": r.run_command,
          "memory_mb": r.memory_mb, "compile_seconds": r.compile_seconds,
          "startup_seconds": r.startup_seconds}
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


NUMERIC_EPSILON = 1e-6


def _numbers_match(expected: str, actual: str) -> bool:
    """Token by token, with anything numeric compared as a number.

    A question whose answer is 0.1 + 0.2 should not turn on whether the
    candidate's runtime prints 0.30000000000000004.
    """
    want, got = expected.split(), actual.split()
    if len(want) != len(got):
        return False
    for a, b in zip(want, got):
        try:
            if abs(float(a) - float(b)) > NUMERIC_EPSILON:
                return False
        except ValueError:
            if a != b:
                return False
    return True


def run_checker(question: Question, case, actual: str, timeout: int) -> bool:
    """Ask the author's own script whether the output is right.

    Runs in the same locked-down sandbox as candidate code — the script is
    admin-authored, but an admin account is exactly what gets taken over, and
    there is no reason for it to run anywhere with more than it needs.
    """
    runtime = RUNTIMES["python"]
    out = sandbox.run_code(
        image=runtime["image"],
        command="python3 checker.py input.txt expected.txt actual.txt",
        files={
            "checker.py": question.checker_code or "",
            "input.txt": case.stdin,
            "expected.txt": case.expected_stdout,
            "actual.txt": actual,
        },
        timeout=timeout,
        memory_mb=runtime.get("memory_mb"),
    )
    return out.exit_code == 0 and not out.timed_out


def output_matches(question: Question, case, actual: str, timeout: int) -> bool:
    """Whether this run's stdout counts as the expected output."""
    mode = getattr(question, "compare_mode", "trim") or "trim"
    if mode == "checker":
        return run_checker(question, case, actual, timeout)
    if mode == "exact":
        return actual == case.expected_stdout
    if mode == "tokens":
        return actual.split() == case.expected_stdout.split()
    if mode == "numeric":
        return _numbers_match(case.expected_stdout, actual)
    return normalise_output(actual) == normalise_output(case.expected_stdout)


def time_budget(question: Question, language: str, runtime: dict) -> int:
    """Seconds one test case may take, before the sandbox's own safety margin.

    The base limit is the question's; the multiplier is the author's allowance
    for a slower runtime, so the same problem stays solvable in Java without
    making the Python limit generous enough to pass a bad algorithm.

    Building is no longer in here. It happens once per submission and has its
    own allowance, so a Java case is no longer given twenty seconds it does not
    need in order to cover a `javac` that has already run.
    """
    if question.time_limit_ms:
        base = question.time_limit_ms / 1000
    elif question.time_limit_seconds:
        base = float(question.time_limit_seconds)
    else:
        base = float(settings.run_timeout_seconds)

    multiplier = float((question.language_multipliers or {}).get(language, 1.0) or 1.0)
    # Starting a runtime is a fixed cost per case — the JVM is most of a second
    # before a line of the candidate's code runs — so it is added rather than
    # taken out of the time they have to solve the problem.
    return max(1, int(round(base * multiplier)) + runtime.get("startup_seconds", 0))


def run_tests(question: Question, code: str, language: str, hidden: bool,
              reveal: bool = False) -> dict:
    runtime = RUNTIMES.get(language)
    if runtime is None:
        return {"error": f"unsupported language {language}", "tests": [],
                "passed": 0, "total": 0, "stdout": "", "stderr": "", "exit_code": -1,
                "duration_ms": 0, "timed_out": False}

    cases = [t for t in question.test_cases if hidden or not t.is_hidden]
    if not cases:
        cases = list(question.test_cases)

    timeout = time_budget(question, language, runtime)

    # One container for the whole submission: built once, then every case in
    # turn. Java used to pay for `javac` on each case, which was four seconds a
    # case and none of it the candidate's code.
    batch = sandbox.run_batch(
        image=runtime["image"],
        compile_command=runtime.get("compile"),
        run_command=runtime["run"],
        files={runtime["file"]: code},
        inputs=[case.stdin for case in cases],
        timeout=timeout,
        compile_timeout=runtime.get("compile_seconds") or 30,
        memory_mb=question.memory_mb or runtime.get("memory_mb"),
    )

    results, passed, last = [], 0, None
    for case, out in zip(cases, batch.runs):
        last = out
        ok = (not out.timed_out and out.exit_code == 0
              and output_matches(question, case, out.stdout, timeout))
        passed += 1 if ok else 0
        entry = {
            "name": case.name, "passed": ok, "weight": case.weight,
            "hidden": case.is_hidden, "timed_out": out.timed_out,
            "exit_code": out.exit_code, "duration_ms": out.duration_ms,
        }
        if reveal or not case.is_hidden:
            # A hidden case never leaks its input, expectation, or the output
            # the candidate's code produced for it — unless the author is the
            # one asking, which is the whole point of checking a reference.
            entry |= {"stdin": case.stdin, "expected": case.expected_stdout,
                      "actual": out.stdout, "stderr": out.stderr}
        results.append(entry)

    outcome = {
        "tests": results, "passed": passed, "total": len(cases),
        "stdout": last.stdout if last else "", "stderr": last.stderr if last else "",
        "exit_code": last.exit_code if last else -1,
        # What the grading actually cost, build included — the number an
        # invigilator watching a queue wants, not the sum of the cases.
        "duration_ms": batch.duration_ms,
        "timed_out": any(r["timed_out"] for r in results),
    }
    if not batch.compiled:
        # Say it once, plainly, rather than leaving the same compiler error
        # repeated against every case as the only explanation.
        outcome["error"] = "the submission did not build"
        outcome["stderr"] = batch.compile_stderr
    return outcome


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


def handle_verify(db, job: ExecutionJob) -> ExecutionResult:
    """Run the author's own solution against every test.

    A reference solution that does not pass is the cheapest way to catch a
    wrong expected output, a limit that is too tight for the language, or a
    test with no input — all of which otherwise surface as a candidate's
    unexplained zero on exam day.
    """
    question = db.get(Question, job.question_id)
    language = job.payload.get("language") or question.reference_language \
        or languages_for(question)[0]
    outcome = run_tests(question, question.reference_solution or "", language,
                        hidden=True, reveal=True)
    return ExecutionResult(
        job_id=job.id, stdout=outcome["stdout"], stderr=outcome["stderr"],
        exit_code=outcome["exit_code"], duration_ms=outcome["duration_ms"],
        timed_out=outcome["timed_out"], passed_count=outcome["passed"],
        total_count=outcome["total"],
        detail={"tests": outcome["tests"], "language": language},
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

    # A warm container of this image, if the pool holds one, is handed over
    # rather than booted. Claiming is net-zero on the container count — a warm
    # machine was already counted against the cap when it was warmed — so it
    # needs no backpressure and skips the cold-start wait entirely. Only a fresh
    # start claims from the pool; a reset reuses the candidate's own machine.
    # (One sandbox-lane consumer serialises these claims today; a second worker
    # node would need a lock on the warm name before the exec below.)
    claimed = False
    if settings.sandbox_warm_pool and job.kind is JobKind.SANDBOX_START:
        profile = sandbox.warm_profile(
            image=env.image, memory_mb=env.memory_mb, cpus=env.cpu_limit,
            network_enabled=env.network_enabled)
        for warm in sandbox.list_warm(profile):
            if sandbox.claim_warm(warm.name, live_name=session.container_name,
                                  flag=flag, setup=env.setup_script):
                session.container_id = warm.id
                claimed = True
                log.info("sandbox start served from warm pool",
                         extra={"session": session.id, "image": env.image})
                break

    if not claimed:
        # Cold start. This one adds a container, so the cap applies: a full host
        # holds the next candidate in a queue, showing "queued", rather than
        # starting another and risking an OOM. The job goes to the back of the
        # lane and tries again once the reaper or a finished attempt frees room.
        cap = settings.sandbox_max_concurrent
        if (cap and job.kind is JobKind.SANDBOX_START
                and sandbox.active_sandbox_count() >= cap):
            if session.state != "queued":
                session.state, session.error = "queued", None
                db.commit()
                log.info("sandbox start queued: at capacity %s", cap,
                         extra={"session": session.id, "cap": cap})
            # A breath so a lane full of waiting starts does not spin a core.
            time.sleep(1)
            queue.enqueue(job.id, lane="sandbox")
            return
        try:
            session.container_id = sandbox.start_terminal(
                name=session.container_name, image=env.image, flag=flag,
                memory_mb=env.memory_mb, cpus=env.cpu_limit,
                network_enabled=env.network_enabled,
                setup=env.setup_script,
            )
        except Exception as exc:  # noqa: BLE001 - surface any docker failure
            session.state, session.error = "failed", str(exc)[:500]
            db.commit()
            return

    session.internal_host = session.container_name
    # Stamp the node that holds this container, so the terminal proxy knows where
    # to reach it. This worker made it, so it is this worker's node. See
    # docs/adr-0001; "local" is the single-node default.
    session.node_id = settings.node_id
    try:
        # Ready means "a candidate can use it", not "docker accepted the run":
        # the entrypoint still plants the flag and runs setup before ttyd. For a
        # warm claim that work starts the moment the claim lands, so the wait is
        # only what remains of it.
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
    # The id the request that queued this job carried, so the worker's lines and
    # the API's lines about the same candidate answer the same search.
    token = observability.request_id.set(f"job-{job_id}")
    started = time.monotonic()
    try:
        job = db.get(ExecutionJob, job_id)
        if job is None or job.status is not JobStatus.QUEUED:
            return
        job.status = JobStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        db.commit()
        observability.actor.set(f"attempt#{job.attempt_id}" if job.attempt_id else "")

        try:
            if job.kind is JobKind.RUN:
                db.add(handle_run(db, job))
            elif job.kind is JobKind.GRADE:
                db.add(handle_grade(db, job))
            elif job.kind is JobKind.VERIFY:
                db.add(handle_verify(db, job))
            elif job.kind in (JobKind.SANDBOX_START, JobKind.SANDBOX_RESET):
                handle_sandbox(db, job)
            job.status = JobStatus.DONE
        except Exception as exc:  # noqa: BLE001
            log.exception("job %s failed", job_id)
            job.status = JobStatus.FAILED
            job.error = str(exc)[:1000]

        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        log.info("job %s %s", job_id, job.status.value,
                 extra={"job": job_id, "kind": job.kind.value,
                        "job_status": job.status.value,
                        "question_id": job.question_id,
                        "duration_ms": int((time.monotonic() - started) * 1000)})
    finally:
        db.close()
        observability.request_id.reset(token)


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
    # Files only, and only this directory: question pictures live in one of
    # their own below it and are not this sweep's business.
    for path in uploads.root().iterdir():
        if path.is_file() and path.name not in known:
            path.unlink(missing_ok=True)
            orphans += 1
    if orphans:
        log.info("removed %s orphaned upload file(s)", orphans)


def manage_warm_pool(db) -> None:
    """Keep a few lab containers booted ahead of demand, and only the right ones.

    "Right" means the image and limits a live exam actually uses: warming a pool
    for an image no exam is running would just burn memory. When the pool is off
    (sandbox_warm_pool = 0) or no live exam uses labs, the desired set is empty
    and every warm container is pruned — so turning it off cleans up after
    itself.

    Warming yields to real work on two fronts: it never pushes warm + live past
    the capacity cap (so the pool cannot cause the OOM the cap exists to prevent),
    and it creates only a few per sweep (so a cold start never waits behind a
    burst of pool warming).
    """
    target = settings.sandbox_warm_pool
    desired: dict[str, tuple] = {}
    if target > 0:
        rows = db.execute(
            select(QuestionEnvironment.image, QuestionEnvironment.memory_mb,
                   QuestionEnvironment.cpu_limit, QuestionEnvironment.network_enabled)
            .join(Question, Question.environment_id == QuestionEnvironment.id)
            .join(ExamQuestion, ExamQuestion.question_id == Question.id)
            .join(Exam, Exam.id == ExamQuestion.exam_id)
            .where(Exam.status == ExamStatus.LIVE)
            .distinct()
        ).all()
        for image, mem, cpu, net in rows:
            key = sandbox.warm_profile(image=image, memory_mb=mem, cpus=cpu,
                                       network_enabled=net)
            desired[key] = (image, mem, cpu, net)

    by_profile: dict[str, list] = {}
    for c in sandbox.list_warm():
        by_profile.setdefault(c.labels.get("lab_profile", ""), []).append(c)

    # Prune: drop warm containers for a profile no live exam wants, and any
    # beyond the target for a profile it does.
    for profile, containers in by_profile.items():
        keep = target if profile in desired else 0
        for c in containers[keep:]:
            sandbox.destroy(c.name)

    # Top up toward the target, within the cap's headroom and a per-sweep budget.
    created, budget = 0, 5
    cap = settings.sandbox_max_concurrent
    for profile, (image, mem, cpu, net) in desired.items():
        have = min(len(by_profile.get(profile, [])), target)
        if not sandbox.ensure_image(image):
            continue
        while have < target and created < budget:
            if cap and sandbox.active_sandbox_count() >= cap:
                return  # host is full; live work has it
            sandbox.start_warm(image=image, memory_mb=mem, cpus=cpu,
                               network_enabled=net)
            have += 1
            created += 1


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

        # Keep the warm pool topped up and trimmed to what live exams need.
        try:
            manage_warm_pool(db)
        except Exception:  # noqa: BLE001 - the pool is an optimisation, never load-bearing
            log.exception("warm pool management failed")
            db.rollback()

        # Only this process can see Docker, so it leaves the counts the API
        # cannot — live labs, and spares waiting in the pool — where /metrics
        # can read them. "Active" counts warm + live; the warm count is reported
        # on its own so the dashboard can show the pool apart from real load.
        metrics.publish_sandbox_active(sandbox.active_sandbox_count())
        metrics.publish_sandbox_warm(len(sandbox.list_warm()))
    except Exception:
        log.exception("sweep failed")
    finally:
        db.close()


def sweeper() -> None:
    """Expiry on its own thread, because it cannot wait behind a Java compile.

    The sweep used to run between jobs on the main loop: dequeue, process,
    then maybe sweep. That is fine until the queue is busy — and the queue is
    busiest at exactly the moment an exam ends and everyone submits at once,
    which is also when attempts are running out of time. A ten-second sweep
    then became however long the grading backlog took.

    Nothing is lost when a sweep is late: a candidate whose time has passed is
    closed by the API on their next request. What is lost is punctuality — the
    invigilator's screen keeps showing people as still sitting, and their
    results arrive late — so the tidying gets its own thread.
    """
    while _running:
        sweep()
        for _ in range(10):
            if not _running:
                return
            time.sleep(1)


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
    threading.Thread(target=sweeper, daemon=True, name="sweeper").start()

    while _running:
        try:
            job_id = queue.dequeue(timeout=3)
            if job_id is not None:
                process(job_id)
        except Exception:
            log.exception("worker loop error")
            time.sleep(2)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
