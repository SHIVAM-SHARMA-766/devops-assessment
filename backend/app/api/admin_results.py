"""Admin: live monitoring, submissions, manual re-evaluation, results, export."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.core.security import derive_flag
from app.db import get_db
from app.models import (
    AttemptQuestion,
    AttemptStatus,
    AuditLog,
    CandidateAnswer,
    Exam,
    ExamAttempt,
    ExamCandidate,
    ExamEvent,
    ExamQuestion,
    ManualReview,
    Question,
    QuestionState,
    QuestionType,
    User,
)
from app.schemas import ReviewIn
from app.services import attempts as svc

router = APIRouter(prefix="/admin", tags=["admin:results"])


@router.get("/exams/{exam_id}/monitor")
def monitor(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Live view for an invigilator. Polled; cheap enough to call every 5s."""
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    assigned = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id)
        .options(selectinload(ExamCandidate.user))
    ).all()
    attempts = db.scalars(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)
        .options(selectinload(ExamAttempt.user))
        .order_by(ExamAttempt.id.desc())
    ).all()

    latest: dict[int, ExamAttempt] = {}
    for attempt in attempts:
        latest.setdefault(attempt.user_id, attempt)

    total_by_attempt = dict(
        db.execute(
            select(AttemptQuestion.attempt_id, func.count(AttemptQuestion.id))
            .group_by(AttemptQuestion.attempt_id)
        ).all()
    )
    answered_by_attempt = dict(
        db.execute(
            select(AttemptQuestion.attempt_id, func.count(AttemptQuestion.id))
            .where(AttemptQuestion.state.in_([QuestionState.ANSWERED, QuestionState.ANSWERED_MARKED]))
            .group_by(AttemptQuestion.attempt_id)
        ).all()
    )

    rows, counts = [], {"not_started": 0, "in_progress": 0, "completed": 0, "flagged": 0}
    for link in assigned:
        attempt = latest.get(link.user_id)
        if attempt is None:
            counts["not_started"] += 1
            rows.append({
                "user_id": link.user_id, "name": link.user.full_name, "email": link.user.email,
                "status": "not_started", "progress": 0, "answered": 0, "total": 0,
                "remaining_seconds": None, "violations": 0, "flagged": False,
                "attempt_id": None, "score": None,
            })
            continue

        total = total_by_attempt.get(attempt.id, 0)
        answered = answered_by_attempt.get(attempt.id, 0)
        if attempt.status is AttemptStatus.IN_PROGRESS:
            counts["in_progress"] += 1
        else:
            counts["completed"] += 1
        if attempt.flagged:
            counts["flagged"] += 1

        rows.append({
            "user_id": link.user_id, "name": link.user.full_name, "email": link.user.email,
            "status": attempt.status.value,
            "progress": round((answered / total) * 100) if total else 0,
            "answered": answered, "total": total,
            "remaining_seconds": svc.remaining_seconds(attempt)
            if attempt.status is AttemptStatus.IN_PROGRESS else None,
            "violations": attempt.violation_count, "flagged": attempt.flagged,
            "attempt_id": attempt.id,
            "score": attempt.final_score if attempt.status is not AttemptStatus.IN_PROGRESS else None,
        })

    return {
        "exam": {"id": exam.id, "title": exam.title, "status": exam.status.value,
                 "duration_minutes": exam.duration_minutes},
        "summary": {"assigned": len(assigned), **counts},
        "candidates": sorted(rows, key=lambda r: (r["status"] != "in_progress", r["name"])),
    }


