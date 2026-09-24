#!/usr/bin/env python3
import sys, time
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
        "code": fx.unique("bad"), "type": "mcq", "module": "Linux", "title": "No correct option",
        "options": [{"text": "a"}, {"text": "b"}],
    })
    check("an MCQ with no correct option is rejected", bad.status_code, 422)

    bad = a.post("/admin/questions", json={
        "code": fx.unique("bad2"), "type": "mcq", "module": "Linux", "title": "Two correct",
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True}],
    })
    check("an MCQ with two correct options is rejected", bad.status_code, 422)

    bad = a.post("/admin/questions", json={
        "code": fx.unique("bad3"), "type": "programming", "module": "Scripting",
        "title": "No tests", "language": "python", "test_cases": [],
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

    section("access control before assignment")
    cand, user_id, email = fx.make_candidate(a)
    check("unassigned candidate sees no exams", len(cand.get("/candidate/exams").json()), 0)
    check("unassigned candidate cannot start",
          cand.post(f"/candidate/exams/{exam_id}/start").status_code, 403)

    fx.assign(a, exam_id, [user_id])
    check("assigned candidate sees the exam", len(cand.get("/candidate/exams").json()), 1)
    check("draft exam cannot be started",
          cand.post(f"/candidate/exams/{exam_id}/start").status_code, 403)

    fx.publish(a, exam_id)
    listing = cand.get("/candidate/exams").json()[0]
    check("published exam is startable", listing["can_start"], True)

    section("attempt and the server clock")
    r = cand.post(f"/candidate/exams/{exam_id}/start")
    check("candidate can start", r.status_code, 200)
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
    other, other_id, _ = fx.make_candidate(a)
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

    section("submission and automatic evaluation")
    r = cand.post(f"/candidate/attempts/{attempt_id}/submit")
    check("submit succeeds", r.status_code, 200)
    body = r.json()
    # mcq 2/2 correct, msq partial 2 of 3 correct chosen -> 2/3 of 3 = 2, short 2/2
    check("score is computed automatically", body["score"], 6.0)
    check("maximum is the sum of marks", body["max_score"], 7.0)
    check("percentage computed", body["percentage"], 85.71)
    check("pass/fail decided", body["passed"], True)

    check("a submitted attempt cannot be answered again",
          cand.put(f"/candidate/attempts/{attempt_id}/answers/{ids['mcq']}",
                   json={"payload": {"option_id": correct_mcq}}).status_code, 409)
    check("a submitted attempt cannot be submitted again",
          cand.post(f"/candidate/attempts/{attempt_id}/submit").status_code, 409)

    section("candidate result")
    res = cand.get(f"/candidate/attempts/{attempt_id}/result").json()
    check("candidate sees their score", res["score"], 6.0)
    check("candidate sees module breakdown", len(res["sections"]) >= 2)
    check("correct answers stay hidden by default", "questions" in res, False)

    for c in (a, cand, other):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
