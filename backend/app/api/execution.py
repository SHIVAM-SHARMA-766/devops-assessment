"""Execution API: terminal sandboxes and code runs.

Nothing here executes anything. Every request becomes a job row plus a queue
push; the worker owns the Docker socket. That separation is the whole point of
the design, and it is why the API container has no Docker access at all.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_candidate
from app.config import settings
from app.core import rate_limit
from app.db import get_db
from app.models import (
    AttemptQuestion,
    AttemptStatus,
    ExamAttempt,
    ExamQuestion,
    ExecutionJob,
    JobKind,
    JobStatus,
    Question,
    QuestionType,
    SandboxSession,
    User,
)
from app.schemas import RunCodeIn
from app.services import attempts as svc
from app.services.evaluation import languages_for
from app.services import queue

router = APIRouter(prefix="/execution", tags=["execution"])


def _attempt_question(db: Session, attempt_id: int, question_id: int, user: User):
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt or attempt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt is closed")
    if svc.is_expired(attempt):
        svc.submit_attempt(db, attempt, AttemptStatus.EXPIRED)
        raise HTTPException(status.HTTP_409_CONFLICT, "Your time is up")

    item = db.scalar(
        select(AttemptQuestion)
        .join(ExamQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
        .where(AttemptQuestion.attempt_id == attempt_id, ExamQuestion.question_id == question_id)
        .options(
            selectinload(AttemptQuestion.exam_question)
            .selectinload(ExamQuestion.question)
            .selectinload(Question.test_cases)
        )
    )
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That question is not on your paper")
    return attempt, item.exam_question.question


@router.post("/attempts/{attempt_id}/sandbox/{question_id}")
def start_sandbox(
    attempt_id: int, question_id: int, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    attempt, question = _attempt_question(db, attempt_id, question_id, user)
    if question.type is not QuestionType.PRACTICAL:
        raise HTTPException(422, "This question has no terminal environment")
    if not question.environment_id:
        raise HTTPException(422, "No environment is configured for this question")

    if not rate_limit.hit(f"sandbox:{user.id}", "10/60"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Slow down")

    session = db.scalar(select(SandboxSession).where(
        SandboxSession.attempt_id == attempt_id, SandboxSession.question_id == question_id))
    if session and session.state == "ready":
        return {"session_id": session.id, "state": session.state}

    if session is None:
        session = SandboxSession(
            attempt_id=attempt_id,
            question_id=question_id,
            container_name=f"sbx-{attempt_id}-{question_id}",
        )
        db.add(session)
    session.state = "pending"
    session.error = None
    db.commit()
    db.refresh(session)

    job = ExecutionJob(
        attempt_id=attempt_id, question_id=question_id, kind=JobKind.SANDBOX_START,
        payload={"session_id": session.id},
    )
    db.add(job)
    db.commit()
    queue.enqueue(job.id, lane="sandbox")
    return {"session_id": session.id, "state": session.state, "job_id": job.id}


@router.post("/attempts/{attempt_id}/sandbox/{question_id}/reset")
def reset_sandbox(
    attempt_id: int, question_id: int,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    attempt, question = _attempt_question(db, attempt_id, question_id, user)
    session = db.scalar(select(SandboxSession).where(
        SandboxSession.attempt_id == attempt_id, SandboxSession.question_id == question_id))
    if not session:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No environment to reset")
    if not rate_limit.hit(f"sandbox-reset:{user.id}", "5/60"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Slow down")

    session.state = "pending"
    db.commit()
    job = ExecutionJob(attempt_id=attempt_id, question_id=question_id,
                       kind=JobKind.SANDBOX_RESET, payload={"session_id": session.id})
    db.add(job)
    db.commit()
    queue.enqueue(job.id, lane="sandbox")
    # The flag is unchanged by a reset, so the task stays solvable.
    return {"session_id": session.id, "state": "pending"}


@router.get("/attempts/{attempt_id}/sandbox/{question_id}")
def sandbox_status(
    attempt_id: int, question_id: int,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt or attempt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    session = db.scalar(select(SandboxSession).where(
        SandboxSession.attempt_id == attempt_id, SandboxSession.question_id == question_id))
    if not session:
        return {"state": "absent"}
    return {"session_id": session.id, "state": session.state, "error": session.error}


@router.post("/attempts/{attempt_id}/run/{question_id}")
def run_code(
    attempt_id: int, question_id: int, body: RunCodeIn,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    attempt, question = _attempt_question(db, attempt_id, question_id, user)
    if question.type is not QuestionType.PROGRAMMING:
        raise HTTPException(422, "This question is not a programming question")

    # Checked here, not only in the editor's dropdown: the request is the thing
    # that decides which runtime a container is started with.
    allowed = languages_for(question)
    if body.language not in allowed:
        raise HTTPException(422, f"This question accepts: {', '.join(allowed)}")

    if not rate_limit.hit(f"run:{user.id}", settings.rate_limit_execute):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many runs, wait a moment")

    job = ExecutionJob(
        attempt_id=attempt_id, question_id=question_id, kind=JobKind.RUN,
        payload={"code": body.code, "language": body.language},
    )
    db.add(job)
    db.commit()
    queue.enqueue(job.id)
    return {"job_id": job.id, "status": job.status.value}


@router.get("/jobs/{job_id}")
def job_status(job_id: int, db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    job = db.get(ExecutionJob, job_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    attempt = db.get(ExamAttempt, job.attempt_id) if job.attempt_id else None
    if attempt and attempt.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")

    out = {"job_id": job.id, "status": job.status.value, "error": job.error}
    if job.result:
        out["result"] = {
            "stdout": job.result.stdout,
            "stderr": job.result.stderr,
            "exit_code": job.result.exit_code,
            "duration_ms": job.result.duration_ms,
            "timed_out": job.result.timed_out,
            "passed_count": job.result.passed_count,
            "total_count": job.result.total_count,
            # Only visible-test detail is ever stored in a RUN job's result.
            "tests": job.result.detail.get("tests", []),
        }
    return out
