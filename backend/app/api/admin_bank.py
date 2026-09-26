"""Admin: question bank and sandbox environments."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.core.languages import catalogue, is_supported
from app.db import get_db
from app.services import blueprint
from app.models import (
    Difficulty,
    Exam,
    ExamQuestion,
    ExamStatus,
    MSQScoring,
    Question,
    QuestionEnvironment,
    QuestionOption,
    QuestionType,
    TestCase,
    User,
)
from app.schemas import (
    EnvironmentIn,
    EnvironmentOut,
    QuestionAdminOut,
    QuestionIn,
)

router = APIRouter(prefix="/admin", tags=["admin:bank"])


def _validate(body: QuestionIn) -> None:
    """Reject questions that cannot possibly be graded, at creation time.

    Finding out on exam morning that an MCQ has no correct option is not an
    acceptable failure mode.
    """
    qtype = QuestionType(body.type)

    if qtype in (QuestionType.MCQ, QuestionType.MSQ):
        if len(body.options) < 2:
            raise HTTPException(422, f"{body.type} needs at least two options")
        correct = [o for o in body.options if o.is_correct]
        if not correct:
            raise HTTPException(422, "At least one option must be marked correct")
        if qtype is QuestionType.MCQ and len(correct) != 1:
            raise HTTPException(422, "An MCQ must have exactly one correct option")

    if qtype is QuestionType.SHORT:
        if not body.accepted_answers:
            raise HTTPException(422, "A short-answer question needs at least one accepted answer")
        for entry in body.accepted_answers:
            if isinstance(entry, str) or entry.kind != "regex":
                continue
            try:
                re.compile(entry.value)
            except re.error as exc:
                raise HTTPException(
                    422, f"'{entry.value}' is not a usable pattern: {exc}") from None

    if qtype is QuestionType.PRACTICAL:
        if not body.environment_id:
            raise HTTPException(422, "A practical question needs an environment")
        if not body.per_candidate_flag and not body.static_answer:
            raise HTTPException(422, "Set a static answer or enable per-candidate flags")

    if qtype is QuestionType.PROGRAMMING:
        if not body.test_cases:
            raise HTTPException(422, "A programming question needs at least one test case")
        for key in body.allowed_languages:
            if not is_supported(key):
                raise HTTPException(422, f"Unknown language '{key}'")
        for key in body.starters:
            if not is_supported(key):
                raise HTTPException(422, f"Starter code given for unknown language '{key}'")
        if body.allowed_languages is not None and len(body.allowed_languages) == 0:
            pass   # empty means "every supported language", which is the default


def _apply(question: Question, body: QuestionIn) -> None:
    question.code = body.code.strip()
    question.type = QuestionType(body.type)
    question.difficulty = Difficulty(body.difficulty)
    question.title = body.title.strip()
    question.body_md = body.body_md
    question.hint = body.hint
    question.marks = body.marks
    question.negative_percent = body.negative_percent
    # A share of the marks beats a fixed number: change 2 marks to 4 and a
    # "25%" penalty follows, while a hand-typed 0.5 quietly stops being 25%.
    question.negative_marks = (
        round(body.marks * body.negative_percent / 100, 3)
        if body.negative_percent is not None else body.negative_marks
    )
    question.expected_time_minutes = body.expected_time_minutes
    question.explanation = body.explanation
    question.snippet = body.snippet
    question.tags = body.tags
    question.time_limit_seconds = body.time_limit_seconds
    question.accepted_answers = [
        a if isinstance(a, str) else {"value": a.value, "kind": a.kind}
        for a in body.accepted_answers
    ]
    question.case_sensitive = body.case_sensitive
    question.ignore_trailing_slash = body.ignore_trailing_slash
    question.max_answer_length = body.max_answer_length
    question.review_unmatched = body.review_unmatched
    question.msq_scoring = MSQScoring(body.msq_scoring)
    question.shuffle_options = body.shuffle_options
    question.pin_last_option = body.pin_last_option
    question.environment_id = body.environment_id
    question.per_candidate_flag = body.per_candidate_flag
    question.static_answer = body.static_answer
    # Empty means every supported runtime; storing the full list would freeze
    # today's set into the question and quietly exclude one added later.
    question.allowed_languages = list(body.allowed_languages)
    question.starters = {k: v for k, v in body.starters.items() if v.strip()}
    question.reference_solution = body.reference_solution

    question.options = [
        QuestionOption(text=o.text, is_correct=o.is_correct, position=i)
        for i, o in enumerate(body.options)
    ]
    question.test_cases = [
        TestCase(
            name=t.name or f"Test {i + 1}",
            stdin=t.stdin,
            expected_stdout=t.expected_stdout,
            is_hidden=t.is_hidden,
            weight=t.weight,
            position=i,
        )
        for i, t in enumerate(body.test_cases)
    ]


@router.get("/languages")
def list_languages(_: User = Depends(require_admin)):
    """Every runtime a programming question can be answered in."""
    return catalogue()


@router.get("/tags")
def list_tags(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Every tag in use, with how many questions carry it.

    The bank has no fixed categories, so this is what the filters and the
    tag suggestions are built from.
    """
    counts: dict[str, int] = {}
    for (tags,) in db.execute(select(Question.tags)).all():
        for tag in tags or []:
            counts[tag] = counts.get(tag, 0) + 1
    return sorted(({"tag": t, "count": c} for t, c in counts.items()),
                  key=lambda r: (-r["count"], r["tag"]))


