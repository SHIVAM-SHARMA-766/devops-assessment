# Setup

## 0. Requirements

A Linux host with Docker and Compose v2. Everything else runs in containers.

```bash
sudo apt install -y docker.io
sudo usermod -aG docker "$USER" && newgrp docker

mkdir -p ~/.docker/cli-plugins
curl -fsSL -o ~/.docker/cli-plugins/docker-compose \
  https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64
chmod +x ~/.docker/cli-plugins/docker-compose
docker compose version
```

For the test suites you also need, on the host:
`python3-httpx`, `python3-websockets`, `python3-selenium`, `chromium`, `chromedriver`.

## 1. Secrets

```bash
cp .env.example .env
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|"               .env
sed -i "s|^FLAG_SECRET=.*|FLAG_SECRET=$(openssl rand -hex 32)|"             .env
sed -i "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$(openssl rand -hex 12)|"       .env
grep ADMIN_ .env      # note these down
```

Two of these matter more than the others:

- **`FLAG_SECRET`** derives every practical flag. If it leaks, every candidate's
  flag is computable. If it changes mid-exam, flags already planted in running
  containers stop matching. Set it once and back it up.
- **`SECRET_KEY`** signs sessions. Changing it logs everyone out.

Set `COOKIE_SECURE=true` as soon as you are behind HTTPS.

### If you will invigilate live, you need HTTPS

A browser will not open a camera, a microphone or a screen share on a page it
does not consider secure, and this is not configurable from the page. Secure
means HTTPS, or `http://localhost` / `http://127.0.0.1` — an exam served to a
hall over `http://192.168.1.10:3000` will show candidates the invigilation gate
and then fail to get past it, however many times they press Allow.

So: invigilation is testable on the machine that runs it, and usable in a hall
only behind HTTPS. Everything else in this platform works fine over plain HTTP
on a trusted network. `STUN_URLS` is unrelated to this — it only helps two
browsers find a route to each other, and can be left empty on one network.

## 2. Build the sandbox images

The worker will not start a lab it cannot find an image for.

```bash
docker build -t assessment/runner-python:1 sandbox/images/runner-python/
docker build -t assessment/runner-bash:1   sandbox/images/runner-bash/
docker build -t assessment/runner-node:1   sandbox/images/runner-node/
docker build -t assessment/runner-java:1   sandbox/images/runner-java/
docker build -t assessment/lab-linux:1     sandbox/images/lab-linux/
```

One image per language. A question in a language whose image is missing fails at
run time with a clear message rather than scoring the candidate zero, but build
them all before an exam. The JDK image is the large one, around 350 MB.

The lab image picks the right `ttyd` binary for your CPU, so this also works on
arm64 hosts such as OCI Ampere.

## 3. Start the stack

```bash
docker compose up -d --build
docker compose ps                       # five services, db and cache healthy
curl -s localhost:3000/api/v1/health    # {"status":"ok"}
```

| Service | Role |
|---|---|
| `web` | nginx serving the SPA and proxying `/api` — the only port you publish |
| `api` | FastAPI. No Docker access. |
| `worker` | Owns the Docker socket, runs code and starts labs |
| `db` | PostgreSQL |
| `cache` | Valkey: sessions, rate limits, job queue |

The API is also published on `:8001` for the test suites. Drop that `ports:` entry
in production so nginx is the only way in.

## 4. Lock down the sandbox network

**Before any candidate connects.** Run it again after `docker compose down`,
because the bridge is recreated.

```bash
./scripts/lockdown_network.sh
```

`internal: true` on the sandbox network stops containers leaving the host, but it
does not stop them reaching each other or the API, which shares that bridge. This
script inverts that: the API may open connections to a sandbox, replies flow back,
and a sandbox may open nothing at all. It applies the rules from a throwaway
privileged container, so you do not need host root.

Verify it:

```bash
docker exec <lab-container> timeout 3 bash -c 'cat </dev/null >/dev/tcp/db/5432' ; echo $?   # non-zero
docker exec <lab-container> timeout 3 bash -c 'cat </dev/null >/dev/tcp/1.1.1.1/53'; echo $?  # non-zero
```

## 5. Seed an exam

A ready-made 60-minute basic paper — 29 questions across Linux, networking, Git,
scripting, Docker, cloud and security, plus one terminal task and one programming
question:

```bash
ADMIN_PASSWORD='<from .env>' python3 scripts/seed_basic_exam.py
```

It prints the exam code. Candidates register with it at `/register`.

`scripts/seed_demo.py` is the smaller mixed-level sample if you want one.

Open <http://localhost:3000>.

## 5a. Seed a real bank

`seed_basic_exam.py` is a demonstration. For an actual drive:

```bash
python3 scripts/seed_syllabus.py          # 72 theory questions, eight modules
python3 scripts/seed_hands_on.py --verify # 3 programming, 2 labs, the fresher form
python3 scripts/seed_fresher_exam.py --publish
```

The third prints the exam code. It goes live with **registration closed**, so
nobody can enrol until you open it from the admin console or with
`POST /admin/exams/{id}/registration?open=true`.

Keep the answer key out of the repository:

```bash
python3 scripts/export_answer_key.py --out ~/answer-key.md
```

## 5b. Point it at your mail server (optional)

Email is configured in the application, not in `.env`, so nothing here needs a
rebuild and nothing about your mailbox is in the repository. Sign in as the admin
and open **Email** in the sidebar (`/admin/settings/mail`):

1. **Pick your provider** — Gmail, Microsoft 365, Zoho, Resend, Brevo, SendGrid,
   Mailgun, Amazon SES, or *Other SMTP server* for your own. The address, port
   and encryption are filled in for you, and the page lists the two or three
   steps that provider needs with a link to where its password is made.
2. **Paste the password.** For Gmail and Microsoft 365 this is an **app
   password**, created after two-step verification is on — the account password
   will not work. For SendGrid and Resend it is an API key, and the username is
   filled in for you. It is encrypted before it is stored and is never sent back
   to the browser.
3. **Set the from address** to one the provider is allowed to send as. With
   Gmail or Microsoft that is the mailbox you signed in with; there is a *Use
   login* button next to the field.
4. Set **Link to put in emails** to the address candidates will actually use
   (`https://exam.company.com`). Left blank, the address the request arrived on
   is used, which is wrong behind a proxy.
5. Tick **Send email from this installation** at the top, then **Save and send a
   test** — it goes to your own address. Saving proves nothing; a host that
   resolves is not a mailbox that accepts.

Two things that catch people out: a new Microsoft 365 tenant has SMTP AUTH
disabled, which an administrator has to turn on for the mailbox, and a new Amazon
SES account is in a sandbox that can only send to addresses you have verified.

Registered candidates then get their candidate id, exam code, time and link by
email. Everything sent is listed under *What has been sent* with its result, so
"did they get it?" has an answer on exam morning. Leave email switched off and
registration still works — each message is recorded as `skipped`, and the
registration page shows the candidate their credentials on screen either way.

## 5c. Changing the schema later

The database is migrated by Alembic, and the application does it itself at
startup — there is no separate step in a deploy, and several API workers
starting at once is safe.

Starting the stack against a database from before migrations existed is also
safe: it is brought level and stamped, not rebuilt, and nothing in it is
destroyed. Check afterwards with:

```bash
curl -s localhost:${API_PORT:-8001}/api/v1/health
# {"status":"ok","schema":"0002_reconcile"}
```

To change a model, write the revision that goes with it:

```bash
docker compose exec api alembic revision --autogenerate -m "what changed"
docker compose cp api:/srv/migrations/versions/<file>.py \
    backend/migrations/versions/<file>.py     # keep it in the repository
docker compose exec api alembic check         # nothing left undeclared
```

Read what autogenerate produced before keeping it. It is good at added columns
and tables and blind to intent: a renamed column looks like one dropped and
another added, which is data loss rather than a rename.

`alembic check` is also what `tests/test_migrations.py` runs, so a model changed
without a migration fails the suite rather than the next deployment.

## 5d. Reading the logs

Every log line is JSON on stdout, and every request has an id that comes back to
the browser as `X-Request-ID`.

```bash
# Everything one request did, API and worker alike
docker compose logs --no-log-prefix | grep '"request_id": "7e3d4c45667c41c8"'

# Everything one candidate did
docker compose logs --no-log-prefix api | grep '"actor": "CAND-C529BD'

# The slowest requests of the run
docker compose logs --no-log-prefix api \
  | jq -c 'select(.duration_ms > 1000) | {ts, path, duration_ms, actor}'
```

