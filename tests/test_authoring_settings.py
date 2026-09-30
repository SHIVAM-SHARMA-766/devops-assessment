#!/usr/bin/env python3
"""Everything the question editor can now author, checked where it is enforced.

Numbers with a tolerance, spacing that matters, drafts that cannot reach a
paper, and the programming settings — limits, comparison, marking — which are
only real if the worker honours them.
"""
import sys, time
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def sit(a: Api, question_id: int, answer) -> dict:
    """One candidate, one question, one answer. Returns the graded attempt."""
    exam_id = fx.make_exam(a, [question_id])
    cand, uid, _ = fx.make_candidate(a, exam_id)
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)
    att = fx.start(cand, exam_id)
    if answer is not None:
        cand.put(f"/candidate/attempts/{att}/answers/{question_id}", json={"payload": answer})
    cand.post(f"/candidate/attempts/{att}/submit")
    detail = a.get(f"/admin/attempts/{att}").json()
    cand.close()
    return detail


def score_of(detail: dict) -> float:
    return detail["answers"][0]["final_score"]


def graded(a: Api, attempt_id: int, timeout: int = 120) -> dict:
    """Wait for the worker to finish grading a programming answer."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        detail = a.get(f"/admin/attempts/{attempt_id}").json()
        answer = detail["answers"][0]
        if answer["final_score"] or (answer.get("detail") or {}).get("total"):
            return detail
        time.sleep(2)
    return a.get(f"/admin/attempts/{attempt_id}").json()


def main():
    """Numbers, spacing, drafts, and the programming limits the worker honours"""
    a = admin()

    section("a number is compared as a number")
    q = a.post("/admin/questions", json={
        "type": "short", "title": "Usable hosts in a /29", "marks": 2, "tags": ["networking"],
        "body_md": "How many usable host addresses does a /29 have?",
        "accepted_answers": [{"value": "6", "kind": "number", "tolerance": 0}],
        "review_unmatched": False}).json()
    check("it is stored with its kind", q["accepted_answers"][0]["kind"], "number")
    check("plain digits are accepted", score_of(sit(a, q["id"], {"text": "6"})), 2.0)
    check("and so is the same number written out",
          score_of(sit(a, q["id"], {"text": "6.0"})), 2.0)
    check("a thousands separator is not a different answer",
          score_of(sit(a, q["id"], {"text": "0,006"})), 2.0)
    check("a different number is wrong", score_of(sit(a, q["id"], {"text": "14"})), 0.0)
    check("and neither is text", score_of(sit(a, q["id"], {"text": "six"})), 0.0)

    section("a tolerance is the author's, not a guess")
    approx = a.post("/admin/questions", json={
        "type": "short", "title": "Round trip time", "marks": 2, "tags": ["networking"],
        "body_md": "Average RTT in ms?",
        "accepted_answers": [{"value": "12.5", "kind": "number", "tolerance": 0.5}],
        "review_unmatched": False}).json()
    check("inside the tolerance scores", score_of(sit(a, approx["id"], {"text": "12.9"})), 2.0)
    check("on the edge scores", score_of(sit(a, approx["id"], {"text": "13"})), 2.0)
    check("outside it does not", score_of(sit(a, approx["id"], {"text": "13.1"})), 0.0)

    r = a.post("/admin/questions", json={
        "type": "short", "title": "Not a number", "marks": 1, "tags": ["networking"],
        "accepted_answers": [{"value": "twelve", "kind": "number"}]})
    check("an answer that is not a number is refused at authoring time", r.status_code, 422)
    check("and says which one", "'twelve' is not a number" in r.text, True)

    section("spacing matters when the author says it does")
    spaced = a.post("/admin/questions", json={
        "type": "short", "title": "The exact directive", "marks": 2, "tags": ["linux"],
        "body_md": "Type the directive exactly as it appears.",
        "accepted_answers": ["Listen 80"], "collapse_whitespace": False,
        "review_unmatched": False}).json()
    check("the setting is kept", spaced["collapse_whitespace"], False)
    check("the exact spelling scores", score_of(sit(a, spaced["id"], {"text": "Listen 80"})), 2.0)
    check("a doubled space is a different answer",
          score_of(sit(a, spaced["id"], {"text": "Listen  80"})), 0.0)

    forgiving = a.post("/admin/questions", json={
        "type": "short", "title": "The same directive, forgivingly", "marks": 2,
        "tags": ["linux"], "accepted_answers": ["Listen 80"], "review_unmatched": False}).json()
    check("and by default a doubled space is not",
          score_of(sit(a, forgiving["id"], {"text": "Listen  80"})), 2.0)

    section("a draft cannot reach a paper")
    draft = a.post("/admin/questions", json={
        "type": "mcq", "title": "Half written", "marks": 1, "tags": ["linux"], "is_draft": True,
        "options": [{"text": "one", "is_correct": True}, {"text": "two", "is_correct": False}],
    }).json()
    check("it is saved as a draft", draft["is_draft"], True)
    exam_id = fx.make_exam(a, [])
    r = a.post(f"/admin/exams/{exam_id}/questions",
               json={"question_id": draft["id"], "position": 1})
    check("adding it to an exam is refused", r.status_code, 422)
    check("and says why", "still a draft" in r.text, True)

    rows = a.put(f"/admin/exams/{exam_id}/rows", json={"rows": [
        {"tags": ["linux"], "type": "mcq", "pick_count": 1, "serve_count": 1, "marks": 1}]})
    check("a row can be written", rows.status_code, 200)
    row_id = rows.json()["rows"][0]["id"]
    matched = a.get(f"/admin/exams/{exam_id}/rows/{row_id}/matches").json()["matches"]
    check("and the draft is not among what it matches",
          draft["id"] in [m["id"] for m in matched], False)

    published = a.put(f"/admin/questions/{draft['id']}", json={
        "type": "mcq", "title": "Half written", "marks": 1, "tags": ["linux"], "is_draft": False,
        "options": [{"text": "one", "is_correct": True}, {"text": "two", "is_correct": False}],
    }).json()
    check("clearing the draft flag lets it be used", published["is_draft"], False)
    # Matching is checked before it is added, because a question already on the
    # exam is left out of the matches for the obvious reason.
    check("a row matches it once it is finished",
          draft["id"] in [m["id"] for m in
                          a.get(f"/admin/exams/{exam_id}/rows/{row_id}/matches")
                          .json()["matches"]], True)
    check("and now it goes on the exam",
          a.post(f"/admin/exams/{exam_id}/questions",
                 json={"question_id": draft["id"], "position": 1}).status_code, 201)

    section("the reference solution is run against every test")
    prog = a.post("/admin/questions", json={
        "type": "programming", "title": "Add two numbers", "marks": 10, "tags": ["dsa"],
        "body_md": "Print the sum of two integers.",
        "input_format": "Two integers on one line.", "output_format": "Their sum.",
        "time_limit_ms": 2000, "memory_mb": 256, "reference_language": "python",
        "reference_solution": "a,b=input().split()\nprint(int(a)+int(b))",
        "language_multipliers": {"java": 2.0},
        "test_cases": [
            {"name": "Sample", "stdin": "2 3", "expected_stdout": "5",
             "is_hidden": False, "weight": 0},
            {"name": "Hidden", "stdin": "10 20", "expected_stdout": "30",
             "is_hidden": True, "weight": 60},
            {"name": "Wrong expectation", "stdin": "1 1", "expected_stdout": "3",
             "is_hidden": True, "weight": 40}]}).json()
    check("the limits are stored", (prog["time_limit_ms"], prog["memory_mb"]), (2000, 256))
    check("and the multiplier for a slower runtime",
          prog["language_multipliers"]["java"], 2.0)

    job = a.post(f"/admin/questions/{prog['id']}/verify").json()["job_id"]
    result = {}
    for _ in range(90):
        result = a.get(f"/admin/questions/verify/{job}").json()
        if result["status"] in ("done", "failed"):
            break
        time.sleep(1)
    check("the run finishes", result["status"], "done")
    check("it ran in the language the author chose", result["language"], "python")
    check("the tests that agree pass", result["passed"], 2)
    failing = [t for t in result["tests"] if not t["passed"]]
    check("and the one that does not is named", failing[0]["name"], "Wrong expectation")
    check("with what the reference actually printed", failing[0]["actual"].strip(), "2")
    check("a hidden test's expectation is shown to the author, not hidden",
          failing[0]["expected"].strip(), "3")

    r = a.post("/admin/questions", json={
        "type": "programming", "title": "No reference", "marks": 5, "tags": ["dsa"],
        "test_cases": [{"stdin": "1", "expected_stdout": "1", "weight": 1}]}).json()
    check("verifying without a solution is refused",
          a.post(f"/admin/questions/{r['id']}/verify").status_code, 422)

    section("how output is compared is the author's choice")

    def verified(**overrides) -> dict:
        """Author a question, run its reference, and say how it went."""
        body = {
            "type": "programming", "title": "Compare probe", "marks": 5, "tags": ["dsa"],
            "body_md": "Print a third.", "time_limit_ms": 2000,
            "reference_language": "python",
            "reference_solution": "print(1/3)",
            "test_cases": [{"name": "Only", "stdin": "x", "expected_stdout": "0.333333",
                            "is_hidden": True, "weight": 100}],
        }
        body.update(overrides)
        made = a.post("/admin/questions", json=body).json()
        job = a.post(f"/admin/questions/{made['id']}/verify").json()["job_id"]
        for _ in range(90):
            out = a.get(f"/admin/questions/verify/{job}").json()
            if out["status"] in ("done", "failed"):
                return out
            time.sleep(1)
        return out

    check("a near-miss float fails an exact comparison",
          verified(compare_mode="trim")["passed"], 0)
    check("and passes when numbers are compared as numbers",
          verified(compare_mode="numeric",
                   test_cases=[{"name": "Only", "stdin": "x",
                                "expected_stdout": "0.3333333333333333",
                                "is_hidden": True, "weight": 100}])["passed"], 1)
    check("spacing alone fails an exact comparison",
          verified(compare_mode="exact", reference_solution="print(' 7 ')",
                   test_cases=[{"name": "Only", "stdin": "x", "expected_stdout": "7",
                                "is_hidden": True, "weight": 100}])["passed"], 0)
    check("and passes token by token",
          verified(compare_mode="tokens", reference_solution="print(' 7 ')",
                   test_cases=[{"name": "Only", "stdin": "x", "expected_stdout": "7",
                                "is_hidden": True, "weight": 100}])["passed"], 1)
    check("a checker script decides for itself",
          verified(compare_mode="checker",
                   checker_code="import sys\n"
                                "got = open(sys.argv[3]).read().split()\n"
                                "sys.exit(0 if got and float(got[0]) > 0 else 1)",
                   reference_solution="print(42)",
                   test_cases=[{"name": "Only", "stdin": "x", "expected_stdout": "anything",
                                "is_hidden": True, "weight": 100}])["passed"], 1)
    check("and can reject as well as accept",
          verified(compare_mode="checker",
                   checker_code="import sys\nsys.exit(1)",
                   reference_solution="print(42)",
                   test_cases=[{"name": "Only", "stdin": "x", "expected_stdout": "42",
                                "is_hidden": True, "weight": 100}])["passed"], 0)

    section("all or nothing means all")
    strict = a.post("/admin/questions", json={
        "type": "programming", "title": "Strictly all", "marks": 10, "tags": ["dsa"],
        "body_md": "Print the sum.", "partial_scoring": False, "time_limit_ms": 2000,
        "test_cases": [
            {"name": "Visible", "stdin": "2 3", "expected_stdout": "5",
             "is_hidden": False, "weight": 0},
            {"name": "One", "stdin": "10 20", "expected_stdout": "30",
             "is_hidden": True, "weight": 50},
            {"name": "Two", "stdin": "4 5", "expected_stdout": "9",
             "is_hidden": True, "weight": 50}]}).json()
    check("the marking rule is stored", strict["partial_scoring"], False)

    exam2 = fx.make_exam(a, [strict["id"]])
    cand, uid, _ = fx.make_candidate(a, exam2)
    fx.assign(a, exam2, [uid]); fx.publish(a, exam2)
    att = fx.start(cand, exam2)
    # Right for one hidden test, wrong for the other.
    cand.put(f"/candidate/attempts/{att}/answers/{strict['id']}", json={"payload": {
        "code": "a,b=input().split()\nprint(30 if int(a)==10 else 0)", "language": "python"}})
    cand.post(f"/candidate/attempts/{att}/submit")
    detail = graded(a, att)
    cand.close()
    check("half the tests passing scores nothing", detail["answers"][0]["final_score"], 0.0)

    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
