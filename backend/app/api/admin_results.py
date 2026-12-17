"""Admin: live monitoring, submissions, manual re-evaluation, results, export."""

from __future__ import annotations

import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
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
    FormSubmission,
    ManualReview,
    ProctorMessage,
    Question,
    QuestionState,
    RegistrationForm,
    QuestionType,
    UploadedFile,
    User,
)
from app.schemas import ReviewIn
from app.services import attempts as svc
from app.services import evaluation
from app.services import workbook

router = APIRouter(prefix="/admin", tags=["admin:results"])

# Only free-text answers are genuinely ambiguous. An MCQ either matched the
# correct option or it did not; a programming answer either passed the test
# cases or it did not. Putting those in a review queue trains the reviewer to
# click through everything, which is how the one answer that mattered gets
# missed. Any answer can still be overridden on request — it just is not queued.
REVIEWABLE_TYPES = {QuestionType.SHORT}


def _shown(value: str, kind: str, tolerance: float) -> str:
    """How an accepted answer reads to a reviewer."""
    if kind == "regex":
        return f"/{value}/"
    if kind == "number":
        return f"{value} ±{tolerance:g}" if tolerance else value
    return value


def _needs_review(answer: CandidateAnswer) -> bool:
    if answer.question.type not in REVIEWABLE_TYPES:
        return False
    if answer.reviews:
        return False          # a human has already looked at it
    if answer.is_correct:
        return False          # matched an accepted answer exactly
    # Some questions have a closed list of right answers, and anything else is
    # simply wrong; queueing those wastes the reviewer's attention on the ones
    # that genuinely need it.
    if not getattr(answer.question, "review_unmatched", True):
        return False
    return bool((answer.payload or {}).get("text", "").strip())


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

    # When each attempt last saw the candidate do something — the most recent of
    # a question visited or an answer saved. Idleness is measured from this, not
    # from the clock, so that giving someone more time does not make them look
    # busy (see svc.seconds_since). started_at covers the case of someone who has
    # done nothing at all yet.
    visited_by_attempt = dict(
        db.execute(
            select(AttemptQuestion.attempt_id, func.max(AttemptQuestion.visited_at))
            .group_by(AttemptQuestion.attempt_id)
        ).all()
    )
    answered_at_by_attempt = dict(
        db.execute(
            select(CandidateAnswer.attempt_id, func.max(CandidateAnswer.updated_at))
            .group_by(CandidateAnswer.attempt_id)
        ).all()
    )

    # Who is waiting to hear back. An invigilator watching thirty names needs
    # the one who cannot open their camera to stand out from the other
    # twenty-nine, without opening anything.
    unread_by_attempt = dict(
        db.execute(
            select(ProctorMessage.attempt_id, func.count(ProctorMessage.id))
            .where(ProctorMessage.from_role == "candidate",
                   ProctorMessage.read_at.is_(None))
            .group_by(ProctorMessage.attempt_id)
        ).all()
    )

    rows, counts = [], {"not_started": 0, "in_progress": 0, "completed": 0, "flagged": 0,
                        "waiting": 0}
    for link in assigned:
        attempt = latest.get(link.user_id)
        if attempt is None:
            counts["not_started"] += 1
            rows.append({
                "user_id": link.user_id, "name": link.user.full_name, "email": link.user.email,
                "status": "not_started", "progress": 0, "answered": 0, "total": 0,
                "remaining_seconds": None, "idle_seconds": None,
                "violations": 0, "flagged": False,
                "attempt_id": None, "score": None,
                "proctor_request": None, "proctor_waived": [], "unread": 0,
            })
            continue

        total = total_by_attempt.get(attempt.id, 0)
        answered = answered_by_attempt.get(attempt.id, 0)
        in_progress = attempt.status is AttemptStatus.IN_PROGRESS
        if in_progress:
            counts["in_progress"] += 1
        else:
            counts["completed"] += 1
        if attempt.flagged:
            counts["flagged"] += 1

        # Seconds since the most recent sign of life. Only meaningful while the
        # attempt is open; a submitted paper is not idle, it is finished.
        idle_seconds = None
        if in_progress:
            idle_seconds = min(
                s for s in (
                    svc.seconds_since(attempt.started_at),
                    svc.seconds_since(visited_by_attempt.get(attempt.id)),
                    svc.seconds_since(answered_at_by_attempt.get(attempt.id)),
                ) if s is not None
            )

        rows.append({
            "user_id": link.user_id, "name": link.user.full_name, "email": link.user.email,
            "status": attempt.status.value,
            "progress": round((answered / total) * 100) if total else 0,
            "answered": answered, "total": total,
            "remaining_seconds": svc.remaining_seconds(attempt) if in_progress else None,
            "idle_seconds": idle_seconds,
            "violations": attempt.violation_count, "flagged": attempt.flagged,
            "attempt_id": attempt.id,
            "score": attempt.final_score if attempt.status is not AttemptStatus.IN_PROGRESS else None,
            # Invigilation, for this one sitting.
            "proctor_request": attempt.proctor_request,
            "proctor_waived": list(attempt.proctor_waived or []),
            "unread": unread_by_attempt.get(attempt.id, 0),
        })
        if attempt.proctor_request or unread_by_attempt.get(attempt.id):
            counts["waiting"] += 1

    return {
        "exam": {"id": exam.id, "title": exam.title, "status": exam.status.value,
                 "duration_minutes": exam.duration_minutes,
                 # Whether there is anything to watch. The monitor only offers a
                 # live view on an exam that asked for one.
                 "require_camera": exam.require_camera,
                 "require_screen": exam.require_screen,
                 "require_mic": exam.require_mic},
        "summary": {"assigned": len(assigned), **counts},
        # Anybody waiting on an answer sorts to the top of the people who are
        # actually sitting it: a question asked mid-exam goes stale in minutes.
        "candidates": sorted(rows, key=lambda r: (r["status"] != "in_progress",
                                                  not (r["proctor_request"] or r["unread"]),
                                                  r["name"])),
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
            # Either a bare string or {"value", "kind"}; a pattern is shown
            # as a pattern, and a number with the slack it allows, so a reviewer
            # knows why an odd answer matched.
            return " | ".join(
                _shown(v, k, tol)
                for v, k, tol in evaluation.accepted_entries(question))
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
                    "tags": a.question.tags,
                    "given": given_for(a), "expected": expected_for(a.question),
                    "auto_score": a.auto_score, "final_score": a.final_score,
                    "max_score": a.max_score, "is_correct": a.is_correct,
                    "detail": a.detail,
                    "needs_review": _needs_review(a),
                    "reviewable": a.question.type in REVIEWABLE_TYPES,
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
        "review_pending": sum(1 for a in answers if _needs_review(a)),
        "events": [
            {"type": e.type, "payload": e.payload, "created_at": e.created_at}
            for e in db.scalars(
                select(ExamEvent).where(ExamEvent.attempt_id == attempt_id)
                .order_by(ExamEvent.created_at.desc()).limit(200)
            ).all()
        ],
    }


