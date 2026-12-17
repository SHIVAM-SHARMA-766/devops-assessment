"""Admin: exams, sections, question assignment, candidate assignment."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.core.codes import normalise_code, unique_exam_code
from app.core.security import hash_password
from app.services import attempts as svc, candidate_view
from app.services.attempts import pool_shortfall
from app.db import get_db
from app.models import (
    AttemptStatus,
    QuestionType,
    Exam,
    ExamAttempt,
    ExamCandidate,
    ExamQuestion,
    ExamRow,
    ExamSection,
    ExamStatus,
    Question,
    Role,
    User,
)
from app.schemas import (
    ExamIn,
    ExamOut,
    ExamQuestionIn,
    SectionIn,
    SectionOut,
    UserOut,
)

router = APIRouter(prefix="/admin", tags=["admin:exams"])


def _get_exam(db: Session, exam_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    return exam


@router.get("/exams", response_model=list[ExamOut])
def list_exams(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(
        select(Exam).options(selectinload(Exam.sections)).order_by(Exam.id.desc())
    ).all()


@router.post("/exams", response_model=ExamOut, status_code=status.HTTP_201_CREATED)
def create_exam(
    body: ExamIn, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise HTTPException(422, "The exam window must end after it starts")

    data = body.model_dump()
    # The code is allocated here, not typed by an admin, because it has to be
    # unique across every exam and a person choosing one will eventually reuse
    # last year's. An admin can still override it afterwards.
    requested = normalise_code(data.pop("registration_code", None))
    exam = Exam(**data, created_by_id=admin.id)
    if requested:
        if db.scalar(select(Exam).where(Exam.registration_code == requested)):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Another exam already uses the code '{requested}'")
        exam.registration_code = requested
    else:
        exam.registration_code = unique_exam_code(db)
    if body.starts_at:
        exam.status = ExamStatus.SCHEDULED
    db.add(exam)
    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.create", entity="exam",
                 entity_id=exam.id, payload={"title": exam.title}, ip=client_ip(request))
    db.commit()
    return exam


# Everything about an exam that describes the paper, as opposed to the sitting
# of it. Listed rather than copied wholesale so that a field added later is a
# deliberate decision about which side of that line it falls on.
PAPER_SETTINGS = (
    "description", "duration_minutes", "max_attempts", "passing_percent",
    "shuffle_questions", "shuffle_options", "allow_navigation",
    "show_results_to_candidate", "reveal_correct_answers", "pool_counts",
    "restrict_to_window", "freshness_exams", "skip_retaker_seen",
    "negative_marking", "form_id",
)


@router.post("/exams/{exam_id}/duplicate", response_model=ExamOut,
             status_code=status.HTTP_201_CREATED)
def duplicate_exam(
    exam_id: int, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Copy the paper, not the sitting of it.

    Running the same assessment for the next batch means the same blueprint,
    the same shortlist, the same settings — and emphatically not the same
    candidates, attempts, results or registration code. Rebuilding it by hand
    is twenty minutes of clicking and one forgotten toggle away from a paper
    that is not the one that was agreed.

    The copy is a draft with registration closed, because a copy that arrived
    live with a code people could already use would be worse than no copy.
    """
    source = db.get(Exam, exam_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")

    copy = Exam(
        title=f"{source.title} (copy)"[:255],
        created_by_id=admin.id,
        status=ExamStatus.DRAFT,
        # Deliberately not carried over: the window belongs to a sitting, and a
        # copy that inherited last month's dates would be a paper that closed
        # before anyone opened it.
        starts_at=None, ends_at=None,
        registration_open=False,
        registration_code=unique_exam_code(db),
        **{field: getattr(source, field) for field in PAPER_SETTINGS},
    )
    db.add(copy)
    db.flush()

    # Sections and rows first: the question links point at both, and the copies
    # have to point at the copies rather than the originals.
    sections = {}
    for original in db.scalars(select(ExamSection).where(ExamSection.exam_id == exam_id)
                               .order_by(ExamSection.position)).all():
        made = ExamSection(exam_id=copy.id, name=original.name,
                           description=original.description, position=original.position)
        db.add(made)
        db.flush()
        sections[original.id] = made.id

    rows = {}
    for original in db.scalars(select(ExamRow).where(ExamRow.exam_id == exam_id)
                               .order_by(ExamRow.position)).all():
        made = ExamRow(exam_id=copy.id, tags=list(original.tags or []),
                       question_type=original.question_type, difficulty=original.difficulty,
                       pick_count=original.pick_count, serve_count=original.serve_count,
                       marks=original.marks, position=original.position)
        db.add(made)
        db.flush()
        rows[original.id] = made.id

    questions = db.scalars(select(ExamQuestion).where(ExamQuestion.exam_id == exam_id)
                           .order_by(ExamQuestion.position)).all()
    for link in questions:
        db.add(ExamQuestion(
            exam_id=copy.id, question_id=link.question_id, position=link.position,
            marks_override=link.marks_override,
            section_id=sections.get(link.section_id),
            row_id=rows.get(link.row_id),
        ))

    db.commit()
    db.refresh(copy)
    audit.record(db, actor_id=admin.id, action="exam.duplicate", entity="exam",
                 entity_id=copy.id,
                 payload={"from": exam_id, "title": copy.title,
                          "questions": len(questions), "rows": len(rows)},
                 ip=client_ip(request))
    db.commit()
    return copy


@router.get("/exams/{exam_id}/preview")
def preview_exam(
    exam_id: int, seed: str = "preview",
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """The paper this exam would serve, without creating an attempt to see it.

    Built by the same draw a candidate gets and serialized by the same function,
    so what an author reads here is what a candidate is sent — the alternative
    is a second description of the paper, which is how a question once went out
    missing the code snippet it was asking about.

    One draw of many where the exam uses blueprint rows or pools: two candidates
    are not served the same paper, and the seed is what picks between them, so
    an author can look at somebody else's.
    """
    exam = _get_exam(db, exam_id)
    paper = svc.draw_paper(db, exam, seed=f"{seed}:{exam.id}")

    questions = []
    for position, (link, option_ids) in enumerate(paper, start=1):
        payload = candidate_view.question_payload(
            link.question,
            marks=link.effective_marks,
            position=position,
            option_order=option_ids,
            section=link.section.name if link.section else None,
        )
        # The author is the one reading this, so the key comes too — in its own
        # block, the way the question preview keeps it.
        payload["author"] = candidate_view.author_extras(link.question)
        questions.append(payload)

    drawn_from = db.scalar(select(func.count()).select_from(ExamQuestion)
                           .where(ExamQuestion.exam_id == exam.id)) or 0
    return {
        "exam": {
            "id": exam.id, "title": exam.title, "status": exam.status.value,
            "duration_minutes": exam.duration_minutes,
            "allow_navigation": exam.allow_navigation,
            "negative_marking": exam.negative_marking,
            "shuffle_questions": exam.shuffle_questions,
        },
        "questions": questions,
        "marks": round(sum(q["marks"] for q in questions), 2),
        "held": drawn_from,
        # Whether every candidate sits this same paper, or a draw from a larger
        # set — which changes what this preview is evidence of.
        "varies": drawn_from > len(questions),
        "seed": seed,
    }


@router.get("/exams/{exam_id}", response_model=ExamOut)
def get_exam(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return _get_exam(db, exam_id)


@router.put("/exams/{exam_id}", response_model=ExamOut)
def update_exam(
    exam_id: int, body: ExamIn, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    exam = _get_exam(db, exam_id)
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise HTTPException(422, "The exam window must end after it starts")

    data = body.model_dump()

    # Once an exam is live the paper is fixed. Two candidates sitting the same
    # exam an hour apart must have been asked the same thing, and a candidate
    # halfway through has already been served a paper built from these rules.
    # Only the things that cannot change the paper stay editable.
    if exam.status is ExamStatus.LIVE:
        unlocked = {"description", "ends_at", "registration_open",
                    "registration_code", "form_id", "show_results_to_candidate",
                    "reveal_correct_answers"}
        changed = [
            key for key, value in data.items()
            if key not in unlocked and getattr(exam, key, None) != value
        ]
        if changed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This exam is live, so " + ", ".join(sorted(changed)) +
                " cannot change. Close it first, or extend the closing time instead.")
        if body.ends_at and exam.ends_at and body.ends_at < svc._aware(exam.ends_at):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A live exam's closing time can be extended, not brought forward.")

    requested = normalise_code(data.pop("registration_code", None))
    if requested and requested != (exam.registration_code or ""):
        if db.scalar(select(Exam).where(Exam.registration_code == requested,
                                        Exam.id != exam_id)):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Another exam already uses the code '{requested}'")
        exam.registration_code = requested
    for key, value in data.items():
        setattr(exam, key, value)
    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.update", entity="exam",
                 entity_id=exam.id, ip=client_ip(request))
    db.commit()
    return exam


@router.post("/exams/{exam_id}/status", response_model=ExamOut)
def set_status(
    exam_id: int, status_value: str, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    exam = _get_exam(db, exam_id)
    try:
        new_status = ExamStatus(status_value)
    except ValueError:
        raise HTTPException(422, f"Unknown status '{status_value}'")

    if new_status is ExamStatus.LIVE:
        if not exam.exam_questions:
            raise HTTPException(422, "Cannot publish an exam with no questions")
        shortfall = pool_shortfall(db, exam)
        if shortfall:
            detail = "; ".join(
                f"{qtype}: {need} to serve but only {have} on the exam"
                for qtype, (have, need) in sorted(shortfall.items()))
            raise HTTPException(422, f"Not enough questions for the pool — {detail}")

    exam.status = new_status
    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.status", entity="exam",
                 entity_id=exam.id, payload={"status": new_status.value}, ip=client_ip(request))
    db.commit()
    return exam


@router.get("/exams/{exam_id}/deletion-impact")
def deletion_impact(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What deleting this exam would destroy.

    Shown before the confirmation, because "are you sure" is not a useful
    question when the answer depends on how much work is about to be lost.
    """
    exam = _get_exam(db, exam_id)
    attempts = db.scalars(select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)).all()
    return {
        "title": exam.title,
        "registrations": db.scalar(
            select(func.count(ExamCandidate.id)).where(ExamCandidate.exam_id == exam_id)),
        "attempts": len(attempts),
        "submitted": sum(1 for a in attempts if a.status is not AttemptStatus.IN_PROGRESS),
        "in_progress": sum(1 for a in attempts if a.status is AttemptStatus.IN_PROGRESS),
        # The bank is untouched: an exam references questions, it does not own them.
        "questions_kept": len(exam.exam_questions),
    }


@router.delete("/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(
    exam_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    """Delete an exam and everything recorded against it.

    Refused while someone is still sitting it: the candidate would lose their
    work mid-answer with no explanation.
    """
    exam = _get_exam(db, exam_id)
    live = db.scalar(
        select(func.count(ExamAttempt.id)).where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.status == AttemptStatus.IN_PROGRESS))
    if live:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{live} candidate(s) are sitting this exam right now. Close it and wait "
            "for them to finish, or end their attempts first.")

    audit.record(db, actor_id=admin.id, action="exam.delete", entity="exam",
                 entity_id=exam.id,
                 payload={"title": exam.title, "code": exam.registration_code},
                 ip=client_ip(request))
    db.delete(exam)
    db.commit()


@router.delete("/exams/{exam_id}/candidates/{user_id}/record", status_code=204)
def delete_candidate_record(
    exam_id: int, user_id: int, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Remove one candidate's registration and attempts from this exam.

    Their account survives — they may be registered for other exams — but
    everything they did on this one goes, so they can be asked to sit it again.
    """
    _get_exam(db, exam_id)
    link = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user_id))
    attempts = db.scalars(select(ExamAttempt).where(
        ExamAttempt.exam_id == exam_id, ExamAttempt.user_id == user_id)).all()
    if not link and not attempts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No record for that candidate")

    audit.record(db, actor_id=admin.id, action="exam.delete_candidate_record",
                 entity="exam", entity_id=exam_id,
                 payload={"user_id": user_id, "attempts": len(attempts)},
                 ip=client_ip(request))
    for attempt in attempts:
        db.delete(attempt)
    if link:
        db.delete(link)
    db.commit()


# ---------------------------------------------------------------- sections -- #
@router.put("/exams/{exam_id}/pool")
def set_pool(
    exam_id: int, counts: dict[str, int], request: Request = None,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """How many questions of each type each candidate is served.

    Refused if the exam does not hold enough to draw from, because the
    alternative is discovering it when the first candidate gets a short paper.
    """
    exam = _get_exam(db, exam_id)
    cleaned = {k: int(v) for k, v in counts.items() if int(v) > 0}
    for qtype in cleaned:
        try:
            QuestionType(qtype)
        except ValueError:
            raise HTTPException(422, f"Unknown question type '{qtype}'") from None

    exam.pool_counts = cleaned
    db.flush()
    shortfall = pool_shortfall(db, exam)
    if shortfall:
        db.rollback()
        detail = "; ".join(
            f"you asked for {need} {qtype} question(s) but the exam has {have}"
            for qtype, (have, need) in sorted(shortfall.items()))
        raise HTTPException(422, detail)

    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.pool", entity="exam",
                 entity_id=exam.id, payload=cleaned,
                 ip=client_ip(request) if request else None)
    db.commit()
    return {"pool_counts": exam.pool_counts}


@router.get("/exams/{exam_id}/pool")
def get_pool(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What the exam holds per type, what it serves, and whether that adds up."""
    exam = _get_exam(db, exam_id)
    links = db.scalars(
        select(ExamQuestion).where(ExamQuestion.exam_id == exam_id)
        .options(selectinload(ExamQuestion.question))
    ).all()

    rows = []
    for qtype in QuestionType:
        bucket = [l for l in links if l.question.type is qtype]
        if not bucket:
            continue
        served = int((exam.pool_counts or {}).get(qtype.value, 0)) or len(bucket)
        marks = sorted({l.effective_marks for l in bucket})
        rows.append({
            "type": qtype.value,
            "available": len(bucket),
            "served": served,
            "pooled": served < len(bucket),
            # Drawing from questions worth different marks means two candidates
            # sit papers out of different totals. Scoring is a percentage so it
            # still compares, but the admin should know.
            "uneven_marks": len(marks) > 1,
            "marks": marks,
        })

    return {
        "pool_counts": exam.pool_counts or {},
        "types": rows,
        "total_available": len(links),
        "total_served": sum(r["served"] for r in rows),
    }


@router.get("/exams/{exam_id}/overview")
def exam_overview(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Everything about one exam on one screen: the code to hand out, who has
    registered, and how far each of them got."""
    exam = _get_exam(db, exam_id)

    links = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id)
        .options(selectinload(ExamCandidate.user))
        .order_by(ExamCandidate.id.desc())
    ).all()
    attempts = db.scalars(
        select(ExamAttempt).where(ExamAttempt.exam_id == exam_id)
        .order_by(ExamAttempt.id.desc())
    ).all()

    latest: dict[int, ExamAttempt] = {}
    for attempt in attempts:
        latest.setdefault(attempt.user_id, attempt)

    rows, counts = [], {"registered": len(links), "not_started": 0,
                        "in_progress": 0, "completed": 0, "flagged": 0}
    for link in links:
        attempt = latest.get(link.user_id)
        if attempt is None:
            status_label = "not_started"
            counts["not_started"] += 1
        elif attempt.status is AttemptStatus.IN_PROGRESS:
            status_label = "in_progress"
            counts["in_progress"] += 1
        else:
            status_label = attempt.status.value
            counts["completed"] += 1
        if attempt is not None and attempt.flagged:
            counts["flagged"] += 1

        rows.append({
            "user_id": link.user.id,
            "candidate_id": link.user.candidate_id,
            "name": link.user.full_name,
            "email": link.user.email,
            "phone": link.user.phone,
            "registered_at": link.created_at,
            "acknowledged": link.acknowledged_at is not None,
            "status": status_label,
            "attempt_id": attempt.id if attempt else None,
            "submitted_at": attempt.submitted_at if attempt else None,
            "score": (attempt.final_score if attempt and
                      attempt.status is not AttemptStatus.IN_PROGRESS else None),
            "max_score": attempt.max_score if attempt else None,
            "passed": (attempt.passed if attempt and
                       attempt.status is not AttemptStatus.IN_PROGRESS else None),
            "flagged": attempt.flagged if attempt else False,
            "violations": attempt.violation_count if attempt else 0,
        })

    return {
        "exam": {
            "id": exam.id, "title": exam.title, "status": exam.status.value,
            "registration_code": exam.registration_code,
            "registration_open": exam.registration_open,
            "duration_minutes": exam.duration_minutes,
            "starts_at": exam.starts_at, "ends_at": exam.ends_at,
            "passing_percent": exam.passing_percent,
            "question_count": len(exam.exam_questions),
            "total_marks": sum(q.effective_marks for q in exam.exam_questions),
        },
        "summary": counts,
        "candidates": rows,
    }


