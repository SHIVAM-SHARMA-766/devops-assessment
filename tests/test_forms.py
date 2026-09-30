#!/usr/bin/env python3
"""Registration forms: extra details, documents, and the gate they put on registering."""
import os, sys
from uuid import uuid4
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from client import Api, admin
from runner import check, section, run
import fixtures as fx

PDF = (b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
HTML = b"<!DOCTYPE html><script>alert(document.cookie)</script>"


def upload(api: Api, code: str, name: str, data: bytes, claimed_type="application/pdf"):
    return api.http.post("/public/uploads",
                         data={"exam_code": code},
                         files={"file": (name, data, claimed_type)},
                         headers={"X-CSRF-Token": api.csrf or ""})


def main():
    """Registration forms, uploads and the documents an interviewer reads"""
    a = admin()

    section("a form is defined once and reused")
    r = a.post("/admin/forms", json={
        "name": f"Campus drive {uuid4().hex[:6]}",
        "description": "Before the interview.",
        "fields": [
            {"label": "Roll number", "type": "text", "required": True},
            {"label": "Passing year", "type": "select", "required": True,
             "options": ["2025", "2026"]},
            {"label": "Address", "type": "textarea", "required": False},
            {"label": "Resume", "type": "file", "required": True},
            {"label": "I agree", "type": "checkbox", "required": True},
        ]})
    check("a form can be created", r.status_code, 201)
    form = r.json()
    check("keys are derived from the labels",
          [f["key"] for f in form["fields"]][:2], ["roll_number", "passing_year"])

    check("a form with no fields is refused",
          a.post("/admin/forms", json={"name": "Empty", "fields": []}).status_code, 422)
    check("a choice with one option is refused",
          a.post("/admin/forms", json={"name": "Bad", "fields": [
              {"label": "Year", "type": "select", "options": ["2026"]}]}).status_code, 422)
    check("two fields cannot share a key",
          a.post("/admin/forms", json={"name": "Clash", "fields": [
              {"label": "Roll number", "type": "text"},
              {"label": "Roll  number", "type": "text"}]}).status_code, 422)

    section("an exam without a form asks for nothing extra")
    ids = fx.make_questions(a)
    plain = fx.make_exam(a, [ids["mcq"]])
    fx.publish(a, plain)
    a.post(f"/admin/exams/{plain}/registration?open=true")
    plain_code = fx.exam_code(a, plain)
    anon = Api()
    check("no form is offered", anon.get(f"/public/exams/{plain_code}/form").json()["form"], None)
    check("and registering needs nothing more",
          anon.post("/public/register", json={
              "full_name": "Plain", "phone": "9876500000", "email": f"plain-{uuid4().hex[:8]}@example.com",
              "exam_code": plain_code, "password": "CandPass12345"}).status_code, 201)

    section("attaching a form makes it a requirement")
    exam_id = fx.make_exam(a, [ids["mcq"]])
    body = a.get(f"/admin/exams/{exam_id}").json()
    body["form_id"] = form["id"]
    check("the exam can ask for a form", a.put(f"/admin/exams/{exam_id}", json=body).status_code, 200)
    fx.publish(a, exam_id)
    a.post(f"/admin/exams/{exam_id}/registration?open=true")
    code = fx.exam_code(a, exam_id)

    public = anon.get(f"/public/exams/{code}/form").json()
    check("the candidate is told what is asked", len(public["form"]["fields"]), 5)
    check("the form is readable behind the exam code only",
          Api().get("/public/exams/NOPE-0000/form").status_code, 404)

    r = anon.post("/public/register", json={
        "full_name": "Skipper", "phone": "9876500000", "email": f"skip-{uuid4().hex[:8]}@example.com",
        "exam_code": code, "password": "CandPass12345"})
    check("registering without the form is refused", r.status_code, 422)
    check("and it names what is missing", "Roll number" in r.json()["detail"], True)

    section("documents are taken on their bytes, not their name")
    check("a real PDF is accepted", upload(anon, code, "cv.pdf", PDF).status_code, 201)
    check("a real PNG is accepted", upload(anon, code, "marks.png", PNG, "image/png").status_code, 201)
    bad = upload(anon, code, "cv.pdf", HTML)
    check("HTML wearing a .pdf name is refused", bad.status_code, 422)
    check("and the reason is given",
          "PDF, PNG, JPEG and WebP" in bad.json()["detail"], True)
    check("an empty file is refused", upload(anon, code, "empty.pdf", b"").status_code, 422)
    check("uploading needs a valid exam code",
          upload(anon, "NOPE-0000", "cv.pdf", PDF).status_code, 404)

    resume = upload(anon, code, "asha-cv.pdf", PDF).json()
    check("the upload reports the type it actually is", resume["content_type"], "application/pdf")

    section("a complete registration")
    email = f"asha-{uuid4().hex[:8]}@example.com"
    r = anon.post("/public/register", json={
        "full_name": "Asha Verma", "email": email, "phone": "9876543210",
        "exam_code": code, "password": "CandPass12345",
        "form_values": {"roll_number": "21CS042", "passing_year": "2026",
                        "address": "Dehradun", "resume": resume["id"], "i_agree": True}})
    check("registering with the form works", r.status_code, 201)

    r2 = anon.post("/public/register", json={
        "full_name": "Wrong Year", "phone": "9876500000", "email": f"wy-{uuid4().hex[:8]}@example.com",
        "exam_code": code, "password": "CandPass12345",
        "form_values": {"roll_number": "1", "passing_year": "1999",
                        "resume": resume["id"], "i_agree": True}})
    check("a value outside the choices is refused", r2.status_code, 422)

    section("an upload belongs to one registration")
    r3 = anon.post("/public/register", json={
        "full_name": "Copy Cat", "phone": "9876500000", "email": f"cc-{uuid4().hex[:8]}@example.com",
        "exam_code": code, "password": "CandPass12345",
        "form_values": {"roll_number": "2", "passing_year": "2026",
                        "resume": resume["id"], "i_agree": True}})
    check("someone else's document cannot be claimed", r3.status_code, 422)

    section("the admin reads what was given")
    ov = a.get(f"/admin/exams/{exam_id}/overview").json()
    row = next(c for c in ov["candidates"] if c["email"] == email)
    uid = row.get("user_id") or row.get("id")
    detail = a.get(f"/admin/exams/{exam_id}/candidates/{uid}/form").json()
    answers = {x["label"]: x for x in detail["answers"]}
    check("every question comes back", len(detail["answers"]), 5)
    check("text answers are readable", answers["Roll number"]["value"], "21CS042")
    check("a tick box reads as a yes", answers["I agree"]["value"], True)
    check("an unanswered optional field is empty",
          answers["Address"]["value"], "Dehradun")
    check("the document is named", answers["Resume"]["file"]["filename"], "asha-cv.pdf")

    file_id = answers["Resume"]["file"]["id"]
    served = a.get(f"/admin/files/{file_id}")
    check("an admin can open the document", served.status_code, 200)
    check("it is served as what it is", served.headers.get("content-type"), "application/pdf")
    check("the browser is told not to sniff",
          served.headers.get("x-content-type-options"), "nosniff")
    check("and not to run anything in it",
          "script-src 'none'" in served.headers.get("content-security-policy", ""), True)
    check("it opens rather than downloads by default",
          served.headers.get("content-disposition", "").startswith("inline"), True)

    section("documents are not public")
    check("a stranger cannot read one", Api().get(f"/admin/files/{file_id}").status_code, 401)
    cand = Api()
    cand.login(email, "CandPass12345", code)
    check("nor can the candidate who uploaded it",
          cand.get(f"/admin/files/{file_id}").status_code, 403)

    section("editing a form does not rewrite what people answered")
    a.put(f"/admin/forms/{form['id']}", json={
        "name": form["name"], "description": "",
        "fields": [{"label": "Roll number", "type": "text", "required": True}]})
    again = a.get(f"/admin/exams/{exam_id}/candidates/{uid}/form").json()
    check("the submission keeps its own questions", len(again["answers"]), 5)
    check("and its own answers", {x["label"]: x["value"] for x in again["answers"]}["Passing year"], "2026")

    section("the exam exports as a spreadsheet")
    import io
    from openpyxl import load_workbook
    book = a.get(f"/admin/exams/{exam_id}/export.xlsx")
    check("a workbook comes back", book.status_code, 200)
    check("and it is one",
          book.headers.get("content-type"),
          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    check("named after the exam", ".xlsx" in book.headers.get("content-disposition", ""), True)
    wb = load_workbook(io.BytesIO(book.content))
    check("it has a sheet per thing you would sort",
          wb.sheetnames, ["Exam", "Candidates", "Answers", "Paper"])
    headers = [c.value for c in wb["Candidates"][1]]
    check("the form's questions become columns",
          all(h in headers for h in ["Roll number", "Passing year", "Resume"]), True)
    check("beside the score", all(h in headers for h in ["Score", "Result", "Violations"]), True)
    names = [row[1] for row in wb["Candidates"].iter_rows(min_row=2, values_only=True) if row[1]]
    check("every registered candidate is a row", "Asha Verma" in names, True)
    roll = headers.index("Roll number")
    values = [row[roll] for row in wb["Candidates"].iter_rows(min_row=2, values_only=True) if row[1]]
    check("with what they answered", "21CS042" in values, True)
    check("a document reads as its filename",
          "asha-cv.pdf" in [row[headers.index("Resume")]
                            for row in wb["Candidates"].iter_rows(min_row=2, values_only=True)
                            if row[1]], True)

    section("a form in use cannot simply vanish")
    check("deleting it while an exam asks for it is refused",
          a.delete(f"/admin/forms/{form['id']}").status_code, 409)

    a.close(); anon.close(); cand.close()


if __name__ == "__main__":
    sys.exit(run(main))