# --------------------------------------------------------- rescuing people --
#
# An exam is run by a person in a room, and rooms have laptops that die, wifi
# that drops and browsers that refuse full screen. Until these existed the
# invigilator could watch a candidate lose their attempt and do nothing about
# it: the only admin actions on an attempt were reading it, overriding a score
# and exporting it. Both of these are deliberate, audited overrides — they are
# recorded on the attempt's own event list, where a reviewer reading the
# timeline afterwards will see them beside whatever went wrong.


@router.post("/attempts/{attempt_id}/extend")
def extend_attempt(
    attempt_id: int, request: Request, minutes: int = Query(ge=1, le=240),
    reason: str = Query(default="", max_length=300),
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Give a candidate more time, on an attempt that is still running.

    The minutes are added to what is left rather than replacing it, so five
    minutes means five more than they had — which is what somebody standing
    over a candidate's shoulder means when they say it.
    """
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "That attempt is already closed. Reinstate it instead, which can "
            "give it time as it reopens.")

    before = attempt.expires_at
    attempt.expires_at = svc._aware(attempt.expires_at) + timedelta(minutes=minutes)
    db.add(ExamEvent(attempt_id=attempt.id, type="TIME_EXTENDED",
                     payload={"minutes": minutes, "by": admin.email, "reason": reason}))
    audit.record(db, actor_id=admin.id, action="attempt.extend", entity="attempt",
                 entity_id=attempt.id,
                 payload={"minutes": minutes, "from": str(before),
                          "to": str(attempt.expires_at), "reason": reason},
                 ip=client_ip(request))
    db.commit()
    db.refresh(attempt)
    return {"attempt_id": attempt.id, "status": attempt.status.value,
            "expires_at": attempt.expires_at,
            "remaining_seconds": svc.remaining_seconds(attempt),
            "added_minutes": minutes}


@router.post("/attempts/{attempt_id}/reinstate")
def reinstate_attempt(
    attempt_id: int, request: Request, minutes: int = Query(ge=1, le=240),
    reason: str = Query(default="", max_length=300),
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Reopen a closed attempt and put the candidate back in it.

    For the laptop that died, the browser that would not go full screen, and
    the attempt terminated by a violation policy that turned out to be wrong.

    The violation count is reset as it reopens. Without that, an attempt closed
    by reaching the auto-submit threshold is already at the threshold, so the
    candidate's first blur would close it again before they had answered
    anything — reinstating would be theatre. `flagged` is left alone: it is a
    note to whoever reviews the paper, not a punishment being served.

    Scores are not cleared. They are recomputed when the attempt is submitted
    again, and if the candidate submits nothing new, what they had stands.
    """
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    if attempt.status is AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "That attempt is still running. Extend it instead.")

    was = attempt.status.value
    violations = attempt.violation_count
    attempt.status = AttemptStatus.IN_PROGRESS
    attempt.submitted_at = None
    attempt.expires_at = svc.now() + timedelta(minutes=minutes)
    attempt.violation_count = 0

    db.add(ExamEvent(attempt_id=attempt.id, type="REINSTATED",
                     payload={"was": was, "minutes": minutes, "by": admin.email,
                              "violations_cleared": violations, "reason": reason}))
    audit.record(db, actor_id=admin.id, action="attempt.reinstate", entity="attempt",
                 entity_id=attempt.id,
                 payload={"was": was, "minutes": minutes,
                          "violations_cleared": violations, "reason": reason},
                 ip=client_ip(request))
    db.commit()
    db.refresh(attempt)
    return {"attempt_id": attempt.id, "status": attempt.status.value,
            "was": was, "expires_at": attempt.expires_at,
            "remaining_seconds": svc.remaining_seconds(attempt),
            "violations_cleared": violations}


