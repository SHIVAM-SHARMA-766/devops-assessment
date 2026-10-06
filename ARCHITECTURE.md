# Architecture

## 1. Shape

```
                    ┌──────────────┐
                    │   Browser    │
                    └──────┬───────┘
                           │ :3000  (the only published port in production)
                    ┌──────▼───────────────────────────┐
                    │ web — nginx                      │
                    │  serves the SPA                  │
                    │  proxies /api, upgrades websockets│
                    └──────┬───────────────────────────┘
                           │
                    ┌──────▼───────────────────────────┐
                    │ api — FastAPI                    │
                    │  auth, RBAC, exams, attempts     │
                    │  grading, terminal proxy         │
                    │  proctor signalling (no media)   │
                    │  NO DOCKER ACCESS                │
                    └───┬───────────┬──────────────┬───┘
                        │           │              │
                 ┌──────▼───┐  ┌────▼─────┐        │ ws proxy only
                 │ Postgres │  │  Valkey  │        │
                 │  state   │  │ sessions │        │
                 └──────────┘  │ limits   │        │
                               │ job queue│        │
                               │ proctor  │        │
                               │  relay   │        │
                               └────┬─────┘        │
                                    │ jobs         │
                    ┌───────────────▼──────────┐   │
                    │ worker                   │   │
                    │  owns the Docker socket  │   │
                    │  runs code, starts labs  │   │
                    │  sweeps expired attempts │   │
                    └───────────┬──────────────┘   │
                                │ creates          │
              ┌─────────────────▼──────────────────▼─────┐
              │ sandbox network (internal, firewalled)   │
              │   run-xxxx   throwaway, no network       │
              │   sbx-a-q    ttyd shell, no host port    │
              └──────────────────────────────────────────┘
```

The single most important line: **the API never executes candidate input**. It
writes a job row and pushes an id onto a queue. Only the worker has the Docker
socket. If the API is compromised through a request, it still cannot start a
container.

## 2. Data model

```
users ──┬─< exam_candidates >── exams ──┬─< exam_sections
        │                               ├─< exam_questions >── questions ──┬─< question_options
        └─< exam_attempts ──┬─< attempt_questions                          ├─< test_cases
                            ├─< candidate_answers ──< manual_reviews       └── question_environments
                            ├─< exam_events
                            ├─< execution_jobs ──< execution_results
                            └─< sandbox_sessions
audit_logs
```

Three choices worth explaining:

**`attempt_questions` freezes the paper.** Question order and option order are
computed once, at start, and stored. Computing them per request would reshuffle
the paper under a candidate who refreshes.

**`manual_reviews` is append-only.** An override writes a new row holding the
previous score, the new score, the reviewer and the reason. `candidate_answers`
keeps `auto_score` and `final_score` separately, so what the machine decided is
never lost.

**Test results live in `candidate_answers.detail`, not `payload`.** The payload
is what the candidate wrote and is echoed back to them on every page load.
Merging hidden-test outcomes into it would leak them.

## 3. The clock

`expires_at` is written once, server-side, when the attempt starts:

```
expires_at = started_at + duration
if exam.restrict_to_window: expires_at = min(expires_at, exam.ends_at)
```

`restrict_to_window` decides what a latecomer gets. On, which is the default, the
closing time is a hard ceiling: an attempt begun ten minutes before the window
closes gets ten minutes. Off, everyone gets the full duration even if that runs
past the closing time — fairer to whoever arrives late, at the cost of not knowing
when the last paper lands. It is set per exam in the wizard's basics, and the
field is locked once the exam is live.

Every write checks it. The browser ticks a local counter for smoothness and
re-reads `/candidate/attempts/{id}/time` every fifteen seconds; the local clock
is display only. A worker sweep expires and grades overdue attempts every ten
seconds, so an abandoned browser still produces a graded result.

## 4. Evaluation

| Type | Rule |
|---|---|
| MCQ | selected option is the correct one |
| MSQ | set equality, or `max(0, hits − misses) / |correct|` for partial credit |
| Short | text, pattern or number; whitespace and case folded unless the question says otherwise |
| Practical | constant-time compare against the recomputed per-candidate flag |
| Programming | weighted fraction of passing test cases, or all-or-nothing |

Everything runs server-side against data the candidate never receives: correct
option ids, accepted answers, the flag, hidden test cases.

A short answer is matched in one of three ways, per accepted answer. Text is
compared after normalising, a pattern must `fullmatch` the whole answer, and a
number is compared as a number within the author's tolerance — so 6, 6.0 and
0,006 are one answer, and 12.9 is right when the author allowed ±0.5. What
normalising does is also the author's: case and a trailing slash have been
optional for a while, and now so is collapsing whitespace, because on a question
about a config line's exact spacing the spacing is the answer.

Programming output is compared the way the question needs: trailing whitespace
ignored (the default), byte-exact, token by token, numerically within 1e-6, or by
an author-written Python checker that receives the input, expected and actual
paths and exits 0 for correct. The checker runs in the same locked-down sandbox
as candidate code — an admin-authored script is not more trusted, it is only
written earlier. Each language can carry a time multiplier, so the same problem
stays solvable in Java without making the Python limit generous enough to pass a
bad algorithm.

Programming is the exception to synchronous grading. On submit the attempt is
closed immediately and a grading job is queued per code answer; the worker runs
every test case, writes the outcome onto the answer, re-scores it and recomputes
the attempt total. The candidate's result page polls `grading_pending`. Making
someone wait for a dozen containers before their exam registers as submitted
would be worse than a progress indicator.

## 4a. Language runtimes

`app/core/languages.py` holds one entry per language: image, source filename,
shell command, memory ceiling, compile allowance and a default starter. The
worker reads it for the image and command; the API reads it to validate what a
candidate submitted and to hand the editor a starter. Adding a language is that
entry plus a Dockerfile.

It lives in one module rather than two because the worker's list and the API's
list have to agree, and two lists kept in step by hand agree right up until they
do not.

**A question does not name a language.** Test cases are stdin and expected
stdout, so any runtime can satisfy them. `allowed_languages` is empty by default,
meaning every supported one — storing the full list instead would freeze today's
set into the question and quietly exclude a language added next month. An author
can narrow it, and `languages_for()` resolves the question to its actual list.

The candidate's choice is checked against that list when they press Run and again
when the answer is graded. The dropdown is a convenience; the request is what
decides which container image starts.

Drafts are held per language in the answer payload, so switching languages does
not discard work. `code` mirrors the active draft, which is what grading reads.

Memory is per language because the numbers genuinely differ — a JVM will not
start in the 256 MB that is ample for a Python script.

Java compiles inside the sandbox, which is why its image carries a JDK and why
`/code` is a writable tmpfs: `javac` writes class files beside the source. The
rest of the filesystem stays read-only, the container still has no network, and
the containment suite runs a socket-opening probe in every runtime, not just one.

**A submission is built once, not once per test case.** Grading used to start a
container per case, which meant Java ran `javac` again on every one: about four
seconds a case, none of it the candidate's code, and half an hour across a drive
of two hundred. `sandbox.run_batch` now builds once and runs every case in the
same container — five Java cases went from 11.7s to 3.6s on the development
machine. Nothing about the isolation changes: it is the same hardened,
networkless, capability-less container, and the code inside it belongs to one
candidate either way.

What did have to be thought about is the cases sharing a container:

* `/code` is made read-only once the build is done, so one case cannot rewrite
  the source or the class files the next one runs;
* each case gets an empty working directory of its own, removed afterwards;
* the inputs arrive as environment variables which are copied into shell
  variables and unset before any candidate code runs, so they are not in the
  environment of the process being graded;
* `timeout` signals the whole process group, so nothing outlives the case that
  started it — which is why the two Alpine images now carry GNU coreutils;
* the harness tags each case's result with a value the candidate cannot guess
  and base64s the payload, so nothing a submission prints can be mistaken for
  the harness talking, and an `exact` comparison still turns on the exact bytes.

The time limit follows from that split: building gets its own allowance
(`compile_seconds`), and a case gets the question's limit plus `startup_seconds`
for the runtime to come up. A Java case is no longer given twenty seconds it does
not need in order to cover a `javac` that has already run.

## 4b. What gets queued for review

`REVIEWABLE_TYPES` is `{SHORT}`. An answer is queued when it is free text, did
not match an accepted answer, has not already been reviewed, and is not blank.

Everything else is graded against something exact — an option id, a flag, a set
of test cases — so there is no judgement to make. Queueing them anyway would mean
a reviewer paging through dozens of unambiguous answers, which is how the one
that needed attention gets waved through.

The queue groups by question rather than by candidate, because judging twenty
answers to the same question in one pass is both faster and more consistent than
re-deciding the same wording twenty times. `bulk-review` applies one decision to
a selection and writes a separate `ManualReview` row per answer, so the audit
trail stays per answer even when the decision was made once.

## 4c. Checking a question before anyone sits it

A programming question carries a reference solution, and `POST
/admin/questions/{id}/verify` queues it as an ordinary execution job — kind
`VERIFY`, no attempt attached — that runs it against every test, hidden ones
included, and returns each test's result with the expected and actual output.

This is the cheapest way to catch the three mistakes that otherwise surface as a
candidate's unexplained zero: an expected output that is wrong, a limit too tight
for the language the question will be answered in, and a test with no input. The
author sees hidden tests in full here, which is the one place that happens — they
wrote them.

A question can also be saved as a draft. Drafts are excluded from every picker:
`blueprint.matches` skips them, and adding one to an exam is refused by name. It
is the difference between "not finished" and "on someone's paper tomorrow".

## 4d. What the candidate is served

`services/candidate_view.question_payload` decides what a question looks like
from the other side, and it is the narrowest part of the whole application: a
field that is authored and stored is still invisible to the candidate unless it
is named here.

That has been got wrong three times. The programming statement's input and output
formats were authored and never sent, so candidates inferred the format from the
samples. The code snippet — the config file or command output a question is
*about* — was never sent, so "what does this print?" arrived with nothing to
read. A short answer's maximum length was enforced by the grader and never
mentioned, so a correct answer past the limit scored zero in silence.

Two rules come out of that:

* everything the author sets that the candidate needs is in the payload —
  body, snippet, marks, negative marks, tags, level, the statement's parts, the
  answer length limit, the languages with their starters, the sample tests;
* everything that decides the mark stays on the server — correct option ids,
  accepted answers, hidden tests, the explanation, and the hint text, which is
  fetched only when asked for and recorded when it is.

`test_exam_flow` asserts both directions on one question that sets every
candidate-visible field, because the cheapest place to catch the fourth instance
of this is a test rather than a candidate.

There is a deeper reason all three happened, and it is fixed rather than tested
around. The admin console drew its own preview from the authoring form, so there
were two answers to "what does the candidate see" and nothing keeping them
honest: the preview showed the snippet, the exam did not send it, and the author
had no way to tell. They are now one function. `POST /admin/questions/preview`
builds an unsaved `Question` from the same body the Save button posts, runs this
serializer over it and returns the result, and the console renders what comes
back; `GET /admin/questions/{id}/candidate-view` does the same for a question
already in the bank. The browser normalises the form into a request body in one
shared place too (`admin/questionBody.ts`), because "the form" and "what is
saved" were a second pair of things that could disagree.

So a field missing from the payload is now missing from the preview, in front of
the author, while they are writing the question. `test_preview` holds the two to
each other directly: it authors a question of every type, serves them to a real
candidate, and asserts the console's view and the attempt's payload are the same
object apart from where the question sits in that candidate's paper.

The preview response keeps the answer key in a separate `author` block — correct
option ids, accepted answers, hidden tests — so that what is the candidate's and
what is not stays visible at a glance and cannot be merged by accident.

## 5. Question pools

`Exam.pool_counts` maps a question type to how many of that type each candidate
is served, e.g. `{"mcq": 40}`. A type absent from the map serves every question of
that type on the exam.

`build_paper` draws the sample before ordering, using the same
`Random(attempt:exam)` seed as the shuffle, so the draw is stable for a candidate
across reloads and different between candidates. The bucket is sorted by id
before sampling, so the draw depends only on the seed and not on whatever order
Postgres returned the rows in — otherwise the same seed could produce different
papers on different runs.

`pool_shortfall` is checked twice: when the pool is set, and again at publish.
Once would be enough if questions could not be removed afterwards, but they can,
so an exam that was valid when configured can stop being valid later.

The saved pool omits types that serve everything. Writing "serve all" as an
explicit number would silently become a cap the moment someone adds another
question to the exam.

A pool drawn from questions worth different marks means candidates sit papers out
of different totals. Scoring is a percentage of each candidate's own maximum, so
results still compare, but the admin is told rather than left to find out.

## 5a. Paper ordering

`build_paper` buckets questions by `(group, section position, section)` where
group is theory (mcq, msq, short) or practical (practical, programming), and
shuffles only inside a bucket. Ordering is therefore a property of the builder,
not of how carefully an admin arranged sections — an admin who drops a coding
question into the theory section still gets a correctly ordered paper.

Each question carries its group to the client, which labels the header and splits
the palette into Part A and Part B.

## 5b. Results and feedback

`show_results_to_candidate` defaults to **false**. Submitting returns a receipt:
exam title, answered count, total, time taken. No score, percentage or verdict
appears in the payload at all, so there is nothing to find in devtools either.
Marks are reachable only through the admin API.

The candidate's only channel back is a rating and comment on the attempt, shown
to whoever reviews the submission. It exists because a candidate who sees no
score has no other way to tell you a question was broken.

## 5d. Rescuing a candidate

An exam is run by a person in a room, and rooms have laptops that die, wifi that
drops and browsers that will not go full screen. For a long time the only admin
actions on an attempt were reading it, overriding a score and exporting it — so
an invigilator could watch somebody lose their paper and do nothing.

Two overrides fix that, both audited and both written onto the attempt's own
event timeline, where whoever reads it afterwards sees them beside whatever went
wrong:

* `POST /admin/attempts/{id}/extend?minutes=N` adds time to an attempt that is
  still running. Added to what is left, not instead of it, because that is what
  somebody standing over a candidate's shoulder means by "five more minutes".
* `POST /admin/attempts/{id}/reinstate?minutes=N` reopens one that closed —
  expired, submitted by mistake, or terminated by a violation policy that turned
  out to be wrong — and gives it a fresh clock.

