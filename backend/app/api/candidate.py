"""Candidate-facing API: my exams, the attempt, answers, events, submission."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_candidate
from app.core import audit, rate_limit
from app.core.security import derive_flag
from app.db import get_db
from app.models import (
    AttemptQuestion,
    AttemptStatus,
    CandidateAnswer,
    Exam,
    ExamAttempt,
    ExamCandidate,
    ExamEvent,
    ExamQuestion,
    ExamStatus,
    Question,
    QuestionState,
    QuestionType,
    User,
)
from app.schemas import AnswerIn, EnrolIn, EventIn, FeedbackIn
from app.services import attempts as svc

router = APIRouter(prefix="/candidate", tags=["candidate"])

# Events that count towards the violation policy. A focus change alone is not
# proof of cheating, so it is recorded and counted, never acted on by itself.
VIOLATION_EVENTS = {"FULLSCREEN_EXIT", "TAB_SWITCH", "WINDOW_BLUR", "COPY", "PASTE"}


def _get_attempt(db: Session, attempt_id: int, user: User) -> ExamAttempt:
    attempt = db.get(ExamAttempt, attempt_id)
    if not attempt or attempt.user_id != user.id:
        # Same answer whether it does not exist or belongs to someone else.
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attempt not found")
    return attempt


def _enforce_live(db: Session, attempt: ExamAttempt) -> None:
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt is already closed")
    if svc.is_expired(attempt):
        svc.submit_attempt(db, attempt, AttemptStatus.EXPIRED)
        raise HTTPException(status.HTTP_409_CONFLICT, "Your time is up; the attempt was submitted")


def _serialize_question(item: AttemptQuestion, attempt: ExamAttempt, answer: CandidateAnswer | None) -> dict:
    question: Question = item.exam_question.question
    order = item.option_order or [o.id for o in question.options]
    by_id = {o.id: o for o in question.options}
    options = [
        {"id": oid, "text": by_id[oid].text} for oid in order if oid in by_id
    ]

    payload: dict = {
        "position": item.position,
        "state": item.state.value,
        "question_id": question.id,
        "type": question.type.value,
        "module": question.module,
        "difficulty": question.difficulty.value,
        "title": question.title,
        "body_md": question.body_md,
        "marks": item.exam_question.effective_marks,
        "negative_marks": question.negative_marks,
        "section": item.exam_question.section.name if item.exam_question.section else None,
        "group": svc.question_group(question),
        # The hint text itself is fetched on demand, so it is not sitting in the
        # page source for every question from the moment the exam loads.
        "has_hint": bool(question.hint),
        "time_limit_seconds": question.time_limit_seconds,
        "answer": (answer.payload if answer else {}) or {},
    }

    if question.type is QuestionType.MCQ or question.type is QuestionType.MSQ:
        # is_correct is deliberately absent. The client never receives the key.
        payload["options"] = options
    if question.type is QuestionType.PROGRAMMING:
        payload["language"] = question.language
        payload["starter_code"] = question.starter_code or ""
        payload["sample_tests"] = [
            {"name": t.name, "stdin": t.stdin, "expected_stdout": t.expected_stdout}
            for t in question.test_cases if not t.is_hidden
        ]
        payload["hidden_test_count"] = sum(1 for t in question.test_cases if t.is_hidden)
    if question.type is QuestionType.PRACTICAL:
        payload["has_environment"] = question.environment_id is not None
        payload["flag_format"] = "FLAG{...}"

    return payload


@router.get("/exams")
def my_exams(db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    links = db.scalars(select(ExamCandidate).where(ExamCandidate.user_id == user.id)).all()
    by_exam = {link.exam_id: link for link in links}
    exam_ids = list(by_exam)
    if not exam_ids:
        return []

    exams = db.scalars(select(Exam).where(Exam.id.in_(exam_ids)).order_by(Exam.id.desc())).all()
    out = []
    for exam in exams:
        rows = db.scalars(
            select(ExamAttempt).where(
                ExamAttempt.exam_id == exam.id, ExamAttempt.user_id == user.id
            ).order_by(ExamAttempt.attempt_no.desc())
        ).all()
        live = next((a for a in rows if a.status is AttemptStatus.IN_PROGRESS), None)
        open_now, reason = svc.exam_is_open(exam)
        link = by_exam.get(exam.id)
        starts = svc._aware(exam.starts_at)
        seconds_until_start = (
            max(0, int((starts - svc.now()).total_seconds())) if starts else 0
        )
        out.append({
            "id": exam.id,
            "title": exam.title,
            "description": exam.description,
            "duration_minutes": exam.duration_minutes,
            "starts_at": exam.starts_at,
            "ends_at": exam.ends_at,
            "status": exam.status.value,
            "can_start": open_now and (live is not None or len(rows) < exam.max_attempts),
            "blocked_reason": "" if open_now else reason,
            "attempts_used": len(rows),
            "max_attempts": exam.max_attempts,
            "active_attempt_id": live.id if live else None,
            "require_fullscreen": exam.require_fullscreen,
            "acknowledged": link.acknowledged_at is not None if link else False,
            "seconds_until_start": seconds_until_start,
            "question_count": len(exam.exam_questions),
            "total_marks": sum(q.effective_marks for q in exam.exam_questions),
            "passing_percent": exam.passing_percent,
            "violation_flag_at": exam.violation_flag_at,
        })
    return out


@router.get("/exams/{exam_id}/instructions")
def instructions(exam_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_candidate)):
    """The rules page a candidate must acknowledge before the exam opens."""
    exam = db.get(Exam, exam_id)
    link = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user.id))
    if not exam or not link:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    open_now, reason = svc.exam_is_open(exam)
    starts = svc._aware(exam.starts_at)
    attempts = db.scalars(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.user_id == user.id)).all()
    live = next((a for a in attempts if a.status is AttemptStatus.IN_PROGRESS), None)

    return {
        "exam": {
            "id": exam.id, "title": exam.title, "description": exam.description,
            "duration_minutes": exam.duration_minutes,
            "starts_at": exam.starts_at, "ends_at": exam.ends_at,
            "question_count": len(exam.exam_questions),
            "total_marks": sum(q.effective_marks for q in exam.exam_questions),
            "passing_percent": exam.passing_percent,
            "require_fullscreen": exam.require_fullscreen,
            "violation_flag_at": exam.violation_flag_at,
            "allow_navigation": exam.allow_navigation,
            "max_attempts": exam.max_attempts,
        },
        "candidate": {"name": user.full_name, "candidate_id": user.candidate_id},
        "acknowledged": link.acknowledged_at is not None,
        "attempts_used": len(attempts),
        "active_attempt_id": live.id if live else None,
        "can_start": open_now and (live is not None or len(attempts) < exam.max_attempts),
        "blocked_reason": "" if open_now else reason,
        "seconds_until_start": max(0, int((starts - svc.now()).total_seconds())) if starts else 0,
        "server_time": svc.now(),
    }


@router.post("/exams/{exam_id}/acknowledge")
def acknowledge(exam_id: int, db: Session = Depends(get_db),
                user: User = Depends(require_candidate)):
    link = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user.id))
    if not link:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You are not registered for this exam")
    if link.acknowledged_at is None:
        link.acknowledged_at = svc.now()
        db.commit()
    return {"acknowledged": True, "at": link.acknowledged_at}


@router.post("/exams/{exam_id}/start")
def start(exam_id: int, request: Request, db: Session = Depends(get_db),
          user: User = Depends(require_candidate)):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    link = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user.id))
    if not link:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not assigned to this exam")
    # Enforced here, not only in the UI: "I have read the rules" has to mean
    # something, so it is a precondition of the attempt existing.
    if link.acknowledged_at is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Read and accept the exam instructions first")

    open_now, reason = svc.exam_is_open(exam)
    if not open_now:
        raise HTTPException(status.HTTP_403_FORBIDDEN, reason)

    try:
        attempt = svc.start_attempt(db, exam, user.id, client_ip(request),
                                    request.headers.get("user-agent", ""))
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    audit.record(db, actor_id=user.id, action="attempt.start", entity="attempt",
                 entity_id=attempt.id, ip=client_ip(request))
    db.commit()
    return {"attempt_id": attempt.id}


@router.get("/attempts/{attempt_id}")
def get_attempt(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    attempt = _get_attempt(db, attempt_id, user)
    exam = db.get(Exam, attempt.exam_id)

    if attempt.status is AttemptStatus.IN_PROGRESS and svc.is_expired(attempt):
        svc.submit_attempt(db, attempt, AttemptStatus.EXPIRED)

    items = db.scalars(
        select(AttemptQuestion)
        .where(AttemptQuestion.attempt_id == attempt.id)
        .options(
            selectinload(AttemptQuestion.exam_question)
            .selectinload(ExamQuestion.question)
            .selectinload(Question.options),
            selectinload(AttemptQuestion.exam_question).selectinload(ExamQuestion.section),
            selectinload(AttemptQuestion.exam_question)
            .selectinload(ExamQuestion.question)
            .selectinload(Question.test_cases),
        )
        .order_by(AttemptQuestion.position)
    ).all()

    answers = {
        a.question_id: a
        for a in db.scalars(select(CandidateAnswer).where(
            CandidateAnswer.attempt_id == attempt.id)).all()
    }

    return {
        "attempt": {
            "id": attempt.id,
            "status": attempt.status.value,
            "started_at": attempt.started_at,
            "expires_at": attempt.expires_at,
            "remaining_seconds": svc.remaining_seconds(attempt),
            "violation_count": attempt.violation_count,
            "flagged": attempt.flagged,
        },
        "exam": {
            "id": exam.id,
            "title": exam.title,
            "allow_navigation": exam.allow_navigation,
            "require_fullscreen": exam.require_fullscreen,
            "violation_warn_at": exam.violation_warn_at,
            "violation_flag_at": exam.violation_flag_at,
            "violation_autosubmit_at": exam.violation_autosubmit_at,
        },
        "questions": [
            _serialize_question(i, attempt, answers.get(i.exam_question.question_id)) for i in items
        ],
    }


@router.get("/attempts/{attempt_id}/time")
def time_left(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    """The clock, from the server. The browser's own timer is decoration."""
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status is AttemptStatus.IN_PROGRESS and svc.is_expired(attempt):
        svc.submit_attempt(db, attempt, AttemptStatus.EXPIRED)
    return {
        "remaining_seconds": svc.remaining_seconds(attempt),
        "status": attempt.status.value,
        "server_time": svc.now(),
    }


