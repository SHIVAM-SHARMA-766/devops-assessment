# DevOps Fresher Assessment Platform

Internal hiring assessment platform. Multiple-choice and short-answer questions,
hands-on Linux tasks in a real browser terminal, and programming questions whose
code actually runs against test cases — all scored automatically, with human
override where it matters.

Every component is free and open source.

**[SETUP.md](SETUP.md) is the step-by-step guide.** Start there.

## What it does

**Administrators** build a reusable question bank across the DevOps syllabus,
compose exams from it with sections and scheduling, assign candidates, watch the
exam live, review every submitted answer, override any score with a recorded
reason, and export results.

**Candidates** never create an account. They open the registration page, enter
the **exam code** they were sent with their name, email and a password they
choose. Signing in takes all three — email, exam code, password — and lands them
straight on the instructions page for that exam. They tick to acknowledge the
rules, and Start appears, or a countdown if the exam has not opened yet.

## Question types

| Type | How it is scored |
|---|---|
| MCQ | One correct option |
| MSQ | Set comparison, all-or-nothing or partial credit |
| Short answer | Normalised comparison against accepted answers: plain text, a regex pattern, or a number within a tolerance |
| Practical | A per-candidate flag planted in an isolated Linux container |
| — | Question text is Markdown: headings, fenced code, lists, bold, inline code. Each question carries tags, a level (basic, medium, advanced) and an optional hint. |
| Programming | The **candidate** picks Python, JavaScript, Java or Bash; the same test cases judge all of them |

## The parts that matter

**The clock belongs to the server.** `expires_at` is written once when the
attempt starts. Refreshing, reopening in a new browser or clearing storage
changes nothing, and a sweeper closes and grades attempts whose time has run out.

**Per-candidate flags.** A practical answer is
`HMAC(FLAG_SECRET, "attempt:question")`, so two candidates solving the same task
submit different strings. A leaked flag scores nothing and identifies whose
attempt it came from. The flag is never stored and never sent to the browser.

**Candidate code never runs on the application server.** The API has no Docker
access at all. It writes a job row; a separate worker owns the Docker socket and
runs the code in a throwaway container with no network, a read-only root
filesystem, an unprivileged user, every capability dropped, and memory, CPU, PID
and wall-clock limits.

**Terminals are proxied, not exposed.** A lab container publishes no host port.
The only route in is an authenticated WebSocket through the API, which checks
that the attempt belongs to the person asking and is still running.

**Leaving the exam blanks it.** Switching tab, losing window focus or exiting
fullscreen covers the whole screen with a lockout carrying a single button back.
The paper is not readable behind it, and the clock keeps running underneath — it
is a deterrent, not a pause. One alt-tab fires two browser events milliseconds
apart, so they are de-duplicated; counting both would flag an honest candidate at
half the configured threshold. Losing focus is held for 2.5 seconds first, and the
shortcuts that open a browser panel — F12, Ctrl+Shift+I/J/C, Ctrl+U/P/S — are
swallowed with a quiet note, along with every other Ctrl / Cmd / Alt combination
and the right-click menu — only editing keys inside an answer box still work.
Opening the console is not walking away, so it is not counted; instead the exam
is covered for as long as developer tools are open, which is what they would be
opened for.

**Theory and practical never interleave.** The paper is always ordered theory
first, then practical, whatever order the questions were added in and however
they shuffle. The question palette is split into Part A and Part B so a candidate
can see at a glance what is left of each.

**A programming question is a problem, not a language.** Test cases compare what
a program prints, so the same question is satisfiable in any runtime — the
candidate picks. Drafts are kept per language, so trying an idea in Python,
switching to Java and coming back does not lose the Python. An author can still
restrict the list where the question is genuinely about one language, and that
restriction is enforced on the request, not just in the dropdown.

**Coding questions get their own workspace.** Problem on the left, editor and
console on the right, with a draggable split — the layout every
competitive-programming site uses, because reading a spec while writing code
should not mean scrolling. Each coding question ships with visible example tests
the candidate can run themselves before submitting, plus hidden tests that only
run on submit.

**An exam owns its candidates.** There is no global candidate directory in the
admin console: a candidate exists in the context of an exam they registered for,
and a flat list of everyone who ever sat anything is a phone book, not an
operational view. Registrations, progress and results live on the exam page.