@router.get("/questions/usage")
def question_usage(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Which exams each question is on, and whether any of them is live.

    Deleting a question removes it from every exam that uses it, so the bank
    should be able to say what that means before anyone agrees to it — and a
    question sitting in a live exam is one nobody should be editing at all.
    """
    rows = db.execute(
        select(ExamQuestion.question_id, Exam.status, func.count())
        .join(Exam, Exam.id == ExamQuestion.exam_id)
        .group_by(ExamQuestion.question_id, Exam.status)
    ).all()

    out: dict[str, dict] = {}
    for question_id, status_value, count in rows:
        entry = out.setdefault(str(question_id), {"exams": 0, "live": False})
        entry["exams"] += count
        if status_value is ExamStatus.LIVE:
            entry["live"] = True
    return out


@router.get("/questions/browse")
def browse_questions(
    tags: list[str] = Query(default_factory=list),
    type: str | None = None,
    difficulty: str | None = None,
    search: str | None = None,
    usage: str = "any",
    archived: bool = False,
    sort: str = "code",
    offset: int = 0,
    limit: int = Query(50, le=200),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """The bank, a page at a time, with the facets to narrow it.

    Separate from the plain list because the two are asked different things.
    Everything else wants "give me the questions"; this wants a page of them,
    the counts to build the filters from, and how used each one is — and a bank
    of five thousand cannot be handed over whole to answer that.

    Tags are ANDed: picking two narrows, it does not widen.
    """
    stmt = select(Question).options(
        selectinload(Question.options), selectinload(Question.test_cases)
    )
    if not archived:
        stmt = stmt.where(Question.is_active.is_(True))
    for tag in tags:
        cleaned = tag.strip().lower()
        if cleaned:
            stmt = stmt.where(Question.tags.contains([cleaned]))
    if type:
        stmt = stmt.where(Question.type == QuestionType(type))
    if difficulty:
        stmt = stmt.where(Question.difficulty == Difficulty(difficulty))
    if search:
        needle = f"%{search.strip()}%"
        stmt = stmt.where(Question.title.ilike(needle) | Question.code.ilike(needle))

    rows = list(db.scalars(stmt).all())
    used = blueprint.usage_map(db)

    if usage == "never":
        rows = [q for q in rows if q.id not in used]
    elif usage == "used":
        rows = [q for q in rows if q.id in used]

    if sort == "newest":
        rows.sort(key=lambda q: q.id, reverse=True)
    elif sort == "least_used":
        rows.sort(key=lambda q: (used.get(q.id, {}).get("exams", 0), q.code))
    elif sort == "most_used":
        rows.sort(key=lambda q: (-used.get(q.id, {}).get("exams", 0), q.code))
    else:
        rows.sort(key=lambda q: q.code)

    page = rows[offset: offset + limit]
    return {
        "items": [
            {
                "id": q.id, "code": q.code, "title": q.title, "type": q.type.value,
                "level": q.difficulty.value, "tags": q.tags, "marks": q.marks,
                "is_active": q.is_active,
                "allowed_languages": q.allowed_languages,
                "used": used.get(q.id, {}).get("exams", 0),
                "last_used": used.get(q.id, {}).get("last_used"),
            }
            for q in page
        ],
        "total": len(rows),
        "offset": offset,
        "limit": limit,
    }


@router.get("/questions/facets")
def question_facets(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What the whole bank holds, for the filter rail.

    Computed over every question rather than the current page, or the counts
    beside each filter would change every time one was applied.
    """
    rows = db.scalars(select(Question)).all()
    by_type: dict[str, int] = {}
    by_level: dict[str, int] = {}
    by_tag: dict[str, int] = {}
    archived = 0
    for q in rows:
        if not q.is_active:
            archived += 1
            continue
        by_type[q.type.value] = by_type.get(q.type.value, 0) + 1
        by_level[q.difficulty.value] = by_level.get(q.difficulty.value, 0) + 1
        for tag in q.tags or []:
            by_tag[tag] = by_tag.get(tag, 0) + 1

    live = len(rows) - archived
    return {
        "total": live,
        "archived": archived,
        "types": by_type,
        "levels": by_level,
        "tags": sorted(({"tag": t, "count": c} for t, c in by_tag.items()),
                       key=lambda r: (-r["count"], r["tag"])),
    }


@router.get("/questions", response_model=list[QuestionAdminOut])
def list_questions(
    tag: str | None = None,
    type: str | None = None,
    difficulty: str | None = None,
    search: str | None = None,
    limit: int = Query(200, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    stmt = select(Question).options(
        selectinload(Question.options), selectinload(Question.test_cases)
    )
    if tag:
        # JSON containment: the tag list holds this tag.
        stmt = stmt.where(Question.tags.contains([tag.strip().lower()]))
    if type:
        stmt = stmt.where(Question.type == QuestionType(type))
    if difficulty:
        stmt = stmt.where(Question.difficulty == Difficulty(difficulty))
    if search:
        stmt = stmt.where(Question.title.ilike(f"%{search}%"))
    return db.scalars(stmt.order_by(Question.id.desc()).limit(limit)).all()


@router.post("/questions", response_model=QuestionAdminOut, status_code=status.HTTP_201_CREATED)
def create_question(
    body: QuestionIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    _validate(body)
    if db.scalar(select(Question).where(Question.code == body.code.strip())):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Question code '{body.code}' already exists")

    question = Question(created_by_id=admin.id)
    _apply(question, body)
    db.add(question)
    db.commit()
    db.refresh(question)

    audit.record(db, actor_id=admin.id, action="question.create", entity="question",
                 entity_id=question.id, payload={"code": question.code}, ip=client_ip(request))
    db.commit()
    return question


@router.get("/questions/{question_id}", response_model=QuestionAdminOut)
def get_question(question_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    return question


@router.put("/questions/{question_id}", response_model=QuestionAdminOut)
def update_question(
    question_id: int,
    body: QuestionIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    _validate(body)

    clash = db.scalar(select(Question).where(Question.code == body.code.strip(), Question.id != question_id))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Question code '{body.code}' already exists")

    _apply(question, body)
    db.commit()
    db.refresh(question)

    audit.record(db, actor_id=admin.id, action="question.update", entity="question",
                 entity_id=question.id, ip=client_ip(request))
    db.commit()
    return question


@router.delete("/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_question(
    question_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    audit.record(db, actor_id=admin.id, action="question.delete", entity="question",
                 entity_id=question.id, payload={"code": question.code}, ip=client_ip(request))
    db.delete(question)
    db.commit()


# ------------------------------------------------------------ environments -- #
@router.get("/environments", response_model=list[EnvironmentOut])
def list_environments(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return db.scalars(select(QuestionEnvironment).order_by(QuestionEnvironment.name)).all()


@router.post("/environments", response_model=EnvironmentOut, status_code=status.HTTP_201_CREATED)
def create_environment(
    body: EnvironmentIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if db.scalar(select(QuestionEnvironment).where(QuestionEnvironment.name == body.name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An environment with that name exists")
    env = QuestionEnvironment(**body.model_dump())
    db.add(env)
    db.commit()
    db.refresh(env)
    audit.record(db, actor_id=admin.id, action="environment.create", entity="environment",
                 entity_id=env.id, ip=client_ip(request))
    db.commit()
    return env
