# Product Review — devops-assessment

**Date:** 2026-12-15
**Reviewer lens:** industry-grade product review — UI, UX, functionality, and product logic
**Build reviewed:** branch `phase-2-close-docs` (Phases 0–2 merged + node-seam/docs PRs open); full stack running locally
**Scope:** candidate exam experience, admin console, design system, product correctness. Not a security audit (hardening already reviewed separately) and not a performance load test.

---

## 1. Verdict

This is a **mature, genuinely well-built product**, not a prototype. The engineering judgment on the things that actually decide an exam platform's fate — an honest clock, no lost answers, a screen that works on a cheap phone, a candidate who is never confused about whether their work is saved — is better than most commercial exam tools. The design system is consistent and the UX discipline is *verified by tests*, which is rare.

The gaps are not foundational. They are: **one data-loss-grade functional bug**, a **handful of product-rule inconsistencies** (popups/palette) that are worth a conscious decision rather than drift, and **polish/completeness debt** (dead theming scaffold, uneven a11y coverage on admin screens). None of these block the current single-tenant use; two of them would block calling it "industry-grade" to a paying customer.

**If I had to rank the work before this is a product someone pays for:**
1. Fix the mid-exam question-edit data loss (HIGH).
2. Decide and reconcile the popup/palette direction (HIGH — it contradicts your own stated product rule).
3. Close the a11y gap on admin interactive widgets, and remove the dead dark-mode scaffold (MEDIUM).

---

## 2. What is genuinely strong

These are not participation trophies — they are the hard parts, done right.

- **The clock is server-authoritative, not a client countdown.** `ExamRunner.tsx` ticks locally every second for smoothness but re-syncs `remaining_seconds` from the server on an interval (`ExamRunner.tsx:180-185`). This resists clock tampering and drift — the single most important correctness property of a timed exam, and the one most products get wrong.
- **Draft-autosave and answer-submit are two distinct states, on purpose.** The `SaveState`/`AnswerBox` comment (`ExamRunner.tsx:837-841`) — *"Collapsing the two into one green tick is what makes people submit the same answer four times"* — is real product thinking. "Draft autosaved {time}" vs "Answer submitted {time}. You can still change it." is exactly the right model.
- **The question navigator is colour-blind safe by construction.** Each of the five states is a *shape* as well as a colour (filled square / ring / dashed outline), see `STATE_STYLE` (`ExamRunner.tsx:63-71`). Someone who can't separate green from amber still reads the grid.
- **Offline is a first-class state.** `online` state + `SaveState` surfaces "offline" and a pending count rather than silently dropping saves (`ExamRunner.tsx:119, 844`).
- **Heavy libraries are code-split where it matters.** CodeMirror and xterm load only when a candidate reaches a coding/lab question (`ExamRunner.tsx:10-11`), with an honest "Loading the {what}…" placeholder. The in-code rationale — "a hall full of phones on the same wifi" — shows the author is designing for the real deployment, not the dev laptop.
- **UX is verified, not asserted.** `tests/ui/test_ux.py` checks, in a real browser: keyboard-only form completion and visible focus, screen-reader labelling of every input, no horizontal overflow on a 390px phone, body text never below 12px, 36px minimum tap targets, login errors that are announced (`role=alert`) *and* don't leak which half was wrong, and preserved input after a failed submit. This is a higher verified-UX bar than most shipping SaaS.
- **Empty / loading / error are first-class primitives.** `Loading`, `EmptyState`, `ErrorState`, `ErrorBoundary` all exist in the component library (`components/ui.tsx`) and `ErrorBoundary` reports to the backend. The design system has semantic CSS tokens and a `:focus-visible` ring, so accessibility isn't bolted on.
- **The component library is complete and consistent.** Buttons with real variants/sizes/loading, `Field`, `Table`/`Row`, `Tabs`, `Badge`, `Stat`, `ProgressBar`, a promise-based `useConfirm`. New screens compose primitives rather than reinventing them.

The takeaway: the foundation is trustworthy. The findings below are about finishing, not rebuilding.

---

## 3. Findings

Severity: **HIGH** (blocks "industry-grade"/paid), **MEDIUM** (polish/completeness debt), **LOW** (nice-to-have).

### HIGH-1 — Editing a question while an attempt is live loses the candidate's answer
*Functionality / product logic.* Known and currently left unfixed on purpose (tracked in internal notes). For a self-hosted exam tool used by one operator this is a documented footgun; for a product it is **data-loss-grade**: an admin fixing a typo mid-exam can blank the question for candidates who are mid-answer. An exam platform's core promise is "your work is safe." This is the one bug that breaks that promise.

