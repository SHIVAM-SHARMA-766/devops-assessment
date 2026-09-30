#!/usr/bin/env python3
import json, sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Exam lifecycle: authoring, scheduling, attempt, autosave, evaluation"""
    a = admin()

    section("question bank")
    ids = fx.make_questions(a)
    check("mcq, msq, short and programming questions created", len(ids) >= 4)

    bad = a.post("/admin/questions", json={
        "code": fx.unique("bad"), "type": "mcq", "title": "No correct option",
        "options": [{"text": "a"}, {"text": "b"}],
    })
    check("an MCQ with no correct option is rejected", bad.status_code, 422)

    bad = a.post("/admin/questions", json={
        "code": fx.unique("bad2"), "type": "mcq", "title": "Two correct",
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}],
    })
    check("an MCQ with two correct options is rejected", bad.status_code, 422)

    bad = a.post("/admin/questions", json={
        "code": fx.unique("bad3"), "type": "programming",         "title": "No tests", "language": "python", "test_cases": [],
    })
    check("a programming question with no test cases is rejected", bad.status_code, 422)

    section("exam authoring and scheduling")
    qids = [ids["mcq"], ids["msq"], ids["short"]]
    exam_id = fx.make_exam(a, qids)
    check("exam created with sections and questions",
          len(a.get(f"/admin/exams/{exam_id}/questions").json()), 3)

    empty = a.post("/admin/exams", json={"title": "Empty exam", "duration_minutes": 30})
    empty_id = empty.json()["id"]
    check("publishing an exam with no questions is refused",
          a.post(f"/admin/exams/{empty_id}/status", params={"status_value": "live"}).status_code, 422)

    bad_window = a.post("/admin/exams", json={
        "title": "Backwards window", "duration_minutes": 30,
        "starts_at": "2026-10-01T12:00:00Z", "ends_at": "2026-10-01T10:00:00Z",
    })
    check("an exam ending before it starts is refused", bad_window.status_code, 422)

    section("access control before registration")
    cand, user_id, email = fx.make_candidate(a)
    code = fx.exam_code(a, exam_id)
    check("a candidate not registered for the exam cannot sign in for it",
          cand.login(email, fx.CANDIDATE_PASSWORD, code).status_code, 401)
    check("and cannot sign in without a code either",
          cand.login(email, fx.CANDIDATE_PASSWORD).status_code, 401)

    fx.assign(a, exam_id, [user_id])
    fx.sign_in(a, cand, exam_id, email)
    check("once registered they can sign in", cand.get("/auth/me").status_code, 200)
    check("the session is scoped to that exam",
          cand.get("/auth/me").json()["exam_id"], exam_id)
    check("registered candidate sees the exam", len(cand.get("/candidate/exams").json()), 1)
    check("draft exam cannot be started",
          cand.post(f"/candidate/exams/{exam_id}/start").status_code, 403)

    fx.publish(a, exam_id)
    listing = cand.get("/candidate/exams").json()[0]
    check("published exam is startable", listing["can_start"], True)

    section("theory and practical never interleave")
    mixed = fx.make_exam(a, [ids["programming"], ids["mcq"], ids["short"], ids["msq"]])
    mc, muid, _ = fx.make_candidate(a, mixed)
    fx.assign(a, mixed, [muid]); fx.publish(a, mixed)
    matt = fx.start(mc, mixed)
    groups = [q["group"] for q in mc.get(f"/candidate/attempts/{matt}").json()["questions"]]
    check("every question is labelled with its part", set(groups) <= {"theory", "practical"}, True)
    check("theory comes first, practical last",
          groups == sorted(groups, key=lambda g: 0 if g == "theory" else 1), True)
    check("the practical question is at the end", groups[-1], "practical")
    mc.close()

    section("what the author sets is what the candidate is served")
    # Written after the third time a field was authored, shown in the admin
    # preview, and then quietly left out of the payload the exam sends — the
    # statement's formats, then the code snippet, then the answer length limit.
    # A question is only as good as the part of it that reaches the person
    # sitting it, so every candidate-visible field is checked here at once.
    rich = a.post("/admin/questions", json={
        "type": "short", "title": "What this loop prints", "marks": 3,
        "tags": ["scripting", "bash"], "difficulty": "medium",
        "body_md": "Read the script below.\n\n**What does it print?**",
        "snippet": "for i in 1 2 3\ndo\n    echo $i\ndone",
        "hint": "Count the iterations.",
        # The second form is a sentinel: "1 2 3" also appears in the snippet, so
        # searching the payload for it proves nothing about leaking.
        "accepted_answers": ["1 2 3", "one-two-three"], "max_answer_length": 40,
        "explanation": "Three iterations, one echo each.",
        "expected_time_minutes": 2}).json()
    rich_exam = fx.make_exam(a, [rich["id"]])
    fx.publish(a, rich_exam)
    rc, ruid, _ = fx.make_candidate(a, rich_exam)
    rich_att = fx.start(rc, rich_exam)
    served = rc.get(f"/candidate/attempts/{rich_att}").json()["questions"][0]

    check("the question text arrives", served["body_md"].startswith("Read the script"), True)
    check("and the snippet it is about", "echo $i" in (served["snippet"] or ""), True)
    check("the marks are the exam's", served["marks"], 3.0)
    check("the tags arrive", set(served["tags"]), {"scripting", "bash"})
    check("the level arrives", served["difficulty"], "medium")
    check("a hint is offered but not given away", served["has_hint"], True)
    check("the answer length limit is stated", served["max_answer_length"], 40)

    blob = json.dumps(served)
    check("the accepted answers are not sent", "one-two-three" in blob, False)
    check("the explanation is not sent", "Three iterations" in blob, False)
    check("nor is the hint text itself", "Count the iterations" in blob, False)
    rc.close()

    section("attempt and the server clock")
    blocked = cand.post(f"/candidate/exams/{exam_id}/start")
    check("starting without accepting the rules is refused", blocked.status_code, 403)
    cand.post(f"/candidate/exams/{exam_id}/acknowledge")
    r = cand.post(f"/candidate/exams/{exam_id}/start")
    check("candidate can start once the rules are accepted", r.status_code, 200)
    attempt_id = r.json()["attempt_id"]

    again = cand.post(f"/candidate/exams/{exam_id}/start")
    check("starting twice resumes the same attempt", again.json()["attempt_id"], attempt_id)

    data = cand.get(f"/candidate/attempts/{attempt_id}").json()
    check("paper has every question", len(data["questions"]), 3)
    check("questions start not visited",
          {q["state"] for q in data["questions"]}, {"not_visited"})
    remaining = data["attempt"]["remaining_seconds"]
    check("clock is counting from the server", 5300 < remaining <= 5400)

    check("correct answers are never sent to the client",
          any("is_correct" in str(o) for q in data["questions"] for o in q.get("options", [])), False)

    section("cross-candidate isolation")
    other, other_id, _ = fx.make_candidate(a, exam_id)
    check("another candidate cannot read this attempt",
          other.get(f"/candidate/attempts/{attempt_id}").status_code, 404)
    check("another candidate cannot answer on this attempt",
          other.put(f"/candidate/attempts/{attempt_id}/answers/{ids['mcq']}",
                    json={"payload": {"option_id": 1}}).status_code, 404)

    section("navigation states and autosave")
    cand.post(f"/candidate/attempts/{attempt_id}/visit/{ids['mcq']}")
    states = {q["question_id"]: q["state"]
              for q in cand.get(f"/candidate/attempts/{attempt_id}").json()["questions"]}
    check("visiting a question marks it visited", states[ids["mcq"]], "visited")

    correct_mcq = ids["mcq_options"]["pwd"]
    r = cand.put(f"/candidate/attempts/{attempt_id}/answers/{ids['mcq']}",
                 json={"payload": {"option_id": correct_mcq}})
    check("answer autosaves", r.json()["saved"], True)
    check("answering updates the state", r.json()["state"], "answered")
    check("saving never leaks correctness", "is_correct" in r.text, False)

    r = cand.put(f"/candidate/attempts/{attempt_id}/answers/{ids['short']}",
                 json={"payload": {"text": "git switch -c"}, "state": "answered_marked"})
    check("marked-for-review state is stored", r.json()["state"], "answered_marked")

    cand.put(f"/candidate/attempts/{attempt_id}/answers/{ids['msq']}",
             json={"payload": {"option_ids": [ids["msq_options"]["Owner"],
                                              ids["msq_options"]["Group"]]}})

    reloaded = cand.get(f"/candidate/attempts/{attempt_id}").json()
    saved = {q["question_id"]: q["answer"] for q in reloaded["questions"]}
    check("answers survive a reload", saved[ids["mcq"]].get("option_id"), correct_mcq)
    check("short answer survives a reload", saved[ids["short"]].get("text"), "git switch -c")

    section("anti-cheat events")
    r = cand.post(f"/candidate/attempts/{attempt_id}/events",
                  json={"type": "TAB_SWITCH", "payload": {}})
    check("first violation warns", r.json()["action"], "warn")
    check("violation counted", r.json()["violation_count"], 1)
    cand.post(f"/candidate/attempts/{attempt_id}/events", json={"type": "FULLSCREEN_EXIT"})
    r = cand.post(f"/candidate/attempts/{attempt_id}/events", json={"type": "WINDOW_BLUR"})
    check("third violation flags the candidate", r.json()["flagged"], True)
    r = cand.post(f"/candidate/attempts/{attempt_id}/events", json={"type": "PAGE_REFRESH"})
    check("a benign event does not count as a violation", r.json()["violation_count"], 3)

    section("submission tells the candidate nothing about their score")
    r = cand.post(f"/candidate/attempts/{attempt_id}/submit")
    check("submit succeeds", r.status_code, 200)
    body = r.json()
    check("submission is confirmed", body["submitted"], True)
    check("it reports what was answered", body["answered"], 3)
    check("out of how many", body["total"], 3)
    check("and how long it took", "time_taken_minutes" in body, True)
    for leaked in ("score", "max_score", "percentage", "passed"):
        check(f"submit does not leak {leaked}", leaked in body, False)

    section("automatic evaluation still happened, admin-side")
    detail = a.get(f"/admin/attempts/{attempt_id}").json()["attempt"]
    # mcq 2/2 correct, msq partial 2 of 3 correct chosen -> 2/3 of 3 = 2, short 2/2
    check("score is computed automatically", detail["final_score"], 6.0)
    check("maximum is the sum of marks", detail["max_score"], 7.0)
    check("percentage computed", detail["percentage"], 85.71)
    check("pass/fail decided", detail["passed"], True)

    check("a submitted attempt cannot be answered again",
          cand.put(f"/candidate/attempts/{attempt_id}/answers/{ids['mcq']}",
                   json={"payload": {"option_id": correct_mcq}}).status_code, 409)
    check("a submitted attempt cannot be submitted again",
          cand.post(f"/candidate/attempts/{attempt_id}/submit").status_code, 409)

    section("candidate result page withholds marks")
    res = cand.get(f"/candidate/attempts/{attempt_id}/result").json()
    check("the candidate gets a receipt", res["submitted"], True)
    check("naming the exam", "exam_title" in res, True)
    for leaked in ("score", "max_score", "percentage", "passed", "sections"):
        check(f"result page does not leak {leaked}", leaked in res, False)
    check("it says results are not published", res["results_visible"], False)

    section("feedback")
    check("no feedback recorded yet", res["feedback_given"], False)
    r = cand.post(f"/candidate/attempts/{attempt_id}/feedback",
                  json={"rating": 4, "comment": "Clear questions, terminal was quick."})
    check("feedback can be left", r.json()["recorded"], True)
    check("the result page remembers it",
          cand.get(f"/candidate/attempts/{attempt_id}/result").json()["feedback_given"], True)
    check("an out-of-range rating is refused",
          cand.post(f"/candidate/attempts/{attempt_id}/feedback",
                    json={"rating": 9}).status_code, 422)
    fb = a.get(f"/admin/attempts/{attempt_id}").json()["attempt"]["feedback"]
    check("the admin sees the rating", fb["rating"], 4)
    check("and the comment", "terminal was quick" in fb["comment"], True)

    section("an exam that does publish results")
    pub = fx.make_exam(a, [ids["mcq"]], show_results_to_candidate=True)
    pc, puid, _ = fx.make_candidate(a, pub)
    fx.assign(a, pub, [puid]); fx.publish(a, pub)
    patt = fx.start(pc, pub)
    pc.put(f"/candidate/attempts/{patt}/answers/{ids['mcq']}",
           json={"payload": {"option_id": correct_mcq}})
    pc.post(f"/candidate/attempts/{patt}/submit")
    pres = pc.get(f"/candidate/attempts/{patt}/result").json()
    check("results appear when the exam publishes them", pres["score"], 2.0)
    check("with a module breakdown", len(pres["sections"]) >= 1, True)
    pc.close()

    for c in (a, cand, other):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