Reinstating **clears the violation count**. Without that, an attempt closed by
reaching the auto-submit threshold is already at the threshold, so the
candidate's first blur would close it again before they had answered anything,
and reinstating would be theatre. `flagged` is deliberately left alone: it is a
note to whoever reviews the paper, not a punishment being served. Scores are not
cleared either — they are recomputed on the next submit, and if the candidate
submits nothing new, what they had stands.

## 5c. Exports

Three of them, for three different questions.

`results.csv` answers "who sat this, and how did they do". It starts from
**registered candidates**, not from attempts, so the people who never turned up
are rows too — `Not attempted`, with the score columns left *blank* rather than
zero, because a zero says "answered everything wrong" and that is a different
fact about a person. `In progress` is treated the same way: the score is not
final, so it is not printed. The registration form's questions become columns,
taken from the form's own definition rather than from what any candidate
answered, so the header does not change shape between exports.

`export.xlsx` is the same record as a workbook, with a sheet per thing you would
sort by. `export` (JSON) is the whole thing — every answer, every override with
its reason, every integrity event — because deleting an exam is permanent and
there has to be something to take away first.

## 6. Security

Argon2 password hashing. Sessions are JWTs in an httpOnly cookie, with a
double-submit CSRF token in a readable one; a cookie alone can never perform a
write. Logout adds the token's session id to a Valkey denylist, because deleting
a cookie does not invalidate a token that was copied.

Authorization is a dependency on the route, not a frontend guard. The UI hides
what a role cannot use as a convenience; every admin test asserts a candidate
gets 403 from the API directly.

Rate limits are **per account, not per address**. Brute force targets an account,
so ten failed logins on one email in a minute is where the limit belongs. The
per-IP limits ship switched off (`RATE_LIMIT_LOGIN_IP` and
`RATE_LIMIT_REGISTER_IP` blank): two hundred candidates in one hall share a NAT
address, and a limit counting that address cannot tell a room from an attacker —
it would lock out the room, mid-exam, as an outage of our own making. They are
settings rather than deleted code: an installation exposed to the open internet
can set them, and a blank, `0`, `off` or `none` spec means no limit at all.
Code execution stays limited per candidate, which is the resource that actually
needs protecting.

Audit entries are written for logins, failed logins, question and exam changes,
candidate management, submissions and every score override.

## 6a. Registration and first sign-in

Registration is unauthenticated by design: a candidate should not need an account
in order to get an account. `POST /public/register` takes name, email and exam
code, and returns a candidate id, a generated password and the exam's details.

Details that matter:

- **One message for every failure.** A wrong code, a closed exam and an
  unpublished one all return the same 404. Otherwise the form is an oracle for
  which codes exist.
- **Codes are unique across every exam**, allocated by the server at creation and
  backed by a unique index. An admin typing codes reuses last year's eventually,
  and the lookup would then pick whichever exam it found first — a mistake the
  candidate discovers only when the wrong paper appears.
- **Passwords live on the registration, not the account.** `ExamCandidate`
  carries its own hash. Two exams means two passwords, so one leaking does not
  open the other, and registering for a second exam can never reset the first —
  which would be an unauthenticated password reset for anyone who knows an email
  and a public code.
- **Candidate ids and exam codes avoid 0/O and 1/I/L**, because they get read
  aloud and copied by hand in an exam hall.
- **There is no open account-creation endpoint.** `/auth/register` is gone; the
  only path to a candidate account is a valid exam code.

Sign-in takes email (or candidate id), exam code and password. Without a code,
only administrators can authenticate — a candidate's password belongs to a
registration, so there is nothing to check it against, and answering "you need a
code" would confirm the email belongs to a candidate. The exam id is carried in
the session token, so a code for one exam cannot reach another the same person
registered for.

## 6b. The instructions gate

`ExamCandidate.acknowledged_at` records that the rules were read. `start` refuses
to create an attempt while it is null, so the checkbox is a precondition rather
than a courtesy — driving the API directly does not skip it.

The instructions endpoint also returns `seconds_until_start` and the server's own
clock. The page ticks locally for smoothness and re-reads every twenty seconds,
the same pattern as the exam timer and for the same reason: the client's clock is
not evidence.

## 6c. Registration codes

An exam carries `registration_open` and an optional `registration_code`. Opening
it is refused when the exam has no questions, because a candidate would enrol
into an empty paper and only discover it at Start.

`GET /candidate/open-exams` lists published exams with registration open, minus
the ones the candidate already joined, and reports whether a code is needed —
never the code itself. Enrolment compares the code in constant time, is rate
limited per candidate, and records both successes and rejections in the audit log.

A phone number is required, because an email address bounces silently and a
number is how a panel reaches a fresher on interview day. It is accepted in
whatever shape people type — `+91 98765 43210`, `098765-43210`, `9876543210` —
and stored as one: separators dropped, the country prefix kept when it was given.
Anything that is not 8 to 15 digits is refused on the server as well as in the
form.

Closing registration stops new enrolments but never removes existing ones.

## 6d. Subjects over tags, tags over modules

Two axes, because one was being asked to do the work of both.

**Tags** replaced a fixed module list, and that decision stands: any enumeration
an admin picks on day one is outgrown, and a question is usually about more than
one thing. **Subjects** are the level above — which body of knowledge a question
belongs to, as opposed to what it covers. A question has one subject and many
tags.

The evidence that the axis was missing is what the bank actually held: 38
questions carrying 26 tags, sitting at three levels of abstraction with nothing
in the data to tell them apart — `linux` and `git` beside `permissions` and
`branching` beside `grep` and `cli`. The question's code came from whichever tag
the author happened to type first, so `MCQ-PERM-0001` and `MCQ-LNX-0001` were
the same kind of question labelled differently by accident.

Subjects are rows in a table an admin manages, not an enum in code, for exactly
the reason modules were dropped. `Question.subject_id` is nullable, because a
bank built before this has none and leaving a question unsorted is better than
filing it under a guess — the rail shows what is unfiled and the bank can be
re-filed in bulk. A subject's `prefix` is fixed once created: codes carry it,
and codes are read aloud in review meetings.

The code falls back to the first tag when a question has no subject, so every
code allocated before this still works.

## 6g. What a bank needs once nobody can read all of it

- **Archiving.** `is_active` existed in the model, in the browse filter and in
  the facet count, and nothing in the application could set it — "archived" was
  a state that could not be reached, so the only way to retire a question was a
  delete that removed it from every exam it had ever been on, taking the record
  of what was asked with it. It is a bulk action now; the question leaves the
  pickers and stays on the papers.
- **Bulk edits.** `POST /admin/questions/bulk` files, tags, untags, archives and
  restores a list of questions, recorded once in the audit log with the ids.
  The alternative to assigning 500 questions a subject is nobody assigning any.
- **Tags that can be corrected.** `POST /admin/tags/rename` renames everywhere,
  and renaming onto a tag that already exists merges the two. `cicd` and `ci-cd`
  were two filter rows and two halves of a subject, and the only thing that made
  them was a typo.
- **Narrowing that can widen.** Tags are ANDed by default; `tag_mode=any` ORs
  them. "A Linux or a networking question" could not be asked for at all.
- **Duplicates.** Nothing stopped the same question being added twice, and a
  bank accumulates them until two land on the same paper. `GET
  /admin/questions/duplicates` compares the words of the title and body, with
  the rare words doing the shortlisting first — a million comparisons at 1,200
  questions becomes 125ms.
