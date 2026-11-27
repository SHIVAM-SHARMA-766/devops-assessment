# ADR-0001: Scaling the sandbox lab workers horizontally

**Status:** Proposed — seam accepted, build deferred
**Date:** 2026-11-27
**Deciders:** the platform owner

This is a design record, not a built feature. It lives in `docs/` rather than
`ARCHITECTURE.md` on purpose: `ARCHITECTURE.md` describes what the system *is*,
and none of this is yet. What follows is the decision about *when* and *how* to
cross the one wall the platform has left, so that the day it must be crossed is
a configuration change and not a rewrite.

## Context

Everything in this system scales the easy way except one thing.

The API is stateless behind a cookie; run two. Postgres and Valkey are ordinary
managed-or-single services with well-trodden scaling stories. The web tier is a
static bundle. None of these is the wall.

The wall is the **lab host**. A single `worker` process owns
`/var/run/docker.sock` and creates every sandbox container — exec runs, and the
long-lived lab terminals — on that one host. The capacity knob,
`SANDBOX_MAX_CONCURRENT`, is really a statement about *one machine's* memory:
each lab holds `SANDBOX_MEM_MB`, and when the host is full the backpressure in
[`handle_sandbox`](../backend/app/worker.py) queues the next candidate rather
than letting the host OOM. Raise the knob only as far as the box is big. That is
the ceiling: an exam with more simultaneous labs than one host can hold.

Two things are nailed to "one host", and both have to come loose before a second
one helps:

1. **The terminal path assumes a shared bridge.** When a candidate opens a lab,
   the API's WebSocket proxy
   ([`terminal` in `main.py`](../backend/app/main.py)) connects to
   `ws://{session.internal_host}:7681/ws`, where `internal_host` is the
   container's name. That resolves only because the API and the lab container
   sit on the same Docker sandbox network on the same host. A container created
   on a *second* host has a name the API cannot resolve and an address no local
   bridge routes to. The terminal would simply never connect.

2. **The warm pool assumes a single claimant.** The
   [warm pool](../backend/app/services/sandbox.py) is safe today because exactly
   one sandbox-lane consumer claims containers, so claims are serialised. Two
   worker nodes draining the same lane would race to claim the same warm
   container — `docker rename` is not a lock — and could hand one machine to two
   candidates.

Add to this the operating constraints that shape the whole product:

- **$0 during development and testing; minimal in production.** A second lab
  host is the first line item that actually costs money and cannot be exercised
  for free on a laptop. Multi-node behaviour is genuinely hard to test at $0.
- **Single-tenant now, a SaaS later** without a rewrite. The seam we cut here
  should also be the seam an `org_id` later rides on (see ADR-0002, when it
  exists).
- **One operator.** Whatever this becomes, it has to be runnable and debuggable
  by one person, not a platform team.

The honest reading of these forces: the platform does **not** need a second lab
host yet, and paying for one — or running an orchestrator to manage a fleet of
one — would spend money and complexity against a problem it does not have. But
the *shape* of the two couplings above is cheap to fix now and expensive to
fix under load. So the decision is about the seam, not the fleet.

## Decision

**Cut the seam now; defer the fleet.**

Introduce the idea of a **named worker node** and route the terminal through it,
so that "which host holds this lab" becomes a value the system carries rather
than an assumption it bakes in. Keep running exactly one node until an exam's
demand, measured on the dashboard the monitoring stack already provides, shows
one host is not enough. Only then stand up a second node — a step this ADR makes
a deployment change rather than a code change.

Concretely, the seam is three small pieces, each of which is correct and inert
with a single node:

- **A node identity.** Each worker process has a `NODE_ID` (default `"local"`)
  and, for the terminal, a reachable **edge address** for that node. One node:
  everything is `local`, nothing changes.
- **Sandbox sessions remember their node.** `SandboxSession` gains a `node_id`,
  stamped by the worker that created the container. One node: always `local`.
