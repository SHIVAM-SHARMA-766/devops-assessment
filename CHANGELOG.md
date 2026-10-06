# Changelog

What has been built, in the order it was built, and why. Entries are grouped by
what they change rather than by commit, because the reason for a change is
usually more useful than the diff.

For how the system fits together read [ARCHITECTURE.md](ARCHITECTURE.md); to run
it read [SETUP.md](SETUP.md).

---

## Where this stands

**Working and used in anger.** The platform has run a real hiring drive: a
question bank across eight DevOps modules, a 90-minute paper drawn per candidate
from blueprint rows, isolated Linux labs, four programming runtimes, live
invigilation, review, and exports. Nothing about that is a demonstration.

**Currently local.** It ran on an AWS EC2 instance (`m7i-flex.xlarge`, ap-south-1)
for the drive; that instance is stopped and the project now runs on one machine
through `docker compose`, on port 3000. Everything in this document applies to
either.

**Verified by 1,255 checks** across thirty-one suites that run against a live
stack — no mocks, real containers, real browsers. `bash tests/run_all.sh` runs
all of them and refuses to run at all if candidates are registered on a live exam
on that host.

Every push runs all of them in GitHub Actions, firewall rules included — which
makes CI stricter than a development machine, where the sandbox lockdown needs
root and is usually skipped.

**Known gaps**, in the order they are worth closing:

| | Why it matters |
| --- | --- |
| No HTTPS in the compose file | Cookies are `Secure` only if something else terminates TLS. Fine behind a proxy, wrong on its own. Deferred until this goes back on a VM. |
| No React error boundary | A render error is a blank white page, and mid-exam that is indistinguishable from the exam being over. |
| No automated backup | `pg_dump` is documented and manual. One command, nobody's job. Deferred until this goes back on a VM. |
| No load test | 200 candidates is a claim from arithmetic, not from a measurement. Deferred until this goes back on a VM. |
| Bulk import, a practice paper, question versioning | Deliberately not built. Each was considered and declined. |

---

## The platform

### Exams, questions and papers

- **Five question types**: multiple choice, multiple select, short answer,
  practical (a Linux lab) and programming. Each is scored by its own rules —
  set comparison for multiple select, normalised or pattern or numeric-with-
  tolerance comparison for short answers, a per-candidate flag for a lab, test
  cases for code.
- **A question does not name a language.** Test cases are stdin and expected
  stdout, so a programming question can be answered in Python, JavaScript, Java
  or Bash and the same cases judge all of them. An author can narrow the list,
  and is told that it narrows who can answer.
- **The paper is described by rows, not by a per-type count.** "Six basic Linux
  questions, four medium Docker" draws a different set for each candidate from
  the same bank, with freshness rules so a retaker does not see the same paper.
- **Tags rather than a fixed module list.** Any enumeration an admin picks on day
  one is outgrown; a question is usually about more than one thing. Question
  codes are generated from the type and the first tag — `MCQ-LNX-0007`.
- **Drafts.** Half a question can be saved and come back to. Drafts never appear
  in a paper.
- **A programming question proves itself.** It carries a reference solution, and
  one click runs it against its own tests — which catches a wrong expected
  output, a limit too tight for the language, or a test with no input, before a
  candidate meets it as an unexplained zero.

### Sitting the exam

- **The clock belongs to the server.** `expires_at` is written once when the
  attempt starts; the browser's timer is decoration and is corrected every
  twenty seconds.
- **Registration happens before there is a login**: name, email, phone, exam code
  and a password the candidate chooses. A wrong code, a closed exam and an
  unpublished one all return the same answer, so the form is not an oracle for
  which codes exist.
- **Passwords belong to a registration, not an account.** Two exams means two
  passwords, so registering for a second can never reset the first.
- **Leaving the exam blanks it.** Switching tab, losing focus or leaving full
  screen covers the paper and is recorded; the violation policy decides what
  happens next. Shortcuts and the context menu are blocked, and full screen is
  checked as a state rather than trusted from an event.
