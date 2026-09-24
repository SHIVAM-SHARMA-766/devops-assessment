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

## 7. Anti-cheat, honestly

Fullscreen exits, tab switches and focus loss are recorded, counted, and drive a
configurable warn / flag / auto-submit policy.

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
