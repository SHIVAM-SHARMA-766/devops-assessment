#!/usr/bin/env python3
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def bank(a, prefix, count, qtype="mcq", marks=2):
    """A batch of interchangeable questions of one type."""
    ids = []
    for i in range(count):
        body = {
            "code": f"{prefix}-{i}-{fx.unique('q').split('-')[-1]}",
            "type": qtype, "title": f"{prefix} question {i}",
            "body_md": f"Question {i}", "marks": marks, "tags": ["pool", prefix],
        }
        if qtype in ("mcq", "msq"):
            body["options"] = [{"text": "right", "is_correct": True},
                               {"text": "wrong"}, {"text": "also wrong"}]
        if qtype == "short":
            body["accepted_answers"] = ["answer"]
        r = a.post("/admin/questions", json=body)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


def main():
    """Question pools: hold sixty, serve forty, a different forty each"""
    a = admin()

    section("an exam serves everything by default")
    ten = bank(a, "plain", 10)
    exam = fx.make_exam(a, ten)
    pool = a.get(f"/admin/exams/{exam}/pool").json()
    check("the pool starts empty", pool["pool_counts"], {})
    row = next(r for r in pool["types"] if r["type"] == "mcq")
    check("it reports what the exam holds", row["available"], 10)
    check("and serves all of them", row["served"], 10)
    check("so it is not pooled", row["pooled"], False)

    section("serving fewer than the exam holds")
    sixty = bank(a, "big", 12)
    pooled = fx.make_exam(a, sixty)
    r = a.put(f"/admin/exams/{pooled}/pool", json={"mcq": 8})
    check("a pool can be set", r.status_code, 200)
    check("it is stored", r.json()["pool_counts"], {"mcq": 8})
    info = a.get(f"/admin/exams/{pooled}/pool").json()
    row = next(x for x in info["types"] if x["type"] == "mcq")
    check("the exam holds twelve", row["available"], 12)
    check("and serves eight", row["served"], 8)
    check("which counts as pooled", row["pooled"], True)

    section("you cannot promise more than you hold")
    over = a.put(f"/admin/exams/{pooled}/pool", json={"mcq": 20})
    check("asking for more than the exam has is refused", over.status_code, 422)
    check("and says exactly what is short",
          "asked for 20" in over.json()["detail"] and "has 12" in over.json()["detail"], True)
    check("the earlier pool is untouched",
          a.get(f"/admin/exams/{pooled}/pool").json()["pool_counts"], {"mcq": 8})

    bad = a.put(f"/admin/exams/{pooled}/pool", json={"nonsense": 3})
    check("an unknown question type is refused", bad.status_code, 422)

    section("publishing checks the pool too")
    thin = fx.make_exam(a, bank(a, "thin", 3))
    a.put(f"/admin/exams/{thin}/pool", json={"mcq": 3})
    # Remove one, so the exam now promises more than it holds.
    links = a.get(f"/admin/exams/{thin}/questions").json()
    a.delete(f"/admin/exams/{thin}/questions/{links[0]['id']}")
    blocked = a.post(f"/admin/exams/{thin}/status?status_value=live")
    check("publishing a short exam is refused", blocked.status_code, 422)
    check("naming the type and the gap",
          "mcq" in blocked.json()["detail"] and "only 2" in blocked.json()["detail"], True)

    section("each candidate draws their own paper")
    fx.publish(a, pooled)
    papers = []
    for _ in range(6):
        cand, uid, _ = fx.make_candidate(a, pooled)
        attempt = fx.start(cand, pooled)
        qs = cand.get(f"/candidate/attempts/{attempt}").json()["questions"]
        papers.append(sorted(q["question_id"] for q in qs))
        cand.close()

    check("every candidate gets exactly eight", {len(p) for p in papers}, {8})
    check("nobody gets a duplicate question",
          all(len(set(p)) == len(p) for p in papers), True)
    check("papers are drawn from the twelve on the exam",
          all(set(p) <= set(sixty) for p in papers), True)
    check("at least two candidates got different papers",
          len({tuple(p) for p in papers}) > 1, True)

    section("a candidate's own paper never changes")
    cand, uid, _ = fx.make_candidate(a, pooled)
    attempt = fx.start(cand, pooled)
    first = [q["question_id"] for q in cand.get(f"/candidate/attempts/{attempt}").json()["questions"]]
    again = [q["question_id"] for q in cand.get(f"/candidate/attempts/{attempt}").json()["questions"]]
    check("reloading serves the same questions", first, again)
    fresh = Api()
    fx.sign_in(a, fresh, pooled, a.get(f"/admin/candidates?search=Flow").json()[0]["email"]) \
        if False else None
    check("in the same order", first == again, True)

    section("scoring uses the drawn paper, not the whole bank")
    detail = a.get(f"/admin/attempts/{attempt}").json()
    check("the maximum is eight questions' worth",
          detail["attempt"]["max_score"], 16.0)
    cand.close()

    section("mixed types draw independently")
    mixed_mcq = bank(a, "mix-mcq", 6, "mcq")
    mixed_short = bank(a, "mix-short", 4, "short")
    mixed = fx.make_exam(a, mixed_mcq + mixed_short)
    a.put(f"/admin/exams/{mixed}/pool", json={"mcq": 3, "short": 2})
    fx.publish(a, mixed)
    mc, muid, _ = fx.make_candidate(a, mixed)
    matt = fx.start(mc, mixed)
    qs = mc.get(f"/candidate/attempts/{matt}").json()["questions"]
    kinds = [q["type"] for q in qs]
    check("three multiple choice are served", kinds.count("mcq"), 3)
    check("two short answers are served", kinds.count("short"), 2)
    check("and nothing else", len(qs), 5)
    mc.close()

    section("uneven marks are surfaced, not hidden")
    uneven = fx.make_exam(a, bank(a, "cheap", 3, "mcq", marks=1)
                             + bank(a, "dear", 3, "mcq", marks=5))
    a.put(f"/admin/exams/{uneven}/pool", json={"mcq": 3})
    row = next(x for x in a.get(f"/admin/exams/{uneven}/pool").json()["types"]
               if x["type"] == "mcq")
    check("the admin is told the pool has uneven marks", row["uneven_marks"], True)
    check("and which marks they are", sorted(row["marks"]), [1.0, 5.0])

    section("authorization")
    other, _, _ = fx.make_candidate(a, pooled)
    check("a candidate cannot read the pool",
          other.get(f"/admin/exams/{pooled}/pool").status_code, 403)
    check("a candidate cannot set the pool",
          other.put(f"/admin/exams/{pooled}/pool", json={"mcq": 1}).status_code, 403)

    for c in (a, other):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