- **The terminal proxy routes by node.** The API looks at the session's
  `node_id`. For its own node it connects to the container directly, exactly as
  today. For another node it connects to that node's edge instead. One node: the
  "another node" branch is never taken.

What is deliberately **not** decided now: the fleet mechanism itself — whether a
second node is a hand-run VM, a Nomad job, or a Kubernetes `Job` — and the
cross-node warm-pool lock. Those are only built alongside the second node, and
Option A below is written so that choice stays open.

## Options considered

### Option A — Node-addressed workers (the seam, then hand-run nodes)

Each worker node registers an id and an edge address; sessions record the node
that owns their container; the API routes the terminal to the owning node's edge
(a thin WebSocket forwarder co-located with each worker). Jobs for a lab stay on
the node that started it; new labs are placed by the queue, which can grow from
one lane to one-lane-per-node when a second node appears.

| Dimension | Assessment |
|-----------|------------|
| Complexity | Low to cut the seam; Medium when the second node is actually added |
| Cost | $0 until a second host is wanted; then just the host |
| Scalability | Linear in hosts for the thing that is the ceiling |
| Testability at $0 | The seam is unit-testable with a stub node; true multi-node still needs two hosts |
| Operability | One operator can run it; a node is "a box running the worker" |
| Lock-in | None — no orchestrator dependency |

**Pros:** cheapest path to the seam; no new infrastructure to run the common
case; the `node_id` column is the same seam a later `org_id` wants; degrades to
exactly today's behaviour with one node.
**Cons:** placement and health-checking of nodes is hand-rolled (fine for a
handful of hosts, not for hundreds); the per-node terminal edge is a new small
component to write; warm-pool claims need a Valkey lock once a second node
exists.

### Option B — Hand placement to an orchestrator (Nomad / Kubernetes Jobs)

Stop creating containers over a local `docker.sock` and instead ask a scheduler
to place each lab as a job somewhere in a pool; reach the terminal through the
orchestrator's service discovery / an ingress.

| Dimension | Assessment |
|-----------|------------|
| Complexity | High — a scheduler to run, learn, secure, and debug |
| Cost | A control plane plus the pool; not $0, not minimal |
| Scalability | Excellent, far past what this product needs |
| Testability at $0 | Poor — needs a cluster even to exercise the happy path |
| Operability | Heavy for one person |
| Lock-in | To the orchestrator's model and failure modes |

**Pros:** placement, health, restart, and discovery are solved by someone else;
the obvious answer at genuine scale.
**Cons:** buys scale the product does not have with complexity and cost it
cannot justify; contradicts "$0 dev, minimal prod, one operator"; the
`docker.sock`-owning worker and its careful container hardening would be
rebuilt against the orchestrator's primitives.

### Option C — Sticky whole-session routing

Route the *entire* candidate session — API included — to a node with an
affinity ingress, so the terminal is always same-host because everything for
that candidate is same-host.

| Dimension | Assessment |
|-----------|------------|
| Complexity | Medium (affinity ingress) but spreads state assumptions into the API tier |
| Cost | Minimal |
| Scalability | By candidate, not by lab — uneven, and a hot exam still lands on one node |
| Testability at $0 | Moderate |
| Operability | Affinity bugs are miserable to debug |
| Lock-in | To the ingress's affinity behaviour |

**Pros:** no explicit node column; "same host" falls out of routing.
**Cons:** couples the stateless API to node affinity it otherwise does not need;
balances the wrong unit (candidates, not labs), so a single large exam does not
spread; affinity failures are subtle. Rejected.

### Option D — Vertical only (a bigger lab host)

Do nothing structural; when the ceiling is hit, rent a bigger box and raise
`SANDBOX_MAX_CONCURRENT`.

| Dimension | Assessment |
|-----------|------------|
| Complexity | None |
| Cost | Grows super-linearly at the top of the instance range |
| Scalability | Bounded by the largest single machine |
| Testability | N/A |
| Operability | Trivial |

