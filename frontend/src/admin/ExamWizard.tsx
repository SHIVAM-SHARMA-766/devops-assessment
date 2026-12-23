import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { when } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, ErrorState, Field, Icon, Loading } from "../components/ui";
import { useToast } from "../lib/toast";
import { ExamRows } from "./ExamRows";

// There used to be a "Structure" step between Basics and Questions. It was
// three read-only cards whose own text said the choice is made by adding rows
// on the next step — a step of the wizard that could not be completed, only
// passed through. What it showed (which parts the paper has, and whether the
// work fits the clock) now sits on the Questions step, next to the rows that
// decide it.
const STEPS = [
  { key: "basics", label: "Basics" },
  { key: "questions", label: "Questions" },
  { key: "rules", label: "Rules" },
  { key: "registration", label: "Registration" },
  { key: "review", label: "Review and publish" },
] as const;

type StepKey = typeof STEPS[number]["key"];

/** Which clock these times are on.
 *
 *  A datetime-local input shows no zone at all, and the browser's own format is
 *  whatever its locale says — somebody scheduling an exam from a different city
 *  to the one it is sat in has no way to tell from the field. The server stores
 *  UTC; this says what the numbers on screen mean. */
const TIMEZONE = (() => {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const offset = -new Date().getTimezoneOffset();
    const sign = offset < 0 ? "-" : "+";
    const pad = (n: number) => String(Math.floor(Math.abs(n))).padStart(2, "0");
    return `Times are ${zone} (UTC${sign}${pad(offset / 60)}:${pad(offset % 60)}).`;
  } catch { return "Times are in this computer's time zone."; }
})();

