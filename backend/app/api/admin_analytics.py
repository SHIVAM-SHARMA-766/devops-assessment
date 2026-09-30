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
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db import get_db
from app.models import (
    AttemptStatus,
    CandidateAnswer,
    ExamAttempt,
    Question,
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