**Recommendation (pick one):**
- **Lock editing** of any question that belongs to an exam with a live/in-progress attempt — grey the edit action with a tooltip ("A candidate is sitting this now"). Smallest, safest fix.
- **Copy-on-write versioning** — an edit forks a new question version; live attempts keep the version they started on. More work, but it's the SaaS-correct answer and you already have versioning on the roadmap.

### HIGH-2 — Modals/popups are used pervasively, against your own stated product rule
*UX consistency / product logic.* The product uses `<Modal>` in **11 places**, including candidate-facing destructive/irreversible flows:
- Candidate: "Submit your exam?" (`ExamRunner.tsx:1134`), "Move on to Part 2 · Practical?" (`ExamRunner.tsx:1107`), "Jump to question" (`ExamRunner.tsx:811`).
- Admin: delete exam, "Add questions from the bank", "Assign candidates", subjects, rename tag, re-evaluate answer, apply review decisions.

Two concrete problems:
1. **It contradicts the "no popups — use pages/inline forms/layout panels" direction** you've set elsewhere. Right now the two products have diverged. Decide deliberately: either this product is exempt, or these should migrate to pages/panels. Drift is the worst outcome.
2. **The modal is dismissible by `Escape` and by backdrop click** (`ui.tsx:298, 308`). For the candidate *submit* dialog that's benign (dismiss = don't submit). But any modal that holds unsaved input (e.g. "Assign candidates", "Add questions from the bank") can be discarded by a stray click on the backdrop — under exam-day time pressure that's a real loss-of-work surface.

**Recommendation:** At minimum, for modals that contain a form or an irreversible action, disable backdrop-dismiss (require the explicit Cancel/Close button) and keep `Escape`. Strategically, bring this product in line with your pages/panels rule — the candidate "Jump to question" and the admin "Add questions" flows are the obvious first two to move onto a panel/page.

### HIGH-3 — Proctoring is configurable but unusable in the intended environment
*Product logic.* The proctor stack exists and is wired (`ProctorGate.tsx`, `proctor.ts`, `require_camera`/`require_screen`/`require_mic` on the exam payload). But camera/screen capture requires a secure context (HTTPS), and the platform runs over plain HTTP until the VM/TLS move. **An exam configured with `require_camera` will gate every candidate who physically cannot grant it over HTTP** — i.e. the feature is a trap in the current deployment.

**Recommendation:** Until HTTPS ships, either hide/disable the proctoring toggles in the exam wizard when the server detects a non-secure context, or show an unmissable admin warning at publish time ("Camera/screen proctoring needs HTTPS; candidates on this server won't be able to start"). This is a 1-hour guardrail that prevents a ruined exam sitting.

### MEDIUM-1 — Dark mode is dead scaffolding that lies to the next maintainer
*UI / code honesty.* `tailwind.config.js` declares `darkMode: ["selector", '[data-theme="dark"]']`, and `index.css` carries a comment implying tokens are defined "once for light and once for dark" — but there is **no `[data-theme="dark"]` token block**, **zero `dark:` utility classes** anywhere in `frontend/src`, and `ThemeProvider` actively *removes* any stored theme and pins `data-theme="light"` (`ui.tsx:62-68`). Light-only is a perfectly defensible product decision for an exam tool (consistency, no surprises under stress). The problem is the leftover wiring: it tells a future reader dark mode exists when it doesn't.

**Recommendation:** Pick one and commit. Either (a) delete the `darkMode` config line and the misleading CSS comment and keep `ThemeProvider` as the "pin to light" it already is, or (b) actually ship the dark token block. Given your constraints, (a) is the right call — 15 minutes, removes a future-bug.

