#!/usr/bin/env python3
"""The paper's blueprint: rows, auto-fill, freshness, and the paper they build."""
import sys
from collections import Counter
from uuid import uuid4
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def make_bank(a, tag: str, n: int, qtype: str = "mcq", level: str = "basic") -> list[int]:
    """n interchangeable questions, all carrying the same tag."""
    ids = []
    for i in range(n):
        r = a.post("/admin/questions", json={
            "code": f"bp-{tag}-{qtype}-{uuid4().hex[:6]}",
            "type": qtype, "difficulty": level, "marks": 2,
            "title": f"{tag} {qtype} #{i}", "body_md": "?",
            "tags": [tag, "blueprint"],
            "options": [{"text": "right", "is_correct": True},
                        {"text": "wrong", "is_correct": False}]
            if qtype in ("mcq", "msq") else [],
            "accepted_answers": ["x"] if qtype == "short" else [],
        })
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


def rows_of(a, exam_id):
    return a.get(f"/admin/exams/{exam_id}/rows").json()


def main():
    """Exam blueprint: rows, auto-fill, freshness and the paper they produce"""
    a = admin()
    tag = f"bp{uuid4().hex[:6]}"
    make_bank(a, tag, 10, "mcq", "basic")
    make_bank(a, tag, 4, "mcq", "advanced")
    make_bank(a, tag, 3, "short", "basic")

    section("a row says what to look for, and how much of it to serve")
    exam_id = fx.make_exam(a, [])
    r = a.put(f"/admin/exams/{exam_id}/rows", json={"rows": [
        {"tags": [tag], "type": "mcq", "level": "basic",
         "pick_count": 6, "serve_count": 2, "marks": 2},
        {"tags": [tag], "type": "short", "level": "basic",
         "pick_count": 3, "serve_count": 3, "marks": 4},
    ], "freshness_exams": 0, "skip_retaker_seen": False})
    check("the blueprint is accepted", r.status_code, 200)
    body = r.json()
    check("it says what each candidate gets", body["shape"]["question_count"], 5)
    check("and what that is worth", body["shape"]["marks"], 2 * 2 + 3 * 4)
    check("a row only matches its own level",
          body["rows"][0]["match_count"], 10)

    section("a blueprint that cannot be sat is refused")
    bad = a.put(f"/admin/exams/{exam_id}/rows", json={"rows": [
        {"tags": [tag], "type": "mcq", "pick_count": 2, "serve_count": 5, "marks": 1}]})
    check("serving more than the row holds", bad.status_code, 422)
    check("and it says which row", "Row 1" in bad.json()["detail"], True)
    check("zero marks is refused",
          a.put(f"/admin/exams/{exam_id}/rows", json={"rows": [
              {"tags": [], "type": "mcq", "pick_count": 1, "serve_count": 1,
               "marks": 0}]}).status_code, 422)

    # Put the good blueprint back.
    a.put(f"/admin/exams/{exam_id}/rows", json={"rows": [
        {"tags": [tag], "type": "mcq", "level": "basic",
         "pick_count": 6, "serve_count": 2, "marks": 2},
        {"tags": [tag], "type": "short", "level": "basic",
         "pick_count": 3, "serve_count": 3, "marks": 4},
    ], "freshness_exams": 0, "skip_retaker_seen": False})

    section("auto-fill picks the shortlist")
    filled = a.post(f"/admin/exams/{exam_id}/rows/autofill").json()
    check("it fills every row", filled["added"], 9)
    check("the first row is full", filled["rows"][0]["picked"], 6)
    check("and has nothing left to say", filled["rows"][0]["problems"], [])
    again = a.post(f"/admin/exams/{exam_id}/rows/autofill").json()
    check("running it again adds nothing", again["added"], 0)

    section("the row's marks win over the bank's")
    links = a.get(f"/admin/exams/{exam_id}/questions").json()
    short_marks = {l["marks"] for l in links if l["type"] == "short"}
    check("a short answer is worth what the row says", short_marks, {4.0})

    section("each candidate draws their own paper")
    fx.publish(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")
    code = fx.exam_code(a, exam_id)
    papers = []
    for i in range(6):
        email = f"bp-{uuid4().hex[:8]}@example.com"
        Api().post("/public/register", json={
            "full_name": "Draw", "phone": "9876500000", "email": email, "exam_code": code,
            "password": "CandPass12345"})
        c = Api(); c.login(email, "CandPass12345", code)
        att = c.post(f"/candidate/exams/{exam_id}/acknowledge") and \
            c.post(f"/candidate/exams/{exam_id}/start").json()["attempt_id"]
        paper = c.get(f"/candidate/attempts/{att}").json()["questions"]
        papers.append({q["question_id"] for q in paper})
        if i == 0:
            kinds = Counter(q["type"] for q in paper)
            check("the paper is the size the blueprint promised", len(paper), 5)
            check("two multiple choice", kinds["mcq"], 2)
            check("three short answers", kinds["short"], 3)
            check("worth what the summary said",
                  sum(q["marks"] for q in paper), 2 * 2 + 3 * 4)
        c.close()

    check("no two candidates get the same paper", len({frozenset(p) for p in papers}) > 1, True)
    check("but everyone's paper is the same size",
          len({len(p) for p in papers}), 1)

    section("a stale question is held back")
    second = fx.make_exam(a, [])
    a.put(f"/admin/exams/{second}/rows", json={"rows": [
        {"tags": [tag], "type": "mcq", "level": "basic",
         "pick_count": 4, "serve_count": 2, "marks": 2}],
        "freshness_exams": 1, "skip_retaker_seen": False})
    state = rows_of(a, second)
    check("the questions on the last exam are held back",
          state["freshness"]["held_back"] >= 6, True)
    check("and the row only offers what is left",
          state["rows"][0]["fresh_match_count"], 4)

    a.post(f"/admin/exams/{second}/rows/autofill")
    picked = {q["question_id"] for q in rows_of(a, second)["rows"][0]["questions"]}
    used_before = {l["question_id"] for l in a.get(f"/admin/exams/{exam_id}/questions").json()
                   if l["type"] == "mcq"}
    check("auto-fill avoided every one of them", picked & used_before, set())

    section("freshness can be turned off")
    a.put(f"/admin/exams/{second}/rows", json={"rows": [
        {"id": rows_of(a, second)["rows"][0]["id"], "tags": [tag], "type": "mcq",
         "level": "basic", "pick_count": 4, "serve_count": 2, "marks": 2}],
        "freshness_exams": 0, "skip_retaker_seen": False})
    check("nothing is held back then", rows_of(a, second)["freshness"]["held_back"], 0)

    section("a mixed-level random row is allowed but called out")
    third = fx.make_exam(a, [])
    a.put(f"/admin/exams/{third}/rows", json={"rows": [
        {"tags": [tag], "type": "mcq", "level": None,
         "pick_count": 8, "serve_count": 2, "marks": 2}],
        "freshness_exams": 0, "skip_retaker_seen": False})
    row = rows_of(a, third)["rows"][0]
    check("it matches every level", row["match_count"], 14)
    check("and warns about fairness",
          any("Mixed levels" in p for p in row["problems"]), True)

    section("picking by hand")
    matches = a.get(f"/admin/exams/{third}/rows/{row['id']}/matches").json()
    check("matches are offered", len(matches["matches"]) > 0, True)
    first = matches["matches"][0]["id"]
    check("a question can be picked",
          a.post(f"/admin/exams/{third}/rows/{row['id']}/questions/{first}").status_code, 201)
    check("the same one cannot be picked twice",
          a.post(f"/admin/exams/{third}/rows/{row['id']}/questions/{first}").status_code, 409)
    check("and it can be dropped again",
          a.delete(f"/admin/exams/{third}/rows/{row['id']}/questions/{first}").status_code, 204)

    section("a row will not hold more than it asks for")
    a.put(f"/admin/exams/{third}/rows", json={"rows": [
        {"id": row["id"], "tags": [tag], "type": "mcq", "level": "basic",
         "pick_count": 1, "serve_count": 1, "marks": 2}],
        "freshness_exams": 0, "skip_retaker_seen": False})
    a.post(f"/admin/exams/{third}/rows/autofill")
    spare = [m["id"] for m in
             a.get(f"/admin/exams/{third}/rows/{row['id']}/matches").json()["matches"]][:1]
    if spare:
        over = a.post(f"/admin/exams/{third}/rows/{row['id']}/questions/{spare[0]}")
        check("adding past Pick is refused", over.status_code, 422)
        check("and it says how to allow it",
              "Raise Pick" in over.json()["detail"], True)

    section("deleting a row takes its shortlist with it")
    a.put(f"/admin/exams/{third}/rows", json={"rows": [],
                                              "freshness_exams": 0, "skip_retaker_seen": False})
    check("the rows are gone", len(rows_of(a, third)["rows"]), 0)
    check("and so are the questions they held",
          len(a.get(f"/admin/exams/{third}/questions").json()), 0)

    section("a row claims what is already on the exam")
    # Attaching questions and then writing the blueprint is an ordinary order to
    # work in, and it used to produce nothing: autofill pulls from the bank and
    # skips whatever is already on the exam, so the row filled with nothing, the
    # exam went on serving all of them, and the blueprint said it was drawing a
    # subset. Silently.
    tag = fx.unique("adopt")
    held = [a.post("/admin/questions", json={
        "type": "mcq", "title": f"Adopt {tag} {n}", "body_md": "Pick one.", "marks": 2,
        "tags": [tag],
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False},
                    {"text": "c", "is_correct": False}]}).json()["id"] for n in range(4)]
    byhand = fx.make_exam(a, held)
    a.put(f"/admin/exams/{byhand}/rows", json={"rows": [{
        "type": "mcq", "tags": [tag], "level": None,
        "pick_count": 4, "serve_count": 2, "marks": 2}]})

    filled = a.post(f"/admin/exams/{byhand}/rows/autofill").json()
    check("the row takes the questions that were already there", filled["adopted"], 4)
    check("without adding duplicates from the bank", filled["added"], 0)
    check("the exam still holds exactly what it held",
          len(a.get(f"/admin/exams/{byhand}/questions").json()), 4)
    row = rows_of(a, byhand)["rows"][0]
    check("and the row is full", row["picked"], 4)
    check("so the paper is a draw rather than everything",
          len(a.get(f"/admin/exams/{byhand}/preview").json()["questions"]), 2)
    check("pressing it again changes nothing",
          a.post(f"/admin/exams/{byhand}/rows/autofill").json()["adopted"], 0)

    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
