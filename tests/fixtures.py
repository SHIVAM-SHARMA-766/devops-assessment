"""Builds a realistic exam so the flow suites have something to run against."""
from __future__ import annotations

import uuid

from client import Api, admin


def unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def make_questions(a: Api) -> dict:
    tag = uuid.uuid4().hex[:6]
    ids = {}

    r = a.post("/admin/questions", json={
        "code": f"lin-mcq-{tag}", "type": "mcq", "module": "Linux", "difficulty": "easy",
        "title": "Current working directory",
        "body_md": "Which command displays the current working directory?",
        "marks": 2, "negative_marks": 0.5, "tags": ["linux", "commands"],
        "options": [
            {"text": "ls", "is_correct": False},
            {"text": "pwd", "is_correct": True},
            {"text": "cd", "is_correct": False},
            {"text": "whoami", "is_correct": False},
        ],
    })
    assert r.status_code == 201, r.text
    ids["mcq"] = r.json()["id"]
    ids["mcq_options"] = {o["text"]: o["id"] for o in r.json()["options"]}

    r = a.post("/admin/questions", json={
        "code": f"lin-msq-{tag}", "type": "msq", "module": "Linux", "difficulty": "medium",
        "title": "Permission classes", "body_md": "Which are valid Linux permission classes?",
        "marks": 3, "msq_scoring": "partial", "tags": ["linux", "permissions"],
        "options": [
            {"text": "Owner", "is_correct": True},
            {"text": "Group", "is_correct": True},
            {"text": "Others", "is_correct": True},
            {"text": "Root", "is_correct": False},
        ],
    })
    assert r.status_code == 201, r.text
    ids["msq"] = r.json()["id"]
    ids["msq_options"] = {o["text"]: o["id"] for o in r.json()["options"]}

    r = a.post("/admin/questions", json={
        "code": f"git-short-{tag}", "type": "short", "module": "Git", "difficulty": "easy",
        "title": "New branch", "body_md": "Which git command creates and switches to a branch?",
        "marks": 2, "accepted_answers": ["git checkout -b", "git switch -c"],
        "tags": ["git"],
    })
    assert r.status_code == 201, r.text
    ids["short"] = r.json()["id"]

    r = a.post("/admin/questions", json={
        "code": f"prog-{tag}", "type": "programming", "module": "Scripting",
        "difficulty": "medium", "title": "Second largest",
        "body_md": "Read N then N integers. Print the second largest.",
        "marks": 10, "language": "python",
        "starter_code": "n = int(input())\n",
        "test_cases": [
            {"name": "sample", "stdin": "5\n3 1 4 1 5\n", "expected_stdout": "4",
             "is_hidden": False, "weight": 1},
            {"name": "hidden-negatives", "stdin": "4\n-5 -1 -3 -2\n", "expected_stdout": "-2",
             "is_hidden": True, "weight": 1},
            {"name": "hidden-dupes", "stdin": "4\n7 7 2 9\n", "expected_stdout": "7",
             "is_hidden": True, "weight": 1},
        ],
    })
    assert r.status_code == 201, r.text
    ids["programming"] = r.json()["id"]
    return ids


def make_practical(a: Api) -> tuple[int, int]:
    """Returns (question_id, environment_id)."""
    name = unique("linux-lab")
    r = a.post("/admin/environments", json={
        "name": name, "image": "assessment/lab-linux:1",
        "network_enabled": False, "cpu_limit": 0.5, "memory_mb": 256,
    })
    assert r.status_code == 201, r.text
    env_id = r.json()["id"]

    r = a.post("/admin/questions", json={
        "code": unique("prac"), "type": "practical", "module": "Linux", "difficulty": "medium",
        "title": "Find the production secret",
        "body_md": "Find the file containing `production-secret` and submit the flag inside it.",
        "marks": 10, "environment_id": env_id, "per_candidate_flag": True,
        "tags": ["linux", "find"],
    })
    assert r.status_code == 201, r.text
    return r.json()["id"], env_id


def make_exam(a: Api, question_ids: list[int], **overrides) -> int:
    body = {
        "title": unique("DevOps Fresher Assessment"),
        "description": "Automated test exam",
        "duration_minutes": 90, "max_attempts": 1, "passing_percent": 50.0,
        "shuffle_questions": True, "shuffle_options": True, "allow_navigation": True,
        "show_results_to_candidate": False, "require_fullscreen": True,
        "violation_warn_at": 1, "violation_flag_at": 3, "violation_autosubmit_at": 0,
    }
    body.update(overrides)
    r = a.post("/admin/exams", json=body)
    assert r.status_code == 201, r.text
    exam_id = r.json()["id"]

    r = a.post(f"/admin/exams/{exam_id}/sections",
               json={"name": "Linux", "description": "", "position": 1})
    assert r.status_code == 201, r.text
    section_id = r.json()["id"]

    for position, qid in enumerate(question_ids, start=1):
        r = a.post(f"/admin/exams/{exam_id}/questions",
                   json={"question_id": qid, "section_id": section_id, "position": position})
        assert r.status_code == 201, r.text
    return exam_id


CANDIDATE_PASSWORD = "CandPass12345"


def exam_code(a: Api, exam_id: int) -> str:
    """The code the server allocated for this exam."""
    return a.get(f"/admin/exams/{exam_id}").json()["registration_code"]


def make_candidate(a: Api, exam_id: int | None = None) -> tuple[Api, int, str]:
    """Create a candidate and, given an exam, sign them in for it.

    Candidate sessions are scoped to one exam, so signing in needs the exam
    code as well as the password. Passing exam_id keeps every suite on the same
    path a real candidate takes instead of each one inventing a shortcut.
    """
    email = f"{unique('cand')}@example.com"
    r = a.post("/admin/candidates", params={
        "email": email, "full_name": "Flow Candidate", "password": CANDIDATE_PASSWORD})
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]

    cand = Api()
    if exam_id is not None:
        assign(a, exam_id, [user_id])
        resp = cand.login(email, CANDIDATE_PASSWORD, exam_code(a, exam_id))
        assert resp.status_code == 200, resp.text
    return cand, user_id, email


def sign_in(a: Api, cand: Api, exam_id: int, email: str,
            password: str = CANDIDATE_PASSWORD) -> None:
    resp = cand.login(email, password, exam_code(a, exam_id))
    assert resp.status_code == 200, resp.text


def assign(a: Api, exam_id: int, user_ids: list[int]) -> None:
    r = a.post(f"/admin/exams/{exam_id}/candidates", json=user_ids)
    assert r.status_code == 201, r.text


def start(cand: Api, exam_id: int) -> int:
    """Start an exam the way a candidate does: acknowledge the rules, then start.

    The API refuses to create an attempt without the acknowledgement, so a
    helper keeps every suite honest about that precondition instead of each one
    quietly working around it.
    """
    cand.post(f"/candidate/exams/{exam_id}/acknowledge")
    r = cand.post(f"/candidate/exams/{exam_id}/start")
    assert r.status_code == 200, r.text
    return r.json()["attempt_id"]


def publish(a: Api, exam_id: int) -> None:
    r = a.post(f"/admin/exams/{exam_id}/status", params={"status_value": "live"})
    assert r.status_code == 200, r.text
