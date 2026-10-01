"""Admin: how questions have actually performed.

A question everybody gets wrong is usually a broken question, not a hard one —
a wrong expected answer, an option that is also correct, an ambiguity nobody
noticed until two hundred people read it at once. The bank has no way of telling
you that, and the only person who finds out is the candidate who lost the mark.

Two numbers say it between them:

* **how many got it right** — low is suspicious but not proof, because some
  questions are meant to be hard;
* **whether the people who did well on the paper did better on this question**
  than the people who did badly. That is the one that separates hard from
  broken. On a hard-but-fair question the strong candidates are well ahead; on a
  broken one everybody guesses, and the two groups look the same.

The second is a crude point-biserial: candidates ranked by total score, split
into a top and a bottom group, and the difference in how often each got this
question right. Crude is the point — it has to be explainable to whoever is
about to delete a question on the strength of it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db import get_db
from app.models import (
    AttemptStatus,
    CandidateAnswer,
    Difficulty,
    ExamAttempt,
    Question,
    QuestionType,
    Subject,
    User,
)

router = APIRouter(prefix="/admin", tags=["admin:analytics"])

# Below this, the numbers are noise: three people getting a question wrong says
# nothing about the question. Reported anyway, flagged as not enough to judge.
ENOUGH = 8

# A question nobody gets right is worth reading again whatever else is true.
POOR = 0.25
# And one where doing well on the paper did not help is worth reading twice —
# unless almost everyone got it right, in which case there was nobody for it to
# separate and that is not a fault.
WEAK_SIGNAL = 0.1
WELL_KNOWN = 0.9


def _attempted(answer: CandidateAnswer) -> bool:
    """Did they put anything down? The grader's own rule, read from the answer."""
    if (answer.detail or {}).get("reason") == "unanswered":
        return False
    payload = answer.payload or {}
    if not payload:
        return False
    if "option_id" in payload:
        return payload.get("option_id") is not None
    if "option_ids" in payload:
        return bool(payload.get("option_ids"))
    if "text" in payload:
        return bool((payload.get("text") or "").strip())
    if "code" in payload:
        return bool((payload.get("code") or "").strip())
    return True