**Records can be deleted, and the console says what that costs.** Deleting an
exam shows how many registrations and attempts go with it before asking, and is
refused outright while someone is still sitting it. One candidate's record can be
removed on its own, leaving their account intact so they can be asked to sit it
again.

**Only free-text answers are queued for review.** A multiple choice either
matched the correct option or it did not; code either passed the test cases or it
did not. Queueing those trains a reviewer to click through everything, which is
how the one answer that mattered gets missed. Short answers that did not match
exactly are grouped by question so twenty of them can be judged in one consistent
pass, and any answer can still be overridden on request.

**Questions are built type-first.** The builder asks what kind of question this
is, then shows only the fields that type needs, with defaults already set, a live
preview of the question as the candidate will meet it, and a checklist down the
side saying which sections are finished and what each unfinished one still needs.

**A question can be saved before it is finished.** Save draft keeps whatever has
been written; drafts are visible in the bank and excluded from every exam picker,
and adding one to an exam is refused by name. Add to bank is the deliberate step,
and it is blocked until the checklist is clear.

**A programming question proves itself.** It carries a reference solution, and one
button runs it against every test — hidden ones included — reporting per test what
was expected and what the solution actually printed. That is the cheapest way to
catch a wrong expected output or a limit too tight for the language, instead of
finding out through a candidate's unexplained zero. Time and memory limits, a
per-language time multiplier, and how output is compared — trailing whitespace
ignored, exact, token by token, numeric within 1e-6, or a custom Python checker —
are all the author's to set.

**Candidates are never shown a score.** Submitting produces a receipt — what was
answered, how long it took, what happens next — and an optional feedback form.
Marks exist only on the admin side unless an exam explicitly publishes them,
which is off by default.

**The bank is organised by tags, not by a fixed module list.** Any enumeration an
admin picks on day one is outgrown, and a question is usually about more than one
thing. Tags are normalised and de-duplicated on save, and the editor suggests the
tags already in use — free-form tags are only useful if people converge on the
same words, and a plain text box guarantees they will not.

**An exam can hold more questions than it serves.** Put sixty multiple-choice
questions on an exam, set the pool to forty, and each candidate is drawn a
different random forty. The draw is seeded per attempt, so a refresh does not
re-draw it. Promising more than the exam holds is refused when the pool is set and
again at publish, naming the type and the gap.

**Every exam gets a unique code when it is created.** The server allocates it, not
an admin typing one — a person choosing codes eventually reuses last year's. It is
unique across every exam, in the application and as a database constraint, and it
is what a candidate types to register and again to sign in.

**Registration happens before there is a login.** `POST /public/register` takes a
name, email, exam code and a password the candidate picks. A wrong code, a closed
exam and an unpublished one all return the same message, so the form cannot be
used to discover which codes exist. There is no open account-creation endpoint at
all: a candidate account only comes into existence through a valid exam code.

**Passwords belong to a registration, not to an account.** Someone sitting two
exams has two registrations and two passwords, so one leaking does not open the
other — and a second registration can never reset the first, which would be an
unauthenticated password reset for anyone who knows an email and a public code.

**Candidate sessions are scoped to one exam.** The exam code decides which exam
the session is for, and it is carried in the token.

**The rules are a precondition, not a page.** Starting an attempt is refused by
the API until the candidate has acknowledged the instructions, so the checkbox
means something even if someone drives the API directly.

**Exports count who did not sit it.** The candidates CSV starts from everyone
registered, not from everyone who attempted, so a no-show is a row saying
`Not attempted` with the score left blank rather than zero — "answered
everything wrong" and "never turned up" are different facts about a person. The
registration form's answers become columns beside the result, so a roll number
sorts next to a score.

**The suites refuse to run where real candidates are.** They create and then
delete data by id watermark, which would take a registration made while they ran
with it. Anyone registered on a live exam stops them dead.

**An exam can be invigilated live, and nothing is recorded.** Per exam, tick
camera, microphone, screen, or any mix: the candidate is asked for them once, in
a gate that names exactly what it wants and says the word — no video, no sound
and no picture of their screen is saved anywhere. An invigilator opens a live
view of one candidate from the monitor and sees their face and every one of
their displays as it happens, each tile labelled and expandable to full size.
There is no recorder in the codebase and nothing to delete afterwards: the media
goes browser to browser over WebRTC and the server only carries the handshake.
A share has to be a whole screen — a single window is refused, because the rest
of that screen is where the answers would be — and a machine with two displays
is asked for both. What is kept is a note rather than a picture: that a camera
stopped, that an invigilator started watching, on the same timeline as every
other event of the sitting.