@router.post("/exams/{exam_id}/sections", response_model=SectionOut, status_code=201)
def add_section(
    exam_id: int, body: SectionIn, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    _get_exam(db, exam_id)
    section = ExamSection(exam_id=exam_id, **body.model_dump())
    db.add(section)
    db.commit()
    db.refresh(section)
    return section


@router.delete("/exams/{exam_id}/sections/{section_id}", status_code=204)
def delete_section(
    exam_id: int, section_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    section = db.get(ExamSection, section_id)
    if not section or section.exam_id != exam_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Section not found")
    db.delete(section)
    db.commit()


# --------------------------------------------------------------- questions -- #
@router.get("/exams/{exam_id}/questions")
def list_exam_questions(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _get_exam(db, exam_id)
    rows = db.scalars(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam_id)
        .options(selectinload(ExamQuestion.question))
        .order_by(ExamQuestion.position)
    ).all()
    return [
        {
            "id": r.id,
            "question_id": r.question_id,
            "section_id": r.section_id,
            "position": r.position,
            "marks": r.effective_marks,
            "code": r.question.code,
            "title": r.question.title,
            "type": r.question.type.value,
            "tags": r.question.tags,
            "difficulty": r.question.difficulty.value,
        }
        for r in rows
    ]


@router.post("/exams/{exam_id}/questions", status_code=201)
def add_exam_question(
    exam_id: int, body: ExamQuestionIn, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    _get_exam(db, exam_id)
    question = db.get(Question, body.question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    # A draft is unfinished by the author's own account. Refusing it here is the
    # difference between "not ready" and "on someone's paper tomorrow".
    if question.is_draft:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"'{question.code}' is still a draft")
    if db.scalar(
        select(ExamQuestion).where(
            ExamQuestion.exam_id == exam_id, ExamQuestion.question_id == body.question_id
        )
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "That question is already on this exam")

    if body.section_id:
        section = db.get(ExamSection, body.section_id)
        if not section or section.exam_id != exam_id:
            raise HTTPException(422, "Section does not belong to this exam")

    position = body.position or (
        db.scalar(select(func.coalesce(func.max(ExamQuestion.position), 0)).where(
            ExamQuestion.exam_id == exam_id)) + 1
    )
    link = ExamQuestion(
        exam_id=exam_id, question_id=body.question_id, section_id=body.section_id,
        position=position, marks_override=body.marks_override,
    )
    db.add(link)
    db.commit()
    return {"id": link.id, "position": link.position}


@router.delete("/exams/{exam_id}/questions/{link_id}", status_code=204)
def remove_exam_question(
    exam_id: int, link_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    link = db.get(ExamQuestion, link_id)
    if not link or link.exam_id != exam_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question is not on this exam")
    db.delete(link)
    db.commit()


# -------------------------------------------------------------- candidates -- #
@router.get("/candidates", response_model=list[UserOut])
def list_candidates(search: str | None = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    stmt = select(User).where(User.role == Role.CANDIDATE)
    if search:
        stmt = stmt.where(User.email.ilike(f"%{search}%") | User.full_name.ilike(f"%{search}%"))
    return db.scalars(stmt.order_by(User.id.desc()).limit(500)).all()


@router.post("/candidates", response_model=UserOut, status_code=201)
def create_candidate(
    email: str, full_name: str, password: str,
    request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    email = email.lower().strip()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That email is already registered")
    if len(password) < 8:
        raise HTTPException(422, "Password must be at least 8 characters")
    user = User(email=email, full_name=full_name.strip(),
                password_hash=hash_password(password), role=Role.CANDIDATE)
    db.add(user)
    db.commit()
    db.refresh(user)
    audit.record(db, actor_id=admin.id, action="candidate.create", entity="user",
                 entity_id=user.id, ip=client_ip(request))
    db.commit()
    return user


@router.post("/candidates/{user_id}/active", response_model=UserOut)
def set_candidate_active(
    user_id: int, active: bool, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if not user or user.role is not Role.CANDIDATE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidate not found")
    user.is_active = active
    db.commit()
    db.refresh(user)
    audit.record(db, actor_id=admin.id, action="candidate.active", entity="user",
                 entity_id=user.id, payload={"active": active}, ip=client_ip(request))
    db.commit()
    return user


@router.get("/exams/{exam_id}/candidates", response_model=list[UserOut])
def list_exam_candidates(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    _get_exam(db, exam_id)
    rows = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id).options(
            selectinload(ExamCandidate.user))
    ).all()
    return [r.user for r in rows]


@router.post("/exams/{exam_id}/candidates", status_code=201)
def assign_candidates(
    exam_id: int, user_ids: list[int], request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    _get_exam(db, exam_id)
    added = 0
    for user_id in user_ids:
        user = db.get(User, user_id)
        if not user or user.role is not Role.CANDIDATE:
            continue
        if db.scalar(select(ExamCandidate).where(
            ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user_id
        )):
            continue
        db.add(ExamCandidate(exam_id=exam_id, user_id=user_id))
        added += 1
    db.commit()
    audit.record(db, actor_id=admin.id, action="exam.assign_candidates", entity="exam",
                 entity_id=exam_id, payload={"added": added}, ip=client_ip(request))
    db.commit()
    return {"added": added}


@router.delete("/exams/{exam_id}/candidates/{user_id}", status_code=204)
def unassign_candidate(
    exam_id: int, user_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    row = db.scalar(select(ExamCandidate).where(
        ExamCandidate.exam_id == exam_id, ExamCandidate.user_id == user_id))
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Candidate is not assigned to this exam")
    db.delete(row)
    db.commit()


@router.post("/exams/{exam_id}/registration", response_model=ExamOut)
def set_registration(
    exam_id: int, open: bool, code: str | None = None, request: Request = None,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Open or close self-registration, and set the access code.

    Opening registration is refused on an exam with no questions: candidates
    would enrol into an empty paper and only find out when they pressed Start.
    """
    exam = _get_exam(db, exam_id)
    if open and not exam.exam_questions:
        raise HTTPException(422, "Add questions before opening registration")

    # A code is how a candidate reaches this exam at all — to register and then
    # to sign in. Clearing it would strand everyone who has it, so an explicit
    # empty one is refused rather than quietly setting it to nothing. (Leaving
    # `code` out entirely still means "do not touch the code".)
    if code is not None and not code.strip():
        raise HTTPException(422, "The exam code cannot be empty")

    # Codes are unique across all exams, so a clash is caught here as well as by
    # the database constraint.
    wanted = normalise_code(code if code is not None else exam.registration_code)
    if wanted:
        clash = db.scalar(select(Exam).where(Exam.id != exam_id,
                                             Exam.registration_code == wanted))
        if clash:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Exam #{clash.id} '{clash.title}' already uses that code. "
                "Choose a different one.")

    exam.registration_open = open
    if code is not None:
        # Store it the one way it is ever compared. A code saved as typed —
        # "devops-2026" — could never be matched against a sign-in normalised to
        # "DEVOPS-2026", so the candidate would be told their own code is wrong.
        exam.registration_code = normalise_code(code) or None
    db.commit()
    db.refresh(exam)

    audit.record(db, actor_id=admin.id, action="exam.registration", entity="exam",
                 entity_id=exam.id,
                 payload={"open": open, "code_set": bool(exam.registration_code)},
                 ip=client_ip(request) if request else None)
    db.commit()
    return exam


@router.get("/exams/{exam_id}/enrolments")
def enrolment_summary(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    exam = _get_exam(db, exam_id)
    rows = db.scalars(
        select(ExamCandidate).where(ExamCandidate.exam_id == exam_id)
        .options(selectinload(ExamCandidate.user)).order_by(ExamCandidate.id.desc())
    ).all()
    return {
        "registration_open": exam.registration_open,
        "registration_code": exam.registration_code,
        "count": len(rows),
        "candidates": [
            {"id": r.user.id, "name": r.user.full_name, "email": r.user.email,
             "enrolled_at": r.created_at}
            for r in rows
        ],
    }
