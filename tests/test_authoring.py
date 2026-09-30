#!/usr/bin/env python3
"""Authoring: patterns, penalties as a share, and the third multi-select rule."""
import re
import sys
from uuid import uuid4
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx


def sit(a, question_id, answer):
    """One candidate, one question, one answer. Returns the score."""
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


def main():
    """Authoring: answer patterns, penalties as a share, strict partial credit"""
    a = admin()

    section("a penalty is a share of the marks, not a number to keep in step")
    r = a.post("/admin/questions", json={
        "code": f"pc-{uuid4().hex[:6]}", "type": "mcq", "title": "Percent penalty",
        "marks": 4, "negative_percent": 25, "tags": ["authoring"],
        "options": [{"text": "right", "is_correct": True},
                    {"text": "wrong", "is_correct": False}]})
    check("the question is created", r.status_code, 201)
    q = r.json()
    check("the penalty is worked out from the marks", q["negative_marks"], 1.0)

    r = a.put(f"/admin/questions/{q['id']}", json={
        **{k: q[k] for k in ("code", "type", "title", "tags")},
        "marks": 8, "negative_percent": 25,
        "options": [{"text": "right", "is_correct": True},
                    {"text": "wrong", "is_correct": False}]})
    check("and it follows when the marks change", r.json()["negative_marks"], 2.0)

    section("a code is allocated from the type and the first tag")
    # Codes are read aloud and typed into search boxes, so they say what the
    # question is and what it is about. Nobody should have to invent one by hand.
    made = []
    for tags, prefix in [(["kubernetes", "linux"], "MCQ-K8S"), (["linux"], "MCQ-LNX"),
                         (["subnetting"], "MCQ-SUBN"), ([], "MCQ")]:
        r = a.post("/admin/questions", json={
            "type": "mcq", "title": f"Autocode {tags or 'no tags'}", "marks": 1,
            "tags": tags,
            "options": [{"text": "right", "is_correct": True},
                        {"text": "wrong", "is_correct": False}]})
        check(f"{tags or 'no tags'} is accepted without a code", r.status_code, 201)
        made.append(r.json())
        check(f"{tags or 'no tags'} becomes {prefix}-####",
              bool(re.fullmatch(rf"{prefix}-\d{{4}}", made[-1]["code"])), True)

    first, second = made[1], made[0]
    r = a.post("/admin/questions", json={
        "type": "mcq", "title": "Second linux question", "marks": 1, "tags": ["linux"],
        "options": [{"text": "right", "is_correct": True},
                    {"text": "wrong", "is_correct": False}]})
    check("the next one in the same subject does not collide",
          r.json()["code"] != first["code"], True)

    kept = a.put(f"/admin/questions/{first['id']}", json={
        "code": "", "type": "mcq", "title": "Renamed but not recoded",
        "marks": 1, "tags": ["linux"],
        "options": [{"text": "right", "is_correct": True},
                    {"text": "wrong", "is_correct": False}]})
    check("editing without a code keeps the one it already had",
          kept.json()["code"], first["code"])

    typed = a.post("/admin/questions", json={
        "code": f"MINE-{uuid4().hex[:4]}", "type": "mcq", "title": "Hand written code",
        "marks": 1, "tags": ["linux"],
        "options": [{"text": "right", "is_correct": True},
                    {"text": "wrong", "is_correct": False}]})
    check("a code someone typed is left alone",
          typed.json()["code"].startswith("MINE-"), True)

    prefixes = a.get("/admin/questions/code-prefixes").json()
    check("the editor can read the same tag map the server uses",
          prefixes["prefixes"]["kubernetes"], "K8S")
    check("and the same type map", prefixes["types"]["programming"], "PRG")

    other = a.post("/admin/questions", json={
        "type": "short", "title": "Same subject, other type", "marks": 1, "tags": ["linux"],
        "accepted_answers": ["ls"]})
    check("the type leads, so the same subject reads differently",
          other.json()["code"].startswith("SHT-LNX"), True)

    section("short answers can accept a pattern")
    r = a.post("/admin/questions", json={
        "code": f"sa-{uuid4().hex[:6]}", "type": "short", "title": "Gateway file",
        "body_md": "Full path?", "marks": 2, "tags": ["authoring"],
        "accepted_answers": [
            {"value": "/etc/network/interfaces", "kind": "text"},
            {"value": r"/etc/network/interfaces\.d/[\w.-]+", "kind": "regex"}],
        "ignore_trailing_slash": True, "max_answer_length": 60})
    check("a pattern is accepted at authoring time", r.status_code, 201)
    short_id = r.json()["id"]

    check("an exact answer scores",
          sit(a, short_id, {"text": "/etc/network/interfaces"})["attempt"]["final_score"], 2.0)
    check("a trailing slash is forgiven",
          sit(a, short_id, {"text": "/etc/network/interfaces/"})["attempt"]["final_score"], 2.0)
    check("the pattern matches a whole family",
          sit(a, short_id, {"text": "/etc/network/interfaces.d/eth0.cfg"})["attempt"]["final_score"], 2.0)
    check("a near miss does not",
          sit(a, short_id, {"text": "/etc/network"})["attempt"]["final_score"], 0.0)
    check("and a pattern is not a substring match",
          sit(a, short_id, {"text": "see /etc/network/interfaces"})["attempt"]["final_score"], 0.0)

    section("an answer longer than the limit is not read")
    check("it scores nothing",
          sit(a, short_id, {"text": "/etc/network/interfaces " + "x" * 200}
              )["attempt"]["final_score"], 0.0)

    section("a broken pattern is refused, not stored")
    check("unterminated character set",
          a.post("/admin/questions", json={
              "code": f"bad-{uuid4().hex[:6]}", "type": "short", "title": "Broken",
              "marks": 1, "accepted_answers": [{"value": "[unclosed", "kind": "regex"}]}
          ).status_code, 422)

    section("a closed list can skip human review")
    r = a.post("/admin/questions", json={
        "code": f"nr-{uuid4().hex[:6]}", "type": "short", "title": "Closed list",
        "marks": 2, "tags": ["authoring"], "accepted_answers": ["yes"],
        "review_unmatched": False})
    closed_id = r.json()["id"]
    detail = sit(a, closed_id, {"text": "something else"})
    check("a wrong answer is simply wrong", detail["attempt"]["final_score"], 0.0)
    check("and nothing is queued for a person", detail["review_pending"], 0)

    r = a.post("/admin/questions", json={
        "code": f"rv-{uuid4().hex[:6]}", "type": "short", "title": "Open text",
        "marks": 2, "tags": ["authoring"], "accepted_answers": ["yes"],
        "review_unmatched": True})
    detail = sit(a, r.json()["id"], {"text": "something else"})
    check("an open question still asks for one", detail["review_pending"], 1)

    section("multi-select: one wrong tick can cost everything")
    body = {
        "code": f"ms-{uuid4().hex[:6]}", "type": "msq", "title": "Strict partial",
        "marks": 4, "tags": ["authoring"], "msq_scoring": "partial_strict",
        "options": [{"text": "a", "is_correct": True}, {"text": "b", "is_correct": True},
                    {"text": "c", "is_correct": False}, {"text": "d", "is_correct": False}]}
    strict = a.post("/admin/questions", json=body).json()
    ids = {o["text"]: o["id"] for o in strict["options"]}

    check("both right scores full",
          sit(a, strict["id"], {"option_ids": [ids["a"], ids["b"]]})["attempt"]["final_score"], 4.0)
    check("one of two right scores half",
          sit(a, strict["id"], {"option_ids": [ids["a"]]})["attempt"]["final_score"], 2.0)
    check("one wrong tick scores nothing",
          sit(a, strict["id"], {"option_ids": [ids["a"], ids["b"], ids["c"]]}
              )["attempt"]["final_score"], 0.0)
    check("ticking everything scores nothing",
          sit(a, strict["id"], {"option_ids": list(ids.values())}
              )["attempt"]["final_score"], 0.0)

    body["code"] = f"ms2-{uuid4().hex[:6]}"
    body["msq_scoring"] = "partial"
    lenient = a.post("/admin/questions", json=body).json()
    lids = {o["text"]: o["id"] for o in lenient["options"]}
    check("the lenient rule still cancels rather than zeroes",
          sit(a, lenient["id"], {"option_ids": [lids["a"], lids["b"], lids["c"]]}
              )["attempt"]["final_score"], 2.0)

    section("a question can sit out the shuffle")
    r = a.post("/admin/questions", json={
        "code": f"pin-{uuid4().hex[:6]}", "type": "mcq", "title": "None of the above",
        "marks": 2, "tags": ["authoring"], "pin_last_option": True,
        "options": [{"text": "one", "is_correct": True}, {"text": "two", "is_correct": False},
                    {"text": "three", "is_correct": False},
                    {"text": "None of the above", "is_correct": False}]})
    pinned = r.json()
    check("it is stored as asked", pinned["pin_last_option"], True)

    exam_id = fx.make_exam(a, [pinned["id"]])
    fx.publish(a, exam_id)
    lasts = set()
    for _ in range(6):
        cand, uid, _ = fx.make_candidate(a, exam_id)
        fx.assign(a, exam_id, [uid])
        att = fx.start(cand, exam_id)
        paper = cand.get(f"/candidate/attempts/{att}").json()["questions"][0]
        lasts.add(paper["options"][-1]["text"])
        cand.close()
    check("the last option stays last for everyone", lasts, {"None of the above"})

    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