- **Candidates are never shown a score.** Submitting produces a receipt.

### Running a drive

- **Live monitoring** of who has started, where they are and what has been
  recorded against them.
- **Rescue.** An invigilator can give a candidate more time on a running attempt,
  or reopen one that expired or was closed by the violation policy — with the
  violation count cleared, the answers kept, and the reason in the audit log.
- **Review is scoped to free text** and groups identical answers into one
  decision. Overrides are append-only: the automatic score is never overwritten.
- **Exports** count who did not sit it. The candidates CSV starts from everyone
  registered, so a no-show is a row saying `Not attempted` with the score blank
  rather than zero.

---

## Isolation and safety

Every candidate container is treated as hostile: non-root, all capabilities
dropped, `no-new-privileges`, read-only root filesystem with small tmpfs mounts,
memory, CPU and PID limits, and an `internal` Docker network with no route off
the host. Terminals are proxied over an authenticated WebSocket; no lab publishes
a host port. Candidate code never runs on the application server — the API has no
Docker socket, only the worker does.

Practical answers are **per-candidate flags**, derived by HMAC from the attempt,
so one candidate's answer is worth nothing to another.

`scripts/lockdown_network.sh` writes the firewall rules for the sandbox bridge.
It asserts `br_netfilter` is loaded and persists it, because without it the
DOCKER-USER rules are silently ignored and the isolation is theatre.

---

## What changed most recently

### A way through for the candidate whose camera will not open

An exam that demands a camera and has no answer for somebody whose laptop has
none is not a stricter exam, it is one that fails shut — and it fails on the
person least able to do anything about it, at the worst possible moment. The
permission screen now has a way through, and the thing on the other end is a
person: the candidate says what they cannot share, the invigilator sees them at
the top of the monitor behind a banner, and decides. What is allowed is recorded
against that one sitting, so an appeal can see this candidate sat without a
camera and who allowed it. Everybody else on the same exam is still asked.

The decision belongs to the invigilator and the server enforces that: a
candidate's attempt to excuse themselves is dropped on the socket and refused
over HTTP, alongside the existing rule that they cannot start a call or ask to
be watched.

### The candidate is no longer told when somebody is looking

The first cut put a live indicator in the strip — "an invigilator is watching
your camera right now" — on the grounds that being watched without being told is
surveillance rather than invigilation. That reasoning was half right, and the
half it got wrong matters more: consent is what makes it honest, and consent is
taken up front, in plain words, before the exam will open. A live indicator adds
nothing to it and subtracts from the invigilation, because it tells a candidate
exactly when it is safe not to be watched.

So the strip says what can be viewed live for as long as they are sitting, and
never says that it is being viewed now. One limit is stated in ARCHITECTURE.md
rather than pretended away: the handshake is peer to peer, so the candidate's
browser has to act when a view opens and somebody reading their own network
traffic could infer it.

### Messages that survive the other side being away

Invigilator and candidate could already type at each other, but only through a
socket and only while the live view was open — so a message sent to a sleeping
laptop vanished, a reload lost the conversation, and saying "ten minutes left"
meant opening a video panel first. Messages are now kept, which makes them the
only thing invigilation stores; the exception is the point, because they are
text somebody chose to type rather than a picture taken of them while they
worked, and "the invigilator told me to carry on" is the first thing an appeal
asks about.

The invigilator's side moved out of the live view into a drawer on the monitor,
with unread counts and anybody stuck at the permission screen sorted to the top.
The live view embeds the same component against the same stored thread.

Building this found a real bug in the first cut: `media-ready` fires the instant
permission is granted, which can be a moment before the socket has connected.
The send was dropped, the "already announced" flag was set anyway, and the event
simply never existed. Facts about the sitting now wait in a small outbox.

### Setting an exam up asks only for real decisions

