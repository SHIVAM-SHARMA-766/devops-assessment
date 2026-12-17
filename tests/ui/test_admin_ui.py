#!/usr/bin/env python3
"""The admin console: guided question creation, and the scoped review queue."""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
import driver as drv
from client import admin
from runner import check, section, run
import fixtures as fx
from selenium.webdriver.common.by import By

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "AdminPass12345")


def page_button(d, text):
    """Authoring is a page now, so buttons are scoped to it rather than a dialog.

    The last match: the same actions sit in the header and in a bar that
    follows the form down, and the one at the bottom is the one in view.
    """
    found = d.find_elements(By.XPATH, f"//main//button[contains(., '{text}')]")
    if not found:
        raise AssertionError(f"no button {text!r} on the page")
    return found[-1]


def leave_editor(d):
    """Cancel the question editor, discarding if it asks first.

    Picking a question type dirties the editor, so Cancel routes through a
    "Discard this question?" confirm (the unsaved-work guard). A clean editor
    closes straight away, so the confirm is handled only when it appears.
    """
    page_button(d, "Cancel").click()
    deadline = time.time() + 6
    while time.time() < deadline:
        btns = d.find_elements(
            By.XPATH, "//*[@role='dialog' or @role='alertdialog']"
                      "//button[contains(., 'Discard')]")
        if btns:
            d.execute_script("arguments[0].click()", btns[0])
            return
        time.sleep(0.3)


