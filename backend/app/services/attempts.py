"""Attempt lifecycle: building the paper, the clock, scoring, submission."""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AttemptQuestion,
    AttemptStatus,
    CandidateAnswer,
    Exam,
    ExamAttempt,
    ExamQuestion,
    ExamRow,
    ExamStatus,
    ExecutionJob,
    JobKind,
    JobStatus,
    Question,
    QuestionState,
    QuestionType,
)
from app.services import queue
from app.services.evaluation import evaluate, languages_for


def eval_payload(answer: CandidateAnswer) -> dict:
    """Payload as the evaluator needs to see it.

    Programming test results live in answer.detail, never in the payload: the
    payload is what the candidate wrote, and merging results into it would ship
    hidden-test outcomes back to them on the next page load.
    """
    payload = dict(answer.payload or {})
    results = (answer.detail or {}).get("test_results")
    if results is not None:
        payload["test_results"] = results
    return payload


# Theory is answered on the page; practical needs a machine or an editor.
# Interleaving them makes a candidate context-switch between reading a multiple
# choice and driving a shell, so the paper is always ordered theory first.
THEORY_TYPES = {QuestionType.MCQ, QuestionType.MSQ, QuestionType.SHORT}


def question_group(question: Question) -> str:
    return "theory" if question.type in THEORY_TYPES else "practical"


GROUP_ORDER = {"theory": 0, "practical": 1}


