"""Admin: question bank and sandbox environments."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import client_ip, require_admin
from app.core import audit
from app.core.codes import TAG_PREFIXES, TYPE_PREFIXES, question_code
from app.core.languages import catalogue, is_supported
from app.db import get_db
from app.services import blueprint, candidate_view, queue
from app.models import (
    AttemptStatus,
    Difficulty,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamStatus,
    ExecutionJob,
    JobKind,
    JobStatus,
    MSQScoring,
    Question,
    QuestionEnvironment,
    Subject,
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
    QuestionPreviewIn,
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
        if body.compare_mode == "checker" and not (body.checker_code or "").strip():
            raise HTTPException(422, "A custom checker needs a checker script")
        if body.reference_language and not is_supported(body.reference_language):
            raise HTTPException(422, f"Unknown language '{body.reference_language}'")
        for key in body.language_multipliers:
            if not is_supported(key):
                raise HTTPException(422, f"Time multiplier given for unknown language '{key}'")
        # Hidden tests carry the marks, so a set of them that all weigh nothing
        # would score every submission zero however good it was.
        hidden = [t for t in body.test_cases if t.is_hidden]
        if hidden and not any(t.weight > 0 for t in hidden):
            raise HTTPException(422, "Hidden tests must carry some weight between them")

    if qtype is QuestionType.SHORT:
        for entry in body.accepted_answers:
            if isinstance(entry, str) or entry.kind != "number":
                continue
            try:
                float(entry.value)
            except ValueError:
                raise HTTPException(
                    422, f"'{entry.value}' is not a number") from None


def _subject_prefix(db: Session, subject_id: int | None) -> str | None:
    """The letters a subject contributes to a question code, if it has one."""
    if subject_id is None:
        return None
    subject = db.get(Subject, subject_id)
    return subject.prefix if subject else None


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
    question.subject_id = body.subject_id
    question.time_limit_seconds = body.time_limit_seconds
    question.accepted_answers = [
        a if isinstance(a, str) else
        ({"value": a.value, "kind": a.kind, "tolerance": a.tolerance}
         if a.kind == "number" else {"value": a.value, "kind": a.kind})
        for a in body.accepted_answers
    ]
    question.case_sensitive = body.case_sensitive
    question.ignore_trailing_slash = body.ignore_trailing_slash
    question.collapse_whitespace = body.collapse_whitespace
    question.is_draft = body.is_draft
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
    question.input_format = body.input_format
    question.output_format = body.output_format
    question.constraints = body.constraints
    question.time_limit_ms = body.time_limit_ms
    question.memory_mb = body.memory_mb
    # Only for runtimes this question actually allows, and never 1x, so the
    # stored map says what was deliberately slowed down.
    question.language_multipliers = {
        k: float(v) for k, v in body.language_multipliers.items()
        if is_supported(k) and float(v) != 1.0
    }
    question.compare_mode = body.compare_mode
    question.checker_code = body.checker_code
    question.partial_scoring = body.partial_scoring
    question.reference_language = body.reference_language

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
    tag_mode: str = Query(default="all", pattern="^(all|any)$"),
    subject_id: int | None = None,
    unsorted: bool = False,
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
    the counts to build the filters from, and how used each one is.

    All of the narrowing, ordering and paging happens in the database. It used
    to happen in Python over every row in the bank, with the options and test
    cases eagerly loaded and then never used — which at 1,200 questions was
    109ms for a page and 181ms for every keystroke in the search box, growing
    with the bank for a result that is fifty rows long either way.

    Tags are ANDed by default: picking two narrows. `tag_mode=any` widens them
    instead, which is what "a Linux or networking question" needs and what the
    rail could not ask for at all.
    """
    used = blueprint.usage_map(db)

    stmt = select(Question)
    if not archived:
        stmt = stmt.where(Question.is_active.is_(True))
    cleaned = [t.strip().lower() for t in tags if t.strip()]
    if cleaned:
        if tag_mode == "any":
            stmt = stmt.where(or_(*[Question.tags.contains([t]) for t in cleaned]))
        else:
            for tag in cleaned:
                stmt = stmt.where(Question.tags.contains([tag]))
    if unsorted:
        stmt = stmt.where(Question.subject_id.is_(None))
    elif subject_id is not None:
        stmt = stmt.where(Question.subject_id == subject_id)
    if type:
        stmt = stmt.where(Question.type == QuestionType(type))
    if difficulty:
        stmt = stmt.where(Question.difficulty == Difficulty(difficulty))
    if search:
        needle = f"%{search.strip()}%"
        stmt = stmt.where(Question.title.ilike(needle) | Question.code.ilike(needle))

    # Usage is a join away but it is also a map the blueprint already computes,
    # and the set is small. Narrowing by it in SQL would mean duplicating that
    # definition of "used" here, which is the thing that drifts.
    if usage == "never":
        stmt = stmt.where(Question.id.not_in(used or [0]))
    elif usage == "used":
        stmt = stmt.where(Question.id.in_(used or [0]))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    if sort == "newest":
        stmt = stmt.order_by(Question.id.desc())
    elif sort in ("least_used", "most_used"):
        # How often a question has been used is not a column, so this one order
        # cannot be done in SQL without restating what "used" means here — which
        # is the definition that would then drift from the blueprint's. Reading
        # the matching ids is the compromise: a column of integers rather than
        # every question and its options.
        matching = [row[0] for row in db.execute(
            select(stmt.subquery().c.id)).all()]
        ranked = sorted(matching, key=lambda qid: used.get(qid, {}).get("exams", 0),
                        reverse=sort == "most_used")
        page_ids = ranked[offset: offset + limit]
        order = {qid: n for n, qid in enumerate(page_ids)}
        page = sorted(db.scalars(select(Question).where(Question.id.in_(page_ids or [0]))).all(),
                      key=lambda q: order.get(q.id, 0))
        return _browse_page(page, total, offset, limit, used)
    else:
        stmt = stmt.order_by(Question.code)

    page = db.scalars(stmt.offset(offset).limit(limit)).all()
    return _browse_page(page, total, offset, limit, used)


