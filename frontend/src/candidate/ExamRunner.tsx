import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { Badge, Button, Icon, Loading, Modal, Spinner } from "../components/ui";
import { useToast } from "../lib/toast";
import { LabTerminal } from "./Terminal";
import { CodeWorkspace } from "./CodeWorkspace";
import { Lockout } from "./Lockout";
import { Markdown } from "../components/Markdown";

interface Question {
  position: number; state: string; question_id: number; type: string;
  tags?: string[]; difficulty: string; title: string; body_md: string;
  marks: number; negative_marks: number; section: string | null;
  answer: Record<string, any>;
  has_hint?: boolean;
  group?: "theory" | "practical";
  options?: { id: number; text: string }[];
  msq_scoring?: "all_or_nothing" | "partial";
  languages?: { key: string; label: string; starter: string }[];
  sample_tests?: { name: string; stdin: string; expected_stdout: string }[];
  hidden_test_count?: number;
}

interface AttemptPayload {
  attempt: { id: number; status: string; remaining_seconds: number; violation_count: number; flagged: boolean };
  exam: { id: number; title: string; allow_navigation: boolean; require_fullscreen: boolean;
          negative_marking: boolean;
          violation_warn_at: number; violation_flag_at: number; violation_autosubmit_at: number };
  questions: Question[];
}

/**
 * The five navigator states.
 *
 * Each one is a shape as well as a colour: a filled square, a ring, a dotted
 * outline. Someone who cannot separate green from amber still reads the grid.
 */
const STATE_STYLE: Record<string, string> = {
  not_visited: "border-dashed border-line-strong bg-surface text-ink-faint",
  visited: "border-line-strong bg-surface text-ink",
  answered: "border-ink bg-ink text-app",
  marked: "border-warn bg-warn-soft text-warn font-semibold",
  answered_marked: "border-warn bg-ink text-app font-semibold",
};

const STATE_LABEL: Record<string, string> = {
  not_visited: "Not seen", visited: "Seen", answered: "Answered",
  marked: "Marked", answered_marked: "Answered & marked",
};

const PARTS = [
  { key: "theory", label: "Theory", ordinal: "Part 1" },
  { key: "practical", label: "Practical", ordinal: "Part 2" },
] as const;

/**
 * Minutes only until the last ten, then seconds.
 *
 * A seconds counter running for an hour is a metronome for anxiety, and it is
 * never the information the candidate needs at that range. It appears when it
 * starts to matter.
 */
