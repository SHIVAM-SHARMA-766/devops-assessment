"""The paper's blueprint: rows, matching, freshness.

A row says what to look for — these tags, this type, this level — how many to
shortlist, and how many of those each candidate gets. Everything here answers
one of three questions: which bank questions match a row, which of them should
be held back as stale, and what the resulting paper adds up to.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AttemptQuestion,
    Difficulty,
    Exam,
    ExamAttempt,
    ExamCandidate,
    ExamQuestion,
    ExamRow,
    ExamStatus,
    Question,
    QuestionType,
    User,
)

THEORY_TYPES = {QuestionType.MCQ, QuestionType.MSQ, QuestionType.SHORT}


# Rough minutes a type takes when the question itself does not say. Generous
# and approximate on purpose: this exists to stop a ninety-minute paper holding
# three hours of work, not to predict anybody's pace.
DEFAULT_MINUTES = {
    QuestionType.MCQ: 1,
    QuestionType.MSQ: 2,
    QuestionType.SHORT: 2,
    QuestionType.PRACTICAL: 20,
    QuestionType.PROGRAMMING: 20,
}


def part_of(question_type: QuestionType) -> str:
    return "theory" if question_type in THEORY_TYPES else "practical"


# --------------------------------------------------------------------- usage --
def usage_map(db: Session) -> dict[int, dict]:
    """How often each question has been used, and when it was last used.

    "Used" means it was on an exam that actually opened — a draft nobody sat
    does not burn a question.
    """
    rows = db.execute(
        select(ExamQuestion.question_id,
               func.count(func.distinct(ExamQuestion.exam_id)),
               func.max(func.coalesce(Exam.starts_at, Exam.created_at)))
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .where(Exam.status != ExamStatus.DRAFT)
        .group_by(ExamQuestion.question_id)
    ).all()
    return {qid: {"exams": count, "last_used": last} for qid, count, last in rows}


def recently_used(db: Session, exam: Exam) -> set[int]:
    """Questions that were on the last N exams before this one.

    N is the exam's own freshness setting. Exams are counted, not days: "the
    last two intakes" is how a hiring team thinks about it, and it does not
    drift when a month is skipped.
    """
    if not exam.freshness_exams:
        return set()

    previous = db.scalars(
        select(Exam.id)
        .where(Exam.id != exam.id, Exam.status != ExamStatus.DRAFT)
        .order_by(func.coalesce(Exam.starts_at, Exam.created_at).desc())
        .limit(exam.freshness_exams)
    ).all()
    if not previous:
        return set()

    return set(db.scalars(
        select(ExamQuestion.question_id).where(ExamQuestion.exam_id.in_(previous))
    ).all())


def retaker_seen(db: Session, exam: Exam) -> set[int]:
    """Questions already served to someone registered for this exam.

    Matched on the candidate's email across every past attempt, because a
    retaker usually comes back with the same address and a new registration —
    a different user row, the same person.
    """
    if not exam.skip_retaker_seen:
        return set()

    emails = set(db.scalars(
        select(func.lower(User.email))
        .join(ExamCandidate, ExamCandidate.user_id == User.id)
        .where(ExamCandidate.exam_id == exam.id)
    ).all())
    if not emails:
        return set()

    return set(db.scalars(
        select(ExamQuestion.question_id)
        .join(AttemptQuestion, AttemptQuestion.exam_question_id == ExamQuestion.id)
        .join(ExamAttempt, ExamAttempt.id == AttemptQuestion.attempt_id)
        .join(User, User.id == ExamAttempt.user_id)
        .where(func.lower(User.email).in_(emails), ExamAttempt.exam_id != exam.id)
    ).all())


def held_back(db: Session, exam: Exam) -> set[int]:
    """Everything this exam should skip: stale, or already seen by a retaker."""
    return recently_used(db, exam) | retaker_seen(db, exam)


# ------------------------------------------------------------------ matching --
def matches(db: Session, row: ExamRow, search: str | None = None) -> list[Question]:
    """Bank questions eligible for this row.

    Tags are ANDed: a row for "linux + networking" wants questions about both,
    not either. That is the whole point of writing two tags.
    """
    stmt = select(Question).where(
        Question.type == row.question_type,
        Question.is_active.is_(True),
        # A draft is a question still being written. It can be found in the
        # bank, but it cannot be put on a paper by accident.
        Question.is_draft.is_(False),
    ).options(selectinload(Question.options))
    if row.difficulty is not None:
        stmt = stmt.where(Question.difficulty == row.difficulty)
    for tag in row.tags or []:
        stmt = stmt.where(Question.tags.contains([tag]))
    if search:
        needle = f"%{search.strip()}%"
        stmt = stmt.where(Question.title.ilike(needle) | Question.code.ilike(needle))
    return list(db.scalars(stmt.order_by(Question.id)).all())


def adoptable(db: Session, exam: Exam, row: ExamRow) -> list[ExamQuestion]:
    """Questions already on this exam, belonging to no row, that this row wants.

    An admin who attaches questions first and writes the blueprint second used
    to get a row that filled with nothing: autofill pulls from the bank and
    skips anything already on the exam, so there was nothing left to pull. The
    row stayed empty, the exam went on serving all of them, and the blueprint
    said it was drawing a subset. It was silent, and it was wrong.

    So a row claims what is already here before it goes looking for more.
    """
    eligible = {q.id for q in matches(db, row)}
    loose = db.scalars(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam.id, ExamQuestion.row_id.is_(None))
        .options(selectinload(ExamQuestion.question))
        .order_by(ExamQuestion.position, ExamQuestion.id)).all()
    return [link for link in loose if link.question_id in eligible]


def autofill(db: Session, exam: Exam, row: ExamRow, search: str | None = None) -> list[int]:
    """Choose questions for a row: fresh first, then least used, then oldest.

    Deterministic rather than random. An admin who presses this twice should
    get the same shortlist, and one who does not like it should be able to
    swap a question out rather than re-roll the whole row.
    """
    already = set(db.scalars(
        select(ExamQuestion.question_id).where(ExamQuestion.exam_id == exam.id)).all())
    skip = held_back(db, exam)
    usage = usage_map(db)

    pool = [q for q in matches(db, row, search) if q.id not in already]
    fresh = [q for q in pool if q.id not in skip]
    # Held-back questions are a last resort, not a hard refusal: a narrow row
    # with nothing fresh left should still fill, and the warning says why.
    ordered = fresh + [q for q in pool if q.id in skip]

    def key(q: Question):
        u = usage.get(q.id, {})
        return (q.id in skip, u.get("exams", 0), q.id)

    ordered.sort(key=key)
    picked = db.scalar(select(func.count(ExamQuestion.id)).where(
        ExamQuestion.exam_id == exam.id, ExamQuestion.row_id == row.id)) or 0
    return [q.id for q in ordered[: max(0, row.pick_count - picked)]]


# -------------------------------------------------------------------- shape --
def row_state(db: Session, exam: Exam, row: ExamRow) -> dict:
    """What a row looks like right now: picked, matching, and what is wrong."""
    links = db.scalars(
        select(ExamQuestion).where(ExamQuestion.exam_id == exam.id,
                                   ExamQuestion.row_id == row.id)
        .options(selectinload(ExamQuestion.question))
    ).all()
    eligible = matches(db, row)
    skip = held_back(db, exam)
    picked_ids = {l.question_id for l in links}

    problems = []
    if len(links) < row.pick_count:
        short = row.pick_count - len(links)
        available = len([q for q in eligible if q.id not in picked_ids and q.id not in skip])
        problems.append(
            f"{short} more to pick"
            + ("" if available >= short else f", but only {available} fresh match")
        )
    if row.difficulty is None and row.serve_count < row.pick_count:
        problems.append("Mixed levels in a random row: candidates may draw "
                        "different difficulty. Pick one level for fairness.")
    stale = [l.question_id for l in links if l.question_id in skip]
    if stale:
        problems.append(f"{len(stale)} picked question(s) were used recently or seen by a retaker")

    return {
        "id": row.id,
        "position": row.position,
        "part": part_of(row.question_type),
        "tags": row.tags,
        "type": row.question_type.value,
        "level": row.difficulty.value if row.difficulty else None,
        "pick_count": row.pick_count,
        "serve_count": row.serve_count,
        "marks": row.marks,
        "picked": len(links),
        "match_count": len(eligible),
        "fresh_match_count": len([q for q in eligible if q.id not in skip]),
        "stale_picked": stale,
        "problems": problems,
        "questions": [
            {"link_id": l.id, "question_id": l.question_id, "code": l.question.code,
             "title": l.question.title, "level": l.question.difficulty.value,
             "tags": l.question.tags, "marks": l.effective_marks,
             "stale": l.question_id in skip}
            for l in links
        ],
    }


def exam_shape(db: Session, exam: Exam) -> dict:
    """What one candidate sits, summed from the rows."""
    rows = db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam.id).order_by(ExamRow.position)
    ).all()
    parts: dict[str, dict] = {}
    served = marks = 0.0

    # Questions no row asked for are served as they are, so they count.
    loose = db.scalars(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam.id, ExamQuestion.row_id.is_(None))
        .options(selectinload(ExamQuestion.question))
    ).all()
    for link in loose:
        bucket = parts.setdefault(part_of(link.question.type),
                                  {"questions": 0, "marks": 0.0, "rows": 0})
        bucket["questions"] += 1
        bucket["marks"] += link.effective_marks
        served += 1
        marks += link.effective_marks

    effort = 0.0
    overlap = 0.0
    for link in loose:
        effort += link.question.expected_time_minutes or \
            DEFAULT_MINUTES.get(link.question.type, 2)
        overlap += 1          # everyone gets it, so it is shared by definition

    for row in rows:
        bucket = parts.setdefault(part_of(row.question_type),
                                  {"questions": 0, "marks": 0.0, "rows": 0})
        bucket["questions"] += row.serve_count
        bucket["marks"] += row.serve_count * row.marks
        bucket["rows"] += 1
        served += row.serve_count
        marks += row.serve_count * row.marks

        shortlist = db.scalars(
            select(Question)
            .join(ExamQuestion, ExamQuestion.question_id == Question.id)
            .where(ExamQuestion.exam_id == exam.id, ExamQuestion.row_id == row.id)
        ).all()
        if shortlist:
            per = sum(q.expected_time_minutes or DEFAULT_MINUTES.get(q.type, 2)
                      for q in shortlist) / len(shortlist)
        else:
            per = DEFAULT_MINUTES.get(row.question_type, 2)
        effort += per * row.serve_count
        held = max(len(shortlist), row.serve_count)
        overlap += (row.serve_count ** 2) / held if held else 0
    return {
        "question_count": int(served),
        "marks": marks,
        "parts": parts,
        "row_count": len(rows),
        "effort_minutes": round(effort),
        # How much of two candidates' papers is the same question.
        #
        # A row that serves S of P gives two independent draws an expected
        # overlap of S x S / P. Summed over the rows, that is how alike any two
        # papers are — the number that says whether pooling is doing anything.
        "overlap": round(overlap, 1),
    }