@router.post("/answers/{answer_id}/review")
def review_answer(
    answer_id: int, body: ReviewIn, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    answer = db.get(CandidateAnswer, answer_id)
    if not answer:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Answer not found")
    # A manual override is bounded by the question: zero (a rejected answer) at
    # the bottom, the question's own maximum at the top. The ceiling was already
    # enforced; the floor was not, so a typo or a crafted request could push an
    # answer below zero and quietly drag the whole attempt's total down with it.
    if body.updated_score < 0:
        raise HTTPException(422, "Score cannot be negative")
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


@router.get("/exams/{exam_id}/review-queue")
def review_queue(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Every free-text answer across the exam that a human still has to judge.

    Grouped by question rather than by candidate: marking twenty answers to the
    same question in one pass is both faster and more consistent than jumping
    between questions candidate by candidate.
    """
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    answers = db.scalars(
        select(CandidateAnswer)
        .join(ExamAttempt, CandidateAnswer.attempt_id == ExamAttempt.id)
        .where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status != AttemptStatus.IN_PROGRESS,
        )
        .options(
            selectinload(CandidateAnswer.question),
            selectinload(CandidateAnswer.reviews),
            selectinload(CandidateAnswer.attempt).selectinload(ExamAttempt.user),
        )
    ).all()

    grouped: dict[int, dict] = {}
    for answer in answers:
        if not _needs_review(answer):
            continue
        bucket = grouped.setdefault(answer.question_id, {
            "question_id": answer.question_id,
            "title": answer.question.title,
            "tags": answer.question.tags,
            "max_score": answer.max_score,
            "accepted": [_shown(v, k, tol) for v, k, tol
                         in evaluation.accepted_entries(answer.question)],
            "answers": [],
        })
        bucket["answers"].append({
            "answer_id": answer.id,
            "attempt_id": answer.attempt_id,
            "candidate": answer.attempt.user.full_name,
            "email": answer.attempt.user.email,
            "given": (answer.payload or {}).get("text", ""),
            "auto_score": answer.auto_score,
            "max_score": answer.max_score,
        })

    questions = sorted(grouped.values(), key=lambda q: -len(q["answers"]))
    return {
        "exam": {"id": exam.id, "title": exam.title},
        "pending": sum(len(q["answers"]) for q in questions),
        "questions": questions,
    }


@router.post("/answers/bulk-review")
def bulk_review(
    answer_ids: list[int], updated_score: float, comment: str = "",
    request: Request = None,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Apply one decision to several answers to the same question at once."""
    if not comment.strip():
        raise HTTPException(422, "A reason is required; this is an audit record")
    # One score for the whole batch, so a negative is wrong for every answer in
    # it rather than for some — fail the call outright instead of silently
    # skipping each. (The per-answer ceiling stays a skip, since max_score can
    # differ between the answers a batch touches.)
    if updated_score < 0:
        raise HTTPException(422, "Score cannot be negative")

    # Some answers in a batch can legitimately have a smaller maximum than the
    # score being applied — one score, many questions — so an over-max answer is
    # skipped rather than failing the whole call. But a skip must be reported,
    # not swallowed: a caller that asked to change ten answers and sees nine
    # changed needs to know the tenth was refused and why, the same way the
    # single-answer endpoint says so with a 422.
    touched, over_max, missing, attempts = 0, 0, 0, set()
    for answer_id in answer_ids:
        answer = db.get(CandidateAnswer, answer_id)
        if answer is None:
            missing += 1
            continue
        if updated_score > answer.max_score:
            over_max += 1
            continue
        db.add(ManualReview(
            answer_id=answer.id, reviewer_id=admin.id,
            original_score=answer.final_score, updated_score=updated_score,
            comment=comment.strip(),
        ))
        answer.final_score = updated_score
        attempts.add(answer.attempt_id)
        touched += 1

    db.flush()
    for attempt_id in attempts:
        attempt = db.get(ExamAttempt, attempt_id)
        if attempt:
            svc.recalculate_total(db, attempt)

    audit.record(db, actor_id=admin.id, action="answer.bulk_review", entity="answer",
                 entity_id=",".join(str(i) for i in answer_ids[:20]),
                 payload={"count": touched, "score": updated_score, "comment": comment,
                          "skipped_over_max": over_max, "skipped_missing": missing},
                 ip=client_ip(request) if request else None)
    db.commit()
    return {"updated": touched, "skipped_over_max": over_max, "skipped_missing": missing}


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


def _full_export(exam_id: int, request: Request, db: Session, admin: User) -> dict:
    """Everything recorded about this exam, in one JSON document.

    The results CSV is a summary for a spreadsheet. This is the record: the
    paper as it was set, every candidate's details, every answer they gave with
    what was expected and what it scored, every manual override with its
    reason, and the integrity events. Deleting an exam is permanent, so there
    has to be something to take away first.
    """
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    links = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id)
        .options(selectinload(ExamCandidate.user))
    ).all()
    # Oldest attempt first, so each candidate's attempts read chronologically
    # and the last one is the retake that counts. Without an explicit order the
    # row order is whatever the database hands back, which the summary sheet
    # then reads as if it were meaningful.
    attempts = db.scalars(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)
        .options(selectinload(ExamAttempt.user))
        .order_by(ExamAttempt.id)
    ).all()
    by_user: dict[int, list[ExamAttempt]] = {}
    for attempt in attempts:
        by_user.setdefault(attempt.user_id, []).append(attempt)

    submissions = {
        s.user_id: s for s in db.scalars(
            select(FormSubmission).where(FormSubmission.exam_id == exam_id)).all()
    }
    documents = {
        f.id: f for f in db.scalars(
            select(UploadedFile).where(UploadedFile.exam_id == exam_id)).all()
    }

    candidates = []
    for link in links:
        user = link.user
        submission = submissions.get(user.id)
        form_answers = []
        for entry in (submission.schema_snapshot if submission else []) or []:
            value = (submission.values or {}).get(entry["key"])
            record = documents.get(value) if entry["type"] == "file" else None
            form_answers.append({
                "key": entry["key"], "label": entry["label"], "type": entry["type"],
                "value": value,
                # What a person reads: a filename rather than an id, a yes
                # rather than a true.
                "display": record.filename if record
                           else ("Yes" if value is True else
                                 "No" if value is False else
                                 "" if value is None else str(value)),
                "file": {"id": record.id, "filename": record.filename,
                         "content_type": record.content_type,
                         "size_bytes": record.size_bytes} if record else None,
            })

        candidates.append({
            "candidate_id": user.candidate_id,
            "name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "registered_at": link.created_at,
            "acknowledged_at": link.acknowledged_at,
            "form": form_answers,
            # Reuses the attempt page's own shaping, so the export cannot drift
            # from what a reviewer saw on screen.
            "attempts": [attempt_detail(a.id, db, admin) for a in by_user.get(user.id, [])],
        })

    audit.record(db, actor_id=admin.id, action="exam.export", entity="exam",
                 entity_id=exam.id,
                 payload={"title": exam.title, "candidates": len(candidates)},
                 ip=client_ip(request))
    db.commit()

    questions = db.scalars(
        select(ExamQuestion).where(ExamQuestion.exam_id == exam_id)
        .options(selectinload(ExamQuestion.question))
        .order_by(ExamQuestion.position)
    ).all()

    document = {
        "exported_at": svc.now(),
        "exported_by": admin.email,
        "exam": {
            "id": exam.id, "title": exam.title, "description": exam.description,
            "registration_code": exam.registration_code,
            "status": exam.status.value,
            "duration_minutes": exam.duration_minutes,
            "starts_at": exam.starts_at, "ends_at": exam.ends_at,
            "passing_percent": exam.passing_percent,
            "max_attempts": exam.max_attempts,
            "negative_marking": exam.negative_marking,
            "shuffle_questions": exam.shuffle_questions,
            "shuffle_options": exam.shuffle_options,
            "require_fullscreen": exam.require_fullscreen,
            "violation_warn_at": exam.violation_warn_at,
            "violation_flag_at": exam.violation_flag_at,
            "violation_autosubmit_at": exam.violation_autosubmit_at,
            "pool_counts": exam.pool_counts,
            "created_at": exam.created_at,
        },
        "paper": [
            {
                "position": link.position,
                "code": link.question.code,
                "title": link.question.title,
                "type": link.question.type.value,
                "level": link.question.difficulty.value,
                "tags": link.question.tags,
                "marks": link.effective_marks,
                "negative_marks": link.question.negative_marks,
                "body_md": link.question.body_md,
            }
            for link in questions
        ],
        "candidates": candidates,
    }

    return document


