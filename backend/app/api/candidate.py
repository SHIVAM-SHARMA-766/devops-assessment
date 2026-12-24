"""Candidate-facing API: my exams, the attempt, answers, events, submission."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_candidate
from app.config import settings
from app.core import audit, rate_limit
from app.core.codes import normalise_code
from app.core.security import derive_flag, hash_password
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
    User,
)
from app.schemas import AnswerIn, EnrolIn, EventIn, FeedbackIn
from sqlalchemy.exc import IntegrityError
from app.services import attempts as svc, candidate_view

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
    """What the browser gets for one question of a live attempt.

    The shape itself lives in `services.candidate_view`, shared with the admin
    preview. Two implementations of "what the candidate sees" is how a question
    came to be served without the snippet it was asking about.
    """
    exam_question = item.exam_question
    return candidate_view.question_payload(
        exam_question.question,
        marks=exam_question.effective_marks,
        position=item.position,
        state=item.state.value,
        option_order=item.option_order,
        section=exam_question.section.name if exam_question.section else None,
        answer=(answer.payload if answer else {}) or {},
    )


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
        shape = svc.paper_shape(db, exam)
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
            "negative_marking": exam.negative_marking,
            "acknowledged": link.acknowledged_at is not None if link else False,
            "seconds_until_start": seconds_until_start,
            # What this candidate is served, not what the exam holds: a pooled
            # exam that promises sixty questions and hands out forty would
            # otherwise have the candidate budgeting their hour for the wrong
            # paper.
            "question_count": shape["question_count"],
            "total_marks": shape["marks_low"],
            "marks_high": shape["marks_high"],
            "held_count": len(exam.exam_questions),
            "breakdown": shape["types"],
            "passing_percent": exam.passing_percent,
            "violation_flag_at": exam.violation_flag_at,
        })
    return out


@router.post("/enrol", status_code=status.HTTP_201_CREATED)
def enrol(body: EnrolIn, request: Request,
          db: Session = Depends(get_db), user: User = Depends(require_candidate)):
    """Add another exam to a signed-in candidate's list, by its code.

    The counterpart to public registration for someone who already has an
    account: same opaque answer for a bad or closed code, a password chosen for
    this exam alone (so two registrations stay independent), and a clear refusal
    if they are already on it. The session stays scoped to whatever exam it was
    for; the new one is sat by signing in again with its code.
    """
    ip = client_ip(request)
    if not rate_limit.hit(f"enrol:{user.id}", settings.rate_limit_register_ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many attempts, wait a moment")

    exam = db.scalar(select(Exam).where(Exam.registration_code == normalise_code(body.code)))
    # One message for a wrong code, a closed exam and an unpublished one: a
    # signed-in candidate must not be able to probe which codes exist either.
    if (exam is None
            or not exam.registration_open
            or exam.status not in (ExamStatus.SCHEDULED, ExamStatus.LIVE)):
        raise HTTPException(status.HTTP_404_NOT_FOUND,
                            "That exam code is not valid, or registration has closed")

    if db.scalar(select(ExamCandidate).where(ExamCandidate.exam_id == exam.id,
                                             ExamCandidate.user_id == user.id)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "You are already registered for this exam.")

    db.add(ExamCandidate(exam_id=exam.id, user_id=user.id,
                         password_hash=hash_password(body.password)))
    try:
        db.flush()
    except IntegrityError:
        # Two taps of the button racing each other; the first one already made it.
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "You are already registered for this exam.") from None
    audit.record(db, actor_id=user.id, action="candidate.enrol", entity="exam",
                 entity_id=exam.id, ip=ip)
    db.commit()
    return {"enrolled": True, "exam_id": exam.id, "title": exam.title}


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
    shape = svc.paper_shape(db, exam)
    attempts = db.scalars(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.user_id == user.id)).all()
    live = next((a for a in attempts if a.status is AttemptStatus.IN_PROGRESS), None)

    return {
        "exam": {
            "id": exam.id, "title": exam.title, "description": exam.description,
            "duration_minutes": exam.duration_minutes,
            "starts_at": exam.starts_at, "ends_at": exam.ends_at,
            "question_count": shape["question_count"],
            "total_marks": shape["marks_low"],
            "marks_high": shape["marks_high"],
            "held_count": len(exam.exam_questions),
            "breakdown": shape["types"],
            "passing_percent": exam.passing_percent,
            "require_fullscreen": exam.require_fullscreen,
            "negative_marking": exam.negative_marking,
            "violation_flag_at": exam.violation_flag_at,
            # Both thresholds the rules page describes: without this the page
            # could never warn that the attempt auto-submits after N exits,
            # even when the exam is set to, and the candidate would learn it
            # only when the exam was taken out of their hands mid-paper.
            "violation_autosubmit_at": exam.violation_autosubmit_at,
            # Said before they agree to sit, not sprung on them at the gate.
            "require_camera": exam.require_camera,
            "require_screen": exam.require_screen,
            "require_mic": exam.require_mic,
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
            "negative_marking": exam.negative_marking,
            "violation_warn_at": exam.violation_warn_at,
            "violation_flag_at": exam.violation_flag_at,
            "violation_autosubmit_at": exam.violation_autosubmit_at,
            # What this exam watches. The candidate's own page needs it to ask
            # for the right permissions and to say, while it is happening, what
            # is being watched.
            "require_camera": exam.require_camera,
            "require_screen": exam.require_screen,
            "require_mic": exam.require_mic,
        },
        "proctor": {
            # What an invigilator has already excused this candidate from, and
            # whether they are still waiting on an answer. On the attempt, not
            # the exam: everybody else is still asked.
            "waived": list(attempt.proctor_waived or []),
            "request": attempt.proctor_request,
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

    # Claim the row before writing to it.
    #
    # Autosave is not one request at a time: a debounce can fire while the
    # candidate is clicking Next, and a slow save overlaps the one behind it.
    # Selecting and then inserting meant both requests found nothing, both
    # inserted, and the second lost the unique constraint — a 500 on a save the
    # candidate was told had happened. The insert is a no-op when the row is
    # already there, and the select after it sees whichever request won.
    db.execute(
        pg_insert(CandidateAnswer)
        .values(attempt_id=attempt.id, question_id=question_id, payload={},
                max_score=item.exam_question.effective_marks)
        .on_conflict_do_nothing(index_elements=["attempt_id", "question_id"])
    )
    answer = db.scalar(select(CandidateAnswer).where(
        CandidateAnswer.attempt_id == attempt.id, CandidateAnswer.question_id == question_id))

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

    # Grouped by question type rather than by tag: a question carries several
    # tags, so a tag breakdown would count the same marks more than once and
    # the parts would not sum to the whole.
    sections: dict[str, dict] = {}
    for row in rows:
        key = row.question.type.value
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


# Browsing and joining exams from inside the app is gone. A candidate account
# only exists because someone registered with an exam code at /public/register,
# and a session is scoped to that exam, so there was nothing left for those
# endpoints to do except offer a second, weaker way in.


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