When somebody reports an error, ask for the request id: the browser's network
tab has it on the failed response, and it is the whole search.

## 6. Run the tests

```bash
./tests/run_all.sh                       # the whole suite
SKIP_UI=1 ./tests/run_all.sh             # skip the browser suite
python3 tests/test_practical.py          # one suite
```

Run these after any change. They are the reason several real bugs were caught
before they reached anyone.

The runner cleans up after itself: it notes the highest id before starting and
removes anything above it at the end, so a test run leaves the database as it
found it. `KEEP_TEST_DATA=1` keeps the fixtures when you want to look at them.

**Never on the machine running a real exam.** Deleting by id watermark would take
a candidate who registered while the suites ran with it, so they refuse to start
when anyone is registered on a live exam:

```
REFUSING TO RUN: 34 candidate(s) are registered on a live exam on this host.
```

`ALLOW_ON_LIVE=1` overrides that, and should only ever be typed against a
database you are willing to lose.

## 7. Running a real exam

1. **Question bank → New question.** Pick the type first; the form then shows
   only the fields that type needs, with sensible defaults already filled in.
   Tag each question — tags are how the bank is filtered and how you find things
   later. The editor suggests tags already in use, which is what stops "k8s",
   "kubernetes" and "Kubernetes" becoming three tags that never match.
   Question text is Markdown — use fenced code blocks for commands and output —
   and there is a live preview of what the candidate will see. Anything still
   missing is listed at the bottom and Save stays disabled until it is fixed, so
   an ungradeable question cannot reach an exam.

   Programming questions are **language-neutral by default**: the candidate
   answers in Python, JavaScript, Java or Bash, and the same test cases judge
   all of them. Only restrict the list when the question is genuinely about one
   language — the editor warns you that it narrows who can answer.

   Leave at least one test case visible: those become the worked examples a
   candidate runs against their own code before submitting. Write them in terms
   of stdin and stdout only, which is what keeps the question portable.
2. **Exams → New exam** → set duration, window, passing score and the violation
   policy.
3. **Add from bank** to build the paper.
4. **Question pool** — decide how many of each type each candidate is served. Put
   sixty multiple-choice questions on the exam and serve forty, and no two
   candidates sit the same paper. Serving fewer than the exam holds is the point;
   serving more is refused, here and at publish.

   If a pooled type has questions worth different marks, the card says so:
   candidates would sit papers out of different totals. Scoring is a percentage
   so it still compares, but keep pooled questions worth the same where you can.
5. **Publish** the exam.
6. **Registration** → set a code and open it. The exam now appears on every
   candidate's dashboard under "Open for registration".
7. The exam page shows an **exam code**, allocated when the exam was created and
   unique across every exam. Copy it and send it to your candidates with the link
   to `/register`.

   They enter the code with their name, email and a password they choose. No
   account is needed beforehand. Signing in then takes all three: email, exam
   code and password — and drops them straight on the instructions page.

   The same exam page lists everyone who registered, whether they accepted the
   rules, whether they have started, their score once submitted, and any flags.
8. **Close registration** once everyone is in.
9. **Monitor** during the exam: who has started, progress, time left, flags.
10. **Review queue** afterwards: only free-text answers that did not match appear
   there, grouped by question so one decision can be applied to every candidate
   who made the same slip. Multiple choice, multi-select and code are graded
   objectively and never queue.
11. **Results**: filter, open any submission, override any score with a reason,
    export CSV.

### What the candidate sees when they sign in

An instructions page: the exam's duration, question count, marks and window, then
the rules — server-side timer, autosave, the lockout on leaving the window, what
practical and coding questions involve, and that no score will be shown. They tick
a box to confirm they have read it, and only then does **Start exam** become
available.

If the exam has not opened yet they see a live countdown instead, with the opening
time spelled out. The page refreshes itself, so Start appears without reloading.
The acknowledgement is enforced by the API as well: an attempt cannot be created
without it.

### What the candidate sees when they submit

A confirmation: which exam, how many questions they answered, how long they took,
and what happens next. **No score, no percentage, no pass or fail.** They are also
invited to leave optional feedback, which appears on the admin's review page.

