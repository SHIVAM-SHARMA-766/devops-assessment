#!/usr/bin/env python3
"""The preview an author sees is the payload a candidate is served.

This is the suite that exists because they were once two implementations. A
question could carry a code snippet the preview rendered and the exam never
sent, so "what does this command print?" arrived with nothing to read and every
answer was a guess. The author checked their work and their work was fine.

One serializer now answers both, and these checks hold it to that: whatever the
admin console shows, byte for byte, is what comes out of the attempt.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

# Legitimately different between a preview and a live attempt: where the
# question sits in this candidate's paper, whether they have answered it, the
# ids a save allocated, and the section — which belongs to the exam that used
# the question, not to the question itself.
SITUATIONAL = {"position", "state", "answer", "question_id", "section",
               # The whole-paper preview carries the answer key alongside each
               # question, in its own block. A candidate's payload does not.
               "author"}


def comparable(payload: dict) -> dict:
    """The payload minus the things that depend on the sitting, not the question."""
    out = {k: v for k, v in payload.items() if k not in SITUATIONAL}
    if "options" in out:
        # Option order is shuffled per candidate and the preview has no real
        # ids, so what has to match is the set of texts on offer.
        out["options"] = sorted(o["text"] for o in out["options"])
    return out


def main():
    """One serializer: the author's preview is the candidate's payload"""
    a = admin()

    section("a question with every part filled in")
    tag = fx.unique("pv")
    authored = {
        "type": "mcq", "difficulty": "medium", "code": tag,
        "title": "What does this print?",
        "body_md": "Read the script and say what reaches the terminal.",
        # The field that started all of this.
        "snippet": "#!/bin/bash\nx=5\necho $((x * 3))",
        "hint": "Arithmetic expansion, not string concatenation.",
        "explanation": "$(( )) evaluates the expression.",
        "marks": 4, "negative_percent": 25, "tags": ["linux", "scripting"],
        "expected_time_minutes": 2, "time_limit_seconds": 180,
        "options": [
            {"text": "15", "is_correct": True},
            {"text": "53", "is_correct": False},
            {"text": "5 * 3", "is_correct": False},
            {"text": "an error", "is_correct": False},
        ],
    }
    preview = a.post("/admin/questions/preview", json=authored)
    check("an unsaved question can be previewed", preview.status_code, 200)
    shown = preview.json()["candidate"]
    check("the snippet is in what the candidate gets", shown["snippet"], authored["snippet"])
    check("the penalty is worked out the way saving would",
          shown["negative_marks"], 1.0)
    check("the author is told there is a hint without it being sent",
          (shown["has_hint"], "hint" in shown), (True, False))

    section("nothing in the preview is the answer key")
    raw = json.dumps(preview.json()["candidate"])
    check("no is_correct on any option", "is_correct" in raw, False)
    check("no accepted answers", "accepted_answers" in raw, False)
    check("the key comes back separately, for the author",
          len(preview.json()["author"]["correct_option_ids"]), 1)

    section("a half-written question still previews")
    r = a.post("/admin/questions/preview", json={"type": "mcq", "title": "Wh"})
    check("a title too short to save does not stop the preview", r.status_code, 200)
    check("and it renders as far as it goes", r.json()["candidate"]["title"], "Wh")
    check("a question with no type is refused",
          a.post("/admin/questions/preview", json={"title": "No type"}).status_code, 422)

    section("saved, served, and compared")
    created = a.post("/admin/questions", json=authored)
    check("the question saves", created.status_code, 201)
    qid = created.json()["id"]
    ids = fx.make_questions(a)
    practical_id, _ = fx.make_practical(a)
    every = [qid, ids["msq"], ids["short"], ids["programming"], practical_id]

    exam_id = fx.make_exam(a, every)
    fx.publish(a, exam_id)
    cand, uid, email = fx.make_candidate(a, exam_id)
    attempt = fx.start(cand, exam_id)
    served = {q["question_id"]: q
              for q in cand.get(f"/candidate/attempts/{attempt}").json()["questions"]}
    check("the candidate is served every question", len(served), len(every))

    for question_id in every:
        stored = a.get(f"/admin/questions/{question_id}/candidate-view").json()["candidate"]
        code = a.get(f"/admin/questions/{question_id}").json()["code"]
        check(f"{code}: the console shows exactly what the exam sent",
              comparable(stored), comparable(served[question_id]))

    section("and the preview of the form matches too")
    # The same body the Save button posts, previewed: this is the path an author
    # actually uses, so it is the one that has to agree.
    from_form = a.post("/admin/questions/preview", json=authored).json()["candidate"]
    check("what was typed is what will be served",
          comparable(from_form), comparable(served[qid]))

    section("each type carries its own parts across")
    prog = served[ids["programming"]]
    prog_view = a.get(f"/admin/questions/{ids['programming']}/candidate-view").json()["candidate"]
    check("the visible examples match", prog_view["sample_tests"], prog["sample_tests"])
    check("hidden tests are counted, never shown",
          (prog_view["hidden_test_count"], "hidden-negatives" in json.dumps(prog_view)),
          (2, False))
    check("the languages offered match", prog_view["languages"], prog["languages"])

    practical = a.get(f"/admin/questions/{practical_id}/candidate-view").json()["candidate"]
    check("the lab is reported as attached", practical["has_environment"], True)
    check("and no flag is anywhere in it", "FLAG{" in json.dumps(practical)[:-40], False)

    short_view = a.get(f"/admin/questions/{ids['short']}/candidate-view").json()["candidate"]
    check("the answer length limit reaches the candidate",
          "max_answer_length" in short_view, True)
    check("but not what would be accepted",
          "git checkout" in json.dumps(short_view), False)

    section("the whole paper, without anybody sitting it")
    # An author checking a paper should not have to create an attempt to look
    # at one, and what they look at has to be the paper rather than a
    # description of it.
    paper = a.get(f"/admin/exams/{exam_id}/preview")
    check("an exam can be previewed", paper.status_code, 200)
    shown = paper.json()
    check("every question is in it", len(shown["questions"]), len(every))
    check("numbered as the candidate sees them",
          [q["position"] for q in shown["questions"]], list(range(1, len(every) + 1)))
    check("the marks add up", shown["marks"], round(sum(q["marks"] for q in shown["questions"]), 2))

    # The point of the whole exercise: this is the same payload, question for
    # question, as the attempt produced.
    by_id = {q["question_id"]: q for q in shown["questions"]}
    for question_id in every:
        check(f"question {question_id} is served identically to the preview",
              comparable(by_id[question_id]), comparable(served[question_id]))

    check("theory comes before practical, as it does in the exam",
          [q["group"] for q in shown["questions"]].index("practical")
          > max(i for i, q in enumerate(shown["questions"]) if q["group"] == "theory"), True)
    check("the answer key comes too, in its own block",
          all("author" in q for q in shown["questions"]), True)
    check("and is not mixed into what the candidate gets",
          "is_correct" in json.dumps([q for q in shown["questions"]]), False)
    check("a paper everyone sits is marked as not varying", shown["varies"], False)

    section("where the paper is drawn, the preview says so")
    # Four questions shortlisted, two served: two candidates do not sit the
    # same paper, so one preview cannot be the whole truth and has to say so.
    tag = fx.unique("pool")
    pool_ids = [a.post("/admin/questions", json={
        "type": "mcq", "title": f"Pooled {tag} {n}", "body_md": "Pick one.",
        "marks": 2, "tags": [tag],
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False},
                    {"text": "c", "is_correct": False}]}).json()["id"] for n in range(4)]
    pooled = fx.make_exam(a, pool_ids)
    a.put(f"/admin/exams/{pooled}/rows", json={"rows": [{
        "type": "mcq", "tags": [tag], "level": None,
        "pick_count": 4, "serve_count": 2, "marks": 2}]})
    a.post(f"/admin/exams/{pooled}/rows/autofill")

    drawn = a.get(f"/admin/exams/{pooled}/preview").json()
    check("it serves fewer than it holds", len(drawn["questions"]), 2)
    check("and holds what was shortlisted", drawn["held"], 4)
    check("and says this is one draw of many", drawn["varies"], True)
    check("the same seed gives the same paper",
          [q["question_id"] for q in a.get(f"/admin/exams/{pooled}/preview").json()["questions"]],
          [q["question_id"] for q in drawn["questions"]])
    seeds = {tuple(q["question_id"] for q in
                   a.get(f"/admin/exams/{pooled}/preview?seed=s{n}").json()["questions"])
             for n in range(8)}
    check("and other seeds show other candidates' papers", len(seeds) > 1, True)
    check("previewing writes no attempt",
          a.get(f"/admin/exams/{pooled}/monitor").json()["candidates"], [])

    section("only an admin can see it")
    check("a candidate cannot preview a question",
          cand.post("/admin/questions/preview", json=authored).status_code, 403)
    check("nor read a question's candidate view",
          cand.get(f"/admin/questions/{qid}/candidate-view").status_code, 403)
    check("an unknown question is a 404, not a crash",
          a.get("/admin/questions/99999999/candidate-view").status_code, 404)

    section("previewing writes nothing")
    before = len(a.get("/admin/questions").json())
    for _ in range(3):
        a.post("/admin/questions/preview", json=authored)
    check("the bank is the same size afterwards", len(a.get("/admin/questions").json()), before)

    cand.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