def _filename(document: dict, suffix: str) -> str:
    stamp = svc.now().strftime("%Y%m%d-%H%M")
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in document["exam"]["title"])[:40]
    return f"{safe}-{stamp}{suffix}"


@router.get("/exams/{exam_id}/export")
def export_everything(exam_id: int, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    """Everything recorded about this exam, in one JSON document."""
    document = _full_export(exam_id, request, db, admin)
    return JSONResponse(
        content=jsonable_encoder(document),
        headers={"Content-Disposition":
                 f'attachment; filename="{_filename(document, "-full-export.json")}"'},
    )


@router.get("/exams/{exam_id}/export.xlsx")
def export_workbook(exam_id: int, request: Request, db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    """The same record as a spreadsheet: summary, candidates, answers, paper.

    The registration form's questions become columns on the candidate sheet, so
    a roll number sorts beside a score instead of living in another file.
    """
    document = _full_export(exam_id, request, db, admin)
    return Response(
        content=workbook.build(document),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f'attachment; filename="{_filename(document, ".xlsx")}"'},
    )


# What a candidate's row says happened to them. The attempt's own status is
# used where there is one; the interesting case is where there is not.
ATTEMPT_LABEL = {
    AttemptStatus.IN_PROGRESS: "In progress",
    AttemptStatus.SUBMITTED: "Submitted",
    AttemptStatus.EXPIRED: "Expired — time ran out",
    AttemptStatus.TERMINATED: "Terminated by the invigilator",
}
NOT_ATTEMPTED = "Not attempted"


@router.get("/exams/{exam_id}/results.csv")
def export_results(exam_id: int, request: Request, db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    """Every registered candidate as a row, whether or not they sat the exam.

    The old version listed attempts, which quietly dropped the people who never
    turned up — exactly the rows a hiring team needs, because "did not attempt"
    is a result. Someone who did not sit it has no score rather than a zero:
    a zero reads as "answered everything wrong", and the two are not the same
    thing to whoever reads this afterwards.

    The registration form's answers become columns, so a roll number and a
    phone number sort beside the score instead of living in another file.
    """
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    links = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id)
        .options(selectinload(ExamCandidate.user))
    ).all()

    # The latest attempt per candidate: a retake is what the result is.
    attempts: dict[int, ExamAttempt] = {}
    for attempt in db.scalars(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)
        .order_by(ExamAttempt.id.desc())
    ).all():
        attempts.setdefault(attempt.user_id, attempt)

    answered = dict(db.execute(
        select(AttemptQuestion.attempt_id, func.count(AttemptQuestion.id))
        .where(AttemptQuestion.state.in_([QuestionState.ANSWERED,
                                          QuestionState.ANSWERED_MARKED]))
        .group_by(AttemptQuestion.attempt_id)
    ).all())
    served = dict(db.execute(
        select(AttemptQuestion.attempt_id, func.count(AttemptQuestion.id))
        .group_by(AttemptQuestion.attempt_id)
    ).all())
    # Who still has a free-text answer a human has to judge. Until that is
    # settled the score and pass/fail in this row are provisional, which is the
    # one thing the column has to tell a reader — the opposite of whether the
    # attempt has *already* been reviewed. Scoped to this exam, and read through
    # the same _needs_review rule the attempt page and the queue use, so the
    # three can never disagree.
    awaiting_review = set()
    for answer in db.scalars(
        select(CandidateAnswer)
        .join(ExamAttempt, CandidateAnswer.attempt_id == ExamAttempt.id)
        .where(ExamAttempt.exam_id == exam_id,
               ExamAttempt.status != AttemptStatus.IN_PROGRESS)
        .options(selectinload(CandidateAnswer.question),
                 selectinload(CandidateAnswer.reviews))
    ).all():
        if _needs_review(answer):
            awaiting_review.add(answer.attempt_id)

    submissions = {
        s.user_id: s for s in db.scalars(
            select(FormSubmission).where(FormSubmission.exam_id == exam_id)).all()
    }
    documents = {
        f.id: f for f in db.scalars(
            select(UploadedFile).where(UploadedFile.exam_id == exam_id)).all()
    }

    # Form columns come from the form itself, not from what people happened to
    # answer, so the header is the same for every export of this exam.
    form_fields: list[dict] = []
    if exam.form_id:
        form = db.get(RegistrationForm, exam.form_id)
        if form:
            form_fields = [{"key": f.key, "label": f.label, "type": f.type.value}
                           for f in form.fields]

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["candidate_id", "name", "email", "phone", "registered_at", "acknowledged"]
        + [f["label"] for f in form_fields]
        + ["status", "started_at", "submitted_at", "time_taken_minutes",
           "score", "max_score", "percentage", "result",
           "answered", "questions_served", "flagged", "violations", "awaiting_review"]
    )

    for link in sorted(links, key=lambda l: l.user.full_name.lower()):
        user = link.user
        attempt = attempts.get(user.id)
        submission = submissions.get(user.id)

        answers = []
        for field in form_fields:
            value = (submission.values or {}).get(field["key"]) if submission else None
            record = documents.get(value) if field["type"] == "file" else None
            answers.append(record.filename if record
                           else "Yes" if value is True
                           else "No" if value is False
                           else "" if value is None else str(value))

        if attempt is None:
            # No score, not a zero. Blank is the honest cell here.
            writer.writerow(
                [user.candidate_id, user.full_name, user.email, user.phone or "",
                 link.created_at, "Yes" if link.acknowledged_at else "No"]
                + answers
                + [NOT_ATTEMPTED, "", "", "", "", "", "", "", "", "", "", "", ""]
            )
            continue

        done = attempt.status is not AttemptStatus.IN_PROGRESS
        writer.writerow(
            [user.candidate_id, user.full_name, user.email, user.phone or "",
             link.created_at, "Yes" if link.acknowledged_at else "No"]
            + answers
            + [
                ATTEMPT_LABEL.get(attempt.status, attempt.status.value),
                attempt.started_at, attempt.submitted_at or "",
                round((attempt.submitted_at - attempt.started_at).total_seconds() / 60, 1)
                if attempt.submitted_at else "",
                attempt.final_score if done else "",
                attempt.max_score if done else "",
                round(attempt.percentage, 1) if done else "",
                ("Pass" if attempt.passed else "Fail") if done else "",
                answered.get(attempt.id, 0), served.get(attempt.id, 0),
                "Yes" if attempt.flagged else "No",
                attempt.violation_count,
                "Yes" if attempt.id in awaiting_review else "No",
            ]
        )

    audit.record(db, actor_id=admin.id, action="exam.export.csv", entity="exam",
                 entity_id=exam.id, payload={"candidates": len(links)},
                 ip=client_ip(request))
    db.commit()

    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="exam-{exam_id}-candidates.csv"'},
    )


@router.get("/audit")
def audit_log(limit: int = Query(200, le=1000), db: Session = Depends(get_db),
              _: User = Depends(require_admin)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()
    return [
        {"id": r.id, "actor_id": r.actor_id,
         # Name the actor, not just their id: this is the one table whose whole
         # job is to say who. A since-deleted admin leaves a record with no name.
         "actor_name": r.actor.full_name if r.actor else None,
         "actor_email": r.actor.email if r.actor else None,
         "action": r.action, "entity": r.entity,
         "entity_id": r.entity_id, "payload": r.payload, "ip": r.ip, "created_at": r.created_at}
        for r in rows
    ]