- **Coverage.** Subject against type and level, as a grid. "What should I write
  next" is answered by whichever cell is empty, and working that out by applying
  filters one at a time is how it does not get worked out.
- **Declared against measured difficulty.** The bank said 35 basic, 3 medium and
  no advanced, which is not a bank where everything is easy — it is a field
  nobody fills in honestly because nothing ever checked it. Now the success rate
  is turned back into a level and held against the one on the question.

### What the bank and the editor look like

Two measurements, because density and length are the whole argument.

**The list.** A row was 77px and ten of twenty-nine fitted on a screen —
`b-cld-01` broke across three lines in a column 24 units wide, "Multiple
choice" wrapped in every row, tags stacked instead of flowing, and the level
sat above the marks. Everything is one line now and a row is 57px: thirteen
rows where there were seven. The header sticks, because a column heading that
has scrolled away takes the meaning of every cell under it. The subject column
only appears once something is filed, rather than being twenty-nine dashes, and
the tags and usage columns stand down when the preview panel opens — clipping
them was worse than hiding them.

`j`/`k` move, `e` edits, Escape closes. The panel walks the list itself, which
is what reading twenty questions against each other actually is.

**The editor.** The first field was the question code — generated on save, with
a hint saying so. The first thing an author met was the one thing they had no
reason to touch, and the title was fifth. The title leads now; the code is
folded away with the code it will be given shown on the fold.

Three optional fields — snippet, explanation, hint — sat between the question
and its options, so the answer started a screen and a half down. They fold too,
and open by themselves when any of them is filled. An MCQ went from 2455px to
1975px, a programming question from 4071px to 3543px.

The question text has a toolbar rather than a syntax lesson in a placeholder
that vanishes at the first keystroke, and the picture button lives in it.

The right column was a sticky preview with empty space under it for the whole
scroll. The similar-questions warning and the advice list live there now,
beside the preview instead of buried in the form — and the two places that said
"before you can save" word for word are one place.

### Writing a question, rather than entering data

Filling a bank is seventy-two repetitions of the same few actions, and most of
what makes it slow or produces a sloppy question is something the application
could say at the time.