To publish marks to candidates instead, turn on **Show result to candidate** in
the exam's Settings. It is off by default on purpose.

### How the paper is ordered

Theory questions (multiple choice, multi-select, short answer) always come before
practical ones (terminal tasks and coding). Shuffling operates inside each part,
never across them, so a coding question can never land in the middle of the
written section. The candidate's palette is labelled Part A and Part B.

### What the candidate sees if they leave the exam

Switching tab, clicking another window, or leaving fullscreen blanks the screen
with a single "Return to exam" button. The event is recorded and counted against
the violation policy, and the clock keeps running. Set the warn / flag /
auto-submit thresholds per exam in **Settings → Violation policy**.

## Operations

```bash
# wipe every exam, candidate, attempt and audit record (admins survive)
./scripts/reset_data.sh --yes

# same, but keep the question bank and environments
./scripts/reset_data.sh --yes --keep-bank

# backup
docker compose exec -T db pg_dump -U assessment assessment > backup.sql

# restore
docker compose exec -T db psql -U assessment -d assessment < backup.sql

# follow the worker during an exam
docker compose logs -f worker

# how many labs are running
docker ps --filter label=assessment=sandbox --format '{{.Names}}' | wc -l
```

Sandboxes are reaped automatically once their attempt is no longer in progress.

`reset_data.sh` refuses to run without `--yes`, and removes the sandbox
containers before the rows that point at them. **Take a backup first** — there is
no undo. Running the test suites fills the database with throwaway exams and
candidates, so this is the way back to a clean slate before a real exam.

### Sizing

Measured, on a four-core machine, rather than guessed:

| | |
|---|---|
| The stack idle | ~170 MB (api 102, worker 22, db 31, cache 3, web 13) |
| A lab container, candidate working in it | **~7 MB** — the 256 MB cap is a ceiling, not a reservation |
| A lab from "start" to a usable shell | ~0.4 s, and they start one after another |
| Grading one submission, three tests | Python 1.3 s · JavaScript 1.3 s · Bash 0.9 s · **Java 11.9 s** |
| Read requests | ~180/s · autosave writes ~100/s |

So 200 candidates sitting practical questions need about **2.5 GB**, not the 51 GB
the caps suggest: 170 MB for the stack, 200 × 7 MB of labs, and one transient
runner. Plan against the caps only if you expect people to try to fill them — a
candidate cannot exceed theirs, since tmpfs writes are charged to the same
cgroup and a container that reaches its limit is killed inside its own sandbox
without touching the host.

Java is the one number that hurts: it recompiles per test case, so a hidden test
set of five costs about twenty seconds per submission. Two hundred Java
submissions arriving at the deadline is roughly half an hour of grading on one
worker, three minutes if they are all Python. Run more `worker` replicas if that
matters — they coordinate through the job queue and need no other change.

Measure it on your own hardware before committing:

```bash
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | head
```

## Troubleshooting

| Symptom | Cause |
|---|---|
| `image ... is not present on the host` when starting a lab | Step 2 was skipped, or the image was built on a different host from the one running the worker |
| Terminal says "Connecting" forever | The API cannot reach the sandbox. Check `SANDBOX_NETWORK`, and that `lockdown_network.sh` used the same `API_SANDBOX_IP` as compose. |
| Lab can reach the database | `lockdown_network.sh` has not been run since the network was recreated |
| `Too many attempts for this account` | Per-email login limit, 10/minute. Per-IP is deliberately loose so a shared NAT cannot lock out a whole room. |
| Code runs return `timed_out` immediately | The worker cannot reach the Docker socket; check the `/var/run/docker.sock` mount |
| Everyone logged out after a deploy | `SECRET_KEY` changed |
| An exam will not open registration | It has no questions yet; add some first |
| Candidates cannot see an exam that is open for registration | It is still in draft — publish it as well as opening registration |
| 502 from nginx after redeploying only the api | Fixed: nginx re-resolves the upstream every 10s. If you see it on an older image, restart `web`. |
| Practical answers stopped scoring | `FLAG_SECRET` changed after flags were planted |
| Cache container restart-loops after switching engines | Old RDB. `docker compose down && docker volume rm devops-assessment_cache-data` |
