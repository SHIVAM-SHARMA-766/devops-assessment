#!/usr/bin/env python3
"""A question in a running exam is frozen, and the freeze lets go cleanly.

Two promises an exam platform has to keep, from one rule:

  1. You can only edit a question that an exam is built on once that exam is
     stopped — moved out of Live — and nobody is still sitting it. Then you
     edit, and set it Live again.
  2. Editing the bank copy during an exam does not change what the exam is
     serving — because the edit is refused while the exam is live at all.

The sharp edge is that closing an exam does not end the attempts already
running inside it: a candidate keeps their own clock. So the freeze is keyed on
a live attempt as well as on the Live status, or an admin could close an exam
with people still in it and edit the paper out from under them.
"""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def mcq_edit(title: str) -> dict:
    """A complete, valid MCQ body that only renames the question.

    The code is sent blank on purpose: the server reads that as "leave the code
    as it is", so the edit never collides with the code it already has.
    """
    return {
        "code": "", "type": "mcq", "difficulty": "basic",
        "title": title,
        "body_md": "Which command displays the current working directory?",
        "marks": 2, "negative_marks": 0.5, "tags": ["linux", "commands"],
        "options": [
            {"text": "ls", "is_correct": False},
            {"text": "pwd", "is_correct": True},
            {"text": "cd", "is_correct": False},
            {"text": "whoami", "is_correct": False},
        ],
    }


def set_status(a: Api, exam_id: int, value: str):
    return a.post(f"/admin/exams/{exam_id}/status", params={"status_value": value})


def main():
    """Questions freeze inside a running exam and thaw when it is stopped"""
    a = admin()
    ids = fx.make_questions(a)
    mcq = ids["mcq"]
    exam_id = fx.make_exam(a, [mcq, ids["short"]], duration_minutes=90)

    section("before it is live, the paper is still clay")
    check("the bank does not flag the question as in use",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], False)
    check("editing a scheduled exam's question is allowed",
          a.put(f"/admin/questions/{mcq}", json=mcq_edit("Working directory — draft edit")).status_code,
          200)

    section("live freezes it")
    fx.publish(a, exam_id)
    check("the bank now flags it as in use",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], True)
    refused = a.put(f"/admin/questions/{mcq}", json=mcq_edit("Edited while live"))
    check("editing is refused while the exam is live", refused.status_code, 409)
    check("and the refusal names the exam, not a bare code",
          exam_id_title(a, exam_id) in refused.text, True)
    check("deleting is refused the same way",
          a.delete(f"/admin/questions/{mcq}").status_code, 409)

    section("a question on no live exam stays editable (the freeze is narrow)")
    # The short question is on the same exam, so it is frozen too — but a brand
    # new question on nothing is not, even with another exam live.
    loose = a.post("/admin/questions", json={
        "code": fx.unique("loose"), "type": "mcq", "difficulty": "basic",
        "title": "Unattached", "body_md": "Anything.", "marks": 1,
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False}],
    }).json()["id"]
    check("an unattached question is editable while another exam is live",
          a.put(f"/admin/questions/{loose}", json={
              "code": "", "type": "mcq", "difficulty": "basic",
              "title": "Unattached — edited", "body_md": "Anything.", "marks": 1,
              "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False}],
          }).status_code, 200)

    section("stopping it with nobody sitting thaws it")
    check("the exam can be stopped", set_status(a, exam_id, "closed").status_code, 200)
    check("the bank no longer flags it",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], False)
    check("and the edit the admin wanted now lands",
          a.put(f"/admin/questions/{mcq}", json=mcq_edit("Edited after stopping")).status_code, 200)

    section("a candidate still sitting keeps it frozen even after the exam is stopped")
    check("the exam can be set live again", set_status(a, exam_id, "live").status_code, 200)
    cand, uid, email = fx.make_candidate(a, exam_id)
    attempt = fx.start(cand, exam_id)
    check("the candidate holds a live attempt",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], True)
    # Stop the exam while that attempt is still open: closing does not end it.
    set_status(a, exam_id, "closed")
    check("closing the exam does not thaw a question someone is still sitting",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], True)
    check("so the edit is still refused",
          a.put(f"/admin/questions/{mcq}", json=mcq_edit("Edited mid-sitting")).status_code, 409)

    section("once the sitting ends, it thaws")
    r = cand.post(f"/candidate/attempts/{attempt}/submit")
    check("the candidate can submit", r.status_code, 200)
    check("the bank releases the question",
          a.get(f"/admin/questions/{mcq}").json()["in_use"], False)
    check("and it is editable again",
          a.put(f"/admin/questions/{mcq}", json=mcq_edit("Edited after the sitting ended")).status_code, 200)

    for c in (a, cand):
        c.close()


def exam_id_title(a: Api, exam_id: int) -> str:
    return a.get(f"/admin/exams/{exam_id}").json()["title"]


if __name__ == "__main__":
    sys.exit(run(main))