def _browse_page(page, total: int, offset: int, limit: int, used: dict) -> dict:
    """One page of the bank. Deliberately not the options or the test cases:
    the list shows neither, and loading them was thousands of rows per request
    that nothing read."""
    return {
        "items": [
            {
                "id": q.id, "code": q.code, "title": q.title, "type": q.type.value,
                "level": q.difficulty.value, "tags": q.tags, "marks": q.marks,
                "is_active": q.is_active, "is_draft": q.is_draft,
                "allowed_languages": q.allowed_languages,
                "subject_id": q.subject_id,
                "subject": q.subject.name if q.subject else None,
                "used": used.get(q.id, {}).get("exams", 0),
                "last_used": used.get(q.id, {}).get("last_used"),
            }
            for q in page
        ],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/questions/facets")
def question_facets(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What the whole bank holds, for the filter rail.

    Counted in the database over every question rather than in Python over
    every object, and computed across the whole bank rather than the current
    page — or the counts beside each filter would change every time one was
    applied.
    """
    live = Question.is_active.is_(True)
    by_type = dict(db.execute(select(Question.type, func.count())
                              .where(live).group_by(Question.type)).all())
    by_level = dict(db.execute(select(Question.difficulty, func.count())
                               .where(live).group_by(Question.difficulty)).all())
    archived = db.scalar(select(func.count()).select_from(Question)
                         .where(Question.is_active.is_(False))) or 0
    total = db.scalar(select(func.count()).select_from(Question).where(live)) or 0
    unsorted = db.scalar(select(func.count()).select_from(Question)
                         .where(live, Question.subject_id.is_(None))) or 0

    # jsonb_array_elements_text unrolls the tag arrays so the counting happens
    # where the data is.
    tag = func.jsonb_array_elements_text(Question.tags).table_valued("value").alias("t")
    tag_rows = db.execute(
        select(tag.c.value, func.count()).select_from(Question, tag)
        .where(live).group_by(tag.c.value).order_by(func.count().desc(), tag.c.value)
    ).all()

    subjects = db.execute(
        select(Subject.id, Subject.name, Subject.prefix, func.count(Question.id))
        .outerjoin(Question, (Question.subject_id == Subject.id) & live)
        .group_by(Subject.id, Subject.name, Subject.prefix)
        .order_by(Subject.position, Subject.name)).all()

    return {
        "total": total,
        "archived": archived,
        "unsorted": unsorted,
        "types": {t.value: n for t, n in by_type.items()},
        "levels": {d.value: n for d, n in by_level.items()},
        "subjects": [{"id": i, "name": n, "prefix": p, "count": c}
                     for i, n, p, c in subjects],
        "tags": [{"tag": t, "count": c} for t, c in tag_rows],
    }


@router.get("/questions/similar")
def similar_questions(
    title: str = Query(default="", max_length=255),
    body_md: str = Query(default="", max_length=4000),
    type: str | None = None,
    exclude: int | None = None,
    limit: int = Query(default=4, ge=1, le=20),
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """Questions already in the bank that look like the one being written.

    The duplicates report finds them afterwards; this is for finding them
    before. An author half way through typing a question they have already
    written should be told then, not in a report nobody opens — the point is
    that the duplicate is never created.

    Deliberately cheap and deliberately generous: it runs on every pause in
    typing, and a near miss shown is better than a duplicate written.
    """
    words = lambda text: {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}
    wanted_title = words(title)
    wanted_all = words(f"{title} {body_md}")
    if len(wanted_title) < 2:
        return {"matches": []}

    stmt = select(Question).where(Question.is_active.is_(True))
    if type:
        stmt = stmt.where(Question.type == QuestionType(type))
    if exclude:
        stmt = stmt.where(Question.id != exclude)

    def overlap(ours: set[str], theirs: set[str]) -> float:
        return len(ours & theirs) / len(ours | theirs) if ours and theirs else 0.0

    scored = []
    for question in db.scalars(stmt).all():
        # Titles against titles as well as everything against everything. An
        # author who has typed only a title is the case this is for, and
        # comparing their three words against a finished question's fifty finds
        # nothing — while the titles matching exactly is the loudest signal
        # there is that this question already exists.
        score = max(overlap(wanted_title, words(question.title)),
                    overlap(wanted_all, words(f"{question.title} {question.body_md or ''}")))
        if score >= 0.45:
            scored.append((score, question))

    scored.sort(key=lambda pair: -pair[0])
    return {"matches": [
        {"id": q.id, "code": q.code, "title": q.title, "type": q.type.value,
         "similarity": round(score, 2)}
        for score, q in scored[:limit]
    ]}


@router.get("/questions/duplicates")
def duplicate_questions(
    threshold: float = Query(default=0.82, ge=0.5, le=1.0),
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """Questions that look like other questions.

    Nothing stops the same question being added twice in different words, and a
    bank accumulates them quietly until two of them land on the same paper and
    a candidate answers the same thing twice.

    Compared on the words of the title and body rather than on the text, so
    wording that differs only in punctuation or order still matches. Exact
    duplicates are reported first because those are never deliberate.

    Comparing every question with every other one is a million comparisons at
    the size a bank reaches — five seconds at 1,200 questions and a minute and a
    half at 5,000 — so the rare words do the work first: two questions that
    share no uncommon word are not near-duplicates, and the overlap is only
    computed for pairs that do. That is 125ms at 1,200.

    What this trades away, said plainly: if a large family of questions is
    worded almost identically, the words they share stop being rare and the
    shortlist no longer pairs them. The identical-title pass below catches the
    exact repeats in such a family; near-identical ones inside it are missed.
    Finding those would need a technique built for it, and the shape this does
    catch — a question asked twice, or two authors covering the same ground in
    their own words — is the one a bank actually accumulates.
    """
    rows = db.scalars(select(Question).where(Question.is_active.is_(True))).all()

    def words(q: Question) -> set[str]:
        text = f"{q.title} {q.body_md or ''}".lower()
        return {w for w in re.findall(r"[a-z0-9]+", text) if len(w) > 2}

    bagged = {q.id: words(q) for q in rows}
    by_id = {q.id: q for q in rows}

    frequency: dict[str, int] = {}
    for bag in bagged.values():
        for word in bag:
            frequency[word] = frequency.get(word, 0) + 1
    common = max(5, len(rows) // 10)

    postings: dict[str, list[int]] = {}
    for qid, bag in bagged.items():
        # The rarest handful is enough: a near-duplicate shares most of its
        # vocabulary, so it shares these.
        rare = sorted((w for w in bag if frequency[w] <= common),
                      key=lambda w: frequency[w])[:8]
        for word in rare:
            postings.setdefault(word, []).append(qid)

    candidates: set[tuple[int, int]] = set()
    for ids in postings.values():
        if len(ids) > 200:
            continue            # still too common to say anything
        for i, left in enumerate(ids):
            for right in ids[i + 1:]:
                candidates.add((left, right) if left < right else (right, left))

    # The shortlist above has one blind spot, and it is the obvious case: when
    # a great many questions are worded almost identically, the words they
    # share stop being rare and drop out, so nothing pairs them. The same
    # question asked twice is exactly that. Grouping by the words of the title
    # catches it in one pass, and each group is reported against its first
    # member rather than every pair, which would be a million rows for a bank
    # that is mostly one question.
    titled: dict[tuple[str, ...], list[int]] = {}
    for qid, q in by_id.items():
        key = tuple(sorted(re.findall(r"[a-z0-9]+", q.title.lower())))
        if key:
            titled.setdefault(key, []).append(qid)
    for group in titled.values():
        first = group[0]
        for other in group[1:]:
            candidates.add((first, other) if first < other else (other, first))

    pairs = []
    for left_id, right_id in candidates:
        left, right = by_id[left_id], by_id[right_id]
        if left.type is not right.type:
            continue
        lw, rw = bagged[left_id], bagged[right_id]
        if not lw or not rw:
            continue
        if min(len(lw), len(rw)) < threshold * max(len(lw), len(rw)):
            continue
        overlap = len(lw & rw) / len(lw | rw)
        if overlap >= threshold:
            pairs.append({
                "similarity": round(overlap, 3),
                "identical": left.title.strip().lower() == right.title.strip().lower(),
                "questions": [
                    {"id": q.id, "code": q.code, "title": q.title,
                     "type": q.type.value, "subject": q.subject.name if q.subject else None,
                     "used": None}
                    for q in (left, right)
                ],
            })

    used = {qid for (qid,) in db.execute(select(ExamQuestion.question_id).distinct()).all()}
    for pair in pairs:
        for entry in pair["questions"]:
            entry["used"] = entry["id"] in used

    pairs.sort(key=lambda p: (not p["identical"], -p["similarity"]))
    return {"pairs": pairs[:200], "compared": len(rows), "threshold": threshold}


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


@router.get("/questions/code-prefixes")
def code_prefixes(admin: User = Depends(require_admin)) -> dict:
    """The tag-to-prefix map, so the editor can show the code before saving.

    Served rather than mirrored in the frontend because the server allocates
    the code, and two copies of this map would drift apart on the first tag
    anyone adds.
    """
    return {"prefixes": TAG_PREFIXES, "types": TYPE_PREFIXES, "fallback": "Q"}


@router.post("/questions", response_model=QuestionAdminOut, status_code=status.HTTP_201_CREATED)
def create_question(
    body: QuestionIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    _validate(body)
    if body.code.strip():
        if db.scalar(select(Question).where(Question.code == body.code.strip())):
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Question code '{body.code}' already exists")
    else:
        body.code = question_code(db, body.tags, body.type, _subject_prefix(db, body.subject_id))

    question = Question(created_by_id=admin.id)
    _apply(question, body)
    db.add(question)
    db.commit()
    db.refresh(question)

    audit.record(db, actor_id=admin.id, action="question.create", entity="question",
                 entity_id=question.id, payload={"code": question.code}, ip=client_ip(request))
    db.commit()
    return question


@router.post("/questions/preview")
def preview_question(body: QuestionPreviewIn, _: User = Depends(require_admin)):
    """The question as a candidate would be served it, from the form as typed.

    This runs the candidate's own serializer over a question built from the
    form and never saved, so the preview cannot show something the exam would
    not send. A separately written preview is how a snippet came to be visible
    to the author, invisible to the candidate, and wrong for everybody.

    Nothing is written. The Question and its options exist for the length of
    this request and are deliberately never added to the session.
    """
    question = Question()
    _apply(question, body)
    # Transient rows have no ids, and the browser needs something stable to key
    # options by and to mark the correct one with. 1..n stands in for the ids a
    # save would allocate; it is a preview, so nothing else depends on them.
    for n, option in enumerate(question.options, start=1):
        option.id = n

    return {
        "candidate": candidate_view.question_payload(question, marks=body.marks),
        "author": candidate_view.author_extras(question),
    }


@router.get("/questions/{question_id}/candidate-view")
def question_candidate_view(question_id: int, db: Session = Depends(get_db),
                            _: User = Depends(require_admin)):
    """What a saved question sends to a candidate, read from the stored row.

    The same serializer again, this time over what is actually in the database
    — so "is this question really going out complete?" can be answered about a
    question already in an exam, not only about one being typed.
    """
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    return {
        "candidate": candidate_view.question_payload(question, marks=question.marks),
        "author": candidate_view.author_extras(question),
    }


def locking_exams(db: Session, question_id: int) -> list[str]:
    """Titles of exams that currently forbid changing this question.

    A question is frozen while it is part of an exam that is live, or that
    still has a candidate sitting it. It is the same principle a live exam's
    paper already follows — "two candidates sitting the same exam an hour apart
    must have been asked the same thing" — carried back into the bank, so an
    edit cannot reach someone halfway through, and so editing the bank copy
    during an exam cannot change what that exam is serving.

    Keyed on an in-progress attempt as well as on LIVE, because closing an exam
    does not end the attempts already running inside it: a candidate keeps their
    own clock until it expires. Editing becomes possible again once the exam is
    stopped (moved out of Live) and everyone sitting it has finished — then it
    can be set Live again.
    """
    return list(
        db.scalars(
            select(Exam.title)
            .join(ExamQuestion, ExamQuestion.exam_id == Exam.id)
            .where(ExamQuestion.question_id == question_id)
            .where(
                or_(
                    Exam.status == ExamStatus.LIVE,
                    Exam.id.in_(
                        select(ExamAttempt.exam_id).where(
                            ExamAttempt.status == AttemptStatus.IN_PROGRESS
                        )
                    ),
                )
            )
            .distinct()
        ).all()
    )


def _in_use_conflict(locked: list[str], verb: str) -> HTTPException:
    names = ", ".join(f'"{t}"' for t in locked)
    return HTTPException(
        status.HTTP_409_CONFLICT,
        f"This question is part of {names}, which is live or still being sat, "
        f"so it cannot be {verb} right now. Stop the exam — move it out of Live "
        "and let anyone still sitting finish — then make your change and set it "
        "Live again.",
    )


@router.get("/questions/{question_id}", response_model=QuestionAdminOut)
def get_question(question_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    question.in_use = bool(locking_exams(db, question_id))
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
    locked = locking_exams(db, question_id)
    if locked:
        raise _in_use_conflict(locked, "edited")
    _validate(body)

    # A blank code on update means "leave it as it is". The editor only sends a
    # code when someone typed one, and an edit must not rename a question that
    # is already written on a shortlist.
    if not body.code.strip():
        body.code = question.code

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


@router.post("/questions/{question_id}/verify", status_code=status.HTTP_202_ACCEPTED)
def verify_reference(
    question_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """Run the question's own reference solution against every test.

    Queued like any other execution, because it runs candidate-grade code in
    the same sandbox — the author's solution is not more trusted than anyone
    else's, it is just written earlier.
    """
    question = db.get(Question, question_id)
    if not question:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Question not found")
    if question.type is not QuestionType.PROGRAMMING:
        raise HTTPException(422, "Only a programming question has a reference solution")
    if not (question.reference_solution or "").strip():
        raise HTTPException(422, "Write a reference solution first")
    if not question.test_cases:
        raise HTTPException(422, "Add a test case first")

    job = ExecutionJob(question_id=question.id, kind=JobKind.VERIFY,
                       payload={"language": question.reference_language})
    db.add(job)
    db.commit()
    queue.enqueue(job.id)
    return {"job_id": job.id}


@router.get("/questions/verify/{job_id}")
def verification(job_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """How the reference run went, once the worker has finished it."""
    job = db.get(ExecutionJob, job_id)
    if not job or job.kind is not JobKind.VERIFY:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such verification")

    out = {"status": job.status.value, "error": job.error}
    if job.status is JobStatus.DONE and job.result:
        out |= {
            "passed": job.result.passed_count, "total": job.result.total_count,
            "duration_ms": job.result.duration_ms,
            "language": (job.result.detail or {}).get("language"),
            "tests": (job.result.detail or {}).get("tests", []),
        }
    return out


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
    locked = locking_exams(db, question_id)
    if locked:
        raise _in_use_conflict(locked, "deleted")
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


@router.put("/environments/{environment_id}", response_model=EnvironmentOut)
def update_environment(
    environment_id: int,
    body: EnvironmentIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """Edit a lab environment — its image, limits, and the script that sets the task.

    Running sandboxes are not touched: the setup script is read when a container
    starts, so an edit applies to the next candidate rather than to someone
    halfway through the question.
    """
    env = db.get(QuestionEnvironment, environment_id)
    if not env:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Environment not found")
    clash = db.scalar(select(QuestionEnvironment).where(
        QuestionEnvironment.name == body.name, QuestionEnvironment.id != environment_id))
    if clash:
        raise HTTPException(status.HTTP_409_CONFLICT, "An environment with that name exists")

    for field, value in body.model_dump().items():
        setattr(env, field, value)
    db.commit()
    db.refresh(env)
    audit.record(db, actor_id=admin.id, action="environment.update", entity="environment",
                 entity_id=env.id, ip=client_ip(request))
    db.commit()
    return env
