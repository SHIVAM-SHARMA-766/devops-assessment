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
                    │  NO DOCKER ACCESS                │
                    └───┬───────────┬──────────────┬───┘
                        │           │              │
                 ┌──────▼───┐  ┌────▼─────┐        │ ws proxy only
                 │ Postgres │  │  Valkey  │        │
                 │  state   │  │ sessions │        │
                 └──────────┘  │ limits   │        │
                               │ job queue│        │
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
expires_at = min(started_at + duration, exam.ends_at)
```

The `min` matters: an attempt begun ten minutes before the window closes gets ten
minutes, not the full duration.

Every write checks it. The browser ticks a local counter for smoothness and
re-reads `/candidate/attempts/{id}/time` every fifteen seconds; the local clock
is display only. A worker sweep expires and grades overdue attempts every ten
seconds, so an abandoned browser still produces a graded result.

## 4. Evaluation

| Type | Rule |
|---|---|
| MCQ | selected option is the correct one |
| MSQ | set equality, or `max(0, hits − misses) / |correct|` for partial credit |
| Short | whitespace collapsed, case folded unless the question says otherwise |
| Practical | constant-time compare against the recomputed per-candidate flag |
| Programming | weighted fraction of passing test cases |

Everything runs server-side against data the candidate never receives: correct
option ids, accepted answers, the flag, hidden test cases.

Programming is the exception to synchronous grading. On submit the attempt is
closed immediately and a grading job is queued per code answer; the worker runs
every test case, writes the outcome onto the answer, re-scores it and recomputes
the attempt total. The candidate's result page polls `grading_pending`. Making
someone wait for a dozen containers before their exam registers as submitted
would be worse than a progress indicator.

## 5. Isolation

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

## 6. Security

Argon2 password hashing. Sessions are JWTs in an httpOnly cookie, with a
double-submit CSRF token in a readable one; a cookie alone can never perform a
write. Logout adds the token's session id to a Valkey denylist, because deleting
a cookie does not invalidate a token that was copied.

Authorization is a dependency on the route, not a frontend guard. The UI hides
what a role cannot use as a convenience; every admin test asserts a candidate
gets 403 from the API directly.

Rate limits are per account for login — brute force targets an account — with a
deliberately loose per-IP cap, because two hundred candidates in one room share a
NAT address and locking that out mid-exam would be an outage of our own making.

Audit entries are written for logins, failed logins, question and exam changes,
candidate management, submissions and every score override.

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
start in the 256 MB that is ample for a Python script. Compiled languages also
get an `extra_seconds` allowance added to the question's time limit, so a
candidate is not charged for `javac` starting up.

Java compiles inside the sandbox, which is why its image carries a JDK and why
`/code` is a writable tmpfs: `javac` writes class files beside the source. The
rest of the filesystem stays read-only, the container still has no network, and
the containment suite runs a socket-opening probe in every runtime, not just one.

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

## 6c. Registration

An exam carries `registration_open` and an optional `registration_code`. Opening
it is refused when the exam has no questions, because a candidate would enrol
into an empty paper and only discover it at Start.

`GET /candidate/open-exams` lists published exams with registration open, minus
the ones the candidate already joined, and reports whether a code is needed —
never the code itself. Enrolment compares the code in constant time, is rate
limited per candidate, and records both successes and rejections in the audit log.

Closing registration stops new enrolments but never removes existing ones.

## 6b. Tags rather than modules

Questions carry free-form tags. A fixed module list is a guess about a taxonomy
made before the bank exists, and it is always wrong by the second exam; it also
forces a question about, say, Git inside a CI pipeline into one box.

Tags are lowercased, trimmed and de-duplicated on save, and `/admin/tags` returns
every tag with a count so the editor can suggest what already exists. That
suggestion is the part that matters: without it, free-form tagging produces
near-duplicates that never match each other in a filter.

The candidate result breakdown groups by question type rather than by tag,
because a question carries several tags and a tag breakdown would count the same
marks more than once — the parts would not sum to the whole.

## 6c. Question content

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

## 7. Anti-cheat, honestly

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

A browser cannot prevent alt-tab, a second device or a person in the room. These
are signals for whoever reviews the results, not a security boundary, and the
admin UI presents them that way. The controls that actually resist cheating are
elsewhere: per-candidate flags make practical answers unshareable, options and
question order differ per candidate, and hidden test cases are never revealed.

## 8. What is not built

- WebSocket live monitoring — five-second polling is enough for an invigilator and
  has fewer ways to fail mid-exam
- Alembic migrations — the schema is created from the models at startup under an
  advisory lock. This is the first thing to add before a second deployment.
- Languages beyond Python and Bash — the runtime table in `worker.py` takes one
  entry per language
- gVisor or Firecracker — the container controls above are the current boundary;
  a stronger runtime is a drop-in change in `sandbox.py` if the threat model grows