**Pictures.** Half a DevOps question is a screenshot — command output, a
diagram, a broken config — and it had to be described in words. `question_images`
holds them; the markdown refers to one by id and the renderer accepts
`![alt](/api/v1/images/7)` and no other shape. That is deliberate: an authored
URL pointing anywhere else is a request leaving an exam hall that is not
supposed to have a route out, and a way to tell who opened the paper and when.
The bytes are sniffed rather than trusted, no SVG (a script container wearing an
image's extension), and the same file uploaded twice is one row. Reading one
needs a session but not an admin, because the candidate sitting the question is
who it is for.

**The duplicate said before it is written.** `GET /admin/questions/similar` runs
on a pause in typing and names what the bank already holds. Titles are compared
on their own as well as everything against everything — an author who has typed
only a title is the case this is for, and three words against a finished
question's fifty finds nothing while the titles matching is the loudest signal
there is.

**Save and write another.** The next question is almost always the same shape:
same type, subject, tags and marks. It keeps those and clears the rest, so a
sitting spent writing twenty questions is twenty questions rather than twenty
trips back through the bank. Ctrl+S saves, Ctrl+Enter saves and goes on.

**What a subject is worth.** Marks are the same for almost every question in a
subject and were typed again for each one. A subject carries a default, applied
when the subject is chosen on a question nobody has saved yet — a starting point
rather than something that overwrites a deliberate number.

**Advice, kept apart from errors.** `advice()` names the tells of a question
written in a hurry: two options that say the same thing, half the options
capitalised, "None of the above" left unpinned while the options shuffle, a
correct option conspicuously longer than the others. None of them block a save,
and they are shown in their own block saying so — a checklist that refuses to go
green over a full stop is a checklist people learn to ignore.

### Seeing a question without sitting one

Three places show a question nobody is answering: the editor's live preview, a
panel beside the bank, and the whole paper. All three render
`CandidateQuestion`, which takes the payload the candidate is sent and nothing
else — because three drawings of the same thing is how one of them ends up
wrong, which is the lesson that produced `candidate_view` in the first place.

**Beside the bank, not instead of it.** Clicking a question used to be a page
away, and on the way back the list was at the top again. Checking twenty
questions against each other is the ordinary thing an author does and it was the
expensive one. The panel is a third grid column on a wide screen and a sheet
over the list on anything narrower, and it is in the address, so a question
somebody should look at can be sent as a link.

**The whole paper, without an attempt.** `GET /admin/exams/{id}/preview` runs the
same draw a candidate gets and the same serializer, so an author reads the paper
rather than a description of it. Nothing is written: `draw_paper` was split out
of `build_paper` for this, so selecting and ordering the questions is one
function and persisting them is another.

It takes the browser window and not the screen. The candidate's runner takes the
screen because there the point is that nothing else is reachable; an author
checking a paper wants to glance and leave, and a page that swallows the display
to do that is a page people stop opening. It is routed outside the admin shell
rather than drawn over it, because a console merely covered is still read by a
screen reader and still walked by the tab key.

Where an exam draws from blueprint rows, one preview is one candidate's paper.
The page says so, and the seed is in the address — so "show me somebody else's"
is a button.

### Sitting the exam without sitting it

The card on the editor's right says what a question looks like. It cannot say
what the exam *feels* like: a clock running down, a palette filling in, a
question you have to come back to, a submit button you are not sure about. That
is the thing an author is actually trying to judge, and judging it meant
registering a candidate and taking the paper.

`TryExam` is that, from two places — one question from the editor, or the whole
paper from the exam preview. It fills the browser window and stops there: the
candidate's runner takes the display because the point there is that nothing
else is reachable, and an author wants to look and leave. A bar across the top
says the clock is real and nothing else is, and submitting says plainly that
nothing was submitted.

What is shared with the real runner is what would be wrong to get wrong — the
question payload, the component that draws it, the metadata line, the clock's
format. The chrome around it is drawn in `TryExam`. That line is deliberate: a
timer styled a pixel differently mis-scores nobody, while a question drawn
differently is the bug this codebase has already paid for twice.

`CandidateQuestion` takes an answer and a handler, and only then do its options
become controls somebody can press. The three read-only callers pass neither, so
there is still one drawing of a question rather than one to look at and another
to answer. The two types that need a machine behind them — a lab's shell, a
code runner — say so rather than pretending: those belong to an attempt, and a
preview that faked them would be the one thing a preview must not do.

### A blueprint row claims what is already there

`autofill` pulls from the bank and skips anything already on the exam, so an
admin who attached questions first and wrote the blueprint second got a row that
filled with nothing. The exam went on serving every question it held while the
blueprint said it was drawing a subset of them. Nothing reported it.

A row now claims matching questions that are on the exam and belong to no row,
up to its pick count, before it goes looking for more. Both orders of working
produce the same paper.

### Browsing a bank that is too big to send

`/admin/questions/browse` narrows, orders and pages **in the database**. It used
to read every question in the bank into Python, with the options and test cases
eagerly loaded and then never used, and filter the list there. Measured on 1,238
questions:

| | before | after |
| --- | --- | --- |
| a page of the bank | 109 ms | 10 ms |
| a keystroke in the search box | 181 ms | 13 ms |
| the facet counts | 36 ms | 9 ms |

The search box is debounced as well, which it was not: typing "kubernetes" was
ten requests, each reading the whole bank.

One ordering stays in Python. How often a question has been used is not a
column, and reproducing the blueprint's definition of "used" in SQL here is the
thing that would drift apart from it, so that sort reads the matching ids — a
column of integers rather than every question and its options.



Questions carry free-form tags. A fixed module list is a guess about a taxonomy
made before the bank exists, and it is always wrong by the second exam; it also
forces a question about, say, Git inside a CI pipeline into one box.

Tags are lowercased, trimmed and de-duplicated on save, and `/admin/tags` returns
every tag with a count so the editor can suggest what already exists. That
suggestion is the part that matters: without it, free-form tagging produces
near-duplicates that never match each other in a filter.

The type and the first tag name the question. A blank code on save becomes
`MCQ-LNX-0004`, `PRG-DSA-0012`, `SHT-NET-0003` — the type from
`core/codes.py:TYPE_PREFIXES`, the subject from `TAG_PREFIXES`, falling back to
the tag's own first four letters so a new subject needs no code change, and the
number from the highest code already using that pair. Type leads because that is
how the bank is read: an admin looking for another multiple choice question scans
a column of MCQ codes. The maps are served at `/admin/questions/code-prefixes`
rather than copied into the frontend, because two copies drift on the first tag
anyone adds. A typed code always wins, and a blank code on an *edit* keeps the
code the question already had: a rename must not change something already written
on a shortlist.

The candidate result breakdown groups by question type rather than by tag,
because a question carries several tags and a tag breakdown would count the same
marks more than once — the parts would not sum to the whole.

## 6e. Question content

Question bodies are Markdown, rendered by a small purpose-written renderer
(`components/Markdown.tsx`) that escapes all input first and then supports only
headings, fenced and inline code, lists, bold, italic and http(s) links.

A full parser plus a sanitiser would also work, but this is the smaller attack
surface for the thing being rendered: admin-authored text is *semi*-trusted, and
"the author is an admin" stops being reassuring the moment an admin account is
taken over. No authored string can become markup here, so there is no sanitiser
to misconfigure.

Hints are held back from the paper payload and fetched only when asked for, so
they are not sitting in the page source from the moment the exam loads. Each
request writes a `HINT_VIEWED` event against the attempt.

## 6f. Email, configured by an admin

There is no SMTP host in the environment and no provider baked in. The server,
port, encryption, credentials and addresses are a single row in `mail_settings`
that an administrator edits at **Settings → Email**, because the people running a
hiring drive change providers, rotate an app password and move from a test
mailbox to the company's own — none of which should need a deploy or somebody
with shell access to the box.

**Providers are presets, not typing.** `services/mail_providers.py` holds Gmail,
Microsoft 365, Zoho, Resend, Brevo, SendGrid, Mailgun, Amazon SES and a plain
custom server, each with its host, port, encryption, what its username actually
is and the two or three steps to get a password. Picking one is the whole setup;
the server applies the preset on save, so a browser cannot end up on Gmail's
address with SSL on port 587 — which fails as a twenty-second timeout with
nothing in it to read. Only the providers whose address genuinely varies — SES by
region, Zoho by data centre, your own server — take a host from the form at all,
and SendGrid's username is filled in as the literal word `apikey`, which is the
commonest reason a correct API key is rejected.

These are presets rather than "Sign in with Google" on purpose. OAuth would need
every installation to register its own client, get it verified for a restricted
scope and keep a client secret — impossible to ship in a public repository, since
the secret cannot be in it, and a week of paperwork before anyone sends one
email. An app password is one page, is what every provider here documents for
SMTP, and works the same for a self-hoster with their own server.

A stored password belongs to the provider it was made for, so changing provider
without giving a new one clears it rather than carrying a Gmail app password to
Amazon SES, where it would fail as an authentication error nobody can explain.
That rule lives on the server; the browser sends what the admin asked for and
nothing more.

- **The password is encrypted at rest** with Fernet, keyed from `SECRET_KEY`, and
  is never returned by the API. `GET /admin/settings/mail` reports `password_set`
  and nothing more; saving with the field blank keeps the stored one, and
  removing it is a separate, deliberate flag. A key change makes the stored
  password unreadable rather than wrong — it is logged and treated as unset.
- **Sending never blocks a candidate.** The registration email goes out in a
  FastAPI background task after the response, on its own session. A mail server
  that is down or slow delays nobody's registration.
- **Every attempt is recorded**, sent, failed or skipped, in `email_log` with the
  reason. "Did the candidate get their exam code?" is asked on the morning of an
  exam and deserves an answer that is not a guess. With email switched off,
  messages are logged as `skipped` rather than silently dropped.
- **The link in the email comes from a setting**, not from the request's host
  header, which is wrong behind a proxy and forgeable in principle.
- **Nothing is sent until it is proven.** Saving tests nothing; `POST
  /admin/settings/mail/test` sends a real message and records the outcome, so an
  admin sees a failure on a quiet Tuesday rather than on exam morning.
- The email carries the candidate id, exam code, time, duration and link — never
  the password, which the candidate chose and which nobody can recover.

## 7. Isolation

Candidates get a shell and an arbitrary-code runner. Every container is treated
as hostile.

| Control | Applied to |
|---|---|
| unprivileged uid, root locked | both |
| `--cap-drop ALL` | code runner |
| `--cap-drop ALL` + CHOWN/FOWNER/FSETID/SETUID/SETGID | lab, root only during flag planting |
| `no-new-privileges` | both |
| read-only rootfs, small tmpfs for writable paths | both |
| memory, CPU and PID limits | both |
| `network_disabled` | code runner |
| internal network + firewall | lab |
| hard timeout, then SIGKILL | code runner |

The lab's build script is `0700 root` — it describes exactly where the flag is
planted, and a candidate who can read it has been handed the answer. That was
found by a test grepping for the target string and hitting the setup script first.

**Network.** Docker's `internal: true` stops sandboxes leaving the host but not
reaching each other or the API, which shares the bridge. `lockdown_network.sh`
adds `DOCKER-USER` rules so the API's fixed address may initiate, replies flow
back, and everything else from the bridge is dropped.

**Terminals.** A lab publishes no host port. The only route in is
`/api/v1/terminal/{session_id}`, which verifies the session belongs to the
requester's attempt and that the attempt is still running before proxying to
ttyd. Both checks have tests that assert an anonymous and a wrong-candidate
connection are refused.

## 7a. What a lab is made of

A practical question points at a `QuestionEnvironment`: an image, its limits, and
a **setup script**. The script is the question — it plants the task and the flag —
and it lives in the database rather than in the image, so writing a new lab does
not mean building and shipping a new image.

It reaches the container as base64 in `LAB_SETUP_B64`, because the root
filesystem is read-only and a bind mount would resolve on the worker's host
rather than inside the sandbox. The entrypoint writes it to `/run`, runs it as
root, deletes it, and unsets both it and `EXAM_FLAG` before dropping to the
candidate's shell: the script contains the answer, so the candidate must never be
able to read it back.

Two constraints shape every setup script, and both are easy to trip over:

* **Root is not omnipotent here.** The container drops all capabilities except
  the few the entrypoint needs, and `CAP_DAC_OVERRIDE` is not among them — so
  root can only write where the permissions already allow. Create everything
  while root still owns it, set the modes, and hand ownership over last. The
  candidate's home is a tmpfs owned by them, so anything that belongs there is
  written with `runuser -u candidate`.
* **`/etc` is read-only.** A script cannot create a user. The `ops` account the
  SSH lab logs into is baked into the image for that reason; only its home,
  which lives on a tmpfs, is built at setup time.

The SSH lab also runs `sshd` as `ops` rather than as root, on port 2222. A root
`sshd` performs a privilege-separation `chroot`, which needs `CAP_SYS_CHROOT`;
the container does not have it, and a user-mode `sshd` skips privsep entirely
while still accepting logins for the user running it.

## 8. Anti-cheat, honestly

Fullscreen exits, tab switches and focus loss are recorded, counted, and drive a
configurable warn / flag / auto-submit policy.

When one fires, the exam is covered by a fixed, full-viewport lockout with a
single button back. This is about shoulder-surfing and screen recording as much
as the candidate: the paper should not stay legible on a monitor the candidate
has walked away from. The clock is not paused, and the overlay cannot be
dismissed by scrolling or by the browser restoring focus — only by the button.

A single alt-tab fires `visibilitychange` and `blur` milliseconds apart. Events
are de-duplicated inside an 800ms window, short enough that two genuine
departures a second apart still count separately. Without it, a three-strike
policy would flag an honest candidate on their second slip.

Keyboard shortcuts are off. Every Ctrl / Cmd / Alt combination and every function
key is swallowed in the capture phase, and so is the context menu. The exception
is editing inside an answer field, where select-all, copy, cut, paste, undo and
redo still work: taking those away breaks answering rather than cheating, and
what a candidate pastes is a different question from what they can press.

Losing focus is not the same as leaving. Devtools, a print dialog, a password
manager and an OS notification all blur the window while the exam is still on
screen, and counting that flagged people for pressing Ctrl+Shift+C. So a blur is
held for 2.5 seconds and only reported if focus has not come back and the page
never hid. A blur within 1.5 seconds of a blocked shortcut is recorded as
`SHORTCUT_BLOCKED`, which the invigilator sees but which does not count towards
the policy. Genuinely leaving still counts: hiding the page fires
`visibilitychange`, which no grace period touches.

Full screen is a state to be in, not an event to have missed. It used to be
checked only when `fullscreenchange` fired, so a request the browser refused —
or one dropped during the navigation from the instructions page into the exam,
which is what Firefox does — produced no event, and the candidate read the whole
paper in a window with nothing said. The state is now read every second: leaving
counts once, on the transition, but *being* outside full screen always covers the
paper. A page that loads outside it has not left anything, so nobody is charged a
violation for a browser that would not cooperate; they are simply shown a curtain
and a button that asks again from a real click, which is the one moment a browser
grants it.

A page cannot stop a browser opening its own developer tools — a menu item works
whatever the page does about the shortcut. What it can do is refuse to be useful
while they are open, which is what they would be opened for, so the exam is
covered by a full-screen curtain until they close. Two signals find them: docked
tools take space the page can measure (`outerWidth − innerWidth > 220`, or 300
vertically), and a separate tools window does not, but it does stop on a
`debugger` statement — a statement that takes more than 120ms to step over was
stepped over by somebody. It is checked once a second, recorded as
`DEVTOOLS_OPEN`, and not counted as a violation: the exam is already blocked, and
punishing a keystroke on top of that is what the grace period above exists to
avoid.

A browser cannot prevent alt-tab, a second device or a person in the room. These
are signals for whoever reviews the results, not a security boundary, and the
admin UI presents them that way. The controls that actually resist cheating are
elsewhere: per-candidate flags make practical answers unshareable, options and
question order differ per candidate, and hidden test cases are never revealed.

## 8a. Watching, without keeping anything

An exam can ask for a camera, a microphone, a screen, or any combination, as
three booleans on the exam (`require_camera`, `require_screen`, `require_mic`).
Nothing is on by default and nothing is global: an exam that did not ask for a
camera never opens one, and the invigilator is not offered a live view of it.

**There is no recorder.** No `MediaRecorder`, no upload endpoint, no object
store, no column that holds a frame. The pictures and the sound travel browser
to browser over WebRTC, and the server carries only the handshake — an offer, an
answer, ICE candidates — plus the typed messages. That is a decision, not an
omission: a recording is a file of somebody's face that then has to be stored,
protected, kept for exactly as long as a policy says and destroyed on time, and
none of that was asked for. Live viewing answers the actual question ("is
somebody else in the room?") without acquiring a duty of care over a hundred
candidates' bedrooms.

### The wire

`api/proctor.py` is one WebSocket per attempt, `/proctor/{attempt_id}`,
authenticated from the session cookie like everything else. An admin may open
any attempt's channel. A candidate may open only their own, and only while it is
`in_progress` and unexpired — a submitted attempt is no longer watchable, so a
channel cannot be used as a back door into a finished sitting.

The relay goes through Valkey pub/sub rather than a dictionary in the process,
because uvicorn runs two workers: a candidate landing on one and an invigilator
on the other would otherwise be shouting into different rooms, and the symptom
would be an intermittently blank live view rather than an error. Each message is
stamped with the sender's role on the way out and dropped on the way in if it
came from the same role, so nobody receives their own echo.

The server does not understand the handshake and does not need to; SDP and ICE
are opaque strings it forwards. What it does act on is a small set of message
types it records, and one rule it enforces: a candidate's `call-offer`,
`watch-start` and `watch-stop` are dropped. A candidate can answer a call and
can type, but cannot dial the invigilator and cannot ask to be watched. Hiding
the button would have been a client-side wish; this is the server refusing.

ICE servers come from `GET /proctor/config` rather than the bundle, so an
installation with no route out can empty `STUN_URLS` and the two browsers fall
back to talking directly, which is what two machines in one hall do anyway.
Across the internet, two browsers behind symmetric NAT need a TURN relay, which
this installation does not run — the panel says so in those words rather than
spinning.

### What the candidate sees

A gate at `z-[205]` — above the full-screen lockout on purpose, because an exam
that wants both would otherwise cover its own permission prompt with "go full
screen" and the candidate could do neither. It names what is wanted, promises
nothing is recorded, says they will be told whenever somebody watches, and says
when it stops. There is one button, and the paper is unreachable behind it.

Screens are asked for one at a time, because a browser will neither enumerate
displays nor hand one over that the person has not picked. `window.screen
.isExtended` says whether there is a second one, which needs no permission, and
the gate explains why it is asking twice. A share whose `displaySurface` is not
`monitor` is rejected and the track stopped: a single window is not a screen,
and sharing a window while the other half of the display holds the answers is
the whole thing this exists to catch.

Then a strip that cannot be dismissed, for the rest of the sitting. It is built
from what the exam actually asks of *this* candidate — it said "your camera and
screen" regardless, once, which tells somebody something untrue about their own
machine, and somebody excused from the camera should stop being told it is on.

**It never says that an invigilator is looking right now.** That is the one
place where the honest-sounding choice is the wrong one. The consent is real and
it is asked for in plain words before the exam opens: a live view can be opened,
and the candidate cannot start until they allow it. A live indicator on top of
that does not add consent — it subtracts invigilation, because it tells somebody
precisely when nobody is watching. So `watch-start` reaches the candidate's
browser, because WebRTC needs it to, and changes nothing on screen.

One honest limit, stated because the interface cannot state it: the handshake is
peer to peer, so the candidate's own browser must act when a view opens, and
somebody reading their network traffic could infer it. The exam already curtains
itself when developer tools are open, which is the nearest thing to a defence
available to a page.

A track that ends because the candidate used the browser's own "stop sharing"
is reported as `PROCTOR_CAMERA_STOPPED` or `PROCTOR_SCREEN_STOPPED`, and the
gate's requirement comes back.

Those reports used to be losable. `media-ready` fires the instant permission is
granted, which can be a moment before the socket has finished connecting; the
send was dropped and the "already announced" flag was set anyway, so nothing
ever retried and the event simply never existed. Facts about the sitting now
wait in a small outbox and go out when there is a wire. Handshake traffic does
not queue: an offer answered two seconds after the other side gave up is noise.

### When the camera will not open

An exam that demands a camera and has no answer for the candidate whose laptop
has none is not a stricter exam, it is one that fails shut. So the permission
screen has a bell, and the thing on the other end is a person rather than a
checkbox the candidate can tick for themselves.

They say what they cannot share and may type why. That sets `proctor_request` on
the attempt, records `PROCTOR_HELP_REQUESTED`, and puts them at the top of the
monitor behind a banner — ahead of everyone who is merely sitting the exam,
because a question asked mid-exam goes stale in minutes. The invigilator allows
it or refuses, and either way the candidate stops waiting.

What is allowed lives on the attempt, not the exam: `proctor_waived` excuses
this one person on this one day, everybody else is still asked, and three weeks
later an appeal can see that this candidate sat without a camera and who said
they could. A refusal is recorded too (`PROCTOR_REFUSED`) — "we said no" is as
much a fact about the sitting as "we said yes".

The server decides, not the client. A candidate's `waiver` on the socket is
dropped the same way their `call-offer` is, and `POST /proctor/{id}/waive` is
403 for anybody who is not an invigilator.

### Talking

Messages are the one thing invigilation stores, and the exception proves the
rule: they are text somebody chose to type, not a picture taken of them while
they worked. Three reasons, all of which are about a message being useless if it
evaporates. One sent while the other side is asleep has to wait somewhere. A
candidate who reloads should not lose what they were told. And "the invigilator
told me to carry on" is the first thing an appeal asks about.

So `ProctorMessage` rows are written by both the REST handler and the socket
relay — a conversation should not depend on which path a client happened to use
— and `GET /proctor/{id}/state` returns the thread, marking the other side's
messages read as it goes. That read is what drives the unread count on the
monitor, so an invigilator with thirty names sees the one who said something.

The invigilator's half deliberately does not live inside the live view. Most of
what is said during an exam has nothing to do with watching anybody — "ten
minutes left", "do the lab question last" — and making somebody open a video
panel to type it would be a strange shape. `ProctorTalk` stands on its own in a
drawer on the monitor, and the live view embeds the same component against the
same stored thread.

### What the invigilator sees

One candidate at a time, from the monitor's list. Two hundred live streams into
one browser is not a thing a browser does, and an invigilator watching everybody
is watching nobody: the list covers the room, the panel is for looking closely
at one person in it. Tiles are labelled, because a bare track says nothing about
whether it is a face or a second monitor — the labels travel with the offer as a
stream-id map — and any tile can be taken full size. They are muted: four rooms
of sound at once is nobody's intent, and the call is where listening happens
deliberately.

Opening the panel sends `watch-start`, which is what tells the candidate. That
ordering is the difference between invigilation and surveillance, and it is why
the candidate's notice is driven by the same message as the publish rather than
by a second one that could be omitted.

### What is recorded

Metadata, through the same `ExamEvent` as the rest of the anti-cheat:
`PROCTOR_READY`, `PROCTOR_CAMERA_STOPPED`, `PROCTOR_SCREEN_STOPPED`,
`PROCTOR_WATCH_STARTED`, `PROCTOR_WATCH_STOPPED`, `PROCTOR_HELP_REQUESTED`,
`PROCTOR_WAIVED`, `PROCTOR_REFUSED`, each with who did it. Those are facts about
the sitting that an appeal may turn on, and they are not pictures of anybody.
Typed messages are kept as well, in `proctor_messages`.
`tests/test_proctor.py` asserts that nothing recorded is media.

A browser refuses `getUserMedia` and `getDisplayMedia` outright on a page it
does not consider secure, which means HTTPS or localhost and nothing a header
can change. Invigilation therefore works on the machine that runs the stack and
in a hall only behind TLS; the rest of the platform is content with plain HTTP
on a trusted network. This is noted in SETUP.md where somebody deploying would
otherwise find out from a candidate.

Capture needs the browser's permission *and* the page's. The app sends
`Permissions-Policy: camera=(self), microphone=(self), display-capture=(self)`
from both nginx and the API middleware — it previously sent `camera=()`, which
is a correct hardening header for an app that does not use a camera and silently
forbade this one in a document that does.

## 9. Running it

### The worker's three loops

The worker runs three things at once, and they are separate for reasons that only
appear under load:

* the **default lane** drains execution jobs — running and grading code;
* the **sandbox lane** starts lab containers. One queue meant a terminal could
  sit on "connecting" behind somebody's Java compile;
* the **sweeper** expires overdue attempts and reaps finished sandboxes, every
  ten seconds.

The sweep used to run between jobs on the main loop, which is fine until the
queue is busy — and the queue is busiest at the moment an exam ends and two
hundred people submit at once, which is also the moment attempts run out of time.
Nothing is *lost* when a sweep is late, because an attempt past its time is
closed by the API on the candidate's next request; what is lost is punctuality,
and an invigilator's screen showing people as still sitting an exam that ended.

### Concurrency on one candidate's row

Autosave is not one request at a time: a debounce can fire while the candidate is
clicking Next, and a slow save overlaps the one behind it. Creating the answer
row with a select followed by an insert meant both requests found nothing, both
inserted, and the second lost the unique constraint — a 500 on a save the
candidate had been told had happened. The row is claimed with
`INSERT … ON CONFLICT DO NOTHING` and then updated, so whichever request wins,
the last write is the answer.

### What the browser downloads

The bundle is split so that a paper of multiple-choice questions does not pay for
the two heavy libraries: CodeMirror arrives with the first coding question, xterm
with the first lab. nginx compresses, and the content-hashed assets are cached
for a year while `index.html` never is. Together that took the first load from
1.27 MB uncompressed to about 125 KB — which is the difference between a hall of
candidates opening the exam and a hall of candidates reloading it.

### One theme

There is no dark mode. It followed the operating system, which meant two people
sitting side by side saw different-looking papers and every screenshot sent to
support showed a different application. An assessment is read once, in a hall,
under someone else's lighting.

### What a person can actually use

The browser suites drive real Chromium through Selenium — real clicks, real
layout, real screenshots. Three of them check that features work; `tests/ui/
test_ux.py` checks the things that decide whether anybody can use them, because
those fail silently and the other suites would never notice.

It covers completing a form from the keyboard alone, where focus lands and
whether it is visible when it gets there, what a screen reader would be told
about each field, the layout at phone and tablet widths with no horizontal
scroll and no text under 12px, whether an error says something in words rather
than a status code and leaves what was typed in place to be fixed, and whether
the console stays quiet while moving around.

It matters more here than in most applications. A candidate sitting an exam
cannot open a second tab to look something up, cannot ask the invigilator to read
the screen for them, and cannot come back tomorrow. Whatever the page does badly,
it does to somebody once, under time pressure.

The first thing it found was a labelling bug across the whole application: the
label sat next to its input rather than being tied to it, which reads correctly
and announces as nothing. Placeholders hid it everywhere except the two password
boxes on the registration form. `Field` generates an id now and ties the label,
the hint and the error to the control.

A note on writing these: scoping every check to `main` made the public pages pass
by finding nothing at all, because they had no such landmark. A check that can
pass vacuously is worse than no check, so each one is written to fail when its
subject is missing.

### The test suites and real data

The suites create exams, questions and candidates, and delete everything above an
id watermark afterwards. That is safe for rows that existed before a suite
started and lethal for a real candidate who registers while one is running.

So `run_all.sh`, `runner.run` and the sweep all ask the database first and refuse
to run when any candidate is registered on a **live** exam. `ALLOW_ON_LIVE=1`
overrides it, which is a sentence someone has to type deliberately.

### Firewalling the sandbox bridge

`scripts/lockdown_network.sh` puts three rules in `DOCKER-USER`: the API may open
connections to a sandbox, replies flow back, and a sandbox may open nothing at
all. Those rules only bite if bridged packets reach iptables, which needs
`br_netfilter` loaded with `bridge-nf-call-iptables=1` — without it, two
containers on the same bridge talk at layer 2 and the rules are applied, printed,
and silently useless. A lab could then reach the API. Development machines
usually have the module loaded already by something else, which is exactly why
the script asserts it, persists it, and exits non-zero if it cannot.

### The schema

Alembic, run by the application at startup under an advisory lock, because
several uvicorn workers start at once and would otherwise race.

It used to be a list of `ALTER TABLE ... IF NOT EXISTS` replayed on every boot,
which said in its own comment that it was a stopgap. The list could add a column
and nothing else: no renames, no type changes, no backfills, no way back, and no
record of what any given database had had done to it. Three things followed from
that, and all three were real on the deployed database rather than theoretical:

* `exam_questions.row_id` was added as a bare integer, so deleting a blueprint
  row left exam questions pointing at nothing — the model has always declared
  the foreign key with `ON DELETE CASCADE`;
* `exams.form_id` the same, so deleting a registration form left exams referring
  to one that was gone;
* the gin index on `questions.tags` existed only where the list had run, so a
  new installation filtered the bank by reading every question in it.

None of those were visible until the models and the database were finally
compared. `versions/0002_reconcile` fixes them and converges the two shapes the
same column had ended up with on different installations.

Three states are handled at startup (`app/migrate.py`):

| The database | What happens |
| --- | --- |
| Empty | `upgrade head` builds it from the migrations alone |
| Already migrated | `upgrade head` applies what is new, otherwise nothing |
| Older than migrations | the old patch list runs once to bring it level, it is stamped at the baseline, then upgraded |

The patch list is kept for that third case alone and nothing is added to it —
new schema work is a revision. `/health` reports the revision the database is on,
so "did the deploy actually migrate?" is answered without reading logs on the
box, and `test_migrations` holds the models and the migrations to each other:
the failure it exists to catch is a model changed and the migration forgotten,
which works on the machine where the table was first created and nowhere else.

### Finding out what happened

Every request gets an id. It travels with the request through a context
variable, goes into every log line the request produces, and comes back as
`X-Request-ID` — so an error somebody reports can be quoted into a search
instead of described. An id supplied by a proxy is kept, filtered to a safe
alphabet first, because it ends up in log lines and an unchecked header is a way
to write newlines into them.

The signed-in user travels with it too, set where the session is resolved, so a
line says `CAND-C529BD#412` rather than only a path. The worker tags its own
lines with the job, which is how "what happened to this candidate at 10:42"
stops being a reconstruction across two logs.

Output is one JSON object per line on stdout, which is what a container log is
for: worse to read by eye than a sentence, far better to search, and ready for
anything that collects logs without a parser written for this application.
uvicorn's own access log is turned off rather than reformatted, because the
middleware emits a richer line for the same request and two lines per request is
how a log stops being read.

### Headers the browser enforces

A Content-Security-Policy on the page, and a much stricter one on the API — a
JSON response should never be loading anything, so it says `default-src 'none'`.

Writing it found that the page had been served with **no security headers at
all**. nginx's `add_header` in a `location` replaces every `add_header`
inherited from the server block rather than adding to it; the page's location
set `Cache-Control`, and silently lost the lot. They live in an include file now
that every location pulls in, which is the only arrangement that cannot quietly
stop applying, and `test_auth_rbac` asserts the page carries them.

Two allowances in the policy are real. `'unsafe-inline'` for styles is there
because React writes a style attribute for every measured width — a progress
bar, a split pane, a zoom level; it does not permit inline scripts, which is the
part that matters. Google Fonts is an external origin: text renders in a system
font until it arrives, so an exam hall with no route to it degrades rather than
breaks.

### Copying an exam

`POST /admin/exams/{id}/duplicate` copies the paper and refuses to copy the
sitting. The settings, sections, blueprint rows and shortlist come across, with
the copies of the rows and sections pointing at each other rather than at the
original's. The candidates, attempts, results and registration code do not, the
window is not inherited — a copy carrying last month's dates would be a paper
that closed before anyone opened it — and the copy is a draft with registration
closed, because a copy that arrived live with a code people already had would be
worse than no copy.

`PAPER_SETTINGS` lists what comes across rather than copying the row wholesale,
so a field added later is a deliberate decision about which side of that line it
falls on.

### Which questions are broken

A question everybody gets wrong is usually a broken question rather than a hard
one — a wrong expected answer, a second option that is also correct, an
ambiguity nobody saw until two hundred people read it at once. Nobody finds out
unless something says so, and the person who pays is the candidate who lost the
mark.

`GET /admin/analytics/questions` answers it with two numbers. How many got it
right, which is suspicious but not proof because some questions are meant to be
hard. And whether the candidates who did well on the paper did better on this
question than the ones who did badly — a crude point-biserial: rank by total
score, take the top and bottom third, compare success rates. Crude is the point;
it has to be explainable to whoever is about to delete a question on the
strength of it.

Two things it refuses to say. Below eight answers it reports the numbers and
says they are not enough to judge. And when everybody scored the same overall
there is no strong and weak, only an alphabetical accident, so the separation is
reported as absent rather than as a measurement — as it is for a question almost
everyone gets right, which cannot separate anybody from anybody and is not at
fault for that.

## 10. What is not built

- WebSocket live monitoring of the *list* — five-second polling is enough for an
  invigilator and has fewer ways to fail mid-exam. The live view of one candidate
  is a WebSocket, because a handshake cannot be polled
- Recording what the camera and screen showed — deliberate, see §8a; it would add
  storage, a retention policy and a deletion duty for a question live viewing
  already answers
- Telling the candidate when a view is open — also deliberate, and for the
  opposite reason: see §8a
- TURN — two browsers behind symmetric NAT cannot reach each other without a
  relay. One hall on one network does not need it; the panel says plainly when
  there is no route rather than pretending
- Languages beyond the four — the runtime table in `core/languages.py` takes one
  entry per language, plus a Dockerfile
- gVisor or Firecracker — the container controls above are the current boundary;
  a stronger runtime is a drop-in change in `sandbox.py` if the threat model grows
