#!/usr/bin/env python3
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def main():
    """Only free-text answers are queued for human review"""
    a = admin()
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["msq"], ids["short"], ids["programming"]])

    right, ruid, _ = fx.make_candidate(a, exam_id)
    typo, tuid, typo_email = fx.make_candidate(a, exam_id)
    blank, buid, _ = fx.make_candidate(a, exam_id)
    fx.publish(a, exam_id)

    # one candidate answers everything correctly
    att_r = fx.start(right, exam_id)
    right.put(f"/candidate/attempts/{att_r}/answers/{ids['mcq']}",
              json={"payload": {"option_id": ids["mcq_options"]["pwd"]}})
    right.put(f"/candidate/attempts/{att_r}/answers/{ids['short']}",
              json={"payload": {"text": "git switch -c"}})
    right.post(f"/candidate/attempts/{att_r}/submit")

    # one makes a typo in the free-text answer and picks a wrong option
    att_t = fx.start(typo, exam_id)
    typo.put(f"/candidate/attempts/{att_t}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["ls"]}})
    typo.put(f"/candidate/attempts/{att_t}/answers/{ids['short']}",
             json={"payload": {"text": "git chekout -b"}})
    typo.post(f"/candidate/attempts/{att_t}/submit")

    # one leaves everything blank
    att_b = fx.start(blank, exam_id)
    blank.post(f"/candidate/attempts/{att_b}/submit")

    section("what gets flagged on a single attempt")
    detail = a.get(f"/admin/attempts/{att_t}").json()
    by_type = {r["type"]: r for r in detail["answers"]}
    check("a mismatched short answer is queued", by_type["short"]["needs_review"], True)
    check("a wrong multiple choice is not queued", by_type["mcq"]["needs_review"], False)
    check("a multi-select is not queued", by_type["msq"]["needs_review"], False)
    check("a programming answer is not queued", by_type["programming"]["needs_review"], False)
    check("only short answers are marked reviewable",
          {t for t, r in by_type.items() if r["reviewable"]}, {"short"})
    check("the attempt reports how many need review", detail["review_pending"], 1)

    section("correct and blank answers are left alone")
    right_detail = a.get(f"/admin/attempts/{att_r}").json()
    check("a correct short answer is not queued", right_detail["review_pending"], 0)
    blank_detail = a.get(f"/admin/attempts/{att_b}").json()
    check("an unanswered question is not queued", blank_detail["review_pending"], 0)

    section("the exam-wide queue")
    queue = a.get(f"/admin/exams/{exam_id}/review-queue").json()
    check("one answer is pending across the exam", queue["pending"], 1)
    check("it is grouped by question", len(queue["questions"]), 1)
    q = queue["questions"][0]
    check("the queue names the question", q["question_id"], ids["short"])
    check("it shows what the accepted answers were",
          "git checkout -b" in q["accepted"], True)
    check("it shows what the candidate wrote", q["answers"][0]["given"], "git chekout -b")
    check("and who wrote it", q["answers"][0]["email"], typo_email)

    section("reviewing clears it from the queue")
    answer_id = q["answers"][0]["answer_id"]
    r = a.post(f"/admin/answers/{answer_id}/review",
               json={"updated_score": 2.0, "comment": "Spelling slip; clearly knew it."})
    check("the override applies", r.json()["final_score"], 2.0)
    check("the queue is now empty",
          a.get(f"/admin/exams/{exam_id}/review-queue").json()["pending"], 0)
    check("the attempt no longer reports pending review",
          a.get(f"/admin/attempts/{att_t}").json()["review_pending"], 0)

    section("bulk review")
    # three more candidates make the same typo
    emails = []
    for _ in range(3):
        c, uid, email = fx.make_candidate(a, exam_id)
        emails.append(email)
        att = fx.start(c, exam_id)
        c.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
              json={"payload": {"text": "git chekout -b"}})
        c.post(f"/candidate/attempts/{att}/submit")
        c.close()

    queue = a.get(f"/admin/exams/{exam_id}/review-queue").json()
    check("all three are queued together", queue["pending"], 3)
    ids_to_fix = [x["answer_id"] for x in queue["questions"][0]["answers"]]

    check("bulk review requires a reason",
          a.post("/admin/answers/bulk-review?updated_score=2",
                 json=ids_to_fix).status_code, 422)

    r = a.post("/admin/answers/bulk-review?updated_score=2&comment=Same+spelling+slip",
               json=ids_to_fix)
    check("one decision applies to all of them", r.json()["updated"], 3)
    check("with nothing skipped when every score is in range", r.json()["skipped_over_max"], 0)
    check("the queue empties", a.get(f"/admin/exams/{exam_id}/review-queue").json()["pending"], 0)

    section("bulk review is audited and bounded")
    over = a.post("/admin/answers/bulk-review?updated_score=999&comment=too+much",
                  json=ids_to_fix)
    check("a score above the maximum is skipped", over.json()["updated"], 0)
    check("and the skip is reported, not swallowed",
          over.json()["skipped_over_max"], len(ids_to_fix))
    actions = {e["action"] for e in a.get("/admin/audit").json()}
    check("bulk review is audited", "answer.bulk_review" in actions, True)

    section("an override is bounded by the question, both ends")
    # The ceiling was always enforced; the floor was not, so a typo or a crafted
    # request could set a negative score and quietly drag the whole attempt's
    # total below what the exam can award.
    before = a.get(f"/admin/attempts/{att_t}").json()
    short_before = next(x for x in before["answers"] if x["type"] == "short")["final_score"]
    check("a negative single override is refused",
          a.post(f"/admin/answers/{answer_id}/review",
                 json={"updated_score": -1, "comment": "typo in the sign"}).status_code, 422)
    check("an above-maximum single override is refused",
          a.post(f"/admin/answers/{answer_id}/review",
                 json={"updated_score": 999, "comment": "too generous"}).status_code, 422)
    check("the refused overrides changed nothing",
          next(x for x in a.get(f"/admin/attempts/{att_t}").json()["answers"]
               if x["type"] == "short")["final_score"], short_before)
    check("a negative bulk override is refused outright",
          a.post("/admin/answers/bulk-review?updated_score=-1&comment=sign+typo",
                 json=ids_to_fix).status_code, 422)

    section("authorization")
    check("a candidate cannot read the review queue",
          right.get(f"/admin/exams/{exam_id}/review-queue").status_code, 403)
    check("a candidate cannot bulk review",
          right.post("/admin/answers/bulk-review?updated_score=2&comment=x",
                     json=ids_to_fix).status_code, 403)

    for c in (a, right, typo, blank):
        c.close()


if __name__ == "__main__":
    sys.exit(run(main))