def main():
    """Admin console: question builder and review queue"""
    a = admin()
    # something for the queue to hold
    ids = fx.make_questions(a)
    exam_id = fx.make_exam(a, [ids["mcq"], ids["short"], ids["programming"]])
    cand, uid, email = fx.make_candidate(a, exam_id)
    fx.assign(a, exam_id, [uid]); fx.publish(a, exam_id)
    att = fx.start(cand, exam_id)
    cand.put(f"/candidate/attempts/{att}/answers/{ids['mcq']}",
             json={"payload": {"option_id": ids["mcq_options"]["ls"]}})
    cand.put(f"/candidate/attempts/{att}/answers/{ids['short']}",
             json={"payload": {"text": "git chekout -b"}})
    cand.post(f"/candidate/attempts/{att}/submit")

    d = drv.browser()
    try:
        drv.login(d, ADMIN_EMAIL, ADMIN_PASSWORD)
        drv.wait_text(d, "Dashboard")

        section("admin shell")
        links = [e.text for e in d.find_elements(By.CSS_SELECTOR, "aside nav a")]
        check("navigation is a sidebar", len(links) >= 4, True)
        check("it covers the admin's work",
              {"Dashboard", "Exams", "Question bank", "Audit log"} <= set(links), True)
        check("there is no global candidate directory",
              any("Candidate" in l for l in links), False)
        check("the signed-in admin is shown", "Administrator" in d.page_source, True)
        drv.shot(d, "admin-dashboard")

        section("the exam's basics say what a latecomer gets")
        d.get(d.current_url.split("/admin")[0] + "/admin/exams/new")
        drv.wait_text(d, "Exam title", timeout=20)
        box = next(e for e in d.find_elements(By.CSS_SELECTOR, "main input[type=checkbox]")
                   if "window" in e.find_element(By.XPATH, "./..").text.lower())
        check("attempts are kept inside the window by default", box.is_selected(), True)
        check("and it says what that means for someone starting late",
              "gets 30 minutes" in d.page_source, True)
        d.execute_script("arguments[0].click()", box)
        time.sleep(0.4)
        check("turning it off promises the full duration instead",
              "even if that runs past the closing time" in d.page_source, True)
        check("with the trade-off spelled out",
              "after the exam was meant to be over" in d.page_source, True)
        drv.shot(d, "admin-exam-window")

        section("the wizard asks only for decisions somebody actually makes")
        steps = [b.text.split("\n")[0] for b in
                 d.find_elements(By.CSS_SELECTOR, "nav button")]
        # There used to be a "Structure" step: three read-only cards whose own
        # text said the choice was made on the next step. A step you can only
        # pass through is a step that should not be there.
        check("there is no step that cannot be completed",
              any("Structure" in x for x in steps), False)
        check("five steps, not six", len(steps), 5)
        check("and none of them is ticked before it has been opened",
              len(d.find_elements(By.CSS_SELECTOR, "nav button .bg-ok")), 0)
        check("the first step offers no way back to itself",
              [b.text for b in d.find_elements(By.TAG_NAME, "button")
               if b.text.startswith("←")], [])
        check("the times say which clock they are on",
              "Times are" in d.page_source and "UTC" in d.page_source, True)
        # The form needs about 500px and had a 1050px card to itself.
        check("the empty half of the page explains the numbers",
              "What a candidate sees" in d.page_source, True)
        check("including what the clock does",
              "counted on the server" in d.page_source, True)

        section("the pre-flight checks say something that can be false")
        drv.fill(d, "main input.input", f"Wizard Check {fx.unique('')}")
        drv.click_text(d, "Next: Questions")
        drv.wait_text(d, "Keep it fresh", timeout=30)
        check("what the paper adds up to is shown beside the rows that decide it",
              "Nothing on the paper yet" in d.page_source, True)

        d.execute_script("""[...document.querySelectorAll('nav button')]
            .find(b => b.innerText.includes('Rules'))?.click();""")
        time.sleep(1.0)
        nums = d.find_elements(By.CSS_SELECTOR, "main input[type=number]")
        for box, value in ((nums[0], "5"), (nums[1], "2")):
            box.clear(); box.send_keys(value)
        time.sleep(0.3)
        d.execute_script("""[...document.querySelectorAll('nav button')]
            .find(b => b.innerText.includes('Review'))?.click();""")
        drv.wait_text(d, "Review and publish", timeout=30)
        time.sleep(0.8)
        # "Violation limits are in order" used to be a hardcoded pass: warn at
        # five and flag at two sailed through it and told the author nothing.
        check("limits in the wrong order are caught",
              "out of order" in d.page_source, True)
        check("and it says what would happen",
              "flagged before they were warned" in d.page_source, True)
        check("the paper can be read as a candidate before it is published",
              any("See it as a candidate" in b.text
                  for b in d.find_elements(By.TAG_NAME, "button")), True)
        drv.shot(d, "admin-exam-review")

        section("the blueprint table survives the picker taking width")
        # The nine-column table shares the page with a 380px panel. When the two
        # were allowed to fight over one column the tags cell was squeezed to
        # zero and every word wrapped onto its own line, which is what this
        # measures rather than describes.
        layout_exam = fx.make_exam(a, [], title=fx.unique("Layout check"))
        a.put(f"/admin/exams/{layout_exam}/rows", json={"rows": [
            {"tags": ["linux"], "type": "mcq", "level": "basic",
             "pick_count": 2, "serve_count": 1, "marks": 1}]})
        d.get(f"{drv.BASE}/admin/exams/{layout_exam}/setup")
        drv.wait_text(d, "Basics", timeout=20)
        drv.click_text(d, "Questions")
        time.sleep(1.5)
        widths = d.execute_script("""
            const t = document.querySelector('main table');
            if (!t) return null;
            const th = [...t.querySelectorAll('thead th')];
            const w = {};
            th.forEach(h => w[h.textContent.trim().split(' ')[0].toLowerCase()] =
                            Math.round(h.getBoundingClientRect().width));
            return w;
        """)
        check("the tags column has room to be read", (widths or {}).get("tags", 0) > 140, True)
        row = d.find_elements(By.CSS_SELECTOR, "main tbody tr")[0]
        d.execute_script("arguments[0].click()", row)
        time.sleep(1.5)
        check("the picker opens", "Pick questions for this row" in d.page_source, True)
        after = d.execute_script("""
            const t = document.querySelector('main table');
            const th = [...t.querySelectorAll('thead th')];
            const w = {};
            th.forEach(h => w[h.textContent.trim().split(' ')[0].toLowerCase()] =
                            Math.round(h.getBoundingClientRect().width));
            const cells = [...t.querySelectorAll('tbody tr:first-child td')]
                .map(c => Math.round(c.getBoundingClientRect().width));
            const panel = [...document.querySelectorAll('aside')].pop().getBoundingClientRect();
            const r = t.getBoundingClientRect();
            // A real overlap is in both directions; side by side or stacked is fine.
            const overlap = r.right > panel.left && r.left < panel.right &&
                            r.bottom > panel.top && r.top < panel.bottom;
            return {w, cells, overlap};
        """)
        check("and the tags column keeps its width", after["w"].get("tags", 0) > 140, True)
        # The remove column's header is sr-only, so the cells are measured
        # rather than the headings, and the last one is allowed to be narrow.
        check("every column is still visible", min(after["cells"][:-1]) > 30, True)
        check("the panel does not sit on top of the table", after["overlap"], False)
        drv.shot(d, "admin-exam-rows")

        section("picking a question means clicking the question")
        # It used to mean clicking a 16px square with a plus in it. The title,
        # the code, the tags — everything a person actually aims at — did
        # nothing, so building a paper felt broken rather than fiddly. This
        # clicks where somebody clicks: the middle of the row, whatever element
        # happens to be on top there.
        blueprint_row = a.get(f"/admin/exams/{layout_exam}/rows").json()["rows"][0]
        picked_before = blueprint_row["picked"]
        # Stated rather than assumed: if the bank has nothing this row could
        # use, the click below proves nothing and should say so.
        check("the bank has something this row could use",
              a.get(f"/admin/exams/{layout_exam}/rows/{blueprint_row['id']}/matches")
               .json()["total"] > 0, True)
        # Any match will do, and it must be found by shape rather than by code:
        # this machine has a seeded bank and a CI runner has only whatever the
        # suites made, so naming a question here is a test that passes at home.
        d.execute_script("""
            const li = document.querySelector('aside ul:last-of-type li:has(button)');
            li && li.scrollIntoView({block: 'center'});
        """)
        time.sleep(0.6)
        # elementFromPoint only sees the viewport, hence the scroll above.
        hit = d.execute_script("""
            const li = document.querySelector('aside ul:last-of-type li:has(button)');
            if (!li) return 'no match in the picker';
            const r = li.getBoundingClientRect();
            const el = document.elementFromPoint(r.left + r.width * 0.6, r.top + r.height / 2);
            if (!el) return 'nothing at that point';
            const inside = !!el.closest('button');
            el.click();
            return inside ? 'added' : 'dead space';
        """)
        check("the middle of a match is a live control", hit, "added")
        time.sleep(2)
        picked_after = a.get(f"/admin/exams/{layout_exam}/rows").json()["rows"][0]["picked"]
        check("and the question really joined the row", picked_after, picked_before + 1)
        check("the shortlist says so on screen",
              f"{picked_after} of 2 picked" in d.page_source, True)
        drv.shot(d, "admin-exam-picker")

        section("question bank")
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank")
        drv.wait_rows(d, 1)
        check("the bank summarises each type",
              all(t in d.page_source for t in
                  ["Multiple choice", "Short answer", "Practical lab", "Programming"]), True)

        section("the rail is the two things that are lists")
        # Subject and tag are the axes that grow; type, level and usage are
        # one-of choices and belong in the toolbar. A column of single-choice
        # blocks pushed the tags out of sight when they were all in the rail.
        rail = d.find_element(By.CSS_SELECTOR, "main aside").text
        check("subjects lead, because they say which bank you are in",
              rail.lower().index("subjects") < rail.lower().index("tags"), True)
        check("type is not in the rail", "Multiple choice" in rail, False)
        check("level is not in the rail", "Advanced" in rail, False)
        check("but they are still filterable from the toolbar",
              all(t in d.page_source for t in ("Any type", "Any level", "Any usage")), True)
        check("several tags can narrow or widen",
              "all of these" in rail and "any of these" in rail, True)
        check("and questions with no subject are findable as a group",
              "Not filed yet" in rail, True)
        drv.shot(d, "admin-bank-rail")

        section("the bank remembers what you narrowed it to")
        # Filters lived in component state: opening a question and pressing
        # back threw them away, and a filtered view could not be sent to
        # anybody.
        tag_row = next(b for b in d.find_elements(By.CSS_SELECTOR, "main aside button")
                       if b.text.strip().startswith("linux"))
        tag_row.click()
        time.sleep(1.2)
        check("the filter is in the address", "tag=linux" in d.current_url, True)
        narrowed = len(d.find_elements(By.CSS_SELECTOR, "tbody tr"))
        d.get(d.current_url)                      # the link on its own
        drv.wait_rows(d, 1, timeout=20)
        check("and opening that address gives the same bank back",
              len(d.find_elements(By.CSS_SELECTOR, "tbody tr")), narrowed)
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_rows(d, 1, timeout=20)

        section("many questions at once")
        boxes = [e for e in d.find_elements(By.CSS_SELECTOR, "tbody input[type=checkbox]")]
        check("each row can be picked", len(boxes) >= 3, True)
        for box in boxes[:3]:
            box.click()
        time.sleep(0.4)
        bulk = d.find_element(By.TAG_NAME, "main").text
        check("the actions appear once something is selected", "3 selected" in bulk, True)
        check("they can be filed under a subject", "File under" in bulk, True)
        check("and archived, which the bank could not do at all before",
              "Archive" in bulk, True)

        section("guided question creation")
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        check("it asks for the type first", "What kind of question" in d.page_source, True)
        check("the builder has an address of its own",
              "/admin/questions/new" in d.current_url, True)
        check("nothing opened on top of the bank",
              len(d.find_elements(By.CSS_SELECTOR, "[role=dialog]")), 0)
        check("every type is offered",
              len(d.find_elements(By.CSS_SELECTOR, "main button")) >= 5, True)
        check("each type explains itself",
              "One correct option" in d.page_source and
              "Code run against tests" in d.page_source, True)
        drv.shot(d, "admin-question-type")

        # --- a multiple choice question, made entirely through the UI ------
        page_button(d, "Multiple choice").click()
        drv.wait_text(d, "Basics", timeout=15)
        check("only the fields this type needs are shown",
              "Options" in d.page_source and "Test cases" not in d.page_source, True)
        check("the bank is organised by tags, not a fixed module list",
              "Tags" in d.page_source and "Module" not in d.page_source, True)

        # The code is generated and the field said so, yet it was the first
        # thing on the page. It is folded away now, with the code it will get
        # shown on the fold, and the title leads.
        first = d.find_elements(By.CSS_SELECTOR, "main input.input")[0]
        check("the first thing asked for is the title",
              first.get_attribute("placeholder"), "Current working directory")
        check("a code is offered rather than demanded",
              "MCQ-" in d.find_element(By.CSS_SELECTOR, "main details summary").text, True)
        drv.click_text(d, "Question code", tag="summary")
        time.sleep(0.4)
        code_box = next(e for e in d.find_elements(By.CSS_SELECTOR, "main input.input")
                        if (e.get_attribute("placeholder") or "").startswith("MCQ-"))
        check("and the author is told where it comes from",
              "Assigned on save, from the type and the subject" in d.page_source, True)

        section("sitting one question, to feel the clock")
        # Checked here rather than on the whole paper: that one runs ninety
        # minutes, and a display in whole minutes does not visibly move inside
        # a test's patience. This one runs for the question's expected time.
        drv.click_text(d, "Preview")
        time.sleep(1.5)
        check("the editor can put the question in an exam",
              "No answer here is recorded" in d.find_element(By.TAG_NAME, "body").text, True)
        clock = lambda: next(e.text for e in d.find_elements(By.CSS_SELECTOR, "header span")
                             if "left" in e.text)
        started = clock()
        time.sleep(3.5)
        check("and the clock actually runs", clock() != started, True)
        d.find_element(By.TAG_NAME, "body").send_keys(u"\ue00c")       # Escape
        time.sleep(0.8)
        check("escape gives the editor back",
              "Question text" in d.find_element(By.TAG_NAME, "main").text, True)

        section("the bank says it already has this one")
        # The duplicates report finds them afterwards; this is for not writing
        # one. Typing a title that exists should say so while it is being typed.
        existing = a.get("/admin/questions/browse?limit=1&type=mcq").json()["items"][0]
        title_box = next(e for e in d.find_elements(By.CSS_SELECTOR, "main input.input")
                         if e.get_attribute("placeholder") == "Current working directory")
        title_box.send_keys(existing["title"])
        time.sleep(2)
        check("it names what the bank already holds",
              "already holds" in d.find_element(By.TAG_NAME, "main").text, True)
        check("and links to it", existing["code"] in d.page_source, True)
        title_box.clear()
        title_box.send_keys("Which command lists files in a directory")
        time.sleep(2)

        section("the question text has a toolbar rather than a syntax lesson")
        body_box = d.find_element(By.CSS_SELECTOR, "main textarea")
        body_box.send_keys("chmod 755 the file")
        d.execute_script("arguments[0].setSelectionRange(6, 9)", body_box)
        next(b for b in d.find_elements(By.CSS_SELECTOR, "main button")
             if b.text.strip() == "</>").click()
        time.sleep(0.5)
        check("the code button wraps what is selected",
              "`755`" in body_box.get_attribute("value"), True)
        check("and a picture goes in from the same place",
              any(b.text.strip() == "Picture" for b in d.find_elements(By.CSS_SELECTOR, "main button")),
              True)

        section("things that are not wrong but are usually a mistake")
        options = [e for e in d.find_elements(By.CSS_SELECTOR, "main input.input")
                   if (e.get_attribute("placeholder") or "").startswith("Option")]
        for box, text in zip(options, ["ls", "Pwd", "cd", "whoami"]):
            box.send_keys(text)
        time.sleep(1.2)
        advice = d.find_element(By.TAG_NAME, "main").text
        check("mixed capitalisation in the options is pointed out",
              "start with a capital" in advice, True)
        check("and it sits beside the preview, not buried in the form",
              "start with a capital" in
              d.find_elements(By.CSS_SELECTOR, "main aside")[-1].text, True)
        check("and it is clear none of it blocks a save",
              "nothing here stops you saving" in advice.lower(), True)
        for box in options:
            box.clear()

        section("writing the next question is not a trip through the bank")
        check("the editor offers to go straight on",
              "Save and write another" in d.page_source, True)
        check("a picture can go in the question",
              "Add a picture" in d.page_source, True)

        section("the checklist says what is still missing")
        check("it lists the sections of this question",
              all(t in d.page_source for t in ("Basics", "Question", "Options", "Scoring")), True)
        check("and what basics still need",
              "Title and at least one tag" in d.page_source, True)
        check("saving to the bank is blocked until they are done",
              page_button(d, "Add to bank").get_attribute("disabled") is not None, True)
        check("a draft can still be saved", page_button(d, "Save draft").is_enabled(), True)

        code = fx.unique("ui-mcq")
        code_box.send_keys(code)
        # The tag input is not a .input box, so it is found by its own markup.
        tag_box = d.find_element(By.CSS_SELECTOR, "main input[placeholder*='chmod']")
        tag_box.send_keys("linux")
        tag_box.send_keys(u"\ue007")                    # Enter commits the tag
        time.sleep(0.3)
        title_box = next(e for e in d.find_elements(By.CSS_SELECTOR, "main input.input")
                         if e.get_attribute("placeholder") == "Current working directory")
        title_box.send_keys("Which command lists files?")
        d.find_element(By.CSS_SELECTOR, "main textarea").send_keys(
            "Name the command that **lists** files in the current directory.")

        opts = [e for e in d.find_elements(By.CSS_SELECTOR, "main input.input")
                if e.get_attribute("placeholder") and
                e.get_attribute("placeholder").startswith("Option")]
        check("four option boxes are ready to fill", len(opts) >= 4, True)
        for box, text in zip(opts, ["ls", "pwd", "cd", "rm"]):
            box.send_keys(text)

        time.sleep(0.8)
        check("the author sees the question as the candidate will",
              "As the candidate sees it" in d.page_source, True)
        preview = lambda: d.find_element(By.XPATH, "(//main//aside)[last()]").text
        check("the preview shows the options they just typed", "pwd" in preview(), True)
        # It is the server's answer, not a second drawing of the form. The two
        # used to disagree, and a question went out missing the code it asked
        # about.
        check("and it says so", "What the server sends to a candidate" in d.page_source, True)
        # The optional fields are folded away so the options are not a screen
        # and a half down; open them to reach the snippet.
        drv.click_text(d, "Snippet, explanation and hint", tag="summary")
        time.sleep(0.5)
        snippet_box = next(e for e in d.find_elements(By.CSS_SELECTOR, "main textarea")
                           if "config file" in (e.get_attribute("placeholder") or ""))
        snippet_box.send_keys("total 4\ndrwxr-xr-x 2 root root")
        time.sleep(1.4)
        check("a snippet the author types is in what the candidate will be sent",
              "drwxr-xr-x" in preview(), True)
        drv.shot(d, "admin-question-editor")

        page_button(d, "Add to bank").click()
        # Wait for the question itself, not for "a table exists": the editor
        # now has a scoring table of its own, so a row count is satisfied
        # before the navigation has even happened.
        drv.wait_text(d, code, timeout=20)
        # Then ask the server. Reading it off the page a second time was a race
        # on a slow runner: the code appears in a toast that the wait catches
        # and the check misses, so a question that really was created came back
        # as "not created". What this means to assert is that the bank has it.
        # /questions/browse is what the bank itself asks, and the only list
        # whose search looks at codes as well as titles.
        check("the question is created",
              any(q["code"] == code for q in
                  a.get("/admin/questions/browse",
                        params={"search": code}).json()["items"]), True)

        section("validation guides rather than fails")
        # The code appears in the toast before the bank has finished rendering,
        # so waiting for the heading is what says the page is ready to click.
        drv.wait_text(d, "Question bank", timeout=25)
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        page_button(d, "Short answer").click()
        drv.wait_text(d, "Accepted answers", timeout=15)
        # Said once, in the rail. It used to be repeated word for word under
        # the form as well.
        check("it lists what is still missing",
              "need attention" in d.find_elements(By.CSS_SELECTOR, "main aside")[0].text, True)
        check("and not twice", d.page_source.count("Before you can save"), 0)
        check("saving is blocked until it is valid",
              page_button(d, "Add to bank").get_attribute("disabled") is not None, True)
        check("the author decides what an unmatched answer means",
              "Send to human review" in d.page_source and "Mark wrong" in d.page_source, True)
        check("an answer can be a pattern rather than a fixed string",
              "Pattern (regex)" in d.page_source, True)
        check("and they can try one before anyone sits it",
              "Try an answer" in d.page_source, True)
        leave_editor(d)
        drv.wait_text(d, "Question bank", timeout=20)

        section("programming questions are language-neutral by default")
        drv.click_text(d, "New question")
        drv.wait_text(d, "What kind of question?", timeout=15)
        page_button(d, "Programming").click()
        drv.wait_text(d, "Problem statement", timeout=15)

        body = d.find_element(By.TAG_NAME, "main").text
        check("the statement is written in the parts a candidate reads",
              all(t in body for t in ("Task", "Input format", "Output format", "Constraints")), True)
        for expected in ("Python", "JavaScript", "Java", "Bash"):
            check(f"{expected} can be allowed", expected in body, True)
        check("every language is on by default",
              "Every language, including any added" in body, True)
        check("the author is told why that is the default",
              "same question works in any of them" in body, True)
        check("a slower runtime can be given more time",
              "multiplier" in body.lower() and "base time limit" in body.lower(), True)
        check("and there is a memory limit to set", "Memory limit" in body, True)
        check("how output is compared is the author's choice",
              all(t in body for t in ("Exact match", "Token by token",
                                      "Numbers within 1e-6", "Custom checker script")), True)
        check("tests are sample or hidden, with weights",
              all(t in body.lower() for t in ("sample", "hidden", "weight")), True)
        check("and the reference solution is run against them",
              "Run against all tests" in body, True)
        check("which cannot be run before the question is saved",
              "Save the question first" in body, True)

        section("a language turned off narrows who can answer")
        rows = d.find_elements(By.XPATH, "//main//td//label[contains(., 'Bash')]//input")
        check("every language starts ticked", rows[0].is_selected(), True)
        d.execute_script("arguments[0].scrollIntoView({block:'center'})", rows[0])
        time.sleep(0.2)
        d.execute_script("arguments[0].click()", rows[0])
        time.sleep(0.5)
        check("removing a language warns about who is excluded",
              "cannot answer this question" in
              d.find_element(By.TAG_NAME, "main").text, True)

        drv.shot(d, "admin-question-programming")
        leave_editor(d)
        drv.wait_text(d, "Question bank", timeout=20)

        section("review queue is scoped to free text")
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/review")
        drv.wait_text(d, "Review queue", timeout=20)
        # The heading renders before the queue it describes, so wait for the
        # answer itself: under load the rows arrive a moment later.
        try:
            drv.wait_text(d, "git chekout -b", timeout=20)
        except Exception:
            pass
        check("the queue holds the short answer", "git chekout -b" in d.page_source, True)
        check("it shows the accepted answers", "git switch -c" in d.page_source, True)
        check("the wrong multiple choice is not queued",
              "Current working directory" in d.page_source, False)
        check("the programming answer is not queued",
              "Second largest" in d.page_source, False)
        drv.shot(d, "admin-review-queue")

        check("identical answers are grouped into one decision",
              "identical answers grouped" in d.page_source, True)
        check("names are hidden while reviewing",
              email in d.page_source, False)

        section("bulk decision")
        # Accept marks the group up; nothing is written until Apply, and Apply
        # still demands a reason.
        d.find_element(By.XPATH, "//button[contains(., 'Accept')]").click()
        time.sleep(0.4)
        check("nothing is applied until it is applied",
              "Apply 1 decision" in d.page_source, True)
        drv.click_text(d, "Apply 1 decision")
        drv.wait_text(d, "Reason", timeout=15)
        check("a reason is demanded", "Reason" in d.page_source, True)
        d.find_element(By.CSS_SELECTOR, "main textarea").send_keys("Spelling slip.")
        page_button(d, "Apply").click()
        time.sleep(3)
        check("the queue empties after the decision",
              "Nothing to review" in d.page_source, True)
        drv.shot(d, "admin-review-empty")

        section("the attempt page separates review from the rest")
        d.get(f"{drv.BASE}/admin/attempts/{att}")
        drv.wait_text(d, "All answers", timeout=20)
        check("answers still all listed", "All answers" in d.page_source, True)
        check("the override is recorded", "Spelling slip" in d.page_source, True)
        drv.shot(d, "admin-attempt-review")
        section("the invigilator can rescue someone from the monitor")
        # The form is inline rather than a dialog: an invigilator is standing
        # next to a candidate whose clock is running, not reading a modal.
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/monitor")
        drv.wait_text(d, "Submitted", timeout=20)
        time.sleep(1)
        labels = {b.text for b in d.find_elements(By.XPATH, "//main//button") if b.text}
        check("a closed attempt offers a way back in", "Let back in" in labels, True)
        back = next(b for b in d.find_elements(By.XPATH, "//main//button")
                    if b.text == "Let back in")
        d.execute_script("arguments[0].click()", back)
        time.sleep(0.8)
        body = d.find_element(By.TAG_NAME, "main").text
        check("the form opens in the page, not over it",
              len(d.find_elements(By.CSS_SELECTOR, "[role=dialog],[role=alertdialog]")), 0)
        check("it says what reinstating does",
              "violation count is cleared" in body and "Answers already given are kept" in body, True)
        check("it asks for a reason", "kept in the audit log" in body, True)
        check("and it can be dismissed", "Cancel" in body, True)

        section("the candidates CSV can be downloaded from the results page")
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/results")
        drv.wait_text(d, "Passing score", timeout=20)
        button = next(b for b in d.find_elements(By.XPATH, "//main//button")
                      if "Candidates CSV" in b.text)
        check("the button is there", button.is_displayed(), True)
        # It used to be disabled whenever nobody had a result, which is exactly
        # when a list of who has not sat the exam is worth having.
        check("and is not disabled by an empty result list",
              button.get_attribute("disabled"), None)
        check("it says what the file holds",
              "Not attempted" in (button.get_attribute("title") or ""), True)

        section("running the same assessment again")
        d.get(f"{drv.BASE}/admin/exams")
        drv.wait_rows(d, 1, timeout=25)
        before = len(d.find_elements(By.CSS_SELECTOR, "tbody tr"))
        row = next(r for r in d.find_elements(By.CSS_SELECTOR, "tbody tr")
                   if "Duplicate" in r.text)
        button = next(b for b in row.find_elements(By.TAG_NAME, "button")
                      if b.text.strip() == "Duplicate")
        check("a copy can be made from the list", button.is_displayed(), True)
        check("and it says what it will do",
              "draft" in (button.get_attribute("title") or "").lower(), True)
        button.click()
        drv.wait_text(d, "(copy)", timeout=25)
        check("it opens the copy, not the original", "(copy)" in d.page_source, True)
        body = d.find_element(By.TAG_NAME, "main").text
        check("which is a draft", "draft" in body.lower(), True)

        d.get(f"{drv.BASE}/admin/exams")
        drv.wait_rows(d, before + 1, timeout=25)
        codes = [r.text for r in d.find_elements(By.CSS_SELECTOR, "tbody tr")]
        check("the original is still there too", len(codes), before + 1)

        section("reading a question without leaving the bank")
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_rows(d, 2, timeout=25)
        listed = len(d.find_elements(By.CSS_SELECTOR, "tbody tr"))
        first = d.find_elements(By.CSS_SELECTOR, "tbody tr td")[2]
        wanted = first.text.strip()
        first.click()
        time.sleep(1.5)
        panel = d.find_elements(By.CSS_SELECTOR, "[aria-label='Question preview']")
        check("a panel opens beside the list", len(panel), 1)
        check("the list is still there", len(d.find_elements(By.CSS_SELECTOR, "tbody tr")), listed)
        check("it shows the question that was clicked", wanted in panel[0].text, True)
        check("rendered as the candidate gets it",
              "What a candidate is sent" in panel[0].text, True)
        check("with what the candidate does not get, kept apart",
              "What the candidate does not get" in panel[0].text, True)
        check("and it is in the address, so the view can be sent to somebody",
              "preview=" in d.current_url, True)
        drv.shot(d, "admin-bank-preview")

        # Reading twenty questions against each other used to be twenty
        # closes and twenty row clicks.
        check("the panel says where it is in the list",
              " of " in panel[0].text, True)
        d.find_element(By.CSS_SELECTOR, "[aria-label='Next question']").click()
        time.sleep(1.2)
        moved = d.find_element(By.CSS_SELECTOR, "[aria-label='Question preview']").text
        check("and walks to the next one without closing", wanted in moved, False)
        d.find_element(By.TAG_NAME, "body").send_keys("k")
        time.sleep(1.2)
        check("k walks back, with the hands already on the keyboard",
              wanted in d.find_element(By.CSS_SELECTOR,
                                       "[aria-label='Question preview']").text, True)

        d.find_element(By.CSS_SELECTOR, "[aria-label='Close the preview']").click()
        time.sleep(0.8)
        check("closing leaves the bank where it was",
              len(d.find_elements(By.CSS_SELECTOR, "[aria-label='Question preview']")), 0)
        check("and takes it out of the address", "preview=" in d.current_url, False)

        section("the paper, as a candidate would be served it")
        d.get(f"{drv.BASE}/admin/exams/{exam_id}/preview")
        drv.wait_text(d, "Back to the exam", timeout=25)
        time.sleep(1.2)
        body = d.find_element(By.TAG_NAME, "main" if d.find_elements(By.TAG_NAME, "main")
                              else "body").text
        check("it takes the window, not the screen",
              d.execute_script("return document.fullscreenElement === null"), True)
        check("the admin chrome is out of the way",
              d.find_element(By.TAG_NAME, "body").text.count("Question bank"), 0)
        check("it says how long the paper is",
              "minutes" in d.find_element(By.TAG_NAME, "body").text, True)
        check("every question is reachable from a palette",
              len(d.find_elements(By.CSS_SELECTOR, "footer button")) >= 3, True)
        check("the answer key can be turned off",
              "Show answers" in d.find_element(By.TAG_NAME, "body").text, True)
        drv.shot(d, "admin-exam-preview")

        section("and what sitting it feels like")
        # The paper view says what is on the paper. It cannot say what the exam
        # feels like — a clock running down, a palette filling in, a submit
        # button you are not sure about — which is the part an author is
        # judging and could only judge by taking the paper themselves.
        next(b for b in d.find_elements(By.TAG_NAME, "button")
             if b.text.strip() == "Preview").click()
        time.sleep(1.5)
        body = d.find_element(By.TAG_NAME, "body").text
        check("it says plainly that it is a preview",
              "No answer here is recorded" in body, True)
        check("there is a clock", "left" in body, True)
        check("and a submit button", "Submit exam" in body, True)
        check("and a question can be marked for review", "Mark for review" in body, True)
        check("it is the browser window, not the screen",
              d.execute_script("return document.fullscreenElement === null"), True)

        # Walk to a question that has options: the paper also holds a lab and a
        # programming question, and neither is answered by clicking.
        picked = False
        for n in range(len(d.find_elements(By.CSS_SELECTOR, "aside button"))):
            d.find_elements(By.CSS_SELECTOR, "aside button")[n].click()
            time.sleep(0.5)
            if d.find_elements(By.CSS_SELECTOR, "[role=button]"):
                picked = True
                break
        check("a question with options can be reached", picked, True)
        d.find_elements(By.CSS_SELECTOR, "[role=button]")[0].click()
        time.sleep(0.6)
        check("and answering one counts it",
              "1/" in d.find_element(By.TAG_NAME, "header").text, True)
        drv.shot(d, "admin-try-exam")

        drv.click_text(d, "Submit exam…")
        time.sleep(0.8)
        check("submitting says nothing was submitted",
              "Nothing was submitted" in d.find_element(By.TAG_NAME, "body").text, True)
        # The one in the dialog, not the one in the bar behind it — which the
        # dialog's own backdrop is covering, as it should be.
        next(b for b in d.find_elements(By.CSS_SELECTOR, "[role=dialog] button")
             if "Leave the preview" in b.text).click()
        time.sleep(1)

        d.get(f"{drv.BASE}/admin/exams/{exam_id}/preview")
        drv.wait_text(d, "Back to the exam", timeout=25)
        drv.click_text(d, "Back to the exam")
        drv.wait_text(d, "Question", timeout=25)
        check("and it gives the exam back", f"/admin/exams/{exam_id}" in d.current_url, True)

        section("what the bank itself can tell you")
        d.get(f"{drv.BASE}/admin/questions")
        drv.wait_text(d, "Question bank", timeout=25)
        check("the bank offers its numbers", "Insights" in d.page_source, True)
        page_button(d, "Insights").click()
        drv.wait_text(d, "Bank insights", timeout=25)
        body = d.find_element(By.TAG_NAME, "main").text
        check("it opens on its own page",
              "/admin/questions/analytics" in d.current_url, True)
        # Asserted on what the page offers rather than on what this database
        # happens to hold: whether any question is currently worth re-reading
        # depends on how many people have sat one.
        check("it offers the four questions worth asking about a bank",
              all(t in body for t in ("Performance", "Coverage",
                                      "Declared vs measured", "Possible duplicates")), True)
        check("an exam can be picked out of the whole bank",
              bool(d.find_elements(By.CSS_SELECTOR, "main select")), True)

        # Four questions about the bank, not one: how questions performed, what
        # the bank covers, whether the declared level survives contact with
        # candidates, and what has been written twice.
        for tab, heading in (("Coverage", "What the bank covers"),
                             ("Declared vs measured", "level"),
                             ("Possible duplicates", "duplicat")):
            drv.click_text(d, tab)
            time.sleep(1.2)
            seen = d.find_element(By.TAG_NAME, "main").text.lower()
            check(f"{tab.lower()} has something to say", heading.lower() in seen, True)
            check(f"and {tab.lower()} is in the address",
                  "view=" in d.current_url, True)

        section("connecting a mail server is a choice, not a form")
        SECRET = "app-password-nobody-should-see"
        field = lambda label: d.find_element(
            By.XPATH, f"//label[normalize-space()='{label}']/following-sibling::*[1]"
            f"/descendant-or-self::input[1]")
        d.get(f"{drv.BASE}/admin/settings/mail")
        drv.wait_text(d, "Send a test", timeout=20)
        body = d.find_element(By.TAG_NAME, "main").text
        check("it starts disconnected", "Not connected" in body, True)
        check("the providers people actually use are offered",
              all(name in body for name in ("Gmail", "Microsoft 365", "Amazon SES",
                                            "Other SMTP server")), True)
        check("and it is plain nothing goes out until it is on",
              "Nothing is sent until it is switched on" in body, True)

        next(b for b in d.find_elements(By.XPATH, "//main//button")
             if b.text.startswith("Gmail")).click()
        time.sleep(0.4)
        body = d.find_element(By.TAG_NAME, "main").text
        # The whole point of a preset: nobody types a hostname or picks a port.
        check("picking Gmail fills in the server", "smtp.gmail.com" in body, True)
        check("and the port and encryption",
              "port 587" in body and "STARTTLS" in body, True)
        check("it says an app password is what Google wants",
              "App password" in body, True)
        check("with a link to where one is made",
              any("app password" in (a.get_attribute("href") or "").lower() or
                  "apppasswords" in (a.get_attribute("href") or "")
                  for a in d.find_elements(By.CSS_SELECTOR, "main a")), True)

        field("Gmail address").send_keys("exams@example.com")
        field("App password").send_keys(SECRET)
        field("From address").send_keys("exams@example.com")
        d.execute_script("window.scrollTo(0, 0)")      # the switch is at the top
        time.sleep(0.3)
        d.find_element(By.XPATH, "//label[contains(., 'Send email from this installation')]"
                                 "//input[@type='checkbox']").click()
        # The page is longer than a screen, so the one that has to work is the
        # button that follows the form down, not the one in the header.
        saves = [b for b in d.find_elements(By.XPATH, "//main//button")
                 if b.text.strip() == "Save"]
        check("Save stays reachable at the bottom of a long page", len(saves) >= 2, True)
        saves[-1].click()
        drv.wait_text(d, "Connected", timeout=20)
        drv.shot(d, "admin-mail-settings")

        # The password goes in once and never comes back out.
        d.get(f"{drv.BASE}/admin/settings/mail")
        drv.wait_text(d, "Send a test", timeout=20)
        body = d.find_element(By.TAG_NAME, "main").text
        check("the choice is remembered", "smtp.gmail.com" in body, True)
        check("the saved password is nowhere in the page", SECRET in d.page_source, False)
        check("its field comes back empty", field("App password").get_attribute("value"), "")
        check("with the form saying so", "Leave blank to keep it" in body, True)
        check("and an explicit way to remove it", "Remove the saved password" in body, True)

        # A password belongs to the provider it was made for.
        next(b for b in d.find_elements(By.XPATH, "//main//button")
             if b.text.startswith("Amazon SES")).click()
        time.sleep(0.4)
        body = d.find_element(By.TAG_NAME, "main").text
        check("moving to another provider says the old password goes with it",
              "belonged to Gmail" in body, True)
        check("and the server address becomes editable, because SES is per region",
              field("Server address").get_attribute("value").startswith("email-smtp."), True)

    finally:
        # Leave email off: nobody using this install afterwards should find a
        # half-configured server pointed at example.com.
        try:
            a.put("/admin/settings/mail", json={
                "enabled": False, "provider": "custom", "host": "", "port": 587,
                "security": "starttls", "username": "", "from_email": "",
                "from_name": "", "reply_to": "", "site_url": "", "clear_password": True})
        except Exception:
            pass
        d.quit()
    a.close()
    cand.close()


if __name__ == "__main__":
    sys.exit(run(main))