@router.get("/analytics/questions")
def question_analytics(
    exam_id: int | None = Query(default=None),
    min_answers: int = Query(default=1, ge=1, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Per-question performance across every graded attempt.

    Scoped to one exam when asked, because the same question on a screening
    round and on a final is answered by different people and the numbers do not
    belong in one pile.
    """
    # A paper that was handed in, ran out of time, or was closed by the
    # violation policy has all been answered under the same conditions. One
    # still in progress has not, and counting it would say a question nobody
    # has reached yet is a question everybody gets wrong.
    finished = select(ExamAttempt).where(
        ExamAttempt.status.in_((AttemptStatus.SUBMITTED, AttemptStatus.EXPIRED,
                                AttemptStatus.TERMINATED)))
    if exam_id is not None:
        finished = finished.where(ExamAttempt.exam_id == exam_id)
    attempts = {a.id: a for a in db.scalars(finished).all()}
    if not attempts:
        return {"questions": [], "attempts": 0}

    answers = db.scalars(
        select(CandidateAnswer).where(CandidateAnswer.attempt_id.in_(attempts))).all()

    # Rank the candidates by how they did overall, so "did the strong ones do
    # better on this question" has something to mean. Ties are kept in order;
    # with few attempts the groups overlap and the signal is reported as not
    # yet meaningful rather than hidden.
    fraction = lambda a: (a.final_score or 0) / (a.max_score or 1)
    ranked = sorted(attempts.values(), key=fraction, reverse=True)
    cut = max(1, len(ranked) // 3)
    strong = {a.id for a in ranked[:cut]}
    weak = {a.id for a in ranked[-cut:]}
    # If everyone scored the same there is no strong and weak, only an
    # alphabetical accident, and any difference between the two groups on one
    # question is noise. Say so rather than reporting a number that looks like
    # a measurement.
    spread = bool(ranked) and (fraction(ranked[0]) - fraction(ranked[-1])) > 0.05

    by_question: dict[int, dict] = {}
    for answer in answers:
        stats = by_question.setdefault(answer.question_id, {
            "served": 0, "attempted": 0, "correct": 0, "score": 0.0, "out_of": 0.0,
            "strong_seen": 0, "strong_right": 0, "weak_seen": 0, "weak_right": 0,
        })
        right = answer.max_score > 0 and answer.final_score >= answer.max_score
        stats["served"] += 1
        stats["attempted"] += 1 if _attempted(answer) else 0
        stats["correct"] += 1 if right else 0
        stats["score"] += answer.final_score
        stats["out_of"] += answer.max_score
        if answer.attempt_id in strong:
            stats["strong_seen"] += 1
            stats["strong_right"] += 1 if right else 0
        if answer.attempt_id in weak:
            stats["weak_seen"] += 1
            stats["weak_right"] += 1 if right else 0

    questions = {q.id: q for q in db.scalars(
        select(Question).where(Question.id.in_(by_question or [0]))).all()}

    out = []
    for question_id, stats in by_question.items():
        question = questions.get(question_id)
        if question is None or stats["served"] < min_answers:
            continue
        served = stats["served"]
        success = stats["correct"] / served
        strong_rate = (stats["strong_right"] / stats["strong_seen"]
                       if stats["strong_seen"] and spread else None)
        weak_rate = (stats["weak_right"] / stats["weak_seen"]
                     if stats["weak_seen"] and spread else None)
        separation = (None if strong_rate is None or weak_rate is None
                      else round(strong_rate - weak_rate, 3))

        enough = served >= ENOUGH
        concerns = []
        if enough and success <= POOR:
            concerns.append("almost nobody got it right")
        # A question almost everyone gets right cannot separate anybody from
        # anybody, and there is nothing wrong with it for that. The signal only
        # means something in the middle, where a question is supposed to be
        # telling one candidate from another.
        if (enough and separation is not None and separation <= WEAK_SIGNAL
                and success < WELL_KNOWN):
            concerns.append("doing well on the paper did not help here")
        if enough and stats["attempted"] < served * 0.6:
            concerns.append("most people left it blank")

        out.append({
            "question_id": question_id,
            "code": question.code,
            "title": question.title,
            "type": question.type.value,
            "difficulty": question.difficulty.value,
            "tags": question.tags,
            "served": served,
            "attempted": stats["attempted"],
            "correct": stats["correct"],
            "success_rate": round(success, 3),
            "average_score": round(stats["score"] / served, 2),
            "max_score": round(stats["out_of"] / served, 2),
            "strong_rate": None if strong_rate is None else round(strong_rate, 3),
            "weak_rate": None if weak_rate is None else round(weak_rate, 3),
            "separation": separation,
            "enough_data": enough,
            "concerns": concerns,
        })

    # Worth reading first: the ones with something wrong with them, then the
    # hardest. Not by code, which is the order nobody needs.
    out.sort(key=lambda row: (not row["concerns"], row["success_rate"]))
    return {
        "questions": out,
        "attempts": len(attempts),
        "enough_data_at": ENOUGH,
    }


# What the bank claims a question is, against what candidates did with it.
# A question declared basic that a quarter of people get right is one of the
# two: mislabelled, or broken. Either is worth knowing before the next paper.
MEASURED = [
    (0.75, "basic"),
    (0.45, "medium"),
    (0.0, "advanced"),
]


def measured_level(success_rate: float) -> str:
    for floor, name in MEASURED:
        if success_rate >= floor:
            return name
    return "advanced"


@router.get("/analytics/coverage")
def bank_coverage(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """What the bank holds, as subject against type and level.

    The question an author actually has is "what should I write next", and the
    answer is whichever cell is empty. Working that out by applying filters one
    at a time is how it does not get worked out.

    Counts only live, finished questions: a draft is not something a paper can
    draw on, and neither is an archived one.
    """
    rows = db.execute(
        select(Question.subject_id, Question.type, Question.difficulty, func.count())
        .where(Question.is_active.is_(True), Question.is_draft.is_(False))
        .group_by(Question.subject_id, Question.type, Question.difficulty)).all()

    subjects = {s.id: s for s in db.scalars(
        select(Subject).order_by(Subject.position, Subject.name)).all()}

    grid: dict[str, dict[str, int]] = {}
    totals: dict[str, int] = {}
    for subject_id, qtype, level, count in rows:
        key = str(subject_id) if subject_id else "unsorted"
        cell = f"{qtype.value}:{level.value}"
        grid.setdefault(key, {})[cell] = grid.setdefault(key, {}).get(cell, 0) + count
        totals[key] = totals.get(key, 0) + count

    out = [
        {"subject_id": s.id, "subject": s.name, "cells": grid.get(str(s.id), {}),
         "total": totals.get(str(s.id), 0)}
        for s in subjects.values()
    ]
    if "unsorted" in grid:
        out.append({"subject_id": None, "subject": "Not filed under a subject",
                    "cells": grid["unsorted"], "total": totals["unsorted"]})

    return {
        "subjects": out,
        "types": [t.value for t in QuestionType],
        "levels": [d.value for d in Difficulty],
    }


@router.get("/analytics/levels")
def declared_against_measured(
    min_answers: int = Query(default=ENOUGH, ge=1, le=1000),
    db: Session = Depends(get_db), _: User = Depends(require_admin),
):
    """Where the level an author declared disagrees with what candidates did.

    The bank's own numbers say the level is barely trusted — on a real bank of
    38 questions, 35 were marked basic and none advanced. That is not a bank
    where everything is easy; it is a field nobody fills in honestly, because
    nothing has ever checked it.

    Now something can. This is the same success rate the question report uses,
    turned back into a level and held against the one on the question.
    """
    finished = db.scalars(select(ExamAttempt).where(
        ExamAttempt.status.in_((AttemptStatus.SUBMITTED, AttemptStatus.EXPIRED,
                                AttemptStatus.TERMINATED)))).all()
    if not finished:
        return {"questions": [], "attempts": 0}

    answers = db.scalars(select(CandidateAnswer).where(
        CandidateAnswer.attempt_id.in_([a.id for a in finished]))).all()

    tally: dict[int, list[int]] = {}
    for answer in answers:
        served, right = tally.setdefault(answer.question_id, [0, 0])
        tally[answer.question_id] = [
            served + 1,
            right + (1 if answer.max_score > 0 and answer.final_score >= answer.max_score else 0),
        ]

    questions = {q.id: q for q in db.scalars(
        select(Question).where(Question.id.in_(tally or [0]))).all()}

    out = []
    for question_id, (served, right) in tally.items():
        question = questions.get(question_id)
        if question is None or served < min_answers:
            continue
        rate = right / served
        measured = measured_level(rate)
        declared = question.difficulty.value
        out.append({
            "question_id": question_id, "code": question.code, "title": question.title,
            "subject": question.subject.name if question.subject else None,
            "declared": declared, "measured": measured,
            "success_rate": round(rate, 3), "served": served,
            "agrees": declared == measured,
        })

    order = {"basic": 0, "medium": 1, "advanced": 2}
    # The ones furthest from what was claimed first; that is the whole point.
    out.sort(key=lambda r: -abs(order[r["declared"]] - order[r["measured"]]))
    return {"questions": out, "attempts": len(finished),
            "disagree": sum(1 for r in out if not r["agrees"])}