### MEDIUM-2 — Accessibility coverage is uneven between candidate and admin surfaces
*UX / a11y.* The candidate flow and the login/register/tables are held to a high, *tested* a11y bar. But only ~28 of ~40 frontend source files contain any `aria-`/`role` usage, and `test_ux.py` concentrates on login, register, candidate screens, and admin *tables* — not the admin *interactive widgets* (Monitor live view, ReviewQueue bulk-apply, the exam wizard's drag/assign steps). Modals set `role="dialog" aria-modal="true"` (`ui.tsx:309`) but have **no focus trap, no initial-focus move, and no `aria-labelledby`** pointing at the title — so a keyboard/screen-reader user can tab out of an open dialog into the page behind it.

**Recommendation:** (1) Add focus trap + initial focus + `aria-labelledby={titleId}` to the shared `Modal` — one fix, fixes all 11 call sites. (2) Extend `test_ux.py` with a keyboard pass over Monitor and ReviewQueue so the admin side is held to the same verified bar as the candidate side.

### MEDIUM-3 — A Ctrl+K command palette is live, also against the stated product rule
*UX consistency.* `CommandPalette` (⌘K/Ctrl-K) is mounted globally in `Layout.tsx:92`. Same reconciliation issue as HIGH-2: it contradicts the "no Ctrl+K palette" direction. It's lower severity because it's admin-only and additive (doesn't block anything), but it's the same drift. Decide: keep it as a deliberate exception for this product, or remove it.

### LOW-1 — "Submit answer" / "Resubmit" on short-answer submits on Enter
*UX.* `AnswerBox` submits the answer when the candidate presses Enter in the field (`ExamRunner.tsx:1016`). For a single-line short answer that's a reasonable convenience, but it's worth confirming it can't fire an accidental submit on a multi-line intent. Low risk; flag for a quick manual check, not a code change yet.

### LOW-2 — The `Modal` body scrolls at `max-h-[68vh]` with no visible scroll affordance
*UI polish.* Wide modals ("Add questions from the bank") cap body height and scroll internally (`ui.tsx:319`). On a tablet this can hide that more content exists below the fold. Minor — a subtle top/bottom fade or a count ("showing 12 of 40") would make it obvious.

---

## 4. Dimension scorecard

| Dimension | Grade | One-line |
|---|---|---|
| Candidate UX (exam-taking) | **A** | Server clock, honest save states, colour-blind-safe, offline-aware, mobile-tested. Best part of the product. |
| Visual / UI design system | **A−** | Consistent tokens, complete primitives, focus-visible. Marred only by the dead dark-mode scaffold. |
| Admin UX | **B+** | Complete and competent; heavier reliance on modals and lighter verified-a11y than the candidate side. |
| Functional correctness | **B** | Strong, except the one HIGH data-loss bug on mid-exam edits. |
| Product logic / rules fit | **B** | Sound core; drifts from your own "no popups / no palette" rule and ships a proctoring trap under HTTP. |
| Accessibility | **B+** | Genuinely good and *tested* on the candidate path; uneven on admin widgets and modals. |
| Perf posture (front end) | **A−** | Route-level and heavy-lib code-splitting done deliberately for the real network. |

---

## 5. Suggested order of work

1. **HIGH-1** lock question edits while an attempt is live (ship the lock now; versioning later with the SaaS phase).
2. **HIGH-3** gate the proctoring toggles behind a secure-context check / publish-time warning.
3. **HIGH-2** reconcile the modal direction; at minimum disable backdrop-dismiss on form/irreversible modals.
4. **MEDIUM-1** delete the dead dark-mode scaffold.
5. **MEDIUM-2** add focus-trap/`aria-labelledby` to the shared `Modal` and extend `test_ux.py` to the admin widgets.
6. **MEDIUM-3 / LOW-\*** decide on the palette; polish items as capacity allows.

Items 1–4 are a day of work and would move the functional/product-logic grades from B to A−. The foundation does not need to change.

---

## 6. Addressed in this change

- **HIGH-1 — ✅ Fixed.** A question that belongs to a live exam, or one still being sat, is frozen: the bank refuses to edit or delete it (`admin_bank.py` `locking_exams` + 409 on PUT/DELETE), and the editor shows the freeze and disables Save before the author starts. It thaws once the exam is stopped and everyone sitting it has finished — then it can be set Live again. Keyed on in-progress attempts as well as on Live, because closing an exam does not end the attempts inside it. Covered by `tests/test_question_lock.py` (17 checks).
- **HIGH-2 — ✅ Fixed (pragmatic).** `Modal` gained a `persistent` flag that ignores a backdrop click (keeping the explicit Close button and Escape), applied to every dialog that holds typed-in work or an irreversible action. The larger "move these onto pages/panels" question is still open and deliberately left for a product decision.
- **HIGH-3 — ✅ Fixed.** The exam wizard warns, inline, when invigilation is switched on while the server is not on a secure context — the camera/screen/mic would otherwise stop every candidate at the door over plain HTTP.
- **MEDIUM-1 — ✅ Fixed.** The dead dark-mode scaffold (the `darkMode` selector and the comment implying dark tokens exist) is gone; the product is documented as light-only on purpose.

Still open from this review: MEDIUM-2 (modal focus-trap + `aria-labelledby`, admin-widget a11y tests), MEDIUM-3 (the Ctrl+K palette decision), LOW-1/2.