@router.get("/attempts/{attempt_id}")
def attempt_detail(attempt_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")

    answers = db.scalars(
        select(CandidateAnswer).where(CandidateAnswer.attempt_id == attempt_id)
        .options(
            selectinload(CandidateAnswer.question).selectinload(Question.options),
            selectinload(CandidateAnswer.reviews).selectinload(ManualReview.reviewer),
        )
    ).all()
    positions = dict(
        db.execute(
            select(ExamQuestion.question_id, AttemptQuestion.position)
            .join(AttemptQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
            .where(AttemptQuestion.attempt_id == attempt_id)
        ).all()
    )

    def expected_for(question: Question) -> str:
        if question.type in (QuestionType.MCQ, QuestionType.MSQ):
            return " | ".join(o.text for o in question.options if o.is_correct)
        if question.type is QuestionType.SHORT:
            return " | ".join(question.accepted_answers or [])
        if question.type is QuestionType.PRACTICAL:
            return derive_flag(attempt_id, question.id) if question.per_candidate_flag \
                else (question.static_answer or "")
        if question.type is QuestionType.PROGRAMMING:
            return f"{len(question.test_cases)} test case(s)"
        return ""

    def given_for(answer: CandidateAnswer) -> str:
        payload = answer.payload or {}
        question = answer.question
        if question.type is QuestionType.MCQ:
            chosen = {o.id: o.text for o in question.options}
            return chosen.get(payload.get("option_id"), "—")
        if question.type is QuestionType.MSQ:
            chosen = {o.id: o.text for o in question.options}
            return " | ".join(chosen.get(i, "?") for i in (payload.get("option_ids") or [])) or "—"
        if question.type is QuestionType.PROGRAMMING:
            return payload.get("code", "") or "—"
        return str(payload.get("text") or "—")

    return {
        "attempt": {
            "id": attempt.id, "status": attempt.status.value,
            "candidate": {"id": attempt.user.id, "name": attempt.user.full_name,
                          "email": attempt.user.email},
            "started_at": attempt.started_at, "submitted_at": attempt.submitted_at,
            "auto_score": attempt.auto_score, "final_score": attempt.final_score,
            "max_score": attempt.max_score, "percentage": attempt.percentage,
            "passed": attempt.passed, "violation_count": attempt.violation_count,
            "flagged": attempt.flagged, "ip": attempt.ip,
            "feedback": {
                "rating": attempt.feedback_rating,
                "comment": attempt.feedback_comment,
                "at": attempt.feedback_at,
            } if attempt.feedback_at else None,
        },
        "answers": sorted(
            [
                {
                    "answer_id": a.id, "question_id": a.question_id,
                    "position": positions.get(a.question_id, 999),
                    "title": a.question.title, "type": a.question.type.value,
                    "module": a.question.module,
                    "given": given_for(a), "expected": expected_for(a.question),
                    "auto_score": a.auto_score, "final_score": a.final_score,
                    "max_score": a.max_score, "is_correct": a.is_correct,
                    "detail": a.detail,
                    "reviews": [
                        {"original_score": r.original_score, "updated_score": r.updated_score,
                         "comment": r.comment, "reviewer": r.reviewer.full_name if r.reviewer else None,
                         "created_at": r.created_at}
                        for r in a.reviews
                    ],
                }
                for a in answers
            ],
            key=lambda r: r["position"],
        ),
        "events": [
            {"type": e.type, "payload": e.payload, "created_at": e.created_at}
            for e in db.scalars(
                select(ExamEvent).where(ExamEvent.attempt_id == attempt_id)
                .order_by(ExamEvent.created_at.desc()).limit(200)
            ).all()
        ],
    }


@router.post("/answers/{answer_id}/review")
def review_answer(
    answer_id: int, body: ReviewIn, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    answer = db.get(CandidateAnswer, answer_id)
    if not answer:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    if body.updated_score > answer.max_score:
        raise HTTPException(422, f"Score cannot exceed the question maximum of {answer.max_score}")

    # Append-only: the previous score is preserved on the review row, so the
    # trail shows who changed what, when, and why.
    review = ManualReview(
        answer_id=answer.id, reviewer_id=admin.id,
        original_score=answer.final_score, updated_score=body.updated_score,
        comment=body.comment,
    )
    db.add(review)
    answer.final_score = body.updated_score
    db.flush()

    attempt = db.get(ExamAttempt, answer.attempt_id)
    svc.recalculate_total(db, attempt)

    audit.record(db, actor_id=admin.id, action="answer.review", entity="answer",
                 entity_id=answer.id,
                 payload={"from": review.original_score, "to": body.updated_score,
                          "comment": body.comment},
                 ip=client_ip(request))
    db.commit()
    return {
        "answer_id": answer.id, "final_score": answer.final_score,
        "attempt_score": attempt.final_score, "attempt_percentage": attempt.percentage,
        "passed": attempt.passed,
    }


@router.get("/exams/{exam_id}/results")
def results(
    exam_id: int,
    passed: bool | None = None,
    flagged: bool | None = None,
    min_percent: float | None = Query(None, ge=0, le=100),
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    stmt = select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id,
        ExamAttempt.status != AttemptStatus.IN_PROGRESS,
    ).options(selectinload(ExamAttempt.user))
    if passed is not None:
        stmt = stmt.where(ExamAttempt.passed == passed)
    if flagged is not None:
        stmt = stmt.where(ExamAttempt.flagged == flagged)

    rows = db.scalars(stmt.order_by(ExamAttempt.final_score.desc())).all()
    if min_percent is not None:
        rows = [r for r in rows if r.percentage >= min_percent]

    pending_review = {
        aid for (aid,) in db.execute(
            select(CandidateAnswer.attempt_id).join(ManualReview).distinct()
        ).all()
    }

    return {
        "exam": {"id": exam.id, "title": exam.title, "passing_percent": exam.passing_percent},
        "results": [
            {
                "attempt_id": r.id, "candidate": r.user.full_name, "email": r.user.email,
                "status": r.status.value, "score": r.final_score, "auto_score": r.auto_score,
                "max_score": r.max_score, "percentage": r.percentage, "passed": r.passed,
                "flagged": r.flagged, "violations": r.violation_count,
                "submitted_at": r.submitted_at,
                "time_taken_minutes": round(
                    ((r.submitted_at - r.started_at).total_seconds() / 60), 1
                ) if r.submitted_at else None,
                "manually_reviewed": r.id in pending_review,
            }
            for r in rows
        ],
    }


@router.get("/exams/{exam_id}/results.csv")
def export_results(exam_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    payload = results(exam_id, None, None, None, db, admin)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "candidate", "email", "status", "score", "auto_score", "max_score",
        "percentage", "passed", "flagged", "violations", "time_taken_minutes",
        "manually_reviewed", "submitted_at",
    ])
    for row in payload["results"]:
        writer.writerow([
            row["candidate"], row["email"], row["status"], row["score"], row["auto_score"],
            row["max_score"], row["percentage"], row["passed"], row["flagged"],
            row["violations"], row["time_taken_minutes"], row["manually_reviewed"],
            row["submitted_at"],
        ])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="exam-{exam_id}-results.csv"'},
    )


@router.get("/audit")
def audit_log(limit: int = Query(200, le=1000), db: Session = Depends(get_db),
              _: User = Depends(require_admin)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return [
        {"id": r.id, "actor_id": r.actor_id, "action": r.action, "entity": r.entity,
         "entity_id": r.entity_id, "payload": r.payload, "ip": r.ip, "created_at": r.created_at}
        for r in rows
    ]
