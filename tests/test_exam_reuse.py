#!/usr/bin/env python3
"""Running the same assessment again, and finding out which questions are broken.

Two things that only matter the second time you run a drive.

Copying an exam has to copy the paper and refuse to copy the sitting: the same
blueprint, shortlist and settings, and emphatically not the candidates, the
attempts, the results or the registration code. The failure to guard against is
a copy that arrives live, with a code people already have, pointing at last
month's window.

And the numbers: a question everybody gets wrong is usually a broken question,
which nobody finds out unless something says so.
"""
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Duplicating an exam, and the numbers that say a question is broken"""
    a = admin()

    section("a copy is the paper, not the sitting")
    ids = fx.make_questions(a)
    source = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"]],
                          duration_minutes=75, passing_percent=40,
                          negative_marking=False, shuffle_questions=False,
                          restrict_to_window=False, freshness_exams=2,
                          show_results_to_candidate=True)
    fx.publish(a, source)
    a.post(f"/admin/exams/{source}/registration?open=true")
    original = a.get(f"/admin/exams/{source}").json()

    # Somebody has already sat it. None of that may come along.
    cand, uid, email = fx.make_candidate(a, source)
    attempt = fx.start(cand, source)
    cand.put(f"/candidate/attempts/{attempt}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})
    cand.post(f"/candidate/attempts/{attempt}/submit")

    made = a.post(f"/admin/exams/{source}/duplicate")
    check("the copy is created", made.status_code, 201)
    copy = made.json()
    copy_id = copy["id"]

    check("it is named after the one it came from", copy["title"],
          f"{original['title']} (copy)")
    check("the duration comes with it", copy["duration_minutes"], 75)
    check("and the pass mark", copy["passing_percent"], 40.0)
    check("and the settings somebody chose deliberately",
          (copy["negative_marking"], copy["shuffle_questions"],
           copy["restrict_to_window"], copy["freshness_exams"],
           copy["show_results_to_candidate"]),
          (False, False, False, 2, True))

    check("it is a draft, whatever the original was", copy["status"], "draft")
    check("with registration closed", copy["registration_open"], False)
    check("and a code of its own",
          copy["registration_code"] != original["registration_code"], True)
    check("the window is not inherited from last month",
          (copy["starts_at"], copy["ends_at"]), (None, None))

    questions = a.get(f"/admin/exams/{copy_id}/questions").json()
    check("every question came across", len(questions), 3)
    check("and they are the same questions, not copies of them",
          sorted(q["question_id"] for q in questions),
          sorted([ids["mcq"], ids["msq"], ids["short"]]))
    check("the sections came too",
          [s["name"] for s in a.get(f"/admin/exams/{copy_id}").json()["sections"]],
          [s["name"] for s in original["sections"]])

    section("nobody is carried into the copy")
    check("no candidates", a.get(f"/admin/exams/{copy_id}/candidates").json(), [])
    monitor = a.get(f"/admin/exams/{copy_id}/monitor").json()
    check("and no attempts", monitor["candidates"], [])
    check("while the original still has its own",
          len(a.get(f"/admin/exams/{source}/candidates").json()), 1)

    section("the blueprint is copied, and points at the copy")
    rows_source = fx.make_exam(a, [])
    r = a.put(f"/admin/exams/{rows_source}/rows", json={"rows": [{
        "type": "mcq", "tags": ["linux"], "level": "basic",
        "pick_count": 1, "serve_count": 1, "marks": 2}]})
    check("a blueprint row is created", r.status_code, 200)
    a.post(f"/admin/exams/{rows_source}/rows/autofill")
    before = a.get(f"/admin/exams/{rows_source}/rows").json()["rows"]
    check("and shortlisted against", bool(before and before[0].get("questions")), True)

    copied = a.post(f"/admin/exams/{rows_source}/duplicate").json()["id"]
    after = a.get(f"/admin/exams/{copied}/rows").json()["rows"]
    check("the row came across", len(after), len(before))
    check("with what it asks for", (after[0]["type"], after[0]["tags"],
                                    after[0]["marks"]), ("mcq", ["linux"], 2.0))
    check("and it is the copy's row, not the original's",
          after[0]["id"] != before[0]["id"], True)
    check("and the shortlist with it, pointing at the copy's row",
          sorted(q["question_id"] for q in after[0].get("questions", [])),
          sorted(q["question_id"] for q in before[0].get("questions", [])))

    section("only an admin may copy an exam")
    check("a candidate cannot",
          cand.post(f"/admin/exams/{source}/duplicate").status_code, 403)
    check("and an exam that does not exist is a 404",
          a.post("/admin/exams/99999999/duplicate").status_code, 404)
    check("the copy is in the audit log",
          any(e["action"] == "exam.duplicate" for e in a.get("/admin/audit").json()), True)

    section("which questions are worth reading again")
    # Ten candidates. Everyone gets the multiple choice right, everyone gets the
    # short answer wrong — which is what a broken question looks like from here.
    marks_exam = fx.make_exam(a, [ids["mcq"], ids["short"]])
    fx.publish(a, marks_exam)
    sitters = []
    for n in range(10):
        c, user_id, _ = fx.make_candidate(a, marks_exam)
        att = fx.start(c, marks_exam)
        c.put(f"/candidate/attempts/{att}/answers/{ids['mcq']}",
              json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})
        c.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
              json={"payload": {"text": f"not the answer {n}"}})
        c.post(f"/candidate/attempts/{att}/submit")
        sitters.append(c)

    report = a.get(f"/admin/analytics/questions?exam_id={marks_exam}").json()
    check("it reports on the attempts it used", report["attempts"], 10)
    rows = {row["code"]: row for row in report["questions"]}
    mcq = a.get(f"/admin/questions/{ids['mcq']}").json()["code"]
    short = a.get(f"/admin/questions/{ids['short']}").json()["code"]

    check("the question everybody got right scores 1.0", rows[mcq]["success_rate"], 1.0)
    check("and raises nothing", rows[mcq]["concerns"], [])
    check("the question everybody got wrong scores 0", rows[short]["success_rate"], 0.0)
    check("and is called out", "almost nobody got it right" in rows[short]["concerns"], True)
    check("the ones worth reading come first",
          report["questions"][0]["code"], short)
    check("it counts who was served it", rows[short]["served"], 10)
    check("and how many actually answered", rows[short]["attempted"], 10)

    section("a handful of answers is not evidence")
    quiet = fx.make_exam(a, [ids["msq"]])
    fx.publish(a, quiet)
    c, _, _ = fx.make_candidate(a, quiet)
    att = fx.start(c, quiet)
    c.put(f"/candidate/attempts/{att}/answers/{ids['msq']}",
          json={"payload": {"option_ids": [ids["msq_options"]["Root"]]}})
    c.post(f"/candidate/attempts/{att}/submit")
    lone = a.get(f"/admin/analytics/questions?exam_id={quiet}").json()["questions"]
    check("one wrong answer is reported", len(lone), 1)
    check("but not judged", lone[0]["concerns"], [])
    check("and it says why", lone[0]["enough_data"], False)
    c.close()

    section("only an admin sees the numbers")
    check("a candidate cannot read them",
          cand.get("/admin/analytics/questions").status_code, 403)

    for client in sitters:
        client.close()
    cand.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
