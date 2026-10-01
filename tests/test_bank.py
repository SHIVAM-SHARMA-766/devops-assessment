#!/usr/bin/env python3
"""Keeping a question bank usable once it is too big to hold in your head.

A bank of 38 questions carried 26 tags sitting at three levels of abstraction —
subjects, topics and single commands, with nothing in the data telling them
apart — and the question's code came from whichever one the author typed first.
Subjects are the axis that was missing.

The rest is what a bank needs once nobody can read all of it: narrowing that can
widen, edits that apply to more than one question, a way to retire a question
without destroying the record of what was asked, a vocabulary that can be
corrected, and something that notices the same question has been added twice.
"""
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Subjects, bulk edits, archiving, tag merges and duplicates"""
    a = admin()
    mine = fx.unique("bank")

    section("a subject is a row, not a list in the code")
    made = a.post("/admin/subjects", json={"name": f"Databases {mine}", "prefix": "DB"})
    check("a subject can be created", made.status_code, 201)
    subject = made.json()
    check("it starts empty", subject["questions"], 0)
    check("naming it twice is refused",
          a.post("/admin/subjects", json={"name": f"Databases {mine}"}).status_code, 409)
    guessed = a.post("/admin/subjects", json={"name": f"Cloud Native {mine}"}).json()
    check("a code is worked out when none is given", guessed["prefix"], "CLO")

    section("the subject names the question's code")
    body = {"type": "mcq", "title": "Which index does this query use?",
            "body_md": "Read the plan.", "marks": 2, "tags": ["indexes", "sql"],
            "subject_id": subject["id"],
            "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": False},
                        {"text": "c", "is_correct": False}]}
    first = a.post("/admin/questions", json=body)
    check("the question is created", first.status_code, 201)
    check("and its code comes from the subject, not the first tag",
          first.json()["code"].startswith("MCQ-DB-"), True)

    # The same question filed nowhere falls back to the old behaviour, because a
    # bank built before subjects has codes that were derived that way.
    unfiled = a.post("/admin/questions", json={**body, "subject_id": None,
                                               "title": "Something else entirely"})
    check("a question with no subject still gets a code from its tag",
          unfiled.json()["code"].startswith("MCQ-"), True)

    section("filing many questions at once")
    ids = [a.post("/admin/questions", json={**body, "subject_id": None,
                                            "title": f"Bulk probe {mine} {n}"}).json()["id"]
           for n in range(5)]
    r = a.post("/admin/questions/bulk", json={
        "question_ids": ids, "action": "assign_subject", "subject_id": subject["id"]})
    check("they are all filed", r.json()["changed"], 5)
    facets = a.get("/admin/questions/facets").json()
    here = next(s for s in facets["subjects"] if s["id"] == subject["id"])
    check("the subject's count says so", here["count"], 6)
    check("an id that does not exist is reported, not fatal",
          a.post("/admin/questions/bulk", json={
              "question_ids": ids[:1] + [99999999], "action": "assign_subject",
              "subject_id": subject["id"]}).json()["missing"], [99999999])

    section("tags, added and taken away in bulk")
    a.post("/admin/questions/bulk", json={
        "question_ids": ids, "action": "add_tags", "tags": ["Needs-Review", "needs-review"]})
    tagged = a.get(f"/admin/questions/browse?tags=needs-review&limit=50").json()
    check("the tag lands on all of them", tagged["total"], 5)
    check("and is stored once, in one case",
          a.get(f"/admin/questions/{ids[0]}").json()["tags"].count("needs-review"), 1)
    a.post("/admin/questions/bulk", json={
        "question_ids": ids, "action": "remove_tags", "tags": ["needs-review"]})
    check("and can be taken off again",
          a.get("/admin/questions/browse?tags=needs-review&limit=50").json()["total"], 0)

    section("retiring a question without destroying the record")
    # Archiving existed in the model, in the filter and in the facet count, and
    # nothing in the application could set it. The only way to retire a question
    # was a delete that also took it off every exam it had ever been on.
    exam = fx.make_exam(a, [ids[0]])
    fx.publish(a, exam)
    before = a.get("/admin/questions/browse?limit=1").json()["total"]
    a.post("/admin/questions/bulk", json={"question_ids": [ids[0]], "action": "archive"})
    check("it leaves the bank", a.get("/admin/questions/browse?limit=1").json()["total"],
          before - 1)
    check("but is still there when asked for",
          a.get("/admin/questions/browse?limit=1&archived=true").json()["total"], before)
    check("and is still on the exam that used it",
          [q["question_id"] for q in a.get(f"/admin/exams/{exam}/questions").json()],
          [ids[0]])
    a.post("/admin/questions/bulk", json={"question_ids": [ids[0]], "action": "restore"})
    check("restoring puts it back", a.get("/admin/questions/browse?limit=1").json()["total"],
          before)

    section("narrowing that can also widen")
    a.post("/admin/questions/bulk", json={"question_ids": ids[:2], "action": "add_tags",
                                          "tags": [f"left-{mine}"]})
    a.post("/admin/questions/bulk", json={"question_ids": ids[2:4], "action": "add_tags",
                                          "tags": [f"right-{mine}"]})
    both = f"tags=left-{mine}&tags=right-{mine}"
    check("two tags together narrow, as they always did",
          a.get(f"/admin/questions/browse?{both}&limit=50").json()["total"], 0)
    check("and now they can widen instead",
          a.get(f"/admin/questions/browse?{both}&tag_mode=any&limit=50").json()["total"], 4)

    section("a vocabulary that can be corrected")
    # cicd and ci-cd are two filter rows, two halves of a subject, and the only
    # thing that made them is a typo.
    a.post("/admin/questions/bulk", json={"question_ids": ids[:3], "action": "add_tags",
                                          "tags": [f"ci-cd-{mine}"]})
    r = a.post("/admin/tags/rename", json={"old": f"ci-cd-{mine}", "new": f"cicd-{mine}"})
    check("renaming moves every question", r.json()["renamed"], 3)
    check("the old tag is gone",
          a.get(f"/admin/questions/browse?tags=ci-cd-{mine}&limit=50").json()["total"], 0)
    check("and the new one has them",
          a.get(f"/admin/questions/browse?tags=cicd-{mine}&limit=50").json()["total"], 3)

    a.post("/admin/questions/bulk", json={"question_ids": ids[3:], "action": "add_tags",
                                          "tags": [f"cicd-{mine}"]})
    a.post("/admin/questions/bulk", json={"question_ids": ids[:2], "action": "add_tags",
                                          "tags": [f"pipeline-{mine}"]})
    merged = a.post("/admin/tags/rename", json={"old": f"pipeline-{mine}",
                                                "new": f"cicd-{mine}"}).json()
    check("renaming onto an existing tag merges the two",
          merged["merged_into_existing"], 2)
    check("without leaving a question carrying it twice",
          a.get(f"/admin/questions/{ids[0]}").json()["tags"].count(f"cicd-{mine}"), 1)
    check("renaming a tag to itself is refused",
          a.post("/admin/tags/rename", json={"old": "linux", "new": "linux"}).status_code, 422)

    section("the same question, added twice")
    twin = a.post("/admin/questions", json={**body, "subject_id": subject["id"]})
    check("nothing stops it being created", twin.status_code, 201)
    report = a.get("/admin/questions/duplicates").json()
    pair = next((p for p in report["pairs"]
                 if {q["id"] for q in p["questions"]} == {first.json()["id"], twin.json()["id"]}),
                None)
    check("but it is reported", bool(pair), True)
    check("as an exact repeat", pair["identical"] if pair else False, True)
    check("and it says which of the two is already on an exam",
          all("used" in q for q in pair["questions"]) if pair else False, True)

    section("what the bank covers, and what it does not")
    coverage = a.get("/admin/analytics/coverage").json()
    row = next((s for s in coverage["subjects"] if s["subject_id"] == subject["id"]), None)
    check("the subject has a row", bool(row), True)
    check("with the questions in it", row["total"] if row else 0, 7)
    check("broken down by type and level",
          "mcq:basic" in (row["cells"] if row else {}), True)
    check("every type is a column whether or not it is used",
          len(coverage["types"]), 5)

    section("a subject nobody can lose questions in")
    check("deleting one that holds questions is refused",
          a.delete(f"/admin/subjects/{subject['id']}").status_code, 409)
    check("an empty one goes",
          a.delete(f"/admin/subjects/{guessed['id']}").status_code, 204)

    section("only an admin")
    cand, _, _ = fx.make_candidate(a, exam)
    check("a candidate cannot create a subject",
          cand.post("/admin/subjects", json={"name": "Nope"}).status_code, 403)
    check("nor edit the bank in bulk",
          cand.post("/admin/questions/bulk",
                    json={"question_ids": ids, "action": "archive"}).status_code, 403)
    check("nor rename a tag",
          cand.post("/admin/tags/rename", json={"old": "a", "new": "b"}).status_code, 403)
    cand.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
