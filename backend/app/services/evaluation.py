"""Automatic evaluation for every question type.

Every rule here runs server-side against data the candidate never sees:
correct option ids, accepted answers, the derived flag, hidden test cases.
"""

from __future__ import annotations

import hmac
import re
from dataclasses import dataclass, field

from app.core.languages import RUNTIMES
from app.core.security import derive_flag


def languages_for(question) -> list[str]:
    """The runtimes this question accepts.

    An empty allowed list means every supported one, so a language added later
    is offered by questions written before it existed. A legacy single-language
    question keeps its restriction.
    """
    allowed = [k for k in (question.allowed_languages or []) if k in RUNTIMES]
    if allowed:
        return allowed
    if question.language and question.language in RUNTIMES:
        return [question.language]
    return list(RUNTIMES)
from app.models import MSQScoring, Question, QuestionType


@dataclass
class Evaluation:
    score: float
    max_score: float
    is_correct: bool
    detail: dict = field(default_factory=dict)


def normalize(text: str, case_sensitive: bool) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    return cleaned if case_sensitive else cleaned.casefold()


def _mcq(question: Question, payload: dict, max_score: float) -> Evaluation:
    selected = payload.get("option_id")
    correct_ids = [o.id for o in question.options if o.is_correct]
    ok = selected in correct_ids
    score = max_score if ok else -question.negative_marks
    return Evaluation(
        score=max(score, -question.negative_marks),
        max_score=max_score,
        is_correct=ok,
        detail={"selected": selected},
    )


def _msq(question: Question, payload: dict, max_score: float) -> Evaluation:
    selected = set(payload.get("option_ids") or [])
    correct = {o.id for o in question.options if o.is_correct}
    incorrect = {o.id for o in question.options} - correct

    hits = len(selected & correct)
    misses = len(selected & incorrect)

    if question.msq_scoring is MSQScoring.ALL_OR_NOTHING:
        ok = selected == correct
        score = max_score if ok else -question.negative_marks
    else:
        # Partial: credit for correct picks, cancelled by wrong picks, floored at
        # zero so a wrong-heavy answer cannot go below an empty one.
        ratio = 0.0 if not correct else max(0.0, (hits - misses) / len(correct))
        score = round(max_score * ratio, 3)
        ok = selected == correct

    return Evaluation(
        score=max(score, -question.negative_marks),
        max_score=max_score,
        is_correct=ok,
        detail={"selected": sorted(selected), "hits": hits, "misses": misses},
    )


def _short(question: Question, payload: dict, max_score: float) -> Evaluation:
    given = normalize(str(payload.get("text") or ""), question.case_sensitive)
    accepted = [normalize(str(a), question.case_sensitive) for a in (question.accepted_answers or [])]
    ok = bool(given) and given in accepted
    score = max_score if ok else -question.negative_marks
    return Evaluation(
        score=max(score, -question.negative_marks),
        max_score=max_score,
        is_correct=ok,
        detail={"submitted": payload.get("text")},
    )


def _practical(question: Question, payload: dict, max_score: float, attempt_id: int) -> Evaluation:
    given = str(payload.get("text") or "").strip()
    if question.per_candidate_flag:
        expected = derive_flag(attempt_id, question.id)
    else:
        expected = (question.static_answer or "").strip()

    ok = bool(given) and bool(expected) and hmac.compare_digest(given, expected)
    score = max_score if ok else -question.negative_marks
    return Evaluation(
        score=max(score, -question.negative_marks),
        max_score=max_score,
        is_correct=ok,
        detail={"submitted": given},
    )


def _programming(question: Question, payload: dict, max_score: float) -> Evaluation:
    """Scored from the grading run the worker already performed.

    The API never executes code, so evaluation reads the stored result rather
    than running anything itself.
    """
    results = payload.get("test_results") or []
    if not results:
        return Evaluation(0.0, max_score, False, {"reason": "not graded"})

    total_weight = sum(float(r.get("weight", 1.0)) for r in results) or 1.0
    passed_weight = sum(float(r.get("weight", 1.0)) for r in results if r.get("passed"))
    ratio = passed_weight / total_weight
    passed = sum(1 for r in results if r.get("passed"))

    return Evaluation(
        score=round(max_score * ratio, 3),
        max_score=max_score,
        is_correct=passed == len(results),
        detail={"passed": passed, "total": len(results), "ratio": round(ratio, 3)},
    )


def is_blank(question: Question, payload: dict) -> bool:
    """Nothing was given for this question.

    An empty dict is the obvious case, but so is {"option_ids": []} from a
    candidate who ticked a box and unticked it again. Both must score zero
    rather than a negative: the penalty is for a wrong answer, not for
    declining to guess.
    """
    if not payload:
        return True
    if question.type is QuestionType.MCQ:
        return payload.get("option_id") is None
    if question.type is QuestionType.MSQ:
        return not payload.get("option_ids")
    if question.type is QuestionType.PROGRAMMING:
        return not (payload.get("code") or "").strip()
    if question.type is QuestionType.SHORT or question.type is QuestionType.PRACTICAL:
        return not str(payload.get("text") or "").strip()
    return False


def evaluate(question: Question, payload: dict, max_score: float, attempt_id: int,
             negative: bool = True) -> Evaluation:
    """Score one answer.

    `negative` is the exam's setting, not the question's: the same bank feeds a
    screening round and a final, and whether a guess costs you is a property of
    the paper you are sitting.
    """
    if is_blank(question, payload):
        return Evaluation(0.0, max_score, False, {"reason": "unanswered"})

    result = _score(question, payload, max_score, attempt_id)
    if not negative and result.score < 0:
        return Evaluation(0.0, result.max_score, result.is_correct,
                          {**result.detail, "negative_marking": "off"})
    return result


def _score(question: Question, payload: dict, max_score: float, attempt_id: int) -> Evaluation:

    if question.type is QuestionType.MCQ:
        return _mcq(question, payload, max_score)
    if question.type is QuestionType.MSQ:
        return _msq(question, payload, max_score)
    if question.type is QuestionType.SHORT:
        return _short(question, payload, max_score)
    if question.type is QuestionType.PRACTICAL:
        return _practical(question, payload, max_score, attempt_id)
    if question.type is QuestionType.PROGRAMMING:
        return _programming(question, payload, max_score)

    return Evaluation(0.0, max_score, False, {"reason": f"unknown type {question.type}"})