**Pros:** genuinely the right first answer, and it is already available — the
knob exists. Buys a lot of headroom for no engineering.
**Cons:** a hard ceiling remains, and the last doublings of a single instance
are the expensive ones; it does nothing for the eventual SaaS story.

## Trade-off analysis

The real tension is **spending now versus spending later**, on two different
currencies.

Option B spends *money and complexity now* to buy scale the product will not use
for a long time, against a constraint that forbids exactly that. Option D spends
*nothing now* but leaves the wall standing and the terminal/warm-pool couplings
in place, so the eventual crossing is a rewrite under load. Option A spends a
*little engineering now* — three inert fields and a routing branch — to make the
eventual crossing a deployment step, while the common case stays precisely as
cheap and simple as today.

D and A are not rivals; they compose. Vertical scaling (D) is the correct first
response and buys the time in which A's seam sits unused but ready. The decision
is to take D's headroom *and* cut A's seam, and to not build A's fleet — or
choose its mechanism — until the monitoring the platform already has shows one
host is no longer enough.

## Consequences

**Easier:**
- The day a second lab host is needed, it is "run the worker on another box with
  a different `NODE_ID` and edge address", not a change to how terminals route.
- The `node_id` seam is the same shape a later multi-tenant `org_id` wants, so
  the SaaS pivot inherits it rather than re-cutting it.
- With one node the system is byte-for-byte today's behaviour, so the seam costs
  nothing to carry.

**Harder / to watch:**
- One more column and one routing branch to keep correct — including a test that
  the "remote node" branch is actually taken when `node_id` differs, since the
  single-node default would otherwise hide a broken remote path.
- Real multi-node behaviour still cannot be exercised at $0; the first true test
  needs a throwaway second host, and that test must happen *before* a live exam
  relies on it, not during one.
- The `docker.sock` blast radius is now multiplied by node count; each node is a
  full-trust container host and must be hardened (and, per the roadmap, rootless
  Docker / gVisor evaluated) before it is exposed.

**To revisit:**
- The warm-pool claim becomes a cross-node race the moment a second node drains
  the lane; a Valkey `SETNX` lock on the warm container's name, taken before the
  claim exec, is the intended fix and belongs with the second node, not before.
- Queue shape: one sandbox lane today; per-node lanes (or a placement step that
  assigns a node then enqueues to it) when nodes exist.

## Action items

Now (cheap, inert, single-node):
1. [ ] Add `NODE_ID` (default `local`) and a per-node terminal **edge address**
       to config; thread `NODE_ID` into the worker.
2. [ ] Add `SandboxSession.node_id`, stamped by the worker that creates the
       container (migration; default `local` for existing rows).
3. [ ] Make the terminal proxy branch on `session.node_id`: local → connect
       directly as today; remote → connect to that node's edge. Add a test that
       forces the remote branch against a stub so it cannot rot.
4. [ ] Write the per-node terminal **edge forwarder** interface (not necessarily
       the deployment) so the remote branch has something real to target.

Later (with the second node, not before):
5. [ ] Choose the fleet mechanism (hand-run VM first; reconsider an orchestrator
       only if node count climbs past a handful).
6. [ ] Add the Valkey lock around warm-pool claims.
7. [ ] Split the sandbox queue per node, or add a placement step.
8. [ ] Harden each node host; evaluate rootless Docker / gVisor for the enlarged
       `docker.sock` blast radius.
9. [ ] Run a real two-host test on throwaway infrastructure before any live exam
       depends on more than one node.

## Related

- The warm pool this builds on: `backend/app/services/sandbox.py`,
  `backend/app/worker.py` (see the "Phase 2" commits).
- The ceiling it raises: the single-host sandbox model in `ARCHITECTURE.md`
  §7 (Isolation) and §9 (Running it).
- The SaaS `org_id` seam this is meant to rhyme with: a future ADR-0002.