A review of the creation flow found a step that could not be completed. The
"Structure" step was three read-only cards whose own text said the choice was
made on the next step, so it has gone and what it showed sits beside the rows
that decide it. The Rules step no longer arrives pre-ticked — a green tick on a
page nobody has opened claims a decision was made. The first step no longer
offers a disabled back button labelled with the step you are standing on. Times
say which time zone they are on, because a `datetime-local` field shows none.
The Basics form had a 1050px card for 500px of fields, and the empty half now
explains what each number does to the person sitting the exam.

The pre-publish checklist asserted "violation limits are in order"
unconditionally, which told the author nothing: warn at five and flag at two
sailed through it. It now catches that and says what would happen, says whether
the exam is invigilated and warns when the site is not on HTTPS, and offers to
open the paper as a candidate would be served it — which was previously only
reachable from a list two pages back.

### Watching a live exam, without recording anybody

An exam can now ask for a candidate's camera, microphone and screens, and an
invigilator can open a live view of one candidate from the monitor while they
are sitting it. Every display, each tile labelled and expandable to full size,
and a share has to be a whole screen — a window is refused, because the rest of
that screen is where the answers would be.

**Nothing is recorded.** There is no `MediaRecorder` in the codebase, no upload
endpoint and no column that holds a frame: the media goes browser to browser
over WebRTC and the server carries only the handshake. That is the point rather
than a shortcut. A recording is a file of somebody's face that then has to be
stored, protected, retained for exactly as long as a policy says and destroyed
on time; live viewing answers "is somebody else in the room?" without taking on
a duty of care over a hundred people's bedrooms. What is written down is
metadata on the attempt's existing timeline — that the candidate allowed it,
that a camera stopped, that an invigilator started and stopped watching.

The candidate is asked once, by a gate that names exactly what it wants and says
in those words that nothing is kept, and is then told for the rest of the exam
what is on and whenever somebody is actually looking. Opening the panel is what
sends that notice, which is the difference between invigilation and
surveillance.

The invigilator can also message one candidate — it appears in their strip
without taking them out of the paper — and offer a call, which the candidate
accepts or refuses. A candidate cannot ring out: that was asked for, and the
server drops a candidate's `call-offer` rather than the client hiding a button.

Three smaller things fell out of building it. The relay goes through Valkey
pub/sub, not a dictionary, because uvicorn runs two workers and a candidate on
one with an invigilator on the other would have been an intermittently blank
screen rather than an error. The permissions header had to change: the app sent
`camera=(), microphone=()`, which is correct hardening for software that does
not use a camera and silently forbade the feature in the document that now does.
And the candidate's strip said "your camera and screen" whatever the exam had
asked for, which tells somebody something untrue about their own machine; it is
built from the exam's own switches now, and the browser suite asserts it.

### One serializer for what a candidate sees

The admin console used to draw its own preview from the authoring form, so there
were two answers to "what does the candidate get" and nothing keeping them
honest. Three fields had been authored, shown in the preview and never sent —
most expensively a code snippet, which made "what does this print?" unanswerable
for everyone who got that question.

They are one function now (`services/candidate_view.py`). The preview posts the
same body the Save button posts, the server runs the candidate's own serializer
over it, and the console renders what comes back. The browser normalises the form
into a request body in one shared place as well, because "the form" and "what is
saved" were a second pair of things that could disagree. `test_preview` authors a
question of every type, serves them to a real candidate and asserts the two are
the same object.

### Email, set up by an administrator rather than an engineer

Nothing about mail is in the environment or the image. Pick a provider — Gmail,
Microsoft 365, Zoho, Resend, Brevo, SendGrid, Mailgun, Amazon SES or your own
server — and the host, port and encryption are filled in, with the two or three
steps that provider needs and a link to where its password is made. The password
is encrypted at rest and never sent back to the browser, a test send proves it
works before an exam depends on it, and every message is logged as sent, failed
or skipped with the reason.