function toLocalInput(iso: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
function toIso(local: string) {
  return local ? new Date(local).toISOString() : null;
}

const BLANK = {
  title: "", description: "", duration_minutes: 90,
  starts_at: "", ends_at: "", max_attempts: 1, passing_percent: 50,
  shuffle_questions: true, shuffle_options: true, allow_navigation: true,
  show_results_to_candidate: false, reveal_correct_answers: false,
  negative_marking: true, restrict_to_window: true, require_fullscreen: true,
  require_camera: false, require_screen: false, require_mic: false,
  violation_warn_at: 1, violation_flag_at: 3, violation_autosubmit_at: 0,
  form_id: null as number | null, registration_open: false,
  freshness_exams: 0, skip_retaker_seen: true,
};

/**
 * Setting an exam up, one decision at a time.
 *
 * It used to be a dialog with every field on it, which is fine for the person
 * who wrote it and no help to someone doing this once a month. The steps are
 * the order the decisions actually depend on each other: what the exam is,
 * what shape it has, what is on it, how it is marked and policed, who can
 * register, and finally whether it is ready.
 *
 * The exam is created when the first step is saved, because everything after
 * it — rows, shortlists, a registration code — has to hang off something.
 */
export function ExamWizard() {
  const { examId } = useParams();
  const nav = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const isNew = !examId;

  const [id, setId] = useState<number | null>(examId ? Number(examId) : null);
  const [form, setForm] = useState<any>({ ...BLANK });
  const [exam, setExam] = useState<any>(null);
  const [plan, setPlan] = useState<any>(null);
  const [forms, setForms] = useState<any[]>([]);
  // Opening a step the creating navigation asked us to land on (see save).
  // Creating the exam moves to a different route and remounts this component,
  // so a plain "basics" default would snap the author back after the first Next.
  const [step, setStep] = useState<StepKey>((location.state as any)?.step ?? "basics");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(isNew);

  const load = async (examId: number) => {
    const e = await api.get<any>(`/admin/exams/${examId}`);
    setExam(e);
    setForm({
      ...BLANK, ...e,
      starts_at: toLocalInput(e.starts_at), ends_at: toLocalInput(e.ends_at),
    });
    setPlan(await api.get<any>(`/admin/exams/${examId}/rows`).catch(() => null));
    setLoaded(true);
  };

  useEffect(() => { if (id) load(id).catch((e) => setError(e.message)); }, [id]);
  useEffect(() => { api.get<any[]>("/admin/forms").then(setForms).catch(() => {}); }, []);
  useCrumb({ [String(id ?? "")]: exam?.title });

  const live = exam?.status === "live";

  const save = async (landOn: StepKey = "basics"): Promise<number | null> => {
    setBusy(true); setError("");
    const body = { ...form, starts_at: toIso(form.starts_at), ends_at: toIso(form.ends_at) };
    try {
      const saved = id
        ? await api.put<any>(`/admin/exams/${id}`, body)
        : await api.post<any>("/admin/exams", body);
      setExam(saved);
      if (!id) {
        setId(saved.id);
        // The exam exists now, so the address should say which one. Otherwise
        // a refresh halfway through setting it up starts again from nothing.
        // That is a different route, so this component remounts and its step
        // resets — carry the step we were heading to, so the fresh mount opens
        // there rather than snapping back to Basics.
        nav(`/admin/exams/${saved.id}/setup`, { replace: true, state: { step: landOn } });
      }
      return saved.id;
    } catch (e: any) { setError(e.message); return null; }
    finally { setBusy(false); }
  };

  const go = async (next: StepKey) => {
    // Everything after Basics needs an exam to hang off, so the first Next is
    // what creates it.
    if (step === "basics") {
      const savedId = await save(next);
      if (!savedId) return;
    } else if (!live && (step === "rules" || step === "registration")) {
      if (!(await save(next))) return;
    }
    setStep(next);
    window.scrollTo({ top: 0 });
  };

  if (error && !loaded) return <ErrorState message={error} />;
  if (!loaded) return <Loading label="Loading the exam" />;

  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));
  const shape = plan?.shape;
  const done = stepState(form, exam, plan);
  const index = STEPS.findIndex((s) => s.key === step);

  const publish = async () => {
    // The review screen reads what is in this form, but the step rail jumps
    // between steps without saving (only a Next button does). So an edit made
    // on Basics or Rules and then reviewed here may never have reached the
    // server — publishing straight away would take the exam live with its older
    // stored values while the author just signed off on the newer ones. Flush
    // first, and let a validation error stop the publish.
    if (!live) {
      const savedId = await save();
      if (!savedId) return;
    }
    setBusy(true);
    try {
      await api.post(`/admin/exams/${id}/status?status_value=live`);
      toast.success("Exam published");
      nav(`/admin/exams/${id}`);
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader
        title={form.title || "New exam"}
        subtitle={exam ? undefined : "Nothing is saved until you leave this step."}
        meta={exam && <>
          <Badge tone={exam.status === "live" ? "green" : exam.status === "closed" ? "red" : "slate"}
                 dot={exam.status === "live"}>{exam.status}</Badge>
          {shape && (
            <span className="text-xs text-ink-muted">
              Each candidate gets {shape.question_count} questions · {shape.marks} marks ·
              {" "}~{shape.effort_minutes} min of {form.duration_minutes}
            </span>
          )}
        </>}
        actions={<>
          {id && <Button variant="secondary" onClick={() => nav(`/admin/exams/${id}`)}>
            Open the exam</Button>}
          {!live && <Button variant="secondary" onClick={() => save()} loading={busy}>Save draft</Button>}
        </>} />

      {live && (
        <p className="mb-5 flex items-center gap-2 rounded-lg border border-warn/30 bg-warn-soft
                      px-3 py-2.5 text-sm text-warn">
          <Icon name="lock" className="h-4 w-4 shrink-0" />
          This exam is live, so its questions, marking and rules are fixed. You can still
          extend the closing time and open or close registration.
        </p>
      )}

      <div className="grid items-start gap-6 lg:grid-cols-[230px_1fr]">
        <nav className="rounded-xl border border-line bg-surface p-1.5 lg:sticky lg:top-[72px]">
          {STEPS.map((s, i) => {
            const state = done[s.key];
            const on = step === s.key;
            return (
              <button key={s.key} onClick={() => setStep(s.key)}
                      className={`flex w-full items-start gap-2.5 rounded-lg px-3 py-2.5 text-left
                                  transition ${on ? "bg-accent-soft" : "hover:bg-hover"}`}>
                <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border
                                  text-2xs ${state.ok === true ? "border-ok bg-ok text-ink-inverse"
                                    : state.ok === false ? "border-warn bg-warn-soft text-warn"
                                    : "border-line-strong text-ink-faint"}`}>
                  {state.ok === true ? <Icon name="check" className="h-3 w-3" />
                   : state.ok === false ? "!" : i + 1}
                </span>
                <span className="min-w-0">
                  <span className={`block text-[13px] font-medium ${on ? "text-accent-text" : "text-ink"}`}>
                    {s.label}
                  </span>
                  <span className="block text-xs text-ink-muted">{state.detail}</span>
                </span>
              </button>
            );
          })}
        </nav>

        <div className="space-y-5">
          {error && (
            <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>
          )}

          {step === "basics" && (
            /* The form needs about 500px and had a 1050px card to itself, so
               half the screen said nothing. The rail is what the author would
               otherwise have to know: what each number does to the person
               sitting it. */
            <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
            <Card title="Basics">
              <Field label="Exam title">
                <input className="input" value={form.title} disabled={live}
                       onChange={(e) => set({ title: e.target.value })}
                       placeholder="Oct 2026 Fresher Assessment" />
              </Field>
              <Field label="Description" hint="Shown on the instructions page.">
                <textarea className="input min-h-[70px]" value={form.description}
                          onChange={(e) => set({ description: e.target.value })} />
              </Field>
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Opens"
                       hint={`Leave blank to open as soon as it is published. ${TIMEZONE}`}>
                  <input className="input" type="datetime-local" value={form.starts_at} disabled={live}
                         onChange={(e) => set({ starts_at: e.target.value })} />
                </Field>
                <Field label="Closes"
                       hint={live ? "A live exam's closing time can be extended, not brought forward."
                                  : `Leave blank for no fixed end. ${TIMEZONE}`}>
                  <input className="input" type="datetime-local" value={form.ends_at}
                         onChange={(e) => set({ ends_at: e.target.value })} />
                </Field>
              </div>
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label="Duration (minutes)">
                  <input className="input" type="number" min={1} max={600} disabled={live}
                         value={form.duration_minutes}
                         onChange={(e) => set({ duration_minutes: Number(e.target.value) })} />
                </Field>
                <Field label="Passing score (%)">
                  <input className="input" type="number" min={0} max={100} disabled={live}
                         value={form.passing_percent}
                         onChange={(e) => set({ passing_percent: Number(e.target.value) })} />
                </Field>
                <Field label="Attempts per candidate">
                  <input className="input" type="number" min={1} max={10} disabled={live}
                         value={form.max_attempts}
                         onChange={(e) => set({ max_attempts: Number(e.target.value) })} />
                </Field>
              </div>
              <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-line bg-surface-sunken/60 p-3">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
                       checked={form.restrict_to_window} disabled={live}
                       onChange={(e) => set({ restrict_to_window: e.target.checked })} />
                <span className="text-sm">
                  <span className="font-medium text-ink">Keep attempts inside the window</span>
                  <span className="mt-0.5 block text-xs text-ink-muted">
                    {form.restrict_to_window
                      ? "The closing time is a hard stop. Someone who starts 30 minutes before it "
                        + `closes gets 30 minutes, not ${form.duration_minutes}.`
                      : `Everyone gets the full ${form.duration_minutes} minutes even if that runs `
                        + "past the closing time. Fairer to a latecomer, but the last paper can "
                        + "land well after the exam was meant to be over."}
                  </span>
                </span>
              </label>
              {form.starts_at && form.ends_at && (
                <p className="text-xs text-ink-muted">
                  Candidates can start any time in the window.{" "}
                  {form.restrict_to_window
                    ? "An attempt started near the end gets the time that is left."
                    : `An attempt started near the end still gets ${form.duration_minutes} minutes.`}
                </p>
              )}
            </Card>
            <BasicsRail form={form} exam={exam} />
            </div>
          )}

          {step === "questions" && (
            id ? <>
                   <Shape plan={plan} duration={form.duration_minutes} />
                   <ExamRows examId={id} onChanged={() => load(id)} />
                 </>
               : <Card title="Questions"><p className="text-sm text-ink-muted">
                   Fill in the basics first.</p></Card>
          )}

          {step === "rules" && <Rules form={form} set={set} live={live} />}

          {step === "registration" && (
            <Registration exam={exam} form={form} set={set} forms={forms}
                          onSaved={() => id && load(id)} />
          )}

          {step === "review" && (
            <Review exam={exam} form={form} plan={plan} done={done}
                    onGo={setStep} onPublish={publish} busy={busy} />
          )}

          <div className="flex items-center justify-between">
            {/* Nothing is behind the first step, and a disabled button
                labelled with the step you are standing on reads as a mistake. */}
            {index > 0 ? (
              <Button variant="secondary" onClick={() => setStep(STEPS[index - 1].key)}>
                ← {STEPS[index - 1].label}
              </Button>
            ) : <span />}
            {index < STEPS.length - 1 && (
              <Button onClick={() => go(STEPS[index + 1].key)} loading={busy}>
                Next: {STEPS[index + 1].label} →
              </Button>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

/* --------------------------------------------------------------- step state -- */
/** "camera and screen", or "" when the exam watches nobody. */
export function invigilation(form: any): string {
  const parts = [form.require_camera && "camera", form.require_mic && "microphone",
                 form.require_screen && "screen"].filter(Boolean) as string[];
  if (parts.length === 0) return "";
  return parts.length === 1 ? parts[0]
    : parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
}

function stepState(form: any, exam: any, plan: any): Record<string, { ok: boolean | null; detail: string }> {
  const shape = plan?.shape;
  const rows = plan?.rows ?? [];
  const short = rows.filter((r: any) => r.picked < r.pick_count).length;

  return {
    basics: {
      ok: form.title.trim().length >= 3 ? true : null,
      detail: `${form.duration_minutes} min · pass ${form.passing_percent}%`,
    },
    questions: {
      ok: !exam ? null : rows.length === 0 && !shape?.question_count ? false : short === 0,
      detail: shape?.question_count
        ? `${shape.question_count} per candidate` + (short ? ` · ${short} row(s) short` : "")
        : "Nothing picked",
    },
    // Null, not true. There is nothing here that can be wrong, but a green
    // tick on a step nobody has opened says "done" about a decision the author
    // has not made — and these are the decisions that reach the candidate.
    rules: {
      ok: null,
      detail: [form.require_fullscreen ? "Full screen" : "No full screen",
               invigilation(form) || null,
               `flag at ${form.violation_flag_at}`].filter(Boolean).join(" · "),
    },
    registration: {
      ok: exam?.registration_open ? true : null,
      detail: exam?.registration_code
        ? `${exam.registration_code} · ${exam.registration_open ? "open" : "closed"}`
        : "Not created yet",
    },
    review: { ok: null, detail: "" },
  };
}

/* -------------------------------------------------------------- basics rail -- */
/** What these numbers mean to the person sitting the exam. */
function BasicsRail({ form, exam }: { form: any; exam: any }) {
  const window = form.starts_at && form.ends_at
    ? Math.round((new Date(form.ends_at).getTime() - new Date(form.starts_at).getTime()) / 60000)
    : null;

  return (
    <div className="space-y-4 rounded-xl border border-line bg-raised p-4 text-[13px]">
      <div>
        <p className="font-medium text-ink">What a candidate sees</p>
        <p className="mt-1 text-ink-muted">
          The title and description open the instructions page, before they
          agree to anything. Write the description for somebody who has never
          sat one of these.
        </p>
      </div>

      <div className="border-t border-line pt-3">
        <p className="font-medium text-ink">The clock</p>
        <p className="mt-1 text-ink-muted">
          {form.duration_minutes} minutes from the moment each candidate starts,
          counted on the server. Refreshing, closing the tab or losing the
          connection does not pause it.
        </p>
        {window != null && window < form.duration_minutes && (
          <p className="mt-1.5 rounded-lg bg-warn-soft px-2 py-1.5 text-warn">
            The window is only {window} minutes long, which is shorter than the
            exam. {form.restrict_to_window
              ? "Nobody will get the full time."
              : "The last paper will finish after the window closes."}
          </p>
        )}
      </div>

      <div className="border-t border-line pt-3">
        <p className="font-medium text-ink">Attempts</p>
        <p className="mt-1 text-ink-muted">
          {form.max_attempts === 1
            ? "One attempt each. A candidate who closes the tab resumes the same attempt, not a new one."
            : `Up to ${form.max_attempts} attempts each. The latest one counts.`}
        </p>
      </div>

      {exam?.registration_code && (
        <div className="border-t border-line pt-3">
          <p className="font-medium text-ink">Exam code</p>
          <p className="mt-1 font-mono text-ink">{exam.registration_code}</p>
          <p className="mt-1 text-ink-muted">
            Allocated when the exam was created, and unique across every exam.
          </p>
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------- shape -- */
/** What the rows below add up to: which parts the paper has, and whether the
 *  work fits the clock. It sits above the blueprint rather than on a step of
 *  its own because it is a readout of them, not a decision. */
function Shape({ plan, duration }: { plan: any; duration: number }) {
  const parts = plan?.shape?.parts ?? {};
  const has = (key: string) => (parts[key]?.questions ?? 0) > 0;
  const effort = plan?.shape?.effort_minutes ?? 0;
  const both = has("theory") && has("practical");
  const shape = both ? "Theory, then practical"
    : has("theory") ? "Theory only"
    : has("practical") ? "Practical only" : "Nothing on the paper yet";

  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-line
                    bg-raised px-5 py-3 text-[13px]">
      <span className="font-medium text-ink">{shape}</span>
      {both && (
        <span className="text-ink-muted">
          Part 2 unlocks when the candidate confirms they are done with Part 1.
        </span>
      )}
      {effort > 0 && (
        <span className={`ml-auto rounded-lg px-2.5 py-1 ${
          effort > duration ? "bg-danger-soft font-medium text-danger" : "text-ink-muted"}`}>
          {effort > duration
            ? `About ${effort} minutes of work in a ${duration} minute exam — longer than the time allowed.`
            : `About ${effort} minutes of work in a ${duration} minute exam.`}
        </span>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------- rules -- */
function Rules({ form, set, live }: { form: any; set: (p: any) => void; live: boolean }) {
  // `also` lets one toggle keep a dependent one honest — turning results off
  // clears "reveal answers" so the stored flags never contradict the UI.
  const toggle = (key: string, title: string, blurb: string, disabled = false,
                  also?: (checked: boolean) => Record<string, any>) => (
    <label key={key}
           className={`flex items-start gap-2.5 py-2 ${disabled ? "opacity-50" : "cursor-pointer"}`}>
      <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
             checked={!!form[key]} disabled={disabled || live}
             onChange={(e) => set({ [key]: e.target.checked, ...(also?.(e.target.checked) ?? {}) })} />
      <span>
        <span className="block text-sm text-ink">{title}</span>
        <span className="block text-xs text-ink-muted">{blurb}</span>
      </span>
    </label>
  );

  return (
    <Card title="Rules">
      <Group title="Question order">
        {toggle("shuffle_questions", "Shuffle questions within each part",
                "Theory always comes before practical, even when shuffled.")}
        {toggle("shuffle_options", "Shuffle options",
                "Frozen per candidate, so a refresh shows the same order.")}
        {toggle("allow_navigation", "Allow going back to earlier questions",
                "Off hides the Previous button.")}
      </Group>

      <Group title="Marking">
        {toggle("negative_marking", "Negative marking",
                "Uses each question's negative marks. A blank answer never loses marks.")}
      </Group>

      <Group title="Integrity">
        {toggle("require_fullscreen", "Require full screen",
                "Leaving full screen counts as a violation.")}
      </Group>

      <Group title="Invigilation">
        <p className="mb-2 text-xs text-ink-muted">
          A live view an invigilator can open while somebody is sitting the
          paper. <strong className="font-medium text-ink">Nothing is recorded</strong> —
          no video, sound or picture of a screen is saved anywhere. The candidate
          agrees to it before they start and cannot begin until they have, but
          is not shown when a view is actually open: a light saying so would
          only tell them when it is safe not to be watched. Somebody whose
          camera will not open can ask you, and you decide.
        </p>
        {toggle("require_camera", "Camera",
                "A live view of the candidate. Their camera light is on for the whole exam.")}
        {toggle("require_screen", "Screen",
                "Every display they have, shared whole — a window is not accepted.")}
        {toggle("require_mic", "Microphone",
                "The room's sound, for the invigilator to listen to or to talk over.")}
        {!window.isSecureContext &&
         (form.require_camera || form.require_screen || form.require_mic) && (
          <p role="alert" className="mt-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
            This server is not on HTTPS, and a browser only shares a camera, screen or microphone
            over a secure connection. With any of these on, every candidate will be stopped at the
            door with nothing they can do about it. Put the exam behind HTTPS first, or leave
            invigilation off for this sitting.
          </p>
        )}
      </Group>

      <Group title="After submitting">
        {toggle("show_results_to_candidate", "Show the result to candidates",
                "Off: they see a receipt only.", false,
                (checked) => checked ? {} : { reveal_correct_answers: false })}
        {toggle("reveal_correct_answers", "Reveal correct answers",
                "Only possible when results are shown.", !form.show_results_to_candidate)}
      </Group>

      <Group title="Leaving the exam window">
        <p className="mb-2 text-xs text-ink-muted">
          Counts full-screen exits, tab switches, window blur, copy and paste.
        </p>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Warn at">
            <input className="input" type="number" min={0} value={form.violation_warn_at}
                   disabled={live}
                   onChange={(e) => set({ violation_warn_at: Number(e.target.value) })} />
          </Field>
          <Field label="Flag for review at">
            <input className="input" type="number" min={0} value={form.violation_flag_at}
                   disabled={live}
                   onChange={(e) => set({ violation_flag_at: Number(e.target.value) })} />
          </Field>
          <Field label="Auto-submit at" hint="0 = never.">
            <input className="input" type="number" min={0} value={form.violation_autosubmit_at}
                   disabled={live}
                   onChange={(e) => set({ violation_autosubmit_at: Number(e.target.value) })} />
          </Field>
        </div>
        <p className="mt-1 text-xs text-ink-muted">
          Warning at {form.violation_warn_at}, flagged at {form.violation_flag_at}
          {form.violation_autosubmit_at > 0
            ? `, submitted automatically at ${form.violation_autosubmit_at}.`
            : ", never submitted automatically."}
        </p>
      </Group>
    </Card>
  );
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-line pt-3 first:border-0 first:pt-0">
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">{title}</p>
      {children}
    </section>
  );
}

/* ------------------------------------------------------------- registration -- */
function Registration({ exam, form, set, forms, onSaved }: {
  exam: any; form: any; set: (p: any) => void; forms: any[]; onSaved: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const invite = useMemo(() => exam ? [
    `You are invited to sit ${exam.title}.`,
    ``,
    `Exam code: ${exam.registration_code}`,
    `Register at: ${window.location.origin}/register`,
    exam.starts_at ? `Opens: ${when(exam.starts_at)}` : "",
    exam.ends_at ? `Closes: ${when(exam.ends_at)}` : "",
    ``,
    `You will choose your own password when you register. Bring the exam code,`,
    `your email and that password to sign in on the day.`,
  ].filter(Boolean).join("\n") : "", [exam]);

  if (!exam) {
    return <Card title="Registration"><p className="text-sm text-ink-muted">
      Fill in the basics first — the code is allocated when the exam is created.</p></Card>;
  }

  const setOpen = async (open: boolean) => {
    setBusy(true);
    try {
      await api.post(`/admin/exams/${exam.id}/registration?open=${open}`);
      toast.success(open ? "Registration open" : "Registration closed");
      onSaved();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Card title="Registration">
      <Field label="Exam code"
             hint="Candidates sign in with email + this code + password. Codes avoid 0, O, 1, I and L.">
        <div className="flex flex-wrap gap-2">
          <input className="input max-w-[220px] font-mono" value={exam.registration_code ?? ""} readOnly />
          <Button variant="secondary" onClick={() => {
            navigator.clipboard?.writeText(invite).then(
              () => toast.success("Invite text copied"), () => {});
          }}>Copy invite text</Button>
        </div>
      </Field>

      <Field label="Extra details to collect"
             hint={form.form_id
               ? "Registration is not complete until this form is filled in."
               : "Optional. Without one, registration asks for a name, an email and a phone number."}>
        <select className="input" value={form.form_id ?? ""}
                onChange={(e) => set({ form_id: e.target.value ? Number(e.target.value) : null })}>
          <option value="">No extra details</option>
          {forms.map((f) => (
            <option key={f.id} value={f.id}>
              {f.name} · {f.fields.length} question{f.fields.length === 1 ? "" : "s"}
            </option>
          ))}
        </select>
      </Field>

      <label className="flex cursor-pointer items-start gap-2.5">
        <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent" disabled={busy}
               checked={!!exam.registration_open}
               onChange={(e) => setOpen(e.target.checked)} />
        <span>
          <span className="block text-sm text-ink">Registration open</span>
          <span className="block text-xs text-ink-muted">
            Anyone with the code can register until you close it.
          </span>
        </span>
      </label>
    </Card>
  );
}

/* ------------------------------------------------------------------ review -- */
function Review({ exam, form, plan, done, onGo, onPublish, busy }: {
  exam: any; form: any; plan: any; done: any;
  onGo: (s: StepKey) => void; onPublish: () => void; busy: boolean;
}) {
  if (!exam) {
    return <Card title="Review and publish"><p className="text-sm text-ink-muted">
      Fill in the basics first.</p></Card>;
  }
  const shape = plan?.shape;
  const rows = plan?.rows ?? [];
  const short = rows.filter((r: any) => r.picked < r.pick_count);
  const stale = rows.reduce(
    (n: number, r: any) => n + (r.questions ?? []).filter((q: any) => q.stale).length, 0);
  const effort = shape?.effort_minutes ?? 0;

  const checks = [
    { ok: form.title.trim().length >= 3, label: `${form.title} · ${form.duration_minutes} min · pass ${form.passing_percent}%` },
    { ok: (shape?.question_count ?? 0) > 0 && short.length === 0,
      label: short.length ? `${short.reduce((n: number, r: any) => n + r.pick_count - r.picked, 0)} more questions to pick`
                          : `${shape?.question_count ?? 0} questions per candidate`,
      fix: "questions" as StepKey },
    { ok: effort <= form.duration_minutes,
      label: `Expected effort ${effort} min ${effort <= form.duration_minutes ? "fits in" : "exceeds"} ${form.duration_minutes} min`,
      fix: "basics" as StepKey },
    { ok: stale === 0, warn: stale > 0,
      label: stale ? `${stale} picked question(s) were used recently` : "Nothing stale on the paper",
      fix: "questions" as StepKey },
    // This used to be a hardcoded pass, which told the author nothing: warn at
    // 5 and flag at 2 sailed through it.
    ...(() => {
      const warn = form.violation_warn_at, flag = form.violation_flag_at;
      const stop = form.violation_autosubmit_at;
      const wrong = (warn > 0 && flag > 0 && warn > flag)
        || (flag > 0 && stop > 0 && flag > stop)
        || (warn > 0 && stop > 0 && warn > stop);
      return [{
        ok: !wrong,
        label: wrong
          ? `Violation limits are out of order: warn at ${warn}, flag at ${flag}`
            + (stop > 0 ? `, submit at ${stop}` : ", never submitted")
            + " — a candidate would be flagged before they were warned."
          : `Warned at ${warn}, flagged at ${flag}`
            + (stop > 0 ? `, submitted automatically at ${stop}` : ", never auto-submitted"),
        fix: "rules" as StepKey,
      }];
    })(),
    // Invigilation is the most consequential thing on the day and the checklist
    // used to be silent about it.
    ...(invigilation(form) ? [{
      ok: window.location.protocol === "https:" || window.location.hostname === "localhost"
          || window.location.hostname === "127.0.0.1",
      warn: !(window.location.protocol === "https:" || window.location.hostname === "localhost"
              || window.location.hostname === "127.0.0.1"),
      label: window.location.protocol === "https:" || window.location.hostname === "localhost"
             || window.location.hostname === "127.0.0.1"
        ? `Invigilated: candidates must share their ${invigilation(form)}. Nothing is recorded.`
        : `Invigilated (${invigilation(form)}), but this site is not on HTTPS — browsers `
          + "refuse a camera or a screen share on an insecure page, so candidates will be "
          + "stopped at the permission screen.",
      fix: "rules" as StepKey,
    }] : []),
    // A window whose end is already past makes exam_is_open refuse every start,
    // so publishing it produces an exam nobody can ever sit — the checklist used
    // to say nothing about the window at all.
    ...(form.ends_at ? [{
      ok: new Date(form.ends_at).getTime() > Date.now(),
      label: new Date(form.ends_at).getTime() > Date.now()
        ? `Closes ${when(toIso(form.ends_at))}`
        : "The closing time is already in the past — publish now and no one could start it.",
      fix: "basics" as StepKey,
    }] : []),
    { ok: !!exam.registration_open, warn: !exam.registration_open,
      label: exam.registration_open
        ? `Registration open · ${exam.registration_code}`
        : "Registration is closed. Candidates can't sign up until you open it.",
      fix: "registration" as StepKey },
  ];
  const blocking = checks.filter((c) => !c.ok && !c.warn);

  return (
    <Card title="Review and publish"
          subtitle={exam.starts_at ? `${when(exam.starts_at)} → ${when(exam.ends_at)}` : "No fixed window"}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[["Each candidate gets", `${shape?.question_count ?? 0} questions`,
           `${shape?.marks ?? 0} marks · pass at ${Math.round((form.passing_percent / 100) * (shape?.marks ?? 0))}`],
          ["Questions on the exam", String(rows.reduce((n: number, r: any) => n + r.pick_count, 0)),
           `${rows.length} row${rows.length === 1 ? "" : "s"}`],
          ["Paper overlap", `≈ ${shape?.overlap ?? 0} of ${shape?.question_count ?? 0}`,
           "Shared on average by two candidates"],
          ["Expected effort", `${effort} min`, `of ${form.duration_minutes} min`],
        ].map(([label, value, sub]) => (
          <div key={label} className="rounded-xl border border-line bg-raised px-4 py-3">
            <p className="text-xs text-ink-muted">{label}</p>
            <p className="mt-0.5 text-xl font-semibold tabular-nums text-ink">{value}</p>
            <p className="mt-0.5 text-xs text-ink-faint">{sub}</p>
          </div>
        ))}
      </div>

      <ul className="mt-5 divide-y divide-line">
        {checks.map((c) => (
          <li key={c.label} className="flex items-center gap-3 py-2.5">
            <span className={`grid h-5 w-5 shrink-0 place-items-center rounded-full text-2xs ${
              c.ok ? "bg-ok-soft text-ok" : c.warn ? "bg-warn-soft text-warn" : "bg-danger-soft text-danger"}`}>
              {c.ok ? <Icon name="check" className="h-3 w-3" /> : c.warn ? "!" : "✗"}
            </span>
            <span className={`flex-1 text-sm ${c.ok ? "text-ink" : c.warn ? "text-warn" : "text-danger"}`}>
              {c.label}
            </span>
            {!c.ok && c.fix && (
              <Button variant="ghost" size="xs" onClick={() => onGo(c.fix!)}>Fix</Button>
            )}
          </li>
        ))}
      </ul>

      <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <p className="flex-1 text-xs text-ink-muted">
          Once live, questions, marking and rules are locked for fairness. You can still
          extend the closing time.
        </p>
        {/* The one screen where somebody is about to commit a paper to real
            people, and the only way to look at it first was from the exams
            list two pages back. */}
        <Button variant="secondary"
                onClick={() => window.open(`/admin/exams/${exam.id}/preview`, "_blank")}>
          See it as a candidate
        </Button>
        <Button size="lg" loading={busy} disabled={blocking.length > 0 || exam.status === "live"}
                onClick={onPublish}>
          {exam.status === "live" ? "Already live" : "Publish exam"}
        </Button>
      </div>
    </Card>
  );
}
