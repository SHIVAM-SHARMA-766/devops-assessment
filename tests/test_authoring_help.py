#!/usr/bin/env python3
"""Writing a question, made less like data entry.

Filling a bank is seventy-two repetitions of the same few actions, and almost
everything that makes it slow or produces a sloppy question is something the
application could have said at the time.

Three things it can say. That the bank already holds this question, while it is
being written rather than in a report afterwards. What a question in this
subject is normally worth, instead of it being typed again. And a picture is a
picture — half a DevOps question is a screenshot, and until now it had to be
described in words.
"""
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 128
JPEG = b"\xff\xd8\xff" + b"\x00" * 128


def upload(api: Api, name: str, data: bytes, mime: str, alt: str = ""):
    return api.http.post(
        "/admin/questions/images",
        files={"file": (name, data, mime)},
        data={"alt": alt} if alt else None,
        headers={"X-CSRF-Token": api.csrf or ""})


def main():
    """Similar questions, subject defaults and pictures"""
    a = admin()
    mine = fx.unique("help")

    section("a question the bank already holds, said while it is being written")
    first = a.post("/admin/questions", json={
        "type": "mcq", "title": f"Which command lists files {mine}",
        "body_md": "Think about the working directory.", "marks": 2, "tags": ["linux"],
        "options": [{"text": "ls", "is_correct": True}, {"text": "pwd", "is_correct": False},
                    {"text": "cd", "is_correct": False}]}).json()

    hit = a.get("/admin/questions/similar", params={
        "title": f"Which command lists files {mine}", "type": "mcq"}).json()
    check("the one being written is found by its title alone",
          [m["id"] for m in hit["matches"]], [first["id"]])
    check("with how alike it is", hit["matches"][0]["similarity"] >= 0.9, True)

    check("a different question is not flagged",
          a.get("/admin/questions/similar", params={
              "title": "Explain how a container differs from an image",
              "type": "mcq"}).json()["matches"], [])
    check("nor is a question of another type",
          a.get("/admin/questions/similar", params={
              "title": f"Which command lists files {mine}", "type": "short"}).json()["matches"], [])
    check("editing a question does not flag itself",
          a.get("/admin/questions/similar", params={
              "title": f"Which command lists files {mine}", "type": "mcq",
              "exclude": first["id"]}).json()["matches"], [])
    check("two words are not enough to go on",
          a.get("/admin/questions/similar", params={"title": "the"}).json()["matches"], [])

    section("a subject says what its questions are worth")
    subject = a.post("/admin/subjects", json={
        "name": f"Networking {mine}", "prefix": "NETX", "default_marks": 4,
        "default_negative_percent": 25}).json()
    check("the default is stored", subject["default_marks"], 4.0)
    check("and the penalty with it", subject["default_negative_percent"], 25.0)
    listed = next(s for s in a.get("/admin/subjects").json() if s["id"] == subject["id"])
    check("and comes back on the list", listed["default_marks"], 4.0)

    changed = a.put(f"/admin/subjects/{subject['id']}", json={
        "name": f"Networking {mine}", "default_marks": 6}).json()
    check("it can be changed", changed["default_marks"], 6.0)
    check("and clearing the penalty is allowed",
          changed["default_negative_percent"], None)

    section("a picture is a picture")
    made = upload(a, "terminal.png", PNG, "image/png", alt="output of ls -la")
    check("a png is accepted", made.status_code, 201)
    image = made.json()
    check("the alt text is kept, because it is what is read aloud",
          image["alt"], "output of ls -la")
    check("and it hands back the markdown to paste",
          image["markdown"], f"![output of ls -la](/api/v1/images/{image['id']})")

    check("a jpeg too", upload(a, "diagram.jpg", JPEG, "image/jpeg").status_code, 201)
    # SVG is a script container wearing an image's extension.
    check("an svg is refused however it is labelled",
          upload(a, "x.png", b"<svg onload=alert(1)></svg>", "image/png").status_code, 400)
    check("and so is a pdf, which is not a picture",
          upload(a, "x.png", b"%PDF-1.4 not a picture", "image/png").status_code, 400)
    check("the same bytes twice are one file",
          upload(a, "again.png", PNG, "image/png").json()["id"], image["id"])

    section("who can see it")
    served = a.get(f"/images/{image['id']}")
    check("an admin can read it", served.status_code, 200)
    check("as the type it actually is", served.headers.get("content-type"), "image/png")
    check("the browser is told not to sniff",
          served.headers.get("x-content-type-options"), "nosniff")
    check("and that it may load nothing of its own",
          "default-src 'none'" in served.headers.get("content-security-policy", ""), True)

    illustrated = a.post("/admin/questions", json={
        "type": "mcq", "title": f"What does this show {mine}",
        "body_md": f"Read the output.\n\n{image['markdown']}\n", "marks": 2,
        "subject_id": subject["id"], "tags": ["linux"],
        "options": [{"text": "a listing", "is_correct": True},
                    {"text": "a process table", "is_correct": False},
                    {"text": "a mount table", "is_correct": False}]}).json()
    exam = fx.make_exam(a, [illustrated["id"]])
    fx.publish(a, exam)
    cand, uid, _ = fx.make_candidate(a, exam)
    attempt = fx.start(cand, exam)
    paper = cand.get(f"/candidate/attempts/{attempt}").json()["questions"]
    check("the picture reaches the candidate inside the question",
          image["markdown"] in paper[0]["body_md"], True)
    check("and the candidate can fetch it",
          cand.get(f"/images/{image['id']}").status_code, 200)

    anon = Api()
    check("a stranger cannot", anon.get(f"/images/{image['id']}").status_code, 401)
    check("and cannot upload one",
          upload(anon, "x.png", PNG, "image/png").status_code, 401)
    check("nor can a candidate upload one",
          upload(cand, "x.png", PNG, "image/png").status_code, 403)
    anon.close()

    section("a picture that is deleted leaves the words behind")
    throwaway = upload(a, "gone.png", b"\x89PNG\r\n\x1a\n" + b"\x01" * 64,
                       "image/png", alt="a diagram").json()
    check("it goes", a.delete(f"/admin/questions/images/{throwaway['id']}").status_code, 204)
    check("and is gone", a.get(f"/images/{throwaway['id']}").status_code, 404)
    check("deleting it twice is a 404, not a crash",
          a.delete(f"/admin/questions/images/{throwaway['id']}").status_code, 404)

    cand.close()
    a.close()


if __name__ == "__main__":
    sys.exit(run(main))