These are presets rather than "Sign in with Google" because OAuth would need
every installation to register its own client and keep a client secret, which
cannot be in a public repository.

### Rate limits per account, not per address

An exam hall of two hundred candidates is one public address. A limit counting
that address cannot tell a room from an attacker, and would lock out the room
mid-exam. Ten failed logins on one email in a minute is the limit that matters,
and it stays on; the per-IP limits ship blank and can be switched on by anyone
exposing this to the open internet.

### A submission is built once, not once per test case

Grading started a container per test case, so Java ran `javac` again on every
one — about four seconds a case, none of it the candidate's code. It builds once
and runs every case in the same container now: five Java cases went from 11.7
seconds to 3.6 on the development machine.

The cases sharing a container had to be thought about: `/code` is made read-only
once the build is done, each case gets an empty working directory of its own, the
inputs are unset from the environment before any candidate code runs, `timeout`
signals the whole process group, and each case's result is tagged with a value
the submission cannot guess so nothing it prints can be mistaken for the harness
talking.

### The schema is migrated, not patched

The schema used to be a list of `ALTER TABLE ... IF NOT EXISTS` replayed on every
boot, which said in its own comment that it was a stopgap. It could add a column
and nothing else.

Alembic owns it now. A database from before migrations is brought level by that
old list once, stamped at the baseline, and is an ordinary migrated database from
then on. Comparing the models with the deployed database for the first time found
three things nobody had seen:

- `exam_questions.row_id` had no foreign key, so deleting a blueprint row left
  exam questions pointing at nothing;
- `exams.form_id` likewise, so deleting a registration form left exams referring
  to one that was gone;
- the gin index on `questions.tags` existed only where the old list had run, so a
  fresh installation filtered the bank by reading every question in it.

`0002_reconcile` fixes all three and converges the two shapes the same column had
ended up with on different installations. `/health` reports the revision the
database is on, and `test_migrations` holds the models and the migrations to each
other — the failure it catches is a model changed and the migration forgotten,
which works on the machine where the table was created and nowhere else.

### A bank you can still use at five thousand questions

Subjects, as a second axis above tags. The bank held 38 questions and 26 tags,
sitting at three levels of abstraction — subjects beside topics beside single
commands — with nothing in the data telling them apart, and the question's code
came from whichever tag the author typed first. Subjects are rows an admin
manages, nullable on existing questions, and they name the code.

Then the things a bank needs once nobody can read all of it: bulk edits, tag
renames that merge, tags that can widen a search instead of only narrowing it,
duplicate detection, a coverage grid that shows which cells are empty, and the
declared level held against what candidates actually did.

Archiving turned out to be a feature that did not exist. `is_active` was in the
model, in the browse filter and in the facet count, and nothing in the whole
application ever set it — so the only way to retire a question was a delete that
also took it off every exam it had been on.

And the browse endpoint, which read every question in the bank into Python on
every request, with the options and test cases eagerly loaded and never used, to
return fifty rows. In the database now: 109ms to 10ms for a page, 181ms to 13ms
for a keystroke, measured at 1,238 questions. The search box is debounced too,
which it was not.

### A hidden table header that scrolled the whole page

Chasing why the bank scrolled sideways led to `<th className="th sr-only">`.
`sr-only` positions absolutely, so inside a table that scrolls horizontally the
cell escaped the clipping and widened the document — a page moving because of a
cell nobody can see. It is an `aria-label` on an empty header now, in all five
tables that had it, and the browser suite checks the page does not scroll
sideways at four widths.

### Copying an exam, and finding the broken questions

Running the same assessment for the next batch was twenty minutes of clicking
and one forgotten toggle away from a paper that was not the one that had been
agreed. `Duplicate` on the exams list copies the settings, sections, blueprint
and shortlist into a new draft with its own code and nobody in it. It is safe to
press on a live exam.