function timeLeft(seconds: number): string {
  if (seconds >= 600) return `${Math.ceil(seconds / 60)} min`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function stamp(d = new Date()): string {
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

export function ExamRunner() {
  const { attemptId } = useParams();
  const id = Number(attemptId);
  const nav = useNavigate();
  const toast = useToast();

  const [data, setData] = useState<AttemptPayload | null>(null);
  const [error, setError] = useState("");
  const [index, setIndex] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [saving, setSaving] = useState<"idle" | "saving" | "saved">("idle");
  const [pending, setPending] = useState(0);
  const [online, setOnline] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [showNav, setShowNav] = useState(false);
  const [showSubmit, setShowSubmit] = useState(false);
  const [lockout, setLockout] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);
  const [gate, setGate] = useState(false);
  const [part2Open, setPart2Open] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);
  const warned = useRef<Set<number>>(new Set());
  const lastEvent = useRef<{ type: string; at: number }>({ type: "", at: 0 });

  const answers = useRef<Record<number, any>>({});
  const saveTimer = useRef<Record<number, number>>({});

  // ---------------------------------------------------------------- load ---
  const load = useCallback(async () => {
    try {
      const payload = await api.get<AttemptPayload>(`/candidate/attempts/${id}`);
      payload.questions.forEach((q) => { answers.current[q.question_id] = q.answer ?? {}; });
      setData(payload);
      setRemaining(payload.attempt.remaining_seconds);
      // Someone who already answered a practical question has passed the gate
      // before, so re-entering the exam must not lock them out of their work.
      setPart2Open(payload.questions.some(
        (q) => q.group === "practical" && q.state !== "not_visited"));
      if (payload.attempt.status !== "in_progress") nav(`/attempts/${id}/result`, { replace: true });
    } catch (e: any) { setError(e.message || "Could not load the exam"); }
  }, [id, nav]);

  useEffect(() => { load(); }, [load]);

  // The exam is over, so the browser should stop behaving like it is not.
  // Guarded because exiting when not in fullscreen throws. Defined above the
  // effects that list it as a dependency: a useCallback referenced earlier in
  // the render is a temporal dead zone error, which the bundler does not catch.
  const leaveFullscreen = useCallback(async () => {
    if (!document.fullscreenElement) return;
    try { await document.exitFullscreen(); } catch { /* nothing useful to do */ }
  }, []);

  // ------------------------------------------------- server-owned clock ----
  useEffect(() => {
    // Ticking locally keeps the display smooth; the server is re-read often so
    // a tampered client clock cannot buy time.
    const tick = setInterval(() => setRemaining((r) => Math.max(0, r - 1)), 1000);
    const sync = setInterval(async () => {
      try {
        const t = await api.get<{ remaining_seconds: number; status: string }>(
          `/candidate/attempts/${id}/time`);
        setRemaining(t.remaining_seconds);
        setOnline(true);
        if (t.status !== "in_progress") {
          await leaveFullscreen();
          nav(`/attempts/${id}/result`, { replace: true });
        }
      } catch { setOnline(false); }
    }, 15000);
    return () => { clearInterval(tick); clearInterval(sync); };
  }, [id, nav, leaveFullscreen]);

  // Two warnings across ninety minutes, and no more. A banner every ten
  // minutes teaches people to ignore banners.
  useEffect(() => {
    for (const [at, text] of [
      [600, "10 minutes left."],
      [60, "1 minute left. Everything you've answered is saved and will be submitted automatically at 0:00."],
    ] as [number, string][]) {
      if (remaining <= at && remaining > at - 5 && !warned.current.has(at)) {
        warned.current.add(at);
        setWarning(text);
      }
    }
  }, [remaining]);

  // ------------------------------------------------------ anti-cheat -------
  const violations = data?.attempt.violation_count ?? 0;
  const flagged = data?.attempt.flagged ?? false;

  const report = useCallback(async (type: string, message: string) => {
    // One alt-tab fires visibilitychange AND blur, milliseconds apart. Without
    // this guard a single switch away is counted twice and flags an honest
    // candidate at half the configured threshold. Kept short so two genuine
    // departures a second apart are still counted separately.
    const now = Date.now();
    if (now - lastEvent.current.at < 800) return;
    lastEvent.current = { type, at: now };

    setLockout(message);
    try {
      const r = await api.post<{ action: string; violation_count: number; flagged: boolean }>(
        `/candidate/attempts/${id}/events`, { type, payload: {} });
      setData((d) => d && {
        ...d,
        attempt: { ...d.attempt, violation_count: r.violation_count, flagged: r.flagged },
      });
      if (r.action === "terminated") {
        nav(`/attempts/${id}/result`, { replace: true });
      }
    } catch { /* never block the candidate on event reporting */ }
  }, [id, nav]);

  useEffect(() => {
    if (!data || data.attempt.status !== "in_progress") return;

    const onVisibility = () => {
      if (document.hidden) report("TAB_SWITCH", "You switched to another tab or application.");
    };
    const onBlur = () => report("WINDOW_BLUR", "The exam window lost focus.");
    const onFullscreen = () => {
      if (!document.fullscreenElement && data.exam.require_fullscreen) {
        report("FULLSCREEN_EXIT", "You left full screen.");
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", onBlur);
    document.addEventListener("fullscreenchange", onFullscreen);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("fullscreenchange", onFullscreen);
    };
  }, [report, data?.attempt.status, data?.exam.require_fullscreen]);

  const returnToExam = useCallback(async () => {
    setLockout(null);
    if (data?.exam.require_fullscreen && !document.fullscreenElement) {
      try { await document.documentElement.requestFullscreen(); }
      catch { /* the browser may refuse without a fresh gesture; not fatal */ }
    }
    // Re-entering fullscreen fires fullscreenchange; do not let that re-lock.
    lastEvent.current = { type: "return", at: Date.now() };
  }, [data?.exam.require_fullscreen]);

  // ------------------------------------------------------------- saving ----
  const persist = useCallback(async (questionId: number, payload: any, state?: string) => {
    setSaving("saving");
    setPending((n) => n + 1);
    try {
      const r = await api.put<{ state: string }>(
        `/candidate/attempts/${id}/answers/${questionId}`, { payload, state });
      setData((d) => d && {
        ...d,
        questions: d.questions.map((q) => q.question_id === questionId ? { ...q, state: r.state } : q),
      });
      setSaving("saved");
      setOnline(true);
      setTimeout(() => setSaving("idle"), 1500);
    } catch (e: any) {
      setSaving("idle");
      if (e.status === 409) { toast.error(e.message); nav(`/attempts/${id}/result`, { replace: true }); }
      else setOnline(false);
    } finally {
      setPending((n) => Math.max(0, n - 1));
    }
  }, [id, nav, toast]);

  const answer = useCallback((questionId: number, payload: any, immediate = false) => {
    answers.current[questionId] = payload;
    setData((d) => d && {
      ...d, questions: d.questions.map((q) => q.question_id === questionId ? { ...q, answer: payload } : q),
    });
    window.clearTimeout(saveTimer.current[questionId]);
    // Debounced so typing does not fire a request per keystroke; choices save at once.
    saveTimer.current[questionId] = window.setTimeout(
      () => persist(questionId, payload), immediate ? 0 : 700);
  }, [persist]);

  const current = data?.questions[index];

  useEffect(() => { setHint(null); }, [current?.question_id]);

  useEffect(() => {
    if (!current) return;
    if (current.state === "not_visited") {
      api.post(`/candidate/attempts/${id}/visit/${current.question_id}`)
        .then(() => setData((d) => d && {
          ...d, questions: d.questions.map((q) =>
            q.question_id === current.question_id ? { ...q, state: "visited" } : q),
        }))
        .catch(() => {});
    }
  }, [current?.question_id, id]);

  // -------------------------------------------------------------- parts ----
  const parts = useMemo(() => PARTS.map((p) => {
    const items = (data?.questions ?? [])
      .map((q, i) => ({ q, i }))
      .filter(({ q }) => (q.group ?? "theory") === p.key);
    const answered = items.filter(
      ({ q }) => q.state === "answered" || q.state === "answered_marked").length;
    return { ...p, items, answered, total: items.length };
  }).filter((p) => p.total > 0), [data]);

  const stats = useMemo(() => {
    const qs = data?.questions ?? [];
    const answered = qs.filter((q) => q.state === "answered" || q.state === "answered_marked");
    const marked = qs.filter((q) => q.state === "marked" || q.state === "answered_marked");
    const unanswered = qs.filter((q) => q.state !== "answered" && q.state !== "answered_marked");
    return { answered, marked, unanswered, total: qs.length,
             percent: qs.length ? (answered.length / qs.length) * 100 : 0 };
  }, [data]);

  const hasPractical = parts.some((p) => p.key === "practical");
  const locked = useCallback((i: number) => {
    if (!data || part2Open) return false;
    return (data.questions[i]?.group ?? "theory") === "practical";
  }, [data, part2Open]);

  const go = useCallback((i: number) => {
    if (!data || i < 0 || i >= data.questions.length) return;
    if (locked(i)) { setGate(true); return; }
    setIndex(i);
  }, [data, locked]);

  const toggleMark = useCallback(() => {
    if (!current) return;
    const marked = current.state === "marked" || current.state === "answered_marked";
    persist(current.question_id, answers.current[current.question_id] ?? {},
            marked ? "answered" : "marked");
  }, [current, persist]);

  // Keys are a courtesy for fast candidates, never the only way to do anything.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      if (el?.isContentEditable || e.metaKey || e.ctrlKey || e.altKey) return;
      if (lockout || showSubmit || gate) return;
      if (e.key === "n" || e.key === "ArrowRight") { go(index + 1); }
      else if (e.key === "p" || e.key === "ArrowLeft") {
        if (data?.exam.allow_navigation) go(index - 1);
      }
      else if (e.key === "m") { toggleMark(); }
      else if (/^[1-9]$/.test(e.key) && current?.options) {
        const opt = current.options[Number(e.key) - 1];
        if (opt) {
          const multi = current.type === "msq";
          const sel: number[] = multi
            ? current.answer?.option_ids ?? []
            : current.answer?.option_id != null ? [current.answer.option_id] : [];
          if (multi) {
            const next = sel.includes(opt.id) ? sel.filter((x) => x !== opt.id) : [...sel, opt.id];
            answer(current.question_id, { option_ids: next }, true);
          } else {
            answer(current.question_id, { option_id: opt.id }, true);
          }
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, go, toggleMark, current, answer, data, lockout, showSubmit, gate]);

  const submit = async () => {
    setSubmitting(true);
    try {
      await api.post(`/candidate/attempts/${id}/submit`);
      await leaveFullscreen();
      nav(`/attempts/${id}/result`, { replace: true });
    } catch (e: any) {
      toast.error(e.message || "Could not submit");
      setSubmitting(false);
      setShowSubmit(false);
    }
  };

  if (error) return <div className="mx-auto max-w-lg p-10 text-center text-danger">{error}</div>;
  if (!data || !current) return <Loading label="Preparing your exam" />;

  const coding = current.type === "programming";
  const lab = current.type === "practical";
  const wide = coding || lab;
  const low = remaining < 600;

  const navigator = (
    <Navigator parts={parts} index={index} onPick={(i) => { go(i); setShowNav(false); }}
               locked={locked} marked={stats.marked} />
  );

  return (
    <div className="flex min-h-screen flex-col bg-app">
      {lockout && (
        <Lockout reason={lockout} violations={violations} flagged={flagged}
                 warnAt={data.exam.violation_warn_at}
                 autoSubmitAt={data.exam.violation_autosubmit_at}
                 remaining={remaining} onReturn={returnToExam} />
      )}

      {/* ----------------------------------------------------- part header -- */}
      <header className="sticky top-0 z-30 border-b border-line bg-surface">
        <div className="mx-auto flex w-full max-w-[1600px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5">
          {parts.map((p) => {
            const here = (current.group ?? "theory") === p.key;
            const shut = p.key === "practical" && !part2Open;
            return (
              <span key={p.key}
                    className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[13px]
                                ${here ? "border-ink bg-ink text-app"
                                       : "border-line bg-raised text-ink-muted"}`}>
                <span className="font-medium">{p.ordinal} · {p.label}</span>
                {shut
                  ? <><Icon name="lock" className="h-3 w-3" /><span className="text-xs">locked</span></>
                  : <span className="text-xs tabular-nums opacity-75">{p.answered}/{p.total}</span>}
              </span>
            );
          })}

          <SaveState saving={saving} online={online} pending={pending} />

          <div className="ml-auto flex items-center gap-2">
            <span aria-live="off"
                  className={`rounded-lg border px-3 py-1 text-[15px] font-semibold tabular-nums
                              ${low ? "border-warn bg-warn-soft text-warn" : "border-line bg-raised text-ink"}`}>
              {timeLeft(remaining)} left
            </span>
            <Button variant="secondary" size="sm" className="xl:hidden"
                    onClick={() => setShowNav(true)}>
              Questions {stats.answered.length}/{stats.total}
            </Button>
            <Button size="sm" onClick={() => setShowSubmit(true)}>Submit exam…</Button>
          </div>
        </div>

        <div className="h-1 w-full bg-sunken">
          <div className="h-full bg-ink transition-[width] duration-500"
               style={{ width: `${stats.percent}%` }} />
        </div>

        {flagged && (
          <p className="border-t border-warn/30 bg-warn-soft px-4 py-1.5 text-center text-xs text-warn">
            This attempt is flagged for review. Stay in the exam window.
          </p>
        )}
      </header>

      {warning && (
        <div role="status" aria-live="assertive"
             className="flex items-start gap-3 border-b border-warn/30 bg-warn-soft px-4 py-2.5 text-sm text-warn">
          <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0" />
          <p className="flex-1">{warning}</p>
          <button onClick={() => setWarning(null)}
                  className="shrink-0 text-xs underline underline-offset-2">dismiss</button>
        </div>
      )}

      {/* ------------------------------------------------------------ body -- */}
      <div className={`mx-auto flex w-full flex-1 gap-5 p-4
                       ${wide ? "max-w-[1600px]" : "max-w-[1400px]"}`}>
        <main className="flex min-w-0 flex-1 flex-col">
          {coding ? (
            <CodeWorkspace
              attemptId={id} questionId={current.question_id}
              title={current.title} body={current.body_md} hint={current.has_hint}
              marks={current.marks}
              languages={current.languages ?? []}
              answer={current.answer ?? {}}
              sampleTests={current.sample_tests ?? []}
              hiddenCount={current.hidden_test_count ?? 0}
              onChange={(payload) => answer(current.question_id, payload)}
              header={<QuestionMeta q={current} onMark={toggleMark} negative={data.exam.negative_marking} />}
            />
          ) : (
            <div className="card flex flex-col">
              <div className="border-b border-line px-6 py-3">
                <QuestionMeta q={current} onMark={toggleMark} negative={data.exam.negative_marking} />
              </div>

              <div className={`px-6 py-6 ${lab ? "grid gap-6 lg:grid-cols-[minmax(0,380px)_1fr]"
                                                : "mx-auto w-full max-w-[70ch]"}`}>
                <div className={lab ? "min-w-0" : ""}>
                <h2 className="text-[21px] font-semibold leading-snug text-ink">{current.title}</h2>
                {current.body_md && <Markdown source={current.body_md} className="mt-3" />}

                {current.has_hint && (
                  <div className="mt-4">
                    {hint ? (
                      <div className="rounded-lg border border-warn/30 bg-warn-soft px-4 py-3">
                        <p className="text-xs font-semibold uppercase tracking-wide text-warn">Hint</p>
                        <Markdown source={hint} className="mt-1 text-warn" />
                      </div>
                    ) : (
                      <Button variant="secondary" size="sm" onClick={async () => {
                        try {
                          const r = await api.post<{ hint: string }>(
                            `/candidate/attempts/${id}/hint/${current.question_id}`);
                          setHint(r.hint);
                        } catch { toast.error("No hint available"); }
                      }}>Show hint <span className="text-ink-faint">· costs 0 marks</span></Button>
                    )}
                  </div>
                )}

                <div className="mt-6">
                  {(current.type === "mcq" || current.type === "msq") && (
                    <ChoiceList question={current} onAnswer={answer} />
                  )}

                  {current.type === "short" && (
                    <AnswerBox
                      label="Your answer" placeholder="Type your answer"
                      value={current.answer?.text ?? ""}
                      submitted={current.state === "answered" || current.state === "answered_marked"}
                      onChange={(text) => answer(current.question_id, { text })}
                      onSubmit={() => persist(current.question_id,
                                              { text: current.answer?.text ?? "" })}
                    />
                  )}

                  {lab && (
                    <AnswerBox
                      label="Your answer (flag)" placeholder="FLAG{…}" mono
                      value={current.answer?.text ?? ""}
                      hint="Your flag is unique to you. Copying someone else's will not score."
                      submitted={current.state === "answered" || current.state === "answered_marked"}
                      onChange={(text) => answer(current.question_id, { text })}
                      onSubmit={() => persist(current.question_id,
                                              { text: current.answer?.text ?? "" })}
                    />
                  )}
                </div>
                </div>
                {lab && (
                  <div className="min-w-0">
                    <LabTerminal attemptId={id} questionId={current.question_id} />
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between gap-3 border-t border-line px-6 py-3">
                <Button variant="secondary" size="sm"
                        disabled={index === 0 || !data.exam.allow_navigation}
                        onClick={() => go(index - 1)}>← Previous</Button>
                <p className="hidden text-xs text-ink-faint sm:block">
                  <span className="kbd">1</span>–<span className="kbd">9</span> select ·{" "}
                  <span className="kbd">N</span> next · <span className="kbd">P</span> previous ·{" "}
                  <span className="kbd">M</span> mark
                </p>
                <Button size="sm" disabled={index >= data.questions.length - 1}
                        onClick={() => go(index + 1)}>Next →</Button>
              </div>
            </div>
          )}

          {coding && (
            <div className="mt-3 flex items-center justify-between gap-3">
              <Button variant="secondary" size="sm"
                      disabled={index === 0 || !data.exam.allow_navigation}
                      onClick={() => go(index - 1)}>← Previous</Button>
              <Button variant="secondary" size="sm" className="xl:hidden"
                      onClick={() => setShowNav(true)}>All questions</Button>
              <Button size="sm" disabled={index >= data.questions.length - 1}
                      onClick={() => go(index + 1)}>Next →</Button>
            </div>
          )}
        </main>

        <aside className="hidden w-[248px] shrink-0 xl:block">{navigator}</aside>
      </div>

      <Modal open={showNav} onClose={() => setShowNav(false)} title="Jump to question">
        {navigator}
      </Modal>

      <SubmitDialog open={showSubmit} onClose={() => setShowSubmit(false)}
                    stats={stats} remaining={remaining} busy={submitting}
                    onJump={(i) => { setShowSubmit(false); go(i); }}
                    questions={data.questions} onSubmit={submit} />

      <PartGate open={gate} onClose={() => setGate(false)}
                left={stats.unanswered.filter((q) => (q.group ?? "theory") === "theory").length}
                onGo={() => {
                  setPart2Open(true);
                  setGate(false);
                  const first = data.questions.findIndex((q) => q.group === "practical");
                  if (first >= 0) setIndex(first);
                }} />
    </div>
  );
}

/* ------------------------------------------------------------------ parts -- */

/**
 * Two save levels, because they mean different things to the candidate.
 *
 * "Draft autosaved" is the machine keeping up with their typing. "Answer
 * submitted" is them saying they are done with it. Collapsing the two into one
 * green tick is what makes people submit the same answer four times.
 */
function SaveState({ saving, online, pending }: {
  saving: "idle" | "saving" | "saved"; online: boolean; pending: number;
}) {
  if (!online) {
    return (
      <span className="flex items-center gap-1.5 rounded-lg bg-warn-soft px-2 py-1 text-xs text-warn">
        <Spinner className="h-3 w-3" />
        Reconnecting…{pending > 0 && ` ${pending} answer${pending === 1 ? "" : "s"} waiting to save`}
      </span>
    );
  }
  if (saving === "saving") {
    return <span className="flex items-center gap-1.5 text-xs text-ink-faint">
             <Spinner className="h-3 w-3" />saving</span>;
  }
  if (saving === "saved") {
    return <span className="flex items-center gap-1 text-xs text-ok">
             <Icon name="check" className="h-3 w-3" />Saved</span>;
  }
  return null;
}

function QuestionMeta({ q, onMark, negative }: {
  q: Question; onMark: () => void; negative: boolean;
}) {
  const marked = q.state === "marked" || q.state === "answered_marked";
  const kind: Record<string, string> = {
    mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
    practical: "Practical lab", programming: "Programming",
  };
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-sm font-semibold text-ink">Q{q.position}</span>
      <Badge tone="slate">{kind[q.type] ?? q.type}</Badge>
      <span className="text-xs text-ink-muted">
        {q.marks} mark{q.marks === 1 ? "" : "s"}
      </span>
      {/* Shown on every question it applies to, so it is never a surprise at
          the point it costs someone marks. */}
      {negative && q.negative_marks > 0 && (
        <span className="rounded border border-danger/30 bg-danger-soft px-1.5 py-0.5 text-xs text-danger">
          −{q.negative_marks} if wrong
        </span>
      )}
      {(q.tags ?? []).slice(0, 3).map((t) => (
        <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">{t}</span>
      ))}
      <Button variant={marked ? "secondary" : "ghost"} size="sm" className="ml-auto" onClick={onMark}>
        <Icon name="flag" className="h-3.5 w-3.5" />
        {marked ? "Unmark" : "Mark for review"}
      </Button>
    </div>
  );
}

function Navigator({ parts, index, onPick, locked, marked }: {
  parts: { key: string; label: string; ordinal: string; items: { q: Question; i: number }[];
           answered: number; total: number }[];
  index: number; onPick: (i: number) => void; locked: (i: number) => boolean;
  marked: Question[];
}) {
  const [filter, setFilter] = useState<"all" | "unanswered" | "marked">("all");

  const keep = (q: Question) =>
    filter === "all" ? true
    : filter === "unanswered" ? q.state !== "answered" && q.state !== "answered_marked"
    : q.state === "marked" || q.state === "answered_marked";

  return (
    <div className="card sticky top-[72px] p-3.5">
      <div className="flex items-center gap-1 text-xs">
        <span className="text-ink-faint">Filter</span>
        {(["all", "unanswered", "marked"] as const).map((f) => (
          <button key={f} onClick={() => setFilter(f)}
                  aria-pressed={filter === f}
                  className={`rounded px-1.5 py-0.5 capitalize transition
                              ${filter === f ? "bg-ink text-app"
                                             : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
            {f}
          </button>
        ))}
      </div>

      {parts.map((part) => {
        const items = part.items.filter(({ q }) => keep(q));
        return (
          <div key={part.key} className="mt-3.5">
            <p className="mb-1.5 flex items-baseline justify-between text-[11px] font-semibold
                          uppercase tracking-wider text-ink-faint">
              <span>{part.ordinal} · {part.label}</span>
              <span className="tabular-nums">{part.answered}/{part.total}</span>
            </p>
            {items.length === 0 ? (
              <p className="text-xs text-ink-faint">Nothing here.</p>
            ) : (
              <div className="grid grid-cols-5 gap-1.5">
                {items.map(({ q, i }) => {
                  const shut = locked(i);
                  return (
                    <button key={q.question_id} onClick={() => onPick(i)}
                            aria-current={i === index}
                            aria-label={`Question ${q.position}, ${STATE_LABEL[q.state] ?? ""}`}
                            title={`Q${q.position} · ${STATE_LABEL[q.state] ?? ""}`}
                            className={`relative h-8 rounded border text-[13px] tabular-nums transition
                                        ${shut ? "border-dashed border-line bg-sunken text-ink-faint"
                                               : STATE_STYLE[q.state] ?? STATE_STYLE.not_visited}
                                        ${i === index ? "outline outline-2 outline-offset-1 outline-accent" : ""}`}>
                      {q.position}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}

      {marked.length > 0 && (
        <p className="mt-3.5 border-t border-line pt-3 text-xs text-ink-muted">
          Marked ({marked.length}): {marked.map((q) => `Q${q.position}`).join(", ")}
        </p>
      )}

      <dl className="mt-3 space-y-1 border-t border-line pt-3">
        {(["answered", "answered_marked", "marked", "visited", "not_visited"] as const).map((k) => (
          <div key={k} className="flex items-center gap-2 text-[11px] text-ink-muted">
            <span className={`h-3 w-3 rounded-sm border ${STATE_STYLE[k]}`} />{STATE_LABEL[k]}
          </div>
        ))}
      </dl>
    </div>
  );
}

/**
 * A text answer with a Submit button.
 *
 * Answers autosave anyway, but a candidate typing into a box and navigating
 * away has no way of knowing that. The button does not do anything the
 * autosave has not already done — it exists so that the person can see it
 * happen and stop worrying about it. Editing after submitting drops back to a
 * draft, so the two states never disagree with what is on screen.
 */
function AnswerBox({ label, placeholder, value, hint, mono, submitted, onChange, onSubmit }: {
  label: string; placeholder: string; value: string; hint?: string; mono?: boolean;
  submitted: boolean; onChange: (v: string) => void; onSubmit: () => Promise<void> | void;
}) {
  const [busy, setBusy] = useState(false);
  const [at, setAt] = useState<string | null>(null);
  const [draftAt, setDraftAt] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);

  const submit = async () => {
    if (!value.trim()) return;
    setBusy(true);
    try { await onSubmit(); setAt(stamp()); setDirty(false); }
    finally { setBusy(false); }
  };

  const change = (v: string) => {
    onChange(v);
    setDraftAt(stamp());
    if (at) setDirty(true);
  };

  return (
    <div>
      <label className="label">{label}</label>
      <div className="flex flex-wrap items-start gap-2">
        <input className={`input max-w-xl ${mono ? "font-mono" : ""}`} placeholder={placeholder}
               value={value} onChange={(e) => change(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); submit(); } }} />
        <Button onClick={submit} loading={busy} disabled={!value.trim()}>
          {at && dirty ? "Resubmit" : "Submit answer"}
        </Button>
      </div>

      <div className="mt-2 space-y-1">
        {draftAt && (!at || dirty) && (
          <p className="text-xs text-ink-faint">Draft autosaved {draftAt}</p>
        )}
        {at && !dirty && (
          <p className="flex items-center gap-1.5 rounded-lg border border-ok/30 bg-ok-soft px-2.5 py-1.5
                        text-xs text-ok">
            <Icon name="check" className="h-3.5 w-3.5" />
            Answer submitted {at}. You can still change it.
          </p>
        )}
        {!at && submitted && (
          <p className="text-xs text-ink-muted">Saved. You can change it until you submit the exam.</p>
        )}
      </div>
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

function ChoiceList({ question, onAnswer }: {
  question: Question; onAnswer: (qid: number, payload: any, immediate?: boolean) => void;
}) {
  const multi = question.type === "msq";
  const selected: number[] = multi
    ? question.answer?.option_ids ?? []
    : question.answer?.option_id != null ? [question.answer.option_id] : [];

  // Clicking the chosen option again clears it. A candidate who picked one by
  // accident, or who would rather leave a negatively-marked question blank,
  // had no way back to "no answer" — and on a radio group the browser gives
  // them none either.
  const toggle = (optionId: number) => {
    if (multi) {
      const next = selected.includes(optionId)
        ? selected.filter((x) => x !== optionId)
        : [...selected, optionId];
      onAnswer(question.question_id, { option_ids: next }, true);
    } else {
      onAnswer(question.question_id,
               selected.includes(optionId) ? {} : { option_id: optionId }, true);
    }
  };

  return (
    <div className="space-y-2">
      <p className="mb-2 text-xs text-ink-muted">
        {multi
          ? `Select all that apply · ${question.msq_scoring === "partial"
              ? "partial credit" : "all or nothing"}`
          : "One answer."}
        {selected.length > 0 && " Click your choice again to clear it."}
      </p>
      {(question.options ?? []).map((o, n) => {
        const on = selected.includes(o.id);
        return (
          <label key={o.id}
                 className={`flex cursor-pointer items-start gap-3 rounded-lg border px-4 py-3 transition
                             ${on ? "border-ink bg-ink text-app"
                                  : "border-line bg-surface text-ink hover:bg-hover"}`}>
            <input type={multi ? "checkbox" : "radio"} checked={on} onChange={() => toggle(o.id)}
                   name={`q-${question.question_id}`}
                   className="sr-only" />
            <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded border text-[11px]
                              tabular-nums ${on ? "border-app/40 bg-app/15" : "border-line-strong text-ink-faint"}`}>
              {n + 1}
            </span>
            <span className="text-sm">{o.text}</span>
          </label>
        );
      })}
    </div>
  );
}

/** The gate between the two parts. Practical work is not something to wander into. */
function PartGate({ open, left, onClose, onGo }: {
  open: boolean; left: number; onClose: () => void; onGo: () => void;
}) {
  return (
    <Modal open={open} onClose={onClose} title="Move on to Part 2 · Practical?">
      <p className="text-sm text-ink-muted">
        Part 2 is a Linux terminal and a code editor. It takes longer per question than
        the theory you have just done.
      </p>
      {left > 0 && (
        <p className="mt-3 rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-sm text-warn">
          {left} theory question{left === 1 ? "" : "s"} still unanswered. You can come back to
          {left === 1 ? " it" : " them"} afterwards.
        </p>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Stay in Part 1</Button>
        <Button onClick={onGo}>Start Part 2</Button>
      </div>
    </Modal>
  );
}

function SubmitDialog({ open, onClose, stats, remaining, busy, questions, onJump, onSubmit }: {
  open: boolean; onClose: () => void; busy: boolean;
  stats: { answered: Question[]; unanswered: Question[]; marked: Question[]; total: number };
  remaining: number; questions: Question[]; onJump: (i: number) => void;
  onSubmit: () => void;
}) {
  const at = (q: Question) => questions.findIndex((x) => x.question_id === q.question_id);
  return (
    <Modal open={open} onClose={onClose} title="Submit your exam?">
      <div className="grid grid-cols-3 gap-2">
        {[["answered", stats.answered.length], ["unanswered", stats.unanswered.length],
          ["marked", stats.marked.length]].map(([label, n]) => (
          <div key={label as string} className="rounded-lg border border-line bg-raised px-3 py-3 text-center">
            <p className="text-2xl font-semibold tabular-nums text-ink">{n as number}</p>
            <p className="text-xs text-ink-muted">{label as string}</p>
          </div>
        ))}
      </div>

      {(stats.unanswered.length > 0 || stats.marked.length > 0) && (
        <div className="mt-3 space-y-1 text-xs text-ink-muted">
          {[["Unanswered", stats.unanswered], ["Marked", stats.marked]]
            .filter(([, list]) => (list as Question[]).length > 0)
            .map(([label, list]) => (
              <p key={label as string}>
                {label as string}:{" "}
                {(list as Question[]).map((q, i) => (
                  <span key={q.question_id}>
                    {i > 0 && " "}
                    <button onClick={() => onJump(at(q))}
                            className="underline underline-offset-2 hover:text-ink">
                      Q{q.position}
                    </button>
                  </span>
                ))}
              </p>
            ))}
        </div>
      )}

      <p className="mt-3 text-sm text-ink-muted">
        You still have {timeLeft(remaining)}. After submitting you can't change anything.
      </p>

      <div className="mt-5 flex justify-end gap-2">
        {/* Focus lands on the safe choice: this dialog opens by accident more
            often than it opens on purpose. */}
        <Button variant="secondary" autoFocus onClick={onClose}>Go back</Button>
        <Button onClick={onSubmit} loading={busy}>Submit exam</Button>
      </div>
    </Modal>
  );
}
