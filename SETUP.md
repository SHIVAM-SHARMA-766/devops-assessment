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

Each lab container is capped at 256 MB and 0.5 CPU, each code run the same and
only for a few seconds. For 200 candidates sitting practical questions at once,
plan against the caps (200 × 256 MB ≈ 51 GB) rather than measured idle use, and
measure on your own hardware before committing:

```bash
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | head
```

Run more `worker` replicas if code runs start queueing; they coordinate through
the job queue and need no other changes.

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
