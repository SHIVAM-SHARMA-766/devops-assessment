import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { Badge, Button, Icon } from "../components/ui";
import { QuestionMeta, timeLeft } from "../candidate/ExamRunner";
import { CandidateQuestion } from "./QuestionPreview";

/**
 * Sitting the exam, without sitting it.
 *
 * The card on the editor's right says what a question looks like. It does not
 * say what the exam feels like: a clock running down, a palette filling in, a
 * question you have to come back to, a submit button you are not sure about.
 * That is the thing an author is trying to judge and could only judge by
 * registering a candidate and taking the paper themselves.
 *
 * It fills the browser window and stops there. The candidate's runner takes the
 * whole display, because there the point is that nothing else is reachable —
 * here the point is that an author can look and leave.
 *
 * What is shared with the real runner is what would be wrong to get wrong: the
 * question payload, the component that draws it, the metadata line and the
 * clock's format. The chrome around it is drawn here. That line is deliberate —
 * if this timer were styled a pixel differently nobody is mis-scored, but a
 * question drawn differently is the bug this codebase has already paid for
 * twice.
 */
export function TryExam({ exam, questions, onClose }: {
  exam: { title: string; duration_minutes: number; negative_marking?: boolean };
  questions: any[];
  onClose: () => void;
}) {
  const [at, setAt] = useState(0);
  const [answers, setAnswers] = useState<Record<number, any>>({});
  const [marked, setMarked] = useState<Set<number>>(new Set());
  const [remaining, setRemaining] = useState(exam.duration_minutes * 60);
  const [done, setDone] = useState(false);

  // A clock that actually moves. A static "90:00" tells an author nothing
  // about whether the paper fits the time.
  useEffect(() => {
    const tick = setInterval(() => setRemaining((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(tick);
  }, []);

  // The page behind it keeps its scroll position but stops scrolling, so a
  // stray wheel does not move something nobody can see.
  useEffect(() => {
    const was = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = was; };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") setAt((n) => Math.min(questions.length - 1, n + 1));
      if (e.key === "ArrowLeft") setAt((n) => Math.max(0, n - 1));
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [questions.length, onClose]);

  const current = questions[at];
  const answered = useMemo(() => new Set(
    Object.entries(answers)
      .filter(([, a]) => a && (a.option_id || (a.option_ids ?? []).length || (a.text ?? "").trim()))
      .map(([id]) => Number(id))), [answers]);
  const percent = questions.length ? (answered.size / questions.length) * 100 : 0;
  const low = remaining < 600;

  // Rendered straight into the body. It is opened from inside a sticky
  // column, and `position: sticky` creates a stacking context of its own — so
  // an overlay nested in one is trapped inside it however high its z-index,
  // and the admin sidebar paints over the left of the exam. Nothing above it
  // in the page can clip it or stack over it from here.
  const portal = (node: React.ReactNode) => createPortal(node, document.body);

  if (!current) {
    return portal(
      <div className="fixed inset-0 z-[100] grid place-items-center bg-app p-8 text-center">
        <div>
          <p className="text-sm text-ink">There is nothing to sit yet.</p>
          <Button className="mt-3" variant="secondary" onClick={onClose}>Close</Button>
        </div>
      </div>);
  }

  return portal(
    <div className="fixed inset-0 z-[100] flex flex-col bg-app">
      {/* Said once, plainly, at the top. An author who forgets this is a
          preview and reports a bug about marks not saving has been misled by
          us, not by themselves. */}
      <div className="flex flex-wrap items-center gap-2 bg-ink px-4 py-1.5 text-xs text-app">
        <Icon name="eye" className="h-3.5 w-3.5" />
        <span>Preview — the clock is real, nothing else is. No answer here is recorded.</span>
        <button onClick={onClose} className="ml-auto underline underline-offset-2">
          Leave the preview (Esc)
        </button>
      </div>

      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
          <span className="truncate text-sm font-medium text-ink">{exam.title}</span>
          <Badge tone="slate">{answered.size}/{questions.length} answered</Badge>
          <div className="ml-auto flex items-center gap-2">
            <span className={`rounded-lg border px-3 py-1 text-[15px] font-semibold tabular-nums
                              ${low ? "border-warn bg-warn-soft text-warn"
                                    : "border-line bg-raised text-ink"}`}>
              {timeLeft(remaining)} left
            </span>
            <Button size="sm" onClick={() => setDone(true)}>Submit exam…</Button>
          </div>
        </div>
        <div className="h-1 w-full bg-sunken">
          <div className="h-full bg-ink transition-[width] duration-500"
               style={{ width: `${percent}%` }} />
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-[1600px] flex-1 gap-5 overflow-hidden px-4 py-4">
        <main className="flex min-w-0 flex-1 flex-col overflow-y-auto">
          <div className="card flex flex-col">
            <div className="border-b border-line px-6 py-3">
              <QuestionMeta q={{ ...current,
                                 state: marked.has(current.question_id) ? "marked" : "visited" } as any}
                            negative={exam.negative_marking !== false}
                            onMark={() => setMarked((m) => {
                              const next = new Set(m);
                              next.has(current.question_id)
                                ? next.delete(current.question_id)
                                : next.add(current.question_id);
                              return next;
                            })} />
            </div>
            <div className="px-6 py-6">
              {/* The two types that need a machine behind them are shown but
                  said plainly: a terminal and a code runner belong to an
                  attempt, and pretending otherwise would be the one thing a
                  preview must not do. */}
              {(current.type === "practical" || current.type === "programming") && (
                <p className="mb-4 flex items-start gap-2 rounded-lg border border-line bg-raised
                              px-3 py-2 text-xs text-ink-muted">
                  <Icon name="terminal" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <span>
                    {current.type === "practical"
                      ? "A candidate gets a Linux shell beside this question."
                      : "A candidate gets a code editor, their language, and the sample tests to run."}
                    {" "}It is started for a real attempt, so it is not here.
                  </span>
                </p>
              )}
              <CandidateQuestion payload={current} bare className="border-0"
                                 answer={answers[current.question_id]}
                                 onAnswer={(payload) =>
                                   setAnswers((a) => ({ ...a, [current.question_id]: payload }))} />
            </div>
          </div>

          <div className="mt-4 flex items-center gap-2">
            <Button variant="secondary" disabled={at === 0} onClick={() => setAt(at - 1)}>
              Previous
            </Button>
            <Button variant="secondary" disabled={at + 1 >= questions.length}
                    onClick={() => setAt(at + 1)}>
              Next
            </Button>
            <span className="ml-auto text-xs text-ink-muted">
              Arrow keys move between questions
            </span>
          </div>
        </main>

        <aside className="hidden w-56 shrink-0 overflow-y-auto xl:block">
          <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
            Questions
          </p>
          <div className="flex flex-wrap gap-1.5">
            {questions.map((q, n) => {
              const isAnswered = answered.has(q.question_id);
              const isMarked = marked.has(q.question_id);
              return (
                <button key={n} onClick={() => setAt(n)}
                        title={`${q.type} · ${q.marks} marks`}
                        className={`relative h-8 w-8 rounded text-xs tabular-nums transition ${
                          n === at ? "bg-accent font-medium text-ink-inverse"
                            : isAnswered ? "bg-ok-soft text-ok"
                            : "bg-sunken text-ink-muted hover:bg-hover"}`}>
                  {n + 1}
                  {isMarked && (
                    <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-warn" />
                  )}
                </button>
              );
            })}
          </div>
          <dl className="mt-4 space-y-1 text-xs text-ink-muted">
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded border border-ok/40 bg-ok-soft" /> answered
            </div>
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded border border-line-strong bg-sunken" /> not yet
            </div>
            <div className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-warn" /> marked for review
            </div>
          </dl>
        </aside>
      </div>

      {done && (
        <div className="fixed inset-0 z-10 grid place-items-center bg-slate-950/50 p-4"
             onMouseDown={(e) => e.target === e.currentTarget && setDone(false)}>
          <div role="dialog" aria-modal="true"
               className="w-full max-w-md rounded-xl border border-line bg-surface p-5">
            <h2 className="text-[15px] font-semibold text-ink">Nothing was submitted</h2>
            <p className="mt-1.5 text-sm text-ink-muted">
              A candidate would see a receipt here: what was answered, what was left,
              and that it has been received. They are never shown a score.
            </p>
            <p className="mt-3 text-sm text-ink">
              You answered {answered.size} of {questions.length} with{" "}
              {timeLeft(remaining)} on the clock.
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setDone(false)}>Keep looking</Button>
              <Button onClick={onClose}>Leave the preview</Button>
            </div>
          </div>
        </div>
      )}
    </div>);
}