And the second thing you want the second time round: which questions were
actually broken. The performance page ranks every question by how many got it
right and by whether the candidates who did well on the paper did better on it —
the number that separates hard from broken, because on a broken question
everybody guesses and the strong and weak groups look the same. It refuses to
judge below eight answers, and refuses to report a separation where everybody
scored the same.

### An id on every request, and JSON logs

"What happened to this candidate at 10:42" used to mean reading uvicorn's access
log, which says a path and a status and nothing about who, and correlating it by
hand with the worker's log, which says a job id and nothing about which request
created it.

Every request now gets an id that travels with it, goes into every line it
produces, and comes back as `X-Request-ID`. The signed-in user is on the line
too, and the worker tags its own lines with the job. Output is one JSON object
per line on stdout.

### Security headers that are actually sent

Adding a Content-Security-Policy found that the page had been served with **no
security headers at all** — not the CSP, not `nosniff`, not the frame refusal.
nginx's `add_header` in a `location` replaces everything inherited from the
server block rather than adding to it, and the page's location set
`Cache-Control`. They live in an include file now that every location pulls in,
and a test asserts the page carries them.

### Every suite runs on every push

A GitHub Actions workflow brings the whole stack up — Postgres, Valkey, the
sandbox images, the firewall rules — and runs all twenty-seven suites, browser
ones included. Screenshots and stack logs are kept when it fails. They were run
by hand until now, which works exactly as long as somebody remembers.

### The same commit produces the same bundle

The frontend image built with `npm install` and no lockfile, so a transitive
dependency publishing a new version changed what an exam was served from and
nobody would have known which build a given drive actually ran. The lockfile is
in the repository now and the image builds with `npm ci`. The backend was already
pinned.

### Labels a screen reader can hear

Every field's label sat next to the input rather than being tied to it: correct
to read, silent to announce. A placeholder hid it on most fields and there was
nothing at all on the two password boxes, which is the worst place for it — a
candidate registering for an exam, on a phone, with no way to ask anybody.

`Field` now generates an id, points the label at it, and ties the hint and the
error to it as well, so the reason a field was refused is read out with the field
instead of being a red line somebody has to go and find. The public pages gained
a `main` landmark at the same time.

A browser suite covers this class of thing now: completing a form from the
keyboard, where focus lands and whether it is visible, what a screen reader would
be told, the layout at phone and tablet widths, whether an error says anything in
words, and whether the console stays quiet.

### Fixes that came out of running a real exam

- **Snippets never reached candidates.** Compensated through the audited review
  path: full marks for that question to everyone who attempted it, right or
  wrong, since it was unanswerable as served. Nothing was overwritten — the
  original score is on the review row with the reason.
- **Full screen was checked on an event, not as a state**, so a browser that
  quietly left it was never noticed. It is polled now, and a browser that refuses
  full screen is covered rather than punished.
- **The blueprint table's Tags column collapsed to nothing** at some widths.
- **The SSH lab never said which host to connect to.**
- **The frontend was loading ten times more than it needed to**, which showed up
  as the environment page being slow.
- **Dark theme removed.** One theme, because two were two things to get right and
  an exam is not the place to discover the second one is wrong.

---

## Testing

Everything is checked against a running stack. There are no mocks: the database
is Postgres, the sandboxes are Docker containers, and the browser suites drive
real Chromium through Selenium.

| Kind | What it covers |
| --- | --- |
| API suites | authoring, scheduling, attempts, grading, review, exports, registration, forms, rate limits, mail, migrations, and what the candidate is served |
| Sandbox suites | isolation, per-candidate flags, the terminal proxy, network lockdown, and every language runtime |
| Browser suites (Selenium) | the whole exam in a real browser, the admin console, public registration, the lockout overlay, live invigilation in two browsers at once, and — separately — keyboard access, screen-reader labelling, phone and tablet layout, and console errors |

The suites create and delete their own data by id watermark, and refuse to run at
all if a live exam has candidates registered on that host, because a registration
made while they ran would be deleted with them.
