import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { clock } from "../lib/format";
import { Badge, Button, Loading, Modal, ProgressBar, Spinner, useConfirm } from "../components/ui";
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
  languages?: { key: string; label: string; starter: string }[];
  sample_tests?: { name: string; stdin: string; expected_stdout: string }[];
  hidden_test_count?: number;
}

interface AttemptPayload {
  attempt: { id: number; status: string; remaining_seconds: number; violation_count: number; flagged: boolean };
  exam: { id: number; title: string; allow_navigation: boolean; require_fullscreen: boolean;
          violation_warn_at: number; violation_flag_at: number; violation_autosubmit_at: number };
  questions: Question[];
}

const STATE_STYLE: Record<string, string> = {
  not_visited: "bg-white text-slate-500 border-slate-300",
  visited: "bg-slate-200 text-slate-700 border-slate-300",
  answered: "bg-emerald-500 text-white border-emerald-500",
  marked: "bg-amber-400 text-white border-amber-400",
  answered_marked: "bg-brand-600 text-white border-brand-600",
};

export function ExamRunner() {
  const { attemptId } = useParams();
  const id = Number(attemptId);
  const nav = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();

  const [data, setData] = useState<AttemptPayload | null>(null);
  const [error, setError] = useState("");
  const [index, setIndex] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [saving, setSaving] = useState<"idle" | "saving" | "saved">("idle");
  const [submitting, setSubmitting] = useState(false);
  const [showPalette, setShowPalette] = useState(false);
  const [lockout, setLockout] = useState<string | null>(null);
  const [hint, setHint] = useState<string | null>(null);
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
        if (t.status !== "in_progress") {
          await leaveFullscreen();
          toast.info("Time is up — your exam has been submitted");
          nav(`/attempts/${id}/result`, { replace: true });
        }
      } catch { /* transient network problems are not fatal */ }
    }, 15000);
    return () => { clearInterval(tick); clearInterval(sync); };
  }, [id, nav, toast, leaveFullscreen]);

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
        toast.error("Your attempt was ended automatically.");
        nav(`/attempts/${id}/result`, { replace: true });
      }
    } catch { /* never block the candidate on event reporting */ }
  }, [id, nav, toast]);

  useEffect(() => {
    if (!data || data.attempt.status !== "in_progress") return;

    const onVisibility = () => {
      if (document.hidden) report("TAB_SWITCH", "You switched to another tab or application.");
    };
    const onBlur = () => report("WINDOW_BLUR", "The exam window lost focus.");
    const onFullscreen = () => {
      if (!document.fullscreenElement && data.exam.require_fullscreen) {
        report("FULLSCREEN_EXIT", "You left fullscreen mode.");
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
    try {
      const r = await api.put<{ state: string }>(
        `/candidate/attempts/${id}/answers/${questionId}`, { payload, state });
      setData((d) => d && {
        ...d,
        questions: d.questions.map((q) => q.question_id === questionId ? { ...q, state: r.state } : q),
      });
      setSaving("saved");
      setTimeout(() => setSaving("idle"), 1200);
    } catch (e: any) {
      setSaving("idle");
      if (e.status === 409) { toast.error(e.message); nav(`/attempts/${id}/result`, { replace: true }); }
      else toast.error("Could not save your answer — check your connection");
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

  const stats = useMemo(() => {
    const qs = data?.questions ?? [];
    const answered = qs.filter((q) => q.state === "answered" || q.state === "answered_marked").length;
    return { answered, total: qs.length, percent: qs.length ? (answered / qs.length) * 100 : 0 };
  }, [data]);

  const submit = async () => {
    const unanswered = stats.total - stats.answered;
    const ok = await confirm({
      title: "Submit your exam?",
      body: unanswered > 0
        ? `You have ${unanswered} unanswered question${unanswered === 1 ? "" : "s"}. Once submitted you cannot go back.`
        : "You have answered every question. Once submitted you cannot go back.",
      confirmLabel: "Submit exam",
      danger: unanswered > 0,
    });
    if (!ok) return;
    setSubmitting(true);
    try {
      await api.post(`/candidate/attempts/${id}/submit`);
      await leaveFullscreen();
      toast.success("Exam submitted");
      nav(`/attempts/${id}/result`, { replace: true });
    } catch (e: any) {
      toast.error(e.message || "Could not submit");
      setSubmitting(false);
    }
  };

  const toggleMark = () => {
    if (!current) return;
    const marked = current.state === "marked" || current.state === "answered_marked";
    persist(current.question_id, answers.current[current.question_id] ?? {},
            marked ? "answered" : "marked");
  };

  if (error) return <div className="mx-auto max-w-lg p-10 text-center text-rose-700">{error}</div>;
  if (!data || !current) return <Loading label="Preparing your exam" />;

  const low = remaining < 300;
  const mid = remaining < 900;

  return (
    <div className="min-h-screen bg-slate-100">
      {lockout && (
        <Lockout reason={lockout} violations={violations} flagged={flagged}
                 onReturn={returnToExam} />
      )}

      {/* ----------------------------------------------------------- top -- */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1400px] items-center gap-4 px-4 py-3">
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-sm font-semibold text-slate-900">{data.exam.title}</h1>
            <div className="mt-1 flex items-center gap-3">
              <div className="w-40"><ProgressBar value={stats.percent} tone="emerald" /></div>
              <span className="text-xs text-slate-500">{stats.answered} of {stats.total} answered</span>
              {saving === "saving" && <span className="flex items-center gap-1 text-xs text-slate-400"><Spinner className="h-3 w-3" />saving</span>}
              {saving === "saved" && <span className="text-xs text-emerald-600">saved</span>}
            </div>
          </div>

          <div className={`rounded-lg px-4 py-2 text-center tabular-nums
                ${low ? "bg-rose-50 text-rose-700" : mid ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-700"}`}>
            <div className="text-[10px] font-medium uppercase tracking-wide opacity-70">Time left</div>
            <div className="text-xl font-semibold leading-none">{clock(remaining)}</div>
          </div>

          <Button variant="secondary" size="sm" className="lg:hidden" onClick={() => setShowPalette(true)}>
            Questions
          </Button>
          <Button variant="success" onClick={submit} loading={submitting}>Submit exam</Button>
        </div>
        {flagged && (
          <div className="border-t border-amber-200 bg-amber-50 px-4 py-2 text-center text-sm text-amber-900">
            This attempt is flagged for review. Stay in the exam window.
          </div>
        )}
      </header>

      {/* A coding question takes the whole width: problem on the left, editor
          and console on the right, with no card chrome competing for space. */}
      {current.type === "programming" ? (
        <div className="p-4">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold text-slate-900">Question {current.position}</span>
            <Badge tone="amber">Part B · Practical</Badge>
            {(current.tags ?? []).slice(0, 2).map((t: string) => (
              <Badge key={t} tone="slate">{t}</Badge>))}
            <div className="ml-auto flex gap-2">
              <Button variant="secondary" size="sm" onClick={toggleMark}>
                {current.state.includes("marked") ? "Unmark" : "Mark for review"}
              </Button>
              <Button variant="secondary" size="sm" disabled={index === 0 || !data.exam.allow_navigation}
                      onClick={() => setIndex((i) => i - 1)}>← Previous</Button>
              <Button variant="secondary" size="sm" disabled={index >= data.questions.length - 1}
                      onClick={() => setIndex((i) => i + 1)}>Next →</Button>
              {/* Always visible here, not lg:hidden: the coding layout takes the
                  full width and has no sidebar, so this is the only way to jump
                  between questions on any screen size. */}
              <Button variant="secondary" size="sm"
                      onClick={() => setShowPalette(true)}>All questions</Button>
            </div>
          </div>
          <CodeWorkspace
            attemptId={id} questionId={current.question_id}
            title={current.title} body={current.body_md} hint={current.has_hint}
            marks={current.marks}
            languages={current.languages ?? []}
            answer={current.answer ?? {}}
            sampleTests={current.sample_tests ?? []}
            hiddenCount={current.hidden_test_count ?? 0}
            onChange={(payload) => answer(current.question_id, payload)}
          />
        </div>
      ) : (
      <div className="mx-auto flex max-w-[1400px] gap-6 p-4">
        {/* ------------------------------------------------------- main -- */}
        <main className="min-w-0 flex-1">
          <div className="card">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-6 py-4">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-slate-900">Question {current.position}</span>
                <Badge tone={current.group === "practical" ? "amber" : "blue"}>
                  {current.group === "practical" ? "Part B · Practical" : "Part A · Theory"}
                </Badge>
                {/* Sections are often named "Theory"/"Practical"/after a module,
                    all of which are already badged. Only show a section name
                    that actually adds information. */}
                {current.section &&
                  current.section.toLowerCase() !== (current.group ?? "") &&
                  <Badge tone="blue">{current.section}</Badge>}
                {(current.tags ?? []).slice(0, 3).map((t: string) => (
                  <Badge key={t} tone="slate">{t}</Badge>))}
                <Badge tone="indigo">{current.marks} mark{current.marks === 1 ? "" : "s"}</Badge>
                {current.negative_marks > 0 && <Badge tone="red">−{current.negative_marks} if wrong</Badge>}
              </div>
              <Button variant="secondary" size="sm" onClick={toggleMark}>
                {current.state.includes("marked") ? "Unmark" : "Mark for review"}
              </Button>
            </div>

            <div className="px-6 py-6">
              <h2 className="text-xl font-semibold leading-snug text-slate-900">{current.title}</h2>
              {current.body_md && <Markdown source={current.body_md} className="mt-3" />}

              {current.has_hint && (
                <div className="mt-4">
                  {hint ? (
                    <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3">
                      <p className="text-xs font-semibold uppercase tracking-wide text-amber-700">Hint</p>
                      <Markdown source={hint} className="mt-1 text-amber-900" />
                    </div>
                  ) : (
                    <Button variant="secondary" size="sm" onClick={async () => {
                      try {
                        const r = await api.post<{ hint: string }>(
                          `/candidate/attempts/${id}/hint/${current.question_id}`);
                        setHint(r.hint);
                      } catch { toast.error("No hint available"); }
                    }}>Show hint</Button>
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
                    saved={current.state === "answered" || current.state === "answered_marked"}
                    onChange={(text) => answer(current.question_id, { text })}
                    onSubmit={() => persist(current.question_id,
                                            { text: current.answer?.text ?? "" })}
                  />
                )}

                {current.type === "practical" && (
                  <div className="space-y-4">
                    <LabTerminal attemptId={id} questionId={current.question_id} />
                    <AnswerBox
                      label="Flag" placeholder="FLAG{...}" mono
                      value={current.answer?.text ?? ""}
                      hint="Your flag is unique to you. Copying someone else's will not score."
                      saved={current.state === "answered" || current.state === "answered_marked"}
                      onChange={(text) => answer(current.question_id, { text })}
                      onSubmit={() => persist(current.question_id,
                                              { text: current.answer?.text ?? "" })}
                    />
                  </div>
                )}


              </div>
            </div>

            <div className="flex items-center justify-between border-t border-slate-200 px-6 py-4">
              <Button variant="secondary" disabled={index === 0 || !data.exam.allow_navigation}
                      onClick={() => setIndex((i) => i - 1)}>← Previous</Button>
              <span className="text-xs text-slate-400">{index + 1} / {data.questions.length}</span>
              <Button variant="secondary" disabled={index >= data.questions.length - 1}
                      onClick={() => setIndex((i) => i + 1)}>Next →</Button>
            </div>
          </div>
        </main>

        {/* --------------------------------------------------- palette --- */}
        <aside className="hidden w-72 shrink-0 lg:block">
          <Palette data={data} index={index} onPick={setIndex} />
        </aside>
      </div>
      )}

      <Modal open={showPalette} onClose={() => setShowPalette(false)} title="Questions">
        <Palette data={data} index={index} onPick={(i) => { setIndex(i); setShowPalette(false); }} />
      </Modal>
    </div>
  );
}

/**
 * A text answer with a Submit button.
 *
 * Answers autosave anyway, but a candidate typing into a box and navigating
 * away has no way of knowing that. The button does not do anything the
 * autosave has not already done — it exists so that the person can see it
 * happen and stop worrying about it.
 */
function AnswerBox({ label, placeholder, value, hint, mono, saved, onChange, onSubmit }: {
  label: string; placeholder: string; value: string; hint?: string; mono?: boolean;
  saved: boolean; onChange: (v: string) => void; onSubmit: () => Promise<void> | void;
}) {
  const [busy, setBusy] = useState(false);
  const [justSaved, setJustSaved] = useState(false);

  const submit = async () => {
    if (!value.trim()) return;
    setBusy(true);
    try {
      await onSubmit();
      setJustSaved(true);
      setTimeout(() => setJustSaved(false), 2500);
    } finally { setBusy(false); }
  };

  return (
    <div>
      <label className="label">{label}</label>
      <div className="flex flex-wrap items-start gap-2">
        <input className={`input max-w-xl ${mono ? "font-mono" : ""}`} placeholder={placeholder}
               value={value} onChange={(e) => onChange(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); submit(); } }} />
        <Button onClick={submit} loading={busy} disabled={!value.trim()}>
          Submit answer
        </Button>
      </div>
      <div className="mt-1.5 flex items-center gap-2">
        {justSaved ? (
          <span className="text-xs font-medium text-emerald-600">✓ Answer saved</span>
        ) : saved ? (
          <span className="text-xs text-slate-500">Saved. You can change it until you submit the exam.</span>
        ) : (
          <span className="text-xs text-slate-400">Not answered yet.</span>
        )}
      </div>
      {hint && <p className="hint">{hint}</p>}
    </div>
  );
}

function Palette({ data, index, onPick }: { data: AttemptPayload; index: number; onPick: (i: number) => void }) {
  const legend = [
    ["answered", "Answered"], ["answered_marked", "Answered & marked"],
    ["marked", "Marked"], ["visited", "Seen"], ["not_visited", "Not seen"],
  ] as const;

  // Theory and practical are never interleaved, so the palette says so plainly
  // rather than presenting one undifferentiated run of numbers.
  const parts: { key: string; label: string; items: { q: Question; i: number }[] }[] = [
    { key: "theory", label: "Part A · Theory", items: [] },
    { key: "practical", label: "Part B · Practical", items: [] },
  ];
  data.questions.forEach((q, i) => {
    const bucket = parts.find((p) => p.key === (q.group ?? "theory"))!;
    bucket.items.push({ q, i });
  });

  return (
    <div className="card sticky top-24 p-4">
      <h3 className="text-sm font-semibold text-slate-900">Questions</h3>
      {parts.filter((p) => p.items.length > 0).map((part) => (
        <div key={part.key} className="mt-3">
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
            {part.label} · {part.items.length}
          </p>
          <div className="grid grid-cols-5 gap-2">
            {part.items.map(({ q, i }) => (
              <button key={q.question_id} onClick={() => onPick(i)}
                      aria-current={i === index}
                      title={`Question ${q.position}: ${q.title}`}
                      className={`h-9 rounded-md border text-sm font-medium transition
                                  ${STATE_STYLE[q.state] ?? STATE_STYLE.not_visited}
                                  ${i === index ? "ring-2 ring-brand-500 ring-offset-1" : ""}`}>
                {q.position}
              </button>
            ))}
          </div>
        </div>
      ))}
      <dl className="mt-4 space-y-1.5 border-t border-slate-200 pt-3">
        {legend.map(([key, label]) => (
          <div key={key} className="flex items-center gap-2 text-xs text-slate-600">
            <span className={`h-3.5 w-3.5 rounded border ${STATE_STYLE[key]}`} />{label}
          </div>
        ))}
      </dl>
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

  const toggle = (optionId: number) => {
    if (multi) {
      const next = selected.includes(optionId)
        ? selected.filter((x) => x !== optionId)
        : [...selected, optionId];
      onAnswer(question.question_id, { option_ids: next }, true);
    } else {
      onAnswer(question.question_id, { option_id: optionId }, true);
    }
  };

  return (
    <div className="space-y-2">
      {multi && <p className="mb-2 text-xs font-medium text-slate-500">Select all that apply.</p>}
      {(question.options ?? []).map((o) => {
        const on = selected.includes(o.id);
        return (
          <label key={o.id}
                 className={`flex cursor-pointer items-start gap-3 rounded-lg border px-4 py-3 transition
                             ${on ? "border-brand-500 bg-brand-50" : "border-slate-200 bg-white hover:bg-slate-50"}`}>
            <input type={multi ? "checkbox" : "radio"} checked={on} onChange={() => toggle(o.id)}
                   name={`q-${question.question_id}`}
                   className="mt-0.5 h-4 w-4 accent-brand-600" />
            <span className="text-sm text-slate-800">{o.text}</span>
          </label>
        );
      })}
    </div>
  );
}
