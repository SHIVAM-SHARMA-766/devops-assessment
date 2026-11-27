# Productization roadmap

Taking the platform from "works on one box" to something that could run a real
hiring season, and later be offered to more than one team — without a rewrite
between the two.

The constraints that shape every choice here:

- **$0 while building and testing** — all of it runs on a laptop for free.
- **Minimal in production** — the running cost is a small VM, not a fleet.
- **Single-tenant now, a SaaS later.** One organisation today, but the seams are
  cut so a multi-tenant version is a change, not a rewrite.
- **One operator.** Everything has to be runnable and debuggable by one person.

Work lands as small PRs behind flags that default to today's behaviour, so each
step is safe to ship on its own and nothing changes until it is switched on.

## Done

### Phase 0 — getting online safely

- **TLS at the edge.** A Caddy profile (`--profile edge`) terminates HTTPS with a
  free, auto-renewing Let's Encrypt certificate — nothing to buy or rotate. This
  is also what unlocks the camera, microphone and screen capture invigilation
  needs, which browsers only grant over HTTPS. Off by default; local stays plain
  HTTP.
- **Backpressure and a capacity knob.** `SANDBOX_MAX_CONCURRENT` caps how many
  lab containers run at once; a full host queues the next candidate ("waiting for
  a free machine") instead of piling on another until it OOMs.

### Phase 1 — knowing what it is doing

- **A `/metrics` endpoint** in Prometheus format, built from Postgres and Valkey
  at scrape time (no client library, correct across API workers): queue depth per
  lane, candidates sitting, exams live, lab containers, the backlog.
- **A monitoring stack** (`--profile monitoring`): Prometheus plus Grafana with a
  platform dashboard preloaded. Off by default, so it costs nothing until wanted.
- **Front-end error tracking, lightweight.** A render or runtime error in a
  browser posts to the API, which logs it (searchable by request id) and bumps a
  counter — a release that breaks a page shows as a step on the dashboard. No
  third-party service, no bundle weight.

### Phase 2 — scale and speed

- **Route-level code splitting.** The admin console and the candidate app no
  longer ship together; the initial JS dropped from 152 kB to 70 kB gzipped, so a
  candidate on a hall's wifi loads a shell, not the whole app.
- **A warm pool of lab containers** (`SANDBOX_WARM_POOL`). Spare labs boot ahead
  of demand so opening one is instant rather than a wait. Built to keep the flag
  isolation intact — a warm container holds no flag and runs no shell until it is
  claimed — and to count against the capacity cap so it can never cause the OOM
  the cap prevents. Off by default.
- **The multi-node seam** ([ADR-0001](adr-0001-horizontal-sandbox-workers.md)).
  A lab now records which node created it, and the terminal proxy routes by that
  node — so the day a second worker host is added, the terminal still finds the
  machine. Inert with one node; byte-for-byte today's behaviour.

## Deferred — built when demand justifies the cost

- **The horizontal fleet.** The seam is in; the fleet is not. A second lab host,
  its terminal forwarder's deployment, per-node queue lanes, and a cross-node
  lock on warm-pool claims are built alongside the real second host — not before,
  because a second host is the first line item that actually costs money and
  cannot be exercised for free. Vertical scaling (a bigger lab box plus the
  capacity knob) is the correct first answer and buys the time until then.
- **CI/CD deploy via GHCR.** Blocked on GitHub Actions billing on the account;
  validated by the local suite in the meantime.
- **A connection pooler (pgbouncer).** Premature until the API runs more than one
  replica against one database.
- **An uptime alert** on top of `/metrics` / `/health`.

## Later — the SaaS turn

- **A tenant seam (`org_id`).** When the first second organisation appears, an
  `organizations` table and an `org_id` on the scoped rows, cut to rhyme with the
  node seam above rather than re-cutting it. A future ADR-0002 when it is due.
- **Hardening for a shared world.** Rootless Docker or gVisor to shrink the
  `docker.sock` blast radius per node; Dependabot and image scanning; a pentest
  before anyone else's candidates sit on it.

## Known limitations

These are real and left as they are on purpose; they are written down so nobody
rediscovers them the hard way.

- **Editing a question while its exam is live** can blank it for the candidates
  sitting it — the answer-deciding fields are replaced wholesale and an
  in-progress attempt loses the options it froze. Left unfixed deliberately; the
  intended fix is to refuse edits to a served question and offer "copy to a new
  version" plus an audited regrade.
- **Live invigilation needs HTTPS**, so it is unusable over plain `http` until the
  edge is on (Phase 0 provides it).
- **One admin-UI check** (`"Keep it fresh"`, in `tests/ui/test_admin_ui`) times
  out and is uninvestigated — present on `main` independent of recent work, so
  not a regression; still, worth a look before trusting the wizard's Questions
  step.
- **The network-lockdown test needs root** and is skipped on dev machines; CI
  applies the firewall and exercises it.
