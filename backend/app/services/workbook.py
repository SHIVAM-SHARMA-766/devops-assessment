"""An exam as a spreadsheet.

The JSON export is the complete record and the CSV is one line per candidate.
Neither is what a hiring panel actually opens: they want sheets they can sort
and filter, with the registration details a campus drive collected sitting next
to the score. That is this.

openpyxl rather than pandas: three sheets and some column widths do not justify
a numerical stack, and the smaller the dependency the less there is to keep
patched on an internal box.
"""

from __future__ import annotations

import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill("solid", fgColor="1F2937")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)


def _plain(value):
    """Excel will not take a timezone-aware datetime, or a dict."""
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, (list, dict)):
        return str(value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return value


def _sheet(book: Workbook, title: str, headers: list[str], rows: list[list]):
    sheet = book.create_sheet(title[:31])
    sheet.append(headers)
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        sheet.append([_plain(v) for v in row])

    # Freeze the header and size the columns to what is in them, capped so one
    # long answer does not push everything else off the screen.
    sheet.freeze_panes = "A2"
    if rows:
        sheet.auto_filter.ref = sheet.dimensions
    for i, header in enumerate(headers, start=1):
        widest = max([len(str(header))] + [len(str(r[i - 1] or "")) for r in rows[:400]])
        sheet.column_dimensions[get_column_letter(i)].width = min(48, max(10, widest + 2))
    return sheet


def build(document: dict) -> bytes:
    """Turn the full-export document into a workbook."""
    book = Workbook()
    book.remove(book.active)

    exam = document["exam"]
    candidates = document["candidates"]

    # ------------------------------------------------------------ summary --
    _sheet(book, "Exam", ["Field", "Value"], [
        ["Title", exam["title"]],
        ["Description", exam["description"]],
        ["Registration code", exam["registration_code"]],
        ["Status", exam["status"]],
        ["Duration (minutes)", exam["duration_minutes"]],
        ["Opens", exam["starts_at"]],
        ["Closes", exam["ends_at"]],
        ["Pass mark (%)", exam["passing_percent"]],
        ["Negative marking", exam["negative_marking"]],
        ["Questions held", len(document["paper"])],
        ["Registered", len(candidates)],
        ["Exported at", document["exported_at"]],
        ["Exported by", document["exported_by"]],
    ])

    # --------------------------------------------------------- candidates --
    # Every form question becomes a column, so a campus drive's roll numbers
    # sort beside the scores instead of living in a separate file.
    form_labels: list[str] = []
    for candidate in candidates:
        for answer in candidate.get("form", []):
            if answer["label"] not in form_labels:
                form_labels.append(answer["label"])

    headers = ["Candidate ID", "Name", "Email", "Phone", "Registered",
               *form_labels,
               "Status", "Score", "Out of", "Percentage", "Result",
               "Violations", "Flagged", "Started", "Submitted", "Minutes used"]
    rows = []
    for candidate in candidates:
        answers = {a["label"]: a for a in candidate.get("form", [])}
        # The latest attempt is the result: a retake replaces the earlier try,
        # so the summary row must read the last one, not the first. (The Answers
        # sheet below still lists every attempt.) attempts arrive oldest-first.
        attempt = (candidate["attempts"] or [{}])[-1].get("attempt", {})
        started, submitted = attempt.get("started_at"), attempt.get("submitted_at")
        minutes = ""
        if started and submitted:
            minutes = round((submitted - started).total_seconds() / 60, 1) \
                if isinstance(started, datetime) else ""
        rows.append([
            candidate["candidate_id"], candidate["name"], candidate["email"],
            candidate["phone"], candidate["registered_at"],
            *[(answers.get(label) or {}).get("display", "") for label in form_labels],
            attempt.get("status", "not started"),
            attempt.get("final_score"), attempt.get("max_score"),
            attempt.get("percentage"),
            "" if attempt.get("passed") is None else ("Pass" if attempt["passed"] else "Fail"),
            attempt.get("violation_count"), attempt.get("flagged"),
            started, submitted, minutes,
        ])
    _sheet(book, "Candidates", headers, rows)

    # ------------------------------------------------------------ answers --
    answer_rows = []
    for candidate in candidates:
        for attempt in candidate["attempts"]:
            for answer in attempt["answers"]:
                answer_rows.append([
                    candidate["candidate_id"], candidate["name"],
                    answer["position"], answer["type"], answer["title"],
                    answer["given"], answer["expected"],
                    answer["auto_score"], answer["final_score"], answer["max_score"],
                    answer["is_correct"],
                    "Yes" if answer["reviews"] else "",
                    "; ".join(r["comment"] for r in answer["reviews"]),
                ])
    _sheet(book, "Answers",
           ["Candidate ID", "Name", "#", "Type", "Question", "Given", "Expected",
            "Auto score", "Final score", "Out of", "Correct", "Reviewed", "Review reason"],
           answer_rows)

    # -------------------------------------------------------------- paper --
    _sheet(book, "Paper",
           ["#", "Code", "Title", "Type", "Level", "Tags", "Marks", "Negative"],
           [[q["position"], q["code"], q["title"], q["type"], q["level"],
             ", ".join(q["tags"] or []), q["marks"], q["negative_marks"]]
            for q in document["paper"]])

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()
