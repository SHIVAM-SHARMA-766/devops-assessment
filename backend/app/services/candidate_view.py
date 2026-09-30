"""What a candidate is served for one question. The only place that decides it.

There used to be two answers to "what does the candidate see": this, built for
the attempt, and a preview the admin console drew from the authoring form. They
agreed until they did not. A question could carry a code snippet that the
preview rendered and the exam never sent, so "what does this command print?"
reached candidates with nothing to read and every answer was a guess. The
question was authored correctly, reviewed correctly, and served broken.

A preview that is a separate implementation is a promise nobody is keeping. So
the admin preview asks the server, the server runs this, and the two cannot drift
because there is only one of them.

Note what is deliberately absent: `is_correct`, the accepted answers, hidden
tests, the practical flag and the hint text. This function is the boundary — if
something must never reach a candidate, not putting it here is what enforces
that, for the exam and the preview at once.
"""

from __future__ import annotations

from app.core.languages import RUNTIMES
from app.models import Question, QuestionType
from app.services import attempts as svc
from app.services.evaluation import languages_for


def question_payload(
    question: Question,
    *,
    marks: float,
    position: int = 1,
    state: str = "unanswered",
    option_order: list[int] | None = None,
    section: str | None = None,
    answer: dict | None = None,
) -> dict:
    """One question as the candidate's browser receives it.

    `marks` is passed in rather than read off the question because an exam may
    weight the same question differently from the bank's default.
    """
    order = option_order or [o.id for o in question.options]
    by_id = {o.id: o for o in question.options}
    options = [{"id": oid, "text": by_id[oid].text} for oid in order if oid in by_id]

    payload: dict = {
        "position": position,
        "state": state,
        "question_id": question.id,
        "type": question.type.value,
        "tags": question.tags,
        "difficulty": question.difficulty.value,
        "title": question.title,
        "body_md": question.body_md,
        # The config file, command output or code the question is about. It was
        # authored, shown in the admin preview, and then never sent — so every
        # question that asked "what does this print" was unanswerable.
        "snippet": question.snippet,
        "marks": marks,
        "negative_marks": question.negative_marks,
        "section": section,
        "group": svc.question_group(question),
        # The hint text itself is fetched on demand, so it is not sitting in the
        # page source for every question from the moment the exam loads.
        "has_hint": bool(question.hint),
        "time_limit_seconds": question.time_limit_seconds,
        "answer": answer or {},
    }

    if question.type is QuestionType.SHORT:
        # Graded against this, so the candidate has to be told: an answer over
        # the limit scores zero however right it is.
        payload["max_answer_length"] = question.max_answer_length

    if question.type is QuestionType.MCQ or question.type is QuestionType.MSQ:
        # is_correct is deliberately absent. The client never receives the key.
        payload["options"] = options
    if question.type is QuestionType.MSQ:
        # How a partly-right answer is treated changes how the candidate plays
        # it, so telling them is fairer than making them guess. It reveals
        # nothing about which options are correct.
        payload["msq_scoring"] = question.msq_scoring.value
    if question.type is QuestionType.PROGRAMMING:
        allowed = languages_for(question)
        payload["languages"] = [
            {"key": key, "label": RUNTIMES[key].label, "short": RUNTIMES[key].short,
             # The question's own starter if the author wrote one, else the
             # runtime's, so no candidate faces an empty editor.
             "starter": (question.starters or {}).get(key) or RUNTIMES[key].starter}
            for key in allowed
        ]
        # The statement is authored in parts, and a candidate needs all of them:
        # the task alone does not say what arrives on stdin or what to print.
        payload["input_format"] = question.input_format
        payload["output_format"] = question.output_format
        payload["constraints"] = question.constraints
        payload["sample_tests"] = [
            {"name": t.name, "stdin": t.stdin, "expected_stdout": t.expected_stdout}
            for t in question.test_cases if not t.is_hidden
        ]
        payload["hidden_test_count"] = sum(1 for t in question.test_cases if t.is_hidden)
    if question.type is QuestionType.PRACTICAL:
        payload["has_environment"] = question.environment_id is not None
        payload["flag_format"] = "FLAG{...}"

    return payload


def author_extras(question: Question) -> dict:
    """The things only the author may see, kept apart from the payload above.

    Separate on purpose: it should be obvious at a glance which half of a
    preview response is the candidate's and which half must never be merged
    into it.
    """
    return {
        "correct_option_ids": [o.id for o in question.options if o.is_correct],
        "accepted_answers": question.accepted_answers or [],
        "hint": question.hint,
        "explanation": question.explanation,
        "shuffle_options": question.shuffle_options,
        "pin_last_option": question.pin_last_option,
        "hidden_tests": [
            {"name": t.name, "stdin": t.stdin, "expected_stdout": t.expected_stdout}
            for t in question.test_cases if t.is_hidden
        ],
    }