**The candidate agrees to it, and is not told when it is happening.** They
cannot start until they have allowed what the exam asks for, and the strip above
the paper says what can be viewed live for as long as they are sitting it. It
never says that somebody is looking right now. A light that did would tell a
candidate exactly when it is safe not to be watched, which is the opposite of
what invigilation is for; consent is asked for in plain words up front, which is
the part that has to be honest.

**A broken webcam does not end somebody's exam.** An exam that demands a camera
would otherwise turn away the candidate whose laptop has none, with nobody to
appeal to — which protects no one. So the permission screen has a way through
that is a person: they say what they cannot share, the invigilator sees them at
the top of the monitor with a banner, and decides. The exemption is recorded
against that one sitting, so an appeal can see this candidate sat without a
camera and who allowed it; everybody else on the same exam is still asked.

**The invigilator can talk to one candidate without stopping the room.** From
the monitor, with no live view open: a message appears in the candidate's strip
without taking them out of the paper, and they can reply. Messages are kept, so
one sent while a laptop is asleep still arrives and a reload does not lose the
conversation — the only thing invigilation stores, and the reason is that "the
invigilator told me to carry on" is what an appeal turns on. Unread replies and
anybody stuck at the permission screen are counted on the monitor and sorted to
the top. A call is offered by the invigilator and the candidate accepts or
refuses it; a candidate cannot ring out, which is enforced on the server rather
than by hiding a button.

**An invigilator can give someone their exam back.** More time on an attempt
that is running, or reopening one that expired or was closed by the violation
policy — with the violation count cleared so it does not close again on the next
blur, the answers already given kept, and both the reason and the act recorded on
the attempt's timeline and in the audit log.

**Connecting email is picking a provider.** Gmail, Microsoft 365, Zoho, Resend,
Brevo, SendGrid, Mailgun, Amazon SES or your own server: choose one on the Email
page and the host, port and encryption are filled in, with the two or three
steps to get a password and a link to the page that makes one. Nothing about
mail is in the environment or in the image, so a fork of this repository is set
up by whoever runs it, in about a minute, without a deploy. The password is
encrypted at rest and never sent back to the browser, a test send proves it
works before an exam depends on it, registrations are emailed in the background
so a slow mail server delays nobody, and every message is logged as sent, failed
or skipped with the reason.

**The author's preview is the candidate's payload — the same code, not the same
intention.** The question builder does not draw its own picture of the question;
it posts the body Save would post and renders what the server returns from the
candidate's own serializer. Three fields had previously been authored, shown in
the preview and never sent, most expensively a code snippet, which made "what
does this print?" unanswerable for everyone who got it. A preview written twice
is a promise nobody is keeping, so there is one of it.

**A field's label is tied to the field.** It used to sit next to it looking like
a label, which reads correctly and announces as nothing — a screen reader says
"edit text, blank" for a field whose visible label is a paragraph a few pixels
above it. Most fields carry a placeholder, which hid it everywhere except the two
password boxes. The browser suite checks this now, along with keyboard order,
focus visibility, phone layout and console errors.

**Setting an exam up asks only for decisions somebody actually makes.** There
used to be a "Structure" step whose three cards were read-only and whose own
text said the choice was made on the next step — a step of the wizard that could
not be completed, only passed through. What it showed now sits beside the rows
that decide it. Times say which time zone they are on, because a
`datetime-local` field shows no zone at all. The Rules step no longer arrives
pre-ticked, since a green tick on a page nobody has opened claims a decision was
made. The pre-publish checklist used to assert "violation limits are in order"
unconditionally; it now catches warn-at-5-flag-at-2 and says what would happen,
says whether the exam is invigilated and warns when the site is not on HTTPS —
browsers refuse a camera on an insecure page — and offers to open the paper as a
candidate would be served it, which was previously only reachable from a list
two pages back.

