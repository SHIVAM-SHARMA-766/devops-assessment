"""Admin: the paper's blueprint.

An exam is described by rows — "two basic Linux multiple-choice questions,
worth two each, drawn from a shortlist of eight" — rather than by a flat list
of questions and a per-type count. The rows say what the paper is; the
shortlist against each row says which questions can satisfy it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.db import get_db
from app.models import (
    Difficulty,
    Exam,
    ExamStatus,
    ExamQuestion,
    ExamRow,
    Question,
    QuestionType,
    User,
)
from app.schemas import RowsIn
from app.services import blueprint

router = APIRouter(prefix="/admin", tags=["admin:rows"])


def _get_exam(db: Session, exam_id: int) -> Exam:
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exam not found")
    return exam


def _editable(exam: Exam) -> Exam:
    """Refuse to change the paper of an exam people are already sitting."""
    if exam.status is ExamStatus.LIVE:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This exam is live, so its questions are locked. Close it to change them.")
    return exam


def _get_row(db: Session, exam_id: int, row_id: int) -> ExamRow:
    row = db.get(ExamRow, row_id)
    if not row or row.exam_id != exam_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That row is not on this exam")
    return row


@router.get("/exams/{exam_id}/rows")
def list_rows(exam_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    exam = _get_exam(db, exam_id)
    rows = db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam_id).order_by(ExamRow.position)
    ).all()
    shape = blueprint.exam_shape(db, exam)
    skip = blueprint.held_back(db, exam)

    # Questions on the exam that no row asked for: everything on an exam built
    # before blueprints existed, and anything added straight through the API.
    # They are still served, so they are still shown.
    loose = db.scalars(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam_id, ExamQuestion.row_id.is_(None))
        .options(selectinload(ExamQuestion.question))
        .order_by(ExamQuestion.position)
    ).all()

    return {
        "rows": [blueprint.row_state(db, exam, r) for r in rows],
        "loose": [
            {"link_id": l.id, "question_id": l.question_id, "code": l.question.code,
             "title": l.question.title, "type": l.question.type.value,
             "level": l.question.difficulty.value, "tags": l.question.tags,
             "marks": l.effective_marks,
             "part": blueprint.part_of(l.question.type)}
            for l in loose
        ],
        "shape": shape,
        "freshness": {
            "exams": exam.freshness_exams,
            "skip_retaker_seen": exam.skip_retaker_seen,
            "held_back": len(skip),
            "bank_size": db.scalar(select(func.count(Question.id)).where(
                Question.is_active.is_(True))) or 0,
        },
    }


@router.put("/exams/{exam_id}/rows")
def replace_rows(
    exam_id: int, body: RowsIn, request: Request,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Replace the whole blueprint.

    Sent whole rather than patched row by row: the admin is editing a table on
    one screen, and a half-applied blueprint is worse than a rejected one.
    Shortlisted questions survive as long as their row does.
    """
    exam = _editable(_get_exam(db, exam_id))

    for i, row in enumerate(body.rows, start=1):
        if row.serve_count > row.pick_count:
            raise HTTPException(422, f"Row {i}: serving {row.serve_count} of {row.pick_count} "
                                     "is more than the row holds")
        if row.pick_count < 1 or row.serve_count < 1:
            raise HTTPException(422, f"Row {i}: pick and serve must both be at least 1")
        if row.marks <= 0:
            raise HTTPException(422, f"Row {i}: marks must be more than zero")
        try:
            QuestionType(row.type)
        except ValueError:
            raise HTTPException(422, f"Row {i}: unknown question type '{row.type}'") from None
        if row.level and row.level not in {d.value for d in Difficulty}:
            raise HTTPException(422, f"Row {i}: unknown level '{row.level}'") from None

    existing = {r.id: r for r in db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam_id)).all()}
    keep: set[int] = set()

    for position, incoming in enumerate(body.rows, start=1):
        row = existing.get(incoming.id) if incoming.id else None
        if row is None:
            row = ExamRow(exam_id=exam_id)
            db.add(row)
        row.tags = [t.strip().lower() for t in incoming.tags if t.strip()]
        row.question_type = QuestionType(incoming.type)
        row.difficulty = Difficulty(incoming.level) if incoming.level else None
        row.pick_count = incoming.pick_count
        row.serve_count = incoming.serve_count
        row.marks = incoming.marks
        row.position = position
        db.flush()
        keep.add(row.id)

    # A removed row takes its shortlist with it: those questions were on the
    # exam because the row asked for them. Deleted here rather than left to the
    # database, because row_id was added to an existing table and so carries no
    # foreign key on deployments that were upgraded rather than created.
    for row_id, row in existing.items():
        if row_id in keep:
            continue
        for link in db.scalars(select(ExamQuestion).where(
                ExamQuestion.exam_id == exam_id, ExamQuestion.row_id == row_id)).all():
            db.delete(link)
        db.delete(row)

    exam.freshness_exams = body.freshness_exams
    exam.skip_retaker_seen = body.skip_retaker_seen
    db.commit()

    audit.record(db, actor_id=admin.id, action="exam.rows", entity="exam", entity_id=exam.id,
                 payload={"rows": len(body.rows)}, ip=client_ip(request))
    db.commit()
    return list_rows(exam_id, db, admin)