@router.put("/attempts/{attempt_id}/answers/{question_id}")
def save_answer(
    attempt_id: int, question_id: int, body: AnswerIn, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    attempt = _get_attempt(db, attempt_id, user)
    _enforce_live(db, attempt)

    item = db.scalar(
        select(AttemptQuestion)
        .join(ExamQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
        .where(AttemptQuestion.attempt_id == attempt.id, ExamQuestion.question_id == question_id)
        .options(selectinload(AttemptQuestion.exam_question).selectinload(ExamQuestion.question))
    )
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That question is not on your paper")

    question = item.exam_question.question
    answer = db.scalar(select(CandidateAnswer).where(
        CandidateAnswer.attempt_id == attempt.id, CandidateAnswer.question_id == question_id))
    if answer is None:
        answer = CandidateAnswer(attempt_id=attempt.id, question_id=question_id,
                                 max_score=item.exam_question.effective_marks)
        db.add(answer)

    # Autosave writes the payload only. Scores are never computed here, so a
    # candidate cannot learn whether an answer was right by watching responses.
    answer.payload = body.payload
    answer.max_score = item.exam_question.effective_marks

    marked = None
    if body.state in ("marked", "answered_marked"):
        marked = True
    elif body.state in ("visited", "answered"):
        marked = False
    svc.set_state(item, svc.has_answer(question, body.payload), marked)
    if item.visited_at is None:
        item.visited_at = svc.now()

    db.commit()
    return {"saved": True, "state": item.state.value, "remaining_seconds": svc.remaining_seconds(attempt)}


@router.post("/attempts/{attempt_id}/visit/{question_id}")
def mark_visited(attempt_id: int, question_id: int, db: Session = Depends(get_db),
                 user: User = Depends(require_candidate)):
    attempt = _get_attempt(db, attempt_id, user)
    _enforce_live(db, attempt)
    item = db.scalar(
        select(AttemptQuestion)
        .join(ExamQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
        .where(AttemptQuestion.attempt_id == attempt.id, ExamQuestion.question_id == question_id)
    )
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That question is not on your paper")
    if item.state is QuestionState.NOT_VISITED:
        item.state = QuestionState.VISITED
        item.visited_at = svc.now()
        db.commit()
    return {"state": item.state.value}


@router.post("/attempts/{attempt_id}/events")
def record_event(
    attempt_id: int, body: EventIn, db: Session = Depends(get_db),
    user: User = Depends(require_candidate),
):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        return {"recorded": False}

    event_type = body.type.upper()[:48]
    db.add(ExamEvent(attempt_id=attempt.id, type=event_type, payload=body.payload))

    exam = db.get(Exam, attempt.exam_id)
    action = "none"
    if event_type in VIOLATION_EVENTS:
        attempt.violation_count += 1
        if exam.violation_flag_at and attempt.violation_count >= exam.violation_flag_at:
            attempt.flagged = True
            action = "flagged"
        elif exam.violation_warn_at and attempt.violation_count >= exam.violation_warn_at:
            action = "warn"
        if exam.violation_autosubmit_at and attempt.violation_count >= exam.violation_autosubmit_at:
            svc.submit_attempt(db, attempt, AttemptStatus.TERMINATED)
            action = "terminated"

    db.commit()
    return {
        "recorded": True,
        "violation_count": attempt.violation_count,
        "flagged": attempt.flagged,
        "action": action,
    }


@router.post("/attempts/{attempt_id}/submit")
def submit(attempt_id: int, request: Request, db: Session = Depends(get_db),
           user: User = Depends(require_candidate)):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status is not AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "This attempt is already submitted")

    svc.submit_attempt(db, attempt, AttemptStatus.SUBMITTED)
    audit.record(db, actor_id=user.id, action="attempt.submit", entity="attempt",
                 entity_id=attempt.id, ip=client_ip(request))
    db.commit()

    # Deliberately no score here, and none at all unless the exam publishes it.
    # A hiring assessment confirms receipt; it does not hand out marks.
    return _submission_summary(db, attempt, db.get(Exam, attempt.exam_id))


def _submission_summary(db: Session, attempt: ExamAttempt, exam: Exam) -> dict:
    """What the candidate is allowed to know: that it arrived, and what they did."""
    items = db.scalars(
        select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt.id)
    ).all()
    answered = sum(
        1 for i in items
        if i.state in (QuestionState.ANSWERED, QuestionState.ANSWERED_MARKED)
    )
    started = svc._aware(attempt.started_at)
    submitted = svc._aware(attempt.submitted_at) or svc.now()

    return {
        "submitted": True,
        "status": attempt.status.value,
        "exam_title": exam.title,
        "answered": answered,
        "total": len(items),
        "submitted_at": attempt.submitted_at,
        "time_taken_minutes": round((submitted - started).total_seconds() / 60, 1),
        "results_visible": exam.show_results_to_candidate,
        "feedback_given": attempt.feedback_at is not None,
    }


@router.post("/attempts/{attempt_id}/feedback")
def leave_feedback(
    attempt_id: int, body: FeedbackIn,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    """Candidates see no marks, so this is the only signal they can send back."""
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status is AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Submit the exam first")

    attempt.feedback_rating = body.rating
    attempt.feedback_comment = body.comment.strip() or None
    attempt.feedback_at = svc.now()
    db.commit()
    return {"recorded": True}


@router.get("/attempts/{attempt_id}/result")
def my_result(attempt_id: int, db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    attempt = _get_attempt(db, attempt_id, user)
    if attempt.status is AttemptStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Submit the exam first")
    exam = db.get(Exam, attempt.exam_id)

    summary = _submission_summary(db, attempt, exam)
    if not exam.show_results_to_candidate:
        return summary

    rows = db.scalars(
        select(CandidateAnswer)
        .where(CandidateAnswer.attempt_id == attempt.id)
        .options(selectinload(CandidateAnswer.question))
    ).all()

    sections: dict[str, dict] = {}
    for row in rows:
        key = row.question.module
        bucket = sections.setdefault(key, {"module": key, "score": 0.0, "max_score": 0.0})
        bucket["score"] += row.final_score
        bucket["max_score"] += row.max_score

    out = {
        **summary,
        "grading_pending": svc.grading_pending(db, attempt.id),
        "score": attempt.final_score,
        "max_score": attempt.max_score,
        "percentage": attempt.percentage,
        "passed": attempt.passed,
        "sections": sorted(sections.values(), key=lambda s: s["module"]),
    }
    # Correct answers stay hidden unless the exam explicitly publishes them.
    if exam.reveal_correct_answers:
        out["questions"] = [
            {
                "title": r.question.title,
                "your_score": r.final_score,
                "max_score": r.max_score,
                "is_correct": r.is_correct,
            }
            for r in rows
        ]
    return out


# --------------------------------------------------------------------------- #
# self-enrolment
# --------------------------------------------------------------------------- #
@router.get("/open-exams")
def open_exams(db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    """Exams a candidate may join right now.

    Only published exams with registration open are listed, and an exam the
    candidate already joined is excluded rather than shown as unavailable.
    """
    joined = {
        row.exam_id
        for row in db.scalars(select(ExamCandidate).where(ExamCandidate.user_id == user.id)).all()
    }
    exams = db.scalars(
        select(Exam).where(
            Exam.registration_open.is_(True),
            Exam.status.in_([ExamStatus.SCHEDULED, ExamStatus.LIVE]),
        ).order_by(Exam.id.desc())
    ).all()

    return [
        {
            "id": e.id,
            "title": e.title,
            "description": e.description,
            "duration_minutes": e.duration_minutes,
            "starts_at": e.starts_at,
            "ends_at": e.ends_at,
            "question_count": len(e.exam_questions),
            "total_marks": sum(q.effective_marks for q in e.exam_questions),
            "passing_percent": e.passing_percent,
            "requires_code": bool(e.registration_code),
        }
        for e in exams if e.id not in joined
    ]


@router.post("/exams/{exam_id}/enrol")
def enrol(
    exam_id: int, body: EnrolIn, request: Request,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    if not exam.registration_open:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration for this exam is closed")
    if exam.status not in (ExamStatus.SCHEDULED, ExamStatus.LIVE):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This exam is not open for registration")

    if not rate_limit.hit(f"enrol:{user.id}", "20/300"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts, wait a moment")

    if exam.registration_code:
        given = (body.code or "").strip()
        if not hmac.compare_digest(given.lower(), exam.registration_code.strip().lower()):
            audit.record(db, actor_id=user.id, action="exam.enrol_rejected", entity="exam",
                         entity_id=exam_id, ip=client_ip(request))
            db.commit()
            raise HTTPException(status.HTTP_403_FORBIDDEN, "That registration code is not correct")

    existing = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user.id))
    if existing:
        return {"enrolled": True, "already": True}

    db.add(ExamCandidate(exam_id=exam_id, user_id=user.id))
    audit.record(db, actor_id=user.id, action="exam.enrol", entity="exam",
                 entity_id=exam_id, ip=client_ip(request))
    db.commit()
    return {"enrolled": True, "already": False}


@router.post("/attempts/{attempt_id}/hint/{question_id}")
def reveal_hint(
    attempt_id: int, question_id: int,
    db: Session = Depends(get_db), user: User = Depends(require_candidate),
):
    """Hints are served on request and the request is recorded, so a reviewer
    can see who needed one."""
    attempt = _get_attempt(db, attempt_id, user)
    _enforce_live(db, attempt)

    item = db.scalar(
        select(AttemptQuestion)
        .join(ExamQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
        .where(AttemptQuestion.attempt_id == attempt.id, ExamQuestion.question_id == question_id)
        .options(selectinload(AttemptQuestion.exam_question).selectinload(ExamQuestion.question))
    )
    if not item:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That question is not on your paper")

    hint = item.exam_question.question.hint
    if not hint:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No hint for this question")

    db.add(ExamEvent(attempt_id=attempt.id, type="HINT_VIEWED",
                     payload={"question_id": question_id}))
    db.commit()
    return {"hint": hint}