**The list is built to be scanned and the editor to be typed in.** A bank row
is one line — thirteen on a screen rather than seven — with a sticky header and
`j`/`k` to move. The editor asks for the title first rather than the code it
generates for you, folds the optional fields away so the answer is not a screen
and a half down, and gives the question text a toolbar.

**An author can sit the exam.** From the editor for one question, or from an
exam for the whole paper: the real clock running down, the palette filling in,
mark for review, submit. It fills the browser window rather than taking the
screen, and says at the top that nothing in it is recorded.

**A question can have a picture in it.** Screenshots, diagrams and command
output go into the question text and reach the candidate. Only images this
installation serves — nothing an author writes can send a candidate's browser
somewhere else.

**The bank says it already has this question while you are writing it**, rather
than in a report afterwards. Writing the next one keeps the type, subject, tags
and marks and clears the rest, and the editor points out the tells of a question
written in a hurry without blocking the save.

**A question can be read beside the list, and a paper can be read whole.**
Clicking a question opens it in a panel next to the bank — what the candidate is
sent, with the answer key kept separate — instead of a page away. An exam has a
preview that draws the paper the way a candidate's would be drawn and shows it in
the browser window, with the palette, so the shape of the paper is visible before
anybody sits it. Where an exam draws from rows, it says so and will show another
candidate's draw.

**The bank has subjects as well as tags.** A tag says what a question covers;
a subject says which body of knowledge it belongs to, and it names the question's
code. They were one axis until a bank of 38 questions had 26 tags at three levels
of abstraction and a code taken from whichever one was typed first. Subjects are
rows an admin manages, not a list in the code — the same reason fixed modules
were dropped.

**A question can be retired without destroying the record.** Archiving existed in
the data, in the filter and in the counts, and nothing could set it, so the only
way to remove a question was a delete that took it off every exam it had been on.
Archived questions leave the pickers and stay on the papers.

**Bulk edits, because the alternative is nobody doing it.** File, tag, untag,
archive or restore any number of questions at once. Tags can be renamed
everywhere, and renaming onto an existing tag merges the two.

**The bank tells you what it is missing and what it has twice.** Coverage as
subject against type and level, so the next question to write is whichever cell
is empty. Possible duplicates, because nothing stopped the same question being
added in different words. And the level an author declared held against the one
candidates' success rate implies.

**Copying an exam copies the paper, not the sitting.** The settings, sections,
blueprint and shortlist come across; the candidates, attempts, results and
registration code do not, and the copy is a draft with registration closed. The
window is not inherited either — a copy carrying last month's dates would be a
paper that closed before anyone opened it.

**A question everybody gets wrong is usually a broken question.** The
performance page says how many got each question right and whether the
candidates who did well on the paper did better on it than the ones who did
badly. Below eight answers it reports the numbers and says they are not enough
to judge; where everybody scored the same it says there is nothing to compare
rather than showing a number that looks like a measurement.

**Every request has an id, and the log lines are JSON.** The id travels with the
request, goes into every line it produces — including the worker's — and comes
back as `X-Request-ID`, so an error somebody reports can be searched for instead
of described. The signed-in candidate is on the line too.

**A submission is built once, not once per test case.** Grading ran a container
per test, so Java paid for `javac` again on every one — four seconds a case, none
of it the candidate's code. It builds once and runs every case in the same
container now: five Java cases went from 11.7 seconds to 3.6. The cases are kept
apart inside it — read-only build, a fresh working directory each time, and a
runaway killed with its whole process group.

**The schema is migrated, not patched.** Alembic runs at startup under an
advisory lock. A database that predates migrations is brought level and stamped
rather than rebuilt, `/health` says which revision it is on, and a test holds the
models and the migrations to each other — the failure it catches is a model
changed and the migration forgotten, which works on the machine where the table
was created and nowhere else.

**Rate limits are per account, not per address.** A hall of two hundred
candidates is one public address; counting requests against it locks out the
room rather than an attacker. Ten failed logins on one email in a minute is the
limit that matters, and it stays on. The per-IP limits ship blank and can be
switched on by anyone exposing this to the open internet.

**Overrides are append-only.** Changing a score writes a new review row holding
the previous score, the new score, the reviewer and the reason. The automatic
score is never overwritten, so you can always see what the machine decided.

## Verified

1,276 checks across thirty-three suites, run against the live stack on every push:

| Suite | Checks | Covers |
|---|---|---|
| `test_auth_rbac` | 40 | registration, login, RBAC, CSRF, privilege escalation, session revocation |
| `test_exam_flow` | 78 | authoring validation, scheduling, attempts, everything the author sets reaching the candidate and nothing secret with it, navigation states, autosave, evaluation, withheld results, feedback |
| `test_authoring` | 35 | answer patterns, penalties as a share, strict partial credit, codes allocated from the type and the first tag |
| `test_authoring_settings` | 40 | numbers with a tolerance, spacing that matters, drafts kept off papers, programming limits, comparison modes and marking |
| `test_blueprint` | 38 | rows, auto-fill, freshness, and the paper they produce |
| `test_execution` | 20 | running code, timeouts, containment, per-attempt authorization |
| `test_languages` | 28 | all four runtimes run, grade and stay contained |
| `test_language_choice` | 25 | one question answered in any language, the whole statement reaching the candidate, and the restriction enforced server-side |
| `test_review_queue` | 25 | only free-text answers queue; bulk decisions and audit |
| `test_practical` | 24 | sandbox isolation, per-candidate flags, the terminal proxy, network lockdown |
| `test_warm_pool` | 11 | a pre-warmed lab gives nothing away until it is claimed, then plants the right flag and hides it |
| `test_node_seam` | 6 | a lab names the node that holds it, and the terminal routes to it — local direct, another node via its edge, no edge refused |
| `test_admin_ops` | 76 | monitoring, review, manual override, audit trail, results, and a candidates CSV that counts who did not sit it |
| `test_forms` | 46 | registration forms, hostile uploads, the documents an interviewer reads, the spreadsheet export |
| `test_authoring_help` | 30 | similar questions found while writing, subject defaults, and pictures that only this installation serves |
| `test_bank` | 38 | subjects, bulk edits, archiving, tag merges, duplicates and coverage |
| `test_exam_reuse` | 36 | copying an exam without copying the sitting, and the numbers that say a question is broken |
| `test_migrations` | 20 | the schema is migrated, an old database is caught up rather than clobbered, and the models and migrations agree |
| `test_grading_batch` | 15 | one build per submission, cases kept apart inside the shared container, a hang that costs only its own time |
| `test_preview` | 48 | the author's preview and the candidate's payload are one thing: every type authored, served and compared |
| `test_mail` | 46 | mail settings an admin owns, a password that never comes back, a failed send recorded, and a registration email that really arrives |
| `test_registration` | 25 | codes, opening registration, the admin overview, hints |
| `test_pooling` | 29 | drawing a random subset per candidate, and refusing to promise more than the exam holds |
| `test_records` | 28 | question levels, deleting an exam or one candidate's record, and what that destroys |
| `test_public_flow` | 46 | code-driven registration, issued credentials, acknowledgement, countdown |
| `test_proctor` | 42 | who may open an attempt's channel, a candidate who cannot call, watch or excuse themselves, the relay between two workers, a conversation that survives nobody being connected, and that what is recorded is metadata rather than media |
| `test_timer` | 13 | clock authority, window capping, whether a latecomer gets the full duration, auto-expiry |
| `tests/ui/test_ui` | 44 | registration, the coding workspace and the whole exam, in a real Chromium |
| `tests/ui/test_admin_ui` | 168 | the exam wizard's basics, the blueprint table's layout, the tag rail, the guided question builder with its checklist, and the review queue |
| `tests/ui/test_public_ui` | 24 | register with a code, sign in with the issued id, acknowledge, start |
| `tests/ui/test_lockout` | 47 | the lockout overlay, de-duplication, blocked shortcuts and right click, full screen as a state, flagging |
| `tests/ui/test_proctor_ui` | 61 | two real browsers at once: the permission gate and what it promises, a camera track arriving over WebRTC, messages both ways, a call the candidate can refuse, a candidate with no webcam asking a person and being let in, and nothing anywhere saying when somebody is looking |
| `tests/ui/test_ux` | 24 | completing a form from the keyboard, what a screen reader is told, phone and tablet layout, honest errors, a quiet console |

```bash
./tests/run_all.sh                    # everything, including the browser suites
SKIP_UI=1 ./tests/run_all.sh          # skip the browser suites
KEEP_TEST_DATA=1 ./tests/run_all.sh   # leave the fixtures behind to inspect
```