@router.get("/exams/{exam_id}/rows/{row_id}/matches")
def row_matches(
    exam_id: int, row_id: int, search: str | None = None, include_held: bool = False,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """Bank questions this row could use, and why some are held back."""
    exam = _get_exam(db, exam_id)
    row = _get_row(db, exam_id, row_id)

    picked = set(db.scalars(select(ExamQuestion.question_id).where(
        ExamQuestion.exam_id == exam_id)).all())
    skip = blueprint.held_back(db, exam)
    usage = blueprint.usage_map(db)

    out, held = [], 0
    for question in blueprint.matches(db, row, search):
        if question.id in picked:
            continue
        stale = question.id in skip
        if stale and not include_held:
            held += 1
            continue
        u = usage.get(question.id, {})
        out.append({
            "id": question.id, "code": question.code, "title": question.title,
            "level": question.difficulty.value, "tags": question.tags,
            "marks": question.marks,
            "used": u.get("exams", 0), "last_used": u.get("last_used"),
            "held_back": stale,
        })

    return {"matches": out[:200], "total": len(out), "held_back": held}


@router.post("/exams/{exam_id}/rows/{row_id}/autofill")
def autofill_row(
    exam_id: int, row_id: int, search: str | None = None,
    db: Session = Depends(get_db), admin: User = Depends(require_admin),
):
    """Fill the row to its pick count, freshest and least used first."""
    exam = _editable(_get_exam(db, exam_id))
    row = _get_row(db, exam_id, row_id)

    # Claim what is already on the exam and belongs to no row before pulling
    # anything new. Attaching questions first and writing the blueprint second
    # is an ordinary way to work, and it used to produce a row that filled with
    # nothing while the exam went on serving every question it held.
    shortfall = row.pick_count - (blueprint.row_state(db, exam, row).get("picked") or 0)
    adopted = 0
    for link in blueprint.adoptable(db, exam, row)[:max(0, shortfall)]:
        link.row_id = row.id
        link.marks_override = row.marks
        adopted += 1

    position = db.scalar(select(func.coalesce(func.max(ExamQuestion.position), 0)).where(
        ExamQuestion.exam_id == exam_id)) or 0
    added = 0
    if adopted:
        db.flush()
    for question_id in blueprint.autofill(db, exam, row, search):
        position += 1
        db.add(ExamQuestion(exam_id=exam_id, question_id=question_id, row_id=row.id,
                            position=position, marks_override=row.marks))
        added += 1
    db.commit()
    return {"added": added, "adopted": adopted,
            "row": blueprint.row_state(db, exam, row)}


@router.post("/exams/{exam_id}/rows/autofill")
def autofill_all(exam_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    exam = _editable(_get_exam(db, exam_id))
    rows = db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam_id).order_by(ExamRow.position)).all()
    added = adopted = 0
    for row in rows:
        result = autofill_row(exam_id, row.id, None, db, admin)
        added += result["added"]
        adopted += result["adopted"]
    return {"added": added, "adopted": adopted, **list_rows(exam_id, db, admin)}


@router.post("/exams/{exam_id}/rows/{row_id}/questions/{question_id}", status_code=201)
def pick_question(
    exam_id: int, row_id: int, question_id: int,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    exam = _editable(_get_exam(db, exam_id))
    row = _get_row(db, exam_id, row_id)
    question = db.get(Question, question_id)
    if question is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if question.type is not row.question_type:
        raise HTTPException(422, "That question is a different type from this row")
    if db.scalar(select(ExamQuestion).where(ExamQuestion.exam_id == exam_id,
                                            ExamQuestion.question_id == question_id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "That question is already on this exam")

    held = db.scalar(select(func.count(ExamQuestion.id)).where(
        ExamQuestion.exam_id == exam_id, ExamQuestion.row_id == row_id)) or 0
    if held >= row.pick_count:
        raise HTTPException(422, f"This row holds {row.pick_count}. Raise Pick to add more.")

    position = (db.scalar(select(func.coalesce(func.max(ExamQuestion.position), 0)).where(
        ExamQuestion.exam_id == exam_id)) or 0) + 1
    db.add(ExamQuestion(exam_id=exam_id, question_id=question_id, row_id=row_id,
                        position=position, marks_override=row.marks))
    db.commit()
    return blueprint.row_state(db, exam, row)


@router.delete("/exams/{exam_id}/rows/{row_id}/questions/{question_id}", status_code=204)
def unpick_question(
    exam_id: int, row_id: int, question_id: int,
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    _editable(_get_exam(db, exam_id))
    link = db.scalar(select(ExamQuestion).where(
        ExamQuestion.exam_id == exam_id, ExamQuestion.row_id == row_id,
        ExamQuestion.question_id == question_id))
    if not link:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "That question is not in this row")
    db.delete(link)
    db.commit()


@router.post("/exams/{exam_id}/rows/swap-stale")
def swap_stale(exam_id: int, request: Request, db: Session = Depends(get_db),
               admin: User = Depends(require_admin)):
    """Drop every held-back question and refill the rows it left short."""
    exam = _editable(_get_exam(db, exam_id))
    skip = blueprint.held_back(db, exam)
    if not skip:
        return {"swapped": 0, **list_rows(exam_id, db, admin)}

    stale = db.scalars(select(ExamQuestion).where(
        ExamQuestion.exam_id == exam_id, ExamQuestion.question_id.in_(skip))).all()
    rows = {l.row_id for l in stale if l.row_id}
    for link in stale:
        db.delete(link)
    db.commit()

    for row_id in rows:
        autofill_row(exam_id, row_id, None, db, admin)

    audit.record(db, actor_id=admin.id, action="exam.swap_stale", entity="exam",
                 entity_id=exam_id, payload={"swapped": len(stale)}, ip=client_ip(request))
    db.commit()
    return {"swapped": len(stale), **list_rows(exam_id, db, admin)}
