"""Admin: exams, sections, question assignment, candidate assignment."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.core.security import hash_password
from app.db import get_db
from app.models import (
    Exam,
    ExamCandidate,
    ExamQuestion,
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

    exam = Exam(**body.model_dump(), created_by_id=admin.id)
    if body.starts_at:
        exam.status = ExamStatus.SCHEDULED
    db.add(exam)
    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.create", entity="exam",
                 entity_id=exam.id, payload={"title": exam.title}, ip=client_ip(request))
    db.commit()
    return exam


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
    for key, value in body.model_dump().items():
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

    if new_status is ExamStatus.LIVE and not exam.exam_questions:
        raise HTTPException(422, "Cannot publish an exam with no questions")

    exam.status = new_status
    db.commit()
    db.refresh(exam)
    audit.record(db, actor_id=admin.id, action="exam.status", entity="exam",
                 entity_id=exam.id, payload={"status": new_status.value}, ip=client_ip(request))
    db.commit()
    return exam


@router.delete("/exams/{exam_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_exam(
    exam_id: int, request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    exam = _get_exam(db, exam_id)
    audit.record(db, actor_id=admin.id, action="exam.delete", entity="exam",
                 entity_id=exam.id, payload={"title": exam.title}, ip=client_ip(request))
    db.delete(exam)
    db.commit()


# ---------------------------------------------------------------- sections -- #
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
            "module": r.question.module,
            "difficulty": r.question.difficulty.value,
        }
        for r in rows
    ]


@router.post("/exams/{exam_id}/questions", status_code=201)
def add_exam_question(
    exam_id: int, body: ExamQuestionIn, db: Session = Depends(get_db), _: User = Depends(require_admin)
):
    _get_exam(db, exam_id)
    if not db.get(Question, body.question_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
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

    # A code is how a candidate names the exam they want. If two open exams
    # share one, whoever registers lands in whichever the lookup happens to
    # find first — silently, and only noticed once they sit the wrong paper.
    wanted = (code if code is not None else exam.registration_code or "").strip()
    if open and wanted:
        clash = db.scalar(
            select(Exam).where(
                Exam.id != exam_id,
                Exam.registration_open.is_(True),
                func.lower(Exam.registration_code) == wanted.lower(),
            )
        )
        if clash:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Exam #{clash.id} '{clash.title}' already uses that code while its "
                "registration is open. Close that one, or choose a different code.",
            )

    exam.registration_open = open
    if code is not None:
        exam.registration_code = code.strip() or None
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