def now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    """Postgres may hand back naive datetimes depending on the driver path."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def exam_is_open(exam: Exam, at: datetime | None = None) -> tuple[bool, str]:
    at = at or now()
    if exam.status is ExamStatus.DRAFT:
        return False, "This exam has not been published yet"
    if exam.status is ExamStatus.CLOSED:
        return False, "This exam is closed"
    starts, ends = _aware(exam.starts_at), _aware(exam.ends_at)
    if starts and at < starts:
        return False, "This exam has not started yet"
    if ends and at > ends:
        return False, "This exam window has closed"
    return True, ""


def remaining_seconds(attempt: ExamAttempt, at: datetime | None = None) -> int:
    at = at or now()
    expires = _aware(attempt.expires_at)
    return max(0, int((expires - at).total_seconds()))


def is_expired(attempt: ExamAttempt, at: datetime | None = None) -> bool:
    return remaining_seconds(attempt, at) <= 0


def seconds_since(ts: datetime | None, at: datetime | None = None) -> int | None:
    """How long ago `ts` was, in whole seconds, or None if it never happened.

    Used for idleness on the monitor, which is why it is measured from a real
    timestamp rather than from the clock: time added to an attempt moves
    `expires_at`, not when the candidate last did anything, so an idle count
    built on the remaining time would reset every time an invigilator gave
    somebody more of it.
    """
    if ts is None:
        return None
    at = at or now()
    return max(0, int((at - _aware(ts)).total_seconds()))


def pool_shortfall(db: Session, exam: Exam) -> dict[str, tuple[int, int]]:
    """Types where the exam holds fewer questions than it promises to serve.

    Returns {type: (available, required)} for each shortfall, so the caller can
    say exactly what is missing rather than "invalid configuration".
    """
    links = db.scalars(
        select(ExamQuestion).where(ExamQuestion.exam_id == exam.id)
        .options(selectinload(ExamQuestion.question))
    ).all()

    available: dict[str, int] = {}
    for link in links:
        key = link.question.type.value
        available[key] = available.get(key, 0) + 1

    return {
        qtype: (available.get(qtype, 0), int(count))
        for qtype, count in (exam.pool_counts or {}).items()
        if int(count) > 0 and available.get(qtype, 0) < int(count)
    }


def paper_shape(db: Session, exam: Exam) -> dict:
    """What one candidate is actually served, by type.

    An exam that holds sixty and serves forty must not tell the candidate they
    are sitting sixty. The draw rule here is the same one build_paper applies,
    kept next to it so the two cannot drift: a type absent from pool_counts, or
    asking for at least as many as the exam holds, serves all of them.

    Marks are a range because pooled questions of a type may carry different
    marks, in which case two candidates sit papers worth different totals.
    """
    links = db.scalars(
        select(ExamQuestion).where(ExamQuestion.exam_id == exam.id)
        .options(selectinload(ExamQuestion.question))
    ).all()

    rows = db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam.id).order_by(ExamRow.position)
    ).all()
    if rows:
        # Rows fix the marks, so every candidate's paper is worth the same even
        # when the questions differ.
        by_row: dict[int, list[ExamQuestion]] = {}
        for link in links:
            if link.row_id:
                by_row.setdefault(link.row_id, []).append(link)
        types, served, total = [], 0, 0.0
        grouped: dict[str, dict] = {}
        for row in rows:
            count = min(row.serve_count, len(by_row.get(row.id, [])))
            key = row.question_type.value
            entry = grouped.setdefault(key, {
                "type": key,
                "group": "theory" if row.question_type in THEORY_TYPES else "practical",
                "count": 0, "held": 0, "marks_low": 0.0, "marks_high": 0.0})
            entry["count"] += count
            entry["held"] += len(by_row.get(row.id, []))
            entry["marks_low"] += count * row.marks
            entry["marks_high"] += count * row.marks
            served += count
            total += count * row.marks
        types = sorted(grouped.values(), key=lambda t: (GROUP_ORDER[t["group"]], t["type"]))
        return {"types": types, "question_count": served,
                "marks_low": total, "marks_high": total}

    by_type: dict[str, list[ExamQuestion]] = {}
    for link in links:
        by_type.setdefault(link.question.type.value, []).append(link)

    pool_counts = exam.pool_counts or {}
    types, served, lo, hi = [], 0, 0.0, 0.0
    for qtype, bucket in sorted(by_type.items()):
        take = int(pool_counts.get(qtype, 0))
        count = take if (take and take < len(bucket)) else len(bucket)
        marks = sorted(l.effective_marks for l in bucket)
        low = sum(marks[:count])
        high = sum(marks[len(marks) - count:])
        types.append({
            "type": qtype,
            "group": "theory" if QuestionType(qtype) in THEORY_TYPES else "practical",
            "count": count,
            "held": len(bucket),
            "marks_low": low,
            "marks_high": high,
        })
        served += count
        lo += low
        hi += high

    types.sort(key=lambda t: (GROUP_ORDER[t["group"]], t["type"]))
    return {"types": types, "question_count": served, "marks_low": lo, "marks_high": hi}


def draw_paper(db: Session, exam: Exam, *, seed: str) -> list[tuple[ExamQuestion, list[int]]]:
    """Which questions this exam serves, in what order, with which option order.

    Pure: it reads the exam and returns a paper, and writes nothing. The draw is
    seeded, so the same seed is the same paper — which is what lets an attempt
    freeze one and lets the console show one without creating an attempt to look
    at. Separated from `build_paper` so that "what paper does this exam produce"
    has one answer rather than one for candidates and another for the preview.
    """
    links = db.scalars(
        select(ExamQuestion)
        .where(ExamQuestion.exam_id == exam.id)
        .options(selectinload(ExamQuestion.question).selectinload(Question.options))
        .order_by(ExamQuestion.position, ExamQuestion.id)
    ).all()

    rng = random.Random(seed)

    # Draw the pool first. An exam can hold sixty multiple-choice questions and
    # serve forty of them, different forty per candidate, so that two people
    # sitting side by side are not answering the same paper.
    #
    # Rows win when the exam has them: a row draws from its own shortlist, so
    # "two basic Linux questions and one networking one" holds for everybody.
    # pool_counts is the older, per-type version and still runs the exams that
    # were built on it.
    rows = db.scalars(
        select(ExamRow).where(ExamRow.exam_id == exam.id).order_by(ExamRow.position)
    ).all()
    if rows:
        by_row: dict[int, list[ExamQuestion]] = {}
        loose: list[ExamQuestion] = []
        for link in links:
            (by_row.setdefault(link.row_id, []) if link.row_id else loose).append(link)

        drawn = list(loose)
        for row in rows:
            bucket = sorted(by_row.get(row.id, []), key=lambda l: l.id)
            take = min(row.serve_count, len(bucket))
            drawn.extend(rng.sample(bucket, take) if take < len(bucket) else bucket)
        links = drawn

    pool_counts = exam.pool_counts or {}
    if not rows and pool_counts:
        by_type: dict[str, list[ExamQuestion]] = {}
        for link in links:
            by_type.setdefault(link.question.type.value, []).append(link)

        drawn: list[ExamQuestion] = []
        for qtype, bucket in by_type.items():
            take = int(pool_counts.get(qtype, 0))
            if take and take < len(bucket):
                # Sorted first so the draw depends only on the seed, not on the
                # order the database happened to return rows in.
                bucket = sorted(bucket, key=lambda l: l.id)
                drawn.extend(rng.sample(bucket, take))
            else:
                drawn.extend(bucket)
        links = drawn

    # Bucket by (group, section) so shuffling can never pull a practical
    # question into the middle of the theory paper.
    grouped: dict[tuple[str, int, int | None], list[ExamQuestion]] = {}
    for link in links:
        group = question_group(link.question)
        position = link.section.position if link.section else 0
        grouped.setdefault((group, position, link.section_id), []).append(link)

    ordered: list[ExamQuestion] = []
    for key in sorted(grouped, key=lambda k: (GROUP_ORDER[k[0]], k[1], k[2] or 0)):
        bucket = grouped[key]
        if exam.shuffle_questions:
            rng.shuffle(bucket)
        ordered.extend(bucket)

    paper: list[tuple[ExamQuestion, list[int]]] = []
    for link in ordered:
        option_ids = [o.id for o in link.question.options]
        # The exam can switch shuffling off for everything, and a question can
        # opt out of it — for the ones where the order carries meaning.
        if exam.shuffle_options and link.question.shuffle_options and option_ids:
            if link.question.pin_last_option and len(option_ids) > 1:
                # "None of the above" only means anything last.
                head, tail = option_ids[:-1], option_ids[-1:]
                rng.shuffle(head)
                option_ids = head + tail
            else:
                rng.shuffle(option_ids)
        paper.append((link, option_ids))
    return paper


def build_paper(db: Session, attempt: ExamAttempt, exam: Exam) -> None:
    """Freeze this candidate's paper.

    Frozen on purpose: computing any of it per request would reshuffle the paper
    under a candidate who refreshes, and re-draw a different sample besides.
    """
    max_score = 0.0
    for position, (link, option_ids) in enumerate(
            draw_paper(db, exam, seed=f"{attempt.id}:{exam.id}"), start=1):
        db.add(
            AttemptQuestion(
                attempt_id=attempt.id,
                exam_question_id=link.id,
                position=position,
                option_order=option_ids,
            )
        )
        max_score += link.effective_marks

    attempt.max_score = max_score


def start_attempt(db: Session, exam: Exam, user_id: int, ip: str, ua: str) -> ExamAttempt:
    previous = db.scalars(
        select(ExamAttempt)
        .where(ExamAttempt.exam_id == exam.id, ExamAttempt.user_id == user_id)
        .order_by(ExamAttempt.attempt_no.desc())
    ).all()

    live = [a for a in previous if a.status is AttemptStatus.IN_PROGRESS]
    if live:
        return live[0]

    if len(previous) >= exam.max_attempts:
        raise ValueError("You have used all attempts for this exam")

    started = now()
    expires = started + timedelta(minutes=exam.duration_minutes)
    # With restrict_to_window on, the window is a hard ceiling: an attempt
    # started ten minutes before close gets ten minutes, not the full duration.
    # With it off, a latecomer still gets the whole duration and the exam ends
    # when their clock does rather than when the window says.
    window_end = _aware(exam.ends_at)
    if exam.restrict_to_window and window_end and window_end < expires:
        expires = window_end

    attempt = ExamAttempt(
        exam_id=exam.id,
        user_id=user_id,
        attempt_no=len(previous) + 1,
        started_at=started,
        expires_at=expires,
        ip=ip,
        user_agent=(ua or "")[:400],
    )
    db.add(attempt)
    db.flush()
    build_paper(db, attempt, exam)
    db.commit()
    db.refresh(attempt)
    return attempt


def grade_attempt(db: Session, attempt: ExamAttempt) -> None:
    """Score every question on the paper, including unanswered ones."""
    exam = db.get(Exam, attempt.exam_id)
    negative = exam.negative_marking if exam else True
    items = db.scalars(
        select(AttemptQuestion)
        .where(AttemptQuestion.attempt_id == attempt.id)
        .options(
            selectinload(AttemptQuestion.exam_question)
            .selectinload(ExamQuestion.question)
            .selectinload(Question.options)
        )
    ).all()

    answers = {
        a.question_id: a
        for a in db.scalars(
            select(CandidateAnswer).where(CandidateAnswer.attempt_id == attempt.id)
        ).all()
    }

    total = 0.0
    max_total = 0.0
    for item in items:
        question = item.exam_question.question
        marks = item.exam_question.effective_marks
        max_total += marks

        answer = answers.get(question.id)
        if answer is None:
            answer = CandidateAnswer(
                attempt_id=attempt.id, question_id=question.id, payload={}, max_score=marks
            )
            db.add(answer)

        if question.type is QuestionType.PROGRAMMING and not (answer.detail or {}).get("test_results"):
            # Graded asynchronously by the worker; leave the score alone so the
            # async result is not overwritten with a zero.
            answer.max_score = marks
            continue

        result = evaluate(question, eval_payload(answer), marks, attempt.id,
                          negative=negative)
        answer.auto_score = result.score
        answer.max_score = marks
        answer.is_correct = result.is_correct
        answer.detail = {**(answer.detail or {}), **result.detail}
        answer.evaluated_at = now()
        # A manual review, once written, wins over re-grading.
        if not answer.reviews:
            answer.final_score = result.score
        total += answer.final_score

    attempt.max_score = max_total
    db.flush()
    recalculate_total(db, attempt)


def recalculate_total(db: Session, attempt: ExamAttempt) -> None:
    rows = db.scalars(
        select(CandidateAnswer).where(CandidateAnswer.attempt_id == attempt.id)
    ).all()
    attempt.auto_score = round(sum(r.auto_score for r in rows), 3)
    attempt.final_score = round(sum(r.final_score for r in rows), 3)
    exam = db.get(Exam, attempt.exam_id)
    attempt.passed = bool(
        attempt.max_score and (attempt.final_score / attempt.max_score) * 100 >= exam.passing_percent
    )


def queue_programming_grading(db: Session, attempt: ExamAttempt) -> int:
    """Run every test case, including hidden ones, for each code answer.

    Asynchronous on purpose: a candidate pressing Submit should not wait for a
    dozen containers to run.
    """
    rows = db.scalars(
        select(CandidateAnswer)
        .where(CandidateAnswer.attempt_id == attempt.id)
        .options(selectinload(CandidateAnswer.question))
    ).all()

    queued = []
    for answer in rows:
        if answer.question.type is not QuestionType.PROGRAMMING:
            continue
        code = (answer.payload or {}).get("code") or ""
        if not code.strip():
            continue
        # Whatever the candidate wrote in, falling back to the first language
        # the question allows rather than a hardcoded one.
        chosen = (answer.payload or {}).get("language")
        allowed = languages_for(answer.question)
        job = ExecutionJob(
            attempt_id=attempt.id,
            question_id=answer.question_id,
            kind=JobKind.GRADE,
            payload={"code": code, "language": chosen if chosen in allowed else allowed[0]},
        )
        db.add(job)
        queued.append(job)

    if not queued:
        return 0
    db.commit()
    for job in queued:
        queue.enqueue(job.id)
    return len(queued)


def grading_pending(db: Session, attempt_id: int) -> bool:
    return db.scalar(
        select(func.count(ExecutionJob.id)).where(
            ExecutionJob.attempt_id == attempt_id,
            ExecutionJob.kind == JobKind.GRADE,
            ExecutionJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
        )
    ) > 0


def submit_attempt(db: Session, attempt: ExamAttempt, status: AttemptStatus) -> None:
    attempt.status = status
    attempt.submitted_at = now()
    grade_attempt(db, attempt)
    db.commit()
    queue_programming_grading(db, attempt)


def expire_overdue(db: Session) -> int:
    """Close attempts whose clock ran out. Called by the worker every few seconds."""
    overdue = db.scalars(
        select(ExamAttempt).where(
            ExamAttempt.status == AttemptStatus.IN_PROGRESS,
            ExamAttempt.expires_at <= now(),
        )
    ).all()
    for attempt in overdue:
        submit_attempt(db, attempt, AttemptStatus.EXPIRED)
    return len(overdue)


def set_state(item: AttemptQuestion, answered: bool, marked: bool | None) -> None:
    currently_marked = item.state in (QuestionState.MARKED, QuestionState.ANSWERED_MARKED)
    marked = currently_marked if marked is None else marked
    if answered and marked:
        item.state = QuestionState.ANSWERED_MARKED
    elif answered:
        item.state = QuestionState.ANSWERED
    elif marked:
        item.state = QuestionState.MARKED
    else:
        item.state = QuestionState.VISITED


def has_answer(question: Question, payload: dict) -> bool:
    if not payload:
        return False
    if question.type is QuestionType.MCQ:
        return payload.get("option_id") is not None
    if question.type is QuestionType.MSQ:
        return bool(payload.get("option_ids"))
    if question.type is QuestionType.PROGRAMMING:
        return bool((payload.get("code") or "").strip())
    return bool(str(payload.get("text") or "").strip())