The suites create exams, questions and candidates as they run. Rather than
marking each one, the runner notes the highest id that exists before it starts
and deletes anything above that afterwards — precise, and it cannot reach data
that was already there. It prints what was left behind, which should be nothing.

The containment checks are adversarial: they run code that tries to read
`/etc/shadow`, open a socket to the internet, write to the root filesystem and
reach the database, and assert that each one fails. The lockout suite asserts the
question is not reachable behind the overlay, not merely that an overlay exists.

## Running it in production

The defaults are a developer's laptop; a few profiles and knobs take it online
without changing how it behaves until you ask.

- **HTTPS at the edge** — `docker compose --profile edge up` runs Caddy with a
  free, auto-renewing Let's Encrypt certificate for your domain. This is also
  what lets the browser hand over the camera, microphone and screen for
  invigilation, which it only does over HTTPS.
- **A capacity knob with backpressure** — `SANDBOX_MAX_CONCURRENT` caps the lab
  containers a host runs at once; a full host queues the next candidate rather
  than falling over.
- **Instant labs** — `SANDBOX_WARM_POOL` keeps spare lab machines booted ahead of
  demand, so opening one is immediate instead of a wait, without ever exceeding
  the cap or weakening the flag isolation.
- **Monitoring** — a Prometheus `/metrics` endpoint, and
  `docker compose --profile monitoring up` for Prometheus plus a Grafana
  dashboard that shows who is sitting, labs running, the queue, and front-end
  errors.
- **Built to grow** — a lab records the node that holds it and the terminal
  routes by it, so a second worker host is a deployment step rather than a
  rewrite. See [docs/roadmap.md](docs/roadmap.md) and
  [docs/adr-0001](docs/adr-0001-horizontal-sandbox-workers.md).

## Stack

| Layer | Choice | Licence |
|---|---|---|
| API | FastAPI, SQLAlchemy 2, Pydantic | MIT / BSD |
| Database | PostgreSQL 16 | PostgreSQL |
| Cache & queue | Valkey 8 | BSD-3 |
| Frontend | React 18, Vite, Tailwind, xterm.js, CodeMirror 6 | MIT |
| Code runtimes | Python 3.12, Node 22, Temurin JDK 21, Debian Bash | PSF / MIT / GPL+CE |
| Sandbox | Docker, ttyd, Debian | Apache-2.0 / MIT |

Valkey rather than Redis on purpose: Redis 7.4+ ships under RSALv2/SSPLv1,
neither of which is OSI-approved.

## Scripts

Everything here is idempotent enough to re-run, and none of it is needed to use
the application — they exist so a bank, an exam or a record can be built the
same way twice.

| Script | What it does |
|---|---|
| `seed_syllabus.py` | 72 theory questions across eight modules: Linux, networking, Git, scripting, CI/CD, Docker, cloud, security |
| `seed_hands_on.py` | Three programming questions, two Linux labs and the fresher registration form. `--verify` runs each reference solution against its own tests; `--update` edits what is already there instead of adding it again |
| `seed_fresher_exam.py` | A 90-minute paper built from rows, so every candidate draws a different set. `--publish` makes it live with registration still closed |
| `export_answer_key.py` | The whole bank as one Markdown answer key — correct options, accepted answers, hidden tests, reference solutions. Write it outside the repository |
| `compensate_snippet_questions.py` | Awards full marks for questions whose snippet failed to reach candidates, to everyone who attempted them, through the audited review path. Reports only until `--apply` |
| `seed_basic_exam.py` | A smaller 60-minute paper with a fixed question list, for trying the flow end to end |
| `seed_demo.py` | A demonstration exam with candidates and attempts already in it |
| `lockdown_network.sh` | The sandbox bridge's firewall rules. Run once per host, before any candidate connects |
| `reset_data.sh` | Back to a clean slate. Refuses without `--yes` |

## Documents

- **[SETUP.md](SETUP.md)** — installing, running, seeding, troubleshooting
- [ARCHITECTURE.md](ARCHITECTURE.md) — how the parts fit, the data model, the isolation model
- [docs/roadmap.md](docs/roadmap.md) — the productization arc: what is done, what is deferred, and the known limitations
- [docs/adr-0001](docs/adr-0001-horizontal-sandbox-workers.md) — the decision record for scaling the sandbox workers across nodes
