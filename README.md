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
| Short answer | Normalised comparison against accepted answers |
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
half the configured threshold.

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
preview of the rendered markdown, and a list of what is still missing before it
can be saved.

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

**Overrides are append-only.** Changing a score writes a new review row holding
the previous score, the new score, the reviewer and the reason. The automatic
score is never overwritten, so you can always see what the machine decided.

## Verified

496 checks across seventeen suites, run against the live stack:

| Suite | Checks | Covers |
|---|---|---|
| `test_auth_rbac` | 19 | registration, login, RBAC, CSRF, privilege escalation, session revocation |
| `test_exam_flow` | 65 | authoring validation, scheduling, attempts, navigation states, autosave, evaluation, withheld results, feedback |
| `test_execution` | 20 | running code, timeouts, containment, per-attempt authorization |
| `test_languages` | 28 | all four runtimes run, grade and stay contained |
| `test_language_choice` | 18 | one question answered in any language, and the restriction enforced server-side |
| `test_review_queue` | 25 | only free-text answers queue; bulk decisions and audit |
| `test_practical` | 22 | sandbox isolation, per-candidate flags, the terminal proxy, network lockdown |
| `test_admin_ops` | 45 | monitoring, review, manual override, audit trail, results, export |
| `test_registration` | 25 | codes, opening registration, the admin overview, hints |
| `test_pooling` | 29 | drawing a random subset per candidate, and refusing to promise more than the exam holds |
| `test_records` | 28 | question levels, deleting an exam or one candidate's record, and what that destroys |
| `test_public_flow` | 41 | code-driven registration, issued credentials, acknowledgement, countdown |
| `test_timer` | 10 | clock authority, window capping, auto-expiry |
| `tests/ui/test_ui` | 40 | registration, the coding workspace and the whole exam, in a real Chromium |
| `tests/ui/test_admin_ui` | 27 | the guided question builder and the review queue |
| `tests/ui/test_public_ui` | 22 | register with a code, sign in with the issued id, acknowledge, start |
| `tests/ui/test_lockout` | 19 | the lockout overlay, de-duplication, flagging |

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

## Documents

- **[SETUP.md](SETUP.md)** — installing, running, seeding, troubleshooting
- [ARCHITECTURE.md](ARCHITECTURE.md) — how the parts fit, the data model, the isolation model
