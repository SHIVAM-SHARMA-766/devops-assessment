import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { when } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { useLive } from "../lib/live";
import { TYPES } from "./QuestionEditor";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Icon, IconButton, Loading, Modal, Row, Stat, Table, Tabs, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";

const STATUS_TONE: Record<string, any> = {
  draft: "slate", scheduled: "amber", live: "green", closed: "red",
};

function toLocalInput(iso: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function toIso(local: string) {
  return local ? new Date(local).toISOString() : null;
}

export function ExamList() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [filter, setFilter] = useState("");
  const nav = useNavigate();

  const load = () => api.get<any[]>("/admin/exams").then(setRows).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  useLive(load, 15000);

  if (error) return <ErrorState message={error} onRetry={load} />;

  const shown = (rows ?? []).filter((e) => !filter || e.status === filter);
  const counts = (rows ?? []).reduce((acc: Record<string, number>, e) => {
    acc[e.status] = (acc[e.status] ?? 0) + 1; return acc;
  }, {});

  return (
    <>
      <PageHeader title="Exams" subtitle="Create, schedule and monitor assessments."
                  actions={<Button icon="plus" onClick={() => setCreating(true)}>New exam</Button>} />

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-4 py-3">
          {[["", "All"], ["live", "Live"], ["scheduled", "Scheduled"],
            ["draft", "Draft"], ["closed", "Closed"]].map(([key, label]) => (
            <button key={key} onClick={() => setFilter(key)}
                    className={`rounded-lg px-2.5 py-1 text-[13px] font-medium transition ${
                      filter === key ? "bg-accent-soft text-accent-text" : "text-ink-muted hover:bg-hover"}`}>
              {label}
              <span className="ml-1.5 tabular-nums opacity-60">
                {key ? (counts[key] ?? 0) : (rows?.length ?? 0)}
              </span>
            </button>
          ))}
        </div>

        {!rows ? <Loading /> : shown.length === 0 ? (
          <div className="p-5">
            <EmptyState icon="exams"
              title={filter ? `No ${filter} exams` : "No exams yet"}
              body={filter ? "Try another filter."
                           : "Create an exam, add questions from the bank, share the code and publish it."}
              action={!filter && <Button icon="plus" onClick={() => setCreating(true)}>New exam</Button>} />
          </div>
        ) : (
          <Table head={<tr>
                   <th className="th">Exam</th><th className="th">Status</th>
                   <th className="th">Code</th><th className="th">Duration</th>
                   <th className="th">Window</th><th className="th">Pass</th>
                   <th className="th sr-only">Actions</th></tr>}>
            {shown.map((e) => (
              <Row key={e.id} onClick={() => nav(`/admin/exams/${e.id}`)}>
                <td className="td">
                  <p className="font-medium text-ink">{e.title}</p>
                  {e.description && (
                    <p className="mt-0.5 line-clamp-1 text-xs text-ink-muted">{e.description}</p>
                  )}
                </td>
                <td className="td">
                  <Badge tone={STATUS_TONE[e.status]} dot={e.status === "live"}>{e.status}</Badge>
                </td>
                <td className="td font-mono text-xs td-muted">{e.registration_code ?? "—"}</td>
                <td className="td td-muted">{e.duration_minutes} min</td>
                <td className="td text-xs td-muted">
                  {e.starts_at ? `${when(e.starts_at)} → ${when(e.ends_at)}` : "Always open"}
                </td>
                <td className="td td-muted">{e.passing_percent}%</td>
                <td className="td whitespace-nowrap text-right">
                  {e.status === "live" && (
                    <Button variant="ghost" size="sm"
                            onClick={(ev) => { ev.stopPropagation(); nav(`/admin/exams/${e.id}/monitor`); }}>
                      Monitor
                    </Button>
                  )}
                  <Button variant="ghost" size="sm"
                          onClick={(ev) => { ev.stopPropagation(); nav(`/admin/exams/${e.id}/results`); }}>
                    Results
                  </Button>
                </td>
              </Row>
            ))}
          </Table>
        )}
      </Card>

      {creating && <ExamForm onClose={() => setCreating(false)}
                             onSaved={(id) => { setCreating(false); nav(`/admin/exams/${id}`); }} />}
    </>
  );
}

function ExamForm({ exam, onClose, onSaved }: { exam?: any; onClose: () => void; onSaved: (id: number) => void }) {
  const [form, setForm] = useState<any>({
    title: exam?.title ?? "", description: exam?.description ?? "",
    duration_minutes: exam?.duration_minutes ?? 90,
    starts_at: toLocalInput(exam?.starts_at ?? null), ends_at: toLocalInput(exam?.ends_at ?? null),
    max_attempts: exam?.max_attempts ?? 1, passing_percent: exam?.passing_percent ?? 50,
    shuffle_questions: exam?.shuffle_questions ?? true, shuffle_options: exam?.shuffle_options ?? true,
    allow_navigation: exam?.allow_navigation ?? true,
    show_results_to_candidate: exam?.show_results_to_candidate ?? true,
    reveal_correct_answers: exam?.reveal_correct_answers ?? false,
    negative_marking: exam?.negative_marking ?? true,
    require_fullscreen: exam?.require_fullscreen ?? true,
    violation_warn_at: exam?.violation_warn_at ?? 1,
    violation_flag_at: exam?.violation_flag_at ?? 3,
    violation_autosubmit_at: exam?.violation_autosubmit_at ?? 0,
    form_id: exam?.form_id ?? null,
  });
  const [forms, setForms] = useState<any[]>([]);
  useEffect(() => { api.get<any[]>("/admin/forms").then(setForms).catch(() => {}); }, []);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));

  const save = async () => {
    setBusy(true); setError("");
    const body = { ...form, starts_at: toIso(form.starts_at), ends_at: toIso(form.ends_at) };
    try {
      const saved = exam
        ? await api.put<any>(`/admin/exams/${exam.id}`, body)
        : await api.post<any>("/admin/exams", body);
      toast.success(exam ? "Exam updated" : "Exam created");
      onSaved(saved.id);
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  const toggles: [string, string, string][] = [
    ["shuffle_questions", "Shuffle questions", "Each candidate gets a different order."],
    ["shuffle_options", "Shuffle options", "Option order differs per candidate."],
    ["allow_navigation", "Allow navigation", "Candidates can move between questions."],
    ["show_results_to_candidate", "Show result to candidate", "Score is visible after submitting."],
    ["reveal_correct_answers", "Reveal correct answers", "Only enable after hiring is done."],
    ["negative_marking", "Negative marking",
     "Apply the negative marks each question carries. Off means a wrong answer costs nothing."],
    ["require_fullscreen", "Require fullscreen", "Prompt fullscreen when the exam starts."],
  ];

  return (
    <Modal open onClose={onClose} wide title={exam ? "Exam settings" : "New exam"}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={save} loading={busy}>{exam ? "Save" : "Create exam"}</Button></>}>
      <div className="space-y-5">
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
        <Field label="Title"><input className="input" value={form.title}
               onChange={(e) => set({ title: e.target.value })}
               placeholder="DevOps Fresher Assessment — September 2026" /></Field>
        <Field label="Description">
          <textarea className="input min-h-[70px]" value={form.description}
                    onChange={(e) => set({ description: e.target.value })} />
        </Field>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Opens at" hint="Leave blank to open immediately once published.">
            <input className="input" type="datetime-local" value={form.starts_at}
                   onChange={(e) => set({ starts_at: e.target.value })} />
          </Field>
          <Field label="Closes at" hint="An attempt can never run past this.">
            <input className="input" type="datetime-local" value={form.ends_at}
                   onChange={(e) => set({ ends_at: e.target.value })} />
          </Field>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Duration (minutes)">
            <input className="input" type="number" min={5} max={600} value={form.duration_minutes}
                   onChange={(e) => set({ duration_minutes: Number(e.target.value) })} />
          </Field>
          <Field label="Max attempts">
            <input className="input" type="number" min={1} max={10} value={form.max_attempts}
                   onChange={(e) => set({ max_attempts: Number(e.target.value) })} />
          </Field>
          <Field label="Passing score (%)">
            <input className="input" type="number" min={0} max={100} value={form.passing_percent}
                   onChange={(e) => set({ passing_percent: Number(e.target.value) })} />
          </Field>
        </div>

        <Field label="Registration form"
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

        <div className="rounded-lg border border-line p-4">
          <h4 className="mb-3 text-sm font-semibold">Behaviour</h4>
          <div className="grid gap-3 sm:grid-cols-2">
            {toggles.map(([key, label, hint]) => (
              <label key={key} className="flex cursor-pointer items-start gap-3 rounded-lg p-2 hover:bg-hover">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-600" checked={form[key]}
                       onChange={(e) => set({ [key]: e.target.checked })} />
                <span><span className="block text-sm font-medium text-ink">{label}</span>
                      <span className="text-xs text-ink-muted">{hint}</span></span>
              </label>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-line p-4">
          <h4 className="mb-1 text-sm font-semibold">Violation policy</h4>
          <p className="mb-3 text-xs text-ink-muted">
            Tab switches and fullscreen exits are counted. A browser cannot reliably
            prevent switching, so these are signals for a human, not a lock.
          </p>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Warn at"><input className="input" type="number" min={0} value={form.violation_warn_at}
                   onChange={(e) => set({ violation_warn_at: Number(e.target.value) })} /></Field>
            <Field label="Flag at"><input className="input" type="number" min={0} value={form.violation_flag_at}
                   onChange={(e) => set({ violation_flag_at: Number(e.target.value) })} /></Field>
            <Field label="Auto-submit at" hint="0 disables.">
              <input className="input" type="number" min={0} value={form.violation_autosubmit_at}
                     onChange={(e) => set({ violation_autosubmit_at: Number(e.target.value) })} /></Field>
          </div>
        </div>
      </div>
    </Modal>
  );
}

export function ExamBuilder() {
  const { examId } = useParams();
  const id = Number(examId);
  const [exam, setExam] = useState<any>(null);
  const [questions, setQuestions] = useState<any[]>([]);
  const [overview, setOverview] = useState<any>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("overview");
  const [pool, setPool] = useState<any>(null);
  const [deleting, setDeleting] = useState(false);
  const [picker, setPicker] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const [settings, setSettings] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();
  const nav = useNavigate();

  const load = async () => {
    try {
      const [e, q, o, p] = await Promise.all([
        api.get<any>(`/admin/exams/${id}`),
        api.get<any[]>(`/admin/exams/${id}/questions`),
        api.get<any>(`/admin/exams/${id}/overview`),
        api.get<any>(`/admin/exams/${id}/pool`).catch(() => null),
      ]);
      setExam(e); setQuestions(q); setOverview(o); setPool(p);
    } catch (e: any) { setError(e.message); }
  };
  useEffect(() => { load(); }, [id]);
  // Registrations and attempts arrive while this page is open; the counts on it
  // are worthless if they are only true at the moment it was opened.
  useLive(load, 10000);
  useCrumb({ [id]: exam?.title });

  const publish = async () => {
    const next = exam.status === "live" ? "closed" : "live";
    const ok = await confirm({
      title: next === "live" ? "Publish this exam?" : "Close this exam?",
      body: next === "live"
        ? "Registered candidates will be able to start it inside its window."
        : "Nobody will be able to start or continue after closing.",
      confirmLabel: next === "live" ? "Publish" : "Close exam",
      danger: next === "closed",
    });
    if (!ok) return;
    try {
      await api.post(`/admin/exams/${id}/status?status_value=${next}`);
      toast.success(next === "live" ? "Exam published" : "Exam closed");
      load();
    } catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!exam) return <Loading />;

  const totalMarks = questions.reduce((sum, q) => sum + q.marks, 0);
  const registered = overview?.summary?.registered ?? 0;
  const blockers = poolBlockers(pool, questions.length);

  return (
    <>
      <PageHeader
        title={exam.title}
        subtitle={exam.description || undefined}
        meta={<>
          <Badge tone={STATUS_TONE[exam.status]} dot={exam.status === "live"}>{exam.status}</Badge>
          <Badge tone={exam.registration_open ? "green" : "slate"}>
            registration {exam.registration_open ? "open" : "closed"}
          </Badge>
          <span className="text-xs text-ink-muted">
            {exam.duration_minutes} min · pass at {exam.passing_percent}% ·{" "}
            {exam.starts_at ? `${when(exam.starts_at)} → ${when(exam.ends_at)}` : "no fixed window"}
          </span>
        </>}
        actions={<>
          <Button variant="secondary" size="sm" onClick={() => setSettings(true)}>Settings</Button>
          {exam.status === "live" && (
            <Button variant="secondary" size="sm" icon="play"
                    onClick={() => nav(`/admin/exams/${id}/monitor`)}>Monitor</Button>
          )}
          <Button variant={exam.status === "live" ? "danger" : "success"} size="sm" onClick={publish}>
            {exam.status === "live" ? "Close exam" : "Publish"}
          </Button>
          <IconButton icon="trash" label="Delete exam" onClick={() => setDeleting(true)}
                      className="hover:bg-danger-soft hover:text-danger" />
        </>} />

      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Questions on the exam" value={questions.length} icon="bank" />
        <Stat label="Total marks" value={totalMarks} icon="check" />
        <Stat label="Registered" value={registered} icon="users"
              tone={registered ? "indigo" : "slate"} />
        <Stat label="Completed" value={overview?.summary?.completed ?? 0} icon="flag"
              tone={(overview?.summary?.completed ?? 0) ? "green" : "slate"}
              hint={overview?.summary?.in_progress
                ? `${overview.summary.in_progress} in progress` : undefined} />
      </div>

      <div className="mb-5">
        <Tabs active={tab} onChange={setTab} tabs={[
          { key: "overview", label: "Overview",
            badge: blockers.length > 0 ? "attention" : undefined },
          { key: "questions", label: "Questions", count: questions.length },
          { key: "pool", label: "Question pool" },
          { key: "registration", label: "Registration",
            badge: exam.registration_open ? "open" : undefined },
          { key: "candidates", label: "Candidates", count: registered },
        ]} />
      </div>

      {tab === "overview" && (
        <Readiness exam={exam} questions={questions} pool={pool} blockers={blockers}
                   onGo={setTab} onPublish={publish} />
      )}

      {tab === "questions" && (
        <Card title="Questions on this exam"
              subtitle="Order is used as-is unless shuffling is on."
              actions={<>
                <Button variant="secondary" size="sm"
                        onClick={() => setAssigning(true)}>Assign manually</Button>
                <Button size="sm" icon="plus" onClick={() => setPicker(true)}>Add from bank</Button>
              </>}
              padded={false}>
          {questions.length === 0 ? (
            <div className="p-5">
              <EmptyState icon="bank" title="No questions on this exam"
                          body="Add questions from the bank. An exam cannot be published while it is empty."
                          action={<Button icon="plus" onClick={() => setPicker(true)}>Add from bank</Button>} />
            </div>
          ) : (
            <Table head={<tr>
                     <th className="th w-10">#</th><th className="th">Question</th>
                     <th className="th">Type</th><th className="th">Tags</th>
                     <th className="th">Level</th><th className="th">Marks</th>
                     <th className="th sr-only">Remove</th></tr>}>
              {questions.map((q, i) => (
                <Row key={q.id}>
                  <td className="td td-muted tabular-nums">{i + 1}</td>
                  <td className="td">
                    <span className="font-medium text-ink">{q.title}</span>
                    <span className="ml-2 font-mono text-xs text-ink-faint">{q.code}</span>
                  </td>
                  <td className="td"><Badge tone={TYPE_TONE[q.type] ?? "slate"}>{q.type}</Badge></td>
                  <td className="td">
                    <div className="flex flex-wrap gap-1">
                      {(q.tags ?? []).slice(0, 3).map((t: string) => (
                        <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-2xs text-ink-muted">{t}</span>
                      ))}
                    </div>
                  </td>
                  <td className="td capitalize td-muted">{q.difficulty}</td>
                  <td className="td tabular-nums">{q.marks}</td>
                  <td className="td text-right">
                    <IconButton icon="trash" label="Remove from exam"
                                className="hover:bg-danger-soft hover:text-danger"
                                onClick={async () => {
                                  await api.del(`/admin/exams/${id}/questions/${q.id}`);
                                  toast.success("Removed"); load();
                                }} />
                  </td>
                </Row>
              ))}
            </Table>
          )}
        </Card>
      )}

      {tab === "pool" && <PoolCard examId={id} onChanged={load} />}
      {tab === "registration" && <RegistrationCard exam={exam} onChanged={load} />}
      {tab === "candidates" && <CandidatesCard examId={id} />}

      {picker && <QuestionPicker examId={id} existing={questions.map((q) => q.question_id)}
                                 onClose={() => setPicker(false)}
                                 onAdded={() => { setPicker(false); load(); }} />}
      {assigning && <CandidatePicker examId={id} existing={[]}
                                     onClose={() => setAssigning(false)}
                                     onAdded={() => { setAssigning(false); load(); }} />}
      {settings && <ExamForm exam={exam} onClose={() => setSettings(false)}
                             onSaved={() => { setSettings(false); load(); }} />}
      <DeleteExamDialog open={deleting} exam={exam} onClose={() => setDeleting(false)}
                        onDeleted={() => nav("/admin/exams")} />
    </>
  );
}

/**
 * What still stands between this exam and being published.
 *
 * The person setting up an exam does it once a month, so the page tells them
 * what is left rather than making them remember. Everything here is derived
 * from the exam itself — there is no separate "readiness" state to drift out of
 * step with reality.
 */
function poolBlockers(pool: any, questionCount: number): string[] {
  const out: string[] = [];
  if (questionCount === 0) out.push("This exam has no questions on it yet.");
  for (const row of pool?.types ?? []) {
    if (row.served > row.available) {
      out.push(`${TYPE_LABEL[row.type] ?? row.type}: serving ${row.served}, ` +
               `exam holds ${row.available}.`);
    }
  }
  return out;
}

/**
 * What a candidate's paper is actually worth.
 *
 * Not the exam's total: a pooled exam holds more than it serves, so the paper
 * in front of one candidate is worth less than the bank behind it. When a
 * pooled type carries more than one mark value the total also differs between
 * candidates, and the range says so. `marks` from the API is the set of
 * distinct values for a type, not one entry per question.
 */
function marksServed(pool: any): { lo: number; hi: number; varies: boolean } | null {
  if (!pool?.types?.length) return null;
  let lo = 0, hi = 0, varies = false;
  for (const row of pool.types) {
    const ms: number[] = row.marks ?? [];
    if (!ms.length) continue;
    const n = Math.min(row.served, row.available);
    const min = Math.min(...ms), max = Math.max(...ms);
    if (row.pooled && min !== max) varies = true;
    lo += n * min;
    hi += n * max;
  }
  return { lo, hi, varies: varies && hi !== lo };
}

function Readiness({ exam, questions, pool, blockers, onGo, onPublish }: {
  exam: any; questions: any[]; pool: any; blockers: string[];
  onGo: (tab: string) => void; onPublish: () => void;
}) {
  const served = (pool?.types ?? []).reduce(
    (sum: number, r: any) => sum + Math.min(r.served, r.available), 0) || questions.length;
  const marks = marksServed(pool);
  const totalMarks = questions.reduce((sum, q) => sum + q.marks, 0);

  const items: { ok: boolean | null; label: string; detail?: string; tab?: string; fix?: string }[] = [
    { ok: true, label: "Title, duration, pass mark",
      detail: `${exam.duration_minutes} min · pass at ${exam.passing_percent}%`, fix: "Settings" },
    { ok: exam.starts_at ? true : null,
      label: exam.starts_at ? `Window: ${when(exam.starts_at)} → ${when(exam.ends_at)}` : "No fixed window",
      detail: exam.starts_at ? undefined : "Candidates can start any time after it is published.",
      fix: "Settings" },
    { ok: true, label: "Integrity rules",
      detail: `${exam.require_fullscreen ? "Full screen required" : "Full screen not required"} · ` +
              `warn at ${exam.violation_warn_at} · flag at ${exam.violation_flag_at} · ` +
              (exam.violation_autosubmit_at > 0
                ? `auto-submit at ${exam.violation_autosubmit_at}` : "never auto-submits"),
      fix: "Settings" },
    { ok: questions.length > 0, label: `${questions.length} question${questions.length === 1 ? "" : "s"} added`,
      detail: questions.length ? `${totalMarks} marks on the exam` : "An exam cannot be published empty.",
      tab: "questions" },
    { ok: blockers.filter((b) => !b.startsWith("This exam has no")).length === 0,
      label: pool?.types?.length
        ? `Pool: each candidate is served ${served} of ${pool.total_available}`
        : "Pool",
      detail: blockers.find((b) => !b.startsWith("This exam has no")),
      tab: "pool" },
    { ok: exam.registration_open ? true : null,
      label: exam.registration_open
        ? `Registration open · code ${exam.registration_code}`
        : "Registration closed",
      detail: exam.registration_open ? undefined : "Candidates cannot enrol until this is open.",
      tab: "registration" },
  ];

  const done = items.filter((i) => i.ok === true).length;

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_300px]">
      <Card title="Ready to publish?" subtitle={`${done} of ${items.length} done`} padded={false}>
        <div className="px-5 pt-4">
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-sunken">
            <div className="h-full rounded-full bg-ink transition-[width] duration-500"
                 style={{ width: `${(done / items.length) * 100}%` }} />
          </div>
        </div>
        <ul className="divide-y divide-line px-5 py-2">
          {items.map((item) => (
            <li key={item.label} className="flex items-start gap-3 py-3">
              <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border text-xs
                                ${item.ok === true ? "border-ok bg-ok-soft text-ok"
                                  : item.ok === false ? "border-danger bg-danger-soft text-danger"
                                  : "border-dashed border-line-strong text-ink-faint"}`}>
                {item.ok === true ? <Icon name="check" className="h-3 w-3" />
                 : item.ok === false ? <Icon name="close" className="h-3 w-3" /> : "·"}
              </span>
              <div className="min-w-0 flex-1">
                <p className={`text-sm ${item.ok === false ? "text-danger" : "text-ink"}`}>{item.label}</p>
                {item.detail && (
                  <p className={`mt-0.5 text-xs ${item.ok === false ? "text-danger" : "text-ink-muted"}`}>
                    {item.detail}
                  </p>
                )}
              </div>
              {item.tab && (
                <Button variant="ghost" size="xs" onClick={() => onGo(item.tab!)}>
                  {item.ok === false ? "Fix" : "Open"}
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Card>

      <div className="space-y-3">
        <Card title="Each candidate gets">
          <p className="text-4xl font-semibold tabular-nums text-ink">{served}</p>
          <p className="mt-1 text-sm text-ink-muted">
            of {pool?.total_available ?? questions.length} on this exam
          </p>
          <dl className="mt-4 space-y-1.5 border-t border-line pt-3 text-sm">
            <div className="flex justify-between">
              <dt className="text-ink-muted">Marks</dt>
              <dd className="tabular-nums text-ink">
                {!marks ? totalMarks : marks.varies ? `${marks.lo}–${marks.hi}` : marks.lo}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-ink-muted">Duration</dt>
              <dd className="tabular-nums text-ink">{exam.duration_minutes} min</dd>
            </div>
          </dl>
          {/* Pooling questions of different marks means two candidates sit
              papers worth different totals. Percentages still compare, but the
              person setting it up should know it is happening. */}
          {marks?.varies && (
            <p className="mt-3 rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-xs text-warn">
              Totals range {marks.lo}–{marks.hi}: pooled questions carry different marks, so
              candidates sit papers worth different amounts. Pass is a percentage, so it still
              compares — but even marks are easier to defend.
            </p>
          )}
        </Card>

        {blockers.length > 0 && (
          <Card title={`${blockers.length} blocker${blockers.length === 1 ? "" : "s"}`}>
            <ul className="space-y-1.5 text-sm text-danger">
              {blockers.map((b) => <li key={b}>{b}</li>)}
            </ul>
          </Card>
        )}

        {exam.status !== "live" && (
          <Button className="w-full" size="lg" disabled={blockers.length > 0} onClick={onPublish}>
            Publish
          </Button>
        )}
      </div>
    </div>
  );
}

/**
 * Deleting an exam, with the damage stated before it is done.
 *
 * Refused outright while anyone is still sitting it — the API says so too, and
 * the message names the two ways out rather than just failing.
 */
function DeleteExamDialog({ open, exam, onClose, onDeleted }: {
  open: boolean; exam: any; onClose: () => void; onDeleted: () => void;
}) {
  const [impact, setImpact] = useState<any>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const toast = useToast();

  useEffect(() => {
    if (!open) { setTyped(""); setRefused(""); return; }
    api.get<any>(`/admin/exams/${exam.id}/deletion-impact`).then(setImpact).catch(() => setImpact(null));
  }, [open, exam?.id]);

  const code = exam?.registration_code ?? "";
  const remove = async () => {
    setBusy(true); setRefused("");
    try {
      await api.del(`/admin/exams/${exam.id}`);
      toast.success("Exam deleted");
      onDeleted();
    } catch (e: any) {
      if (e.status === 409) setRefused(e.message);
      else toast.error(e.message);
    } finally { setBusy(false); }
  };

  return (
    <Modal open={open} onClose={onClose} title={`Delete "${exam?.title}"?`}>
      {impact ? (
        <p className="text-sm text-ink-muted">
          This removes {impact.registrations} candidate record{impact.registrations === 1 ? "" : "s"},{" "}
          {impact.attempts} attempt{impact.attempts === 1 ? "" : "s"}
          {impact.submitted > 0 && ` (${impact.submitted} submitted)`}.{" "}
          The {impact.questions_kept} question{impact.questions_kept === 1 ? "" : "s"} stay in the bank.
        </p>
      ) : (
        <p className="text-sm text-ink-muted">
          Everything recorded against this exam will be deleted permanently.
        </p>
      )}

      {refused ? (
        <p className="mt-4 rounded-lg border border-danger/30 bg-danger-soft px-3 py-2.5 text-sm text-danger">
          {refused}
        </p>
      ) : (
        <div className="mt-4">
          <label className="label">Type the exam code to confirm</label>
          <input className="input font-mono" placeholder={code} value={typed} autoFocus
                 onChange={(e) => setTyped(e.target.value)} />
        </div>
      )}

      <div className="mt-5 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button variant="danger" loading={busy} onClick={remove}
                disabled={!!refused || typed.trim().toUpperCase() !== code.toUpperCase()}>
          Delete exam
        </Button>
      </div>
    </Modal>
  );
}

const TYPE_TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

const TYPE_LABEL: Record<string, string> = {
  mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
  practical: "Practical lab", programming: "Programming",
};

/**
 * How many of each type each candidate is served.
 *
 * Put sixty multiple-choice questions on the exam and serve forty, and no two
 * candidates sit the same paper. Serving more than the exam holds is refused
 * here and again by the API, because the alternative is finding out when the
 * first candidate gets a short paper.
 */
function PoolCard({ examId, onChanged }: { examId: number; onChanged: () => void }) {
  const [data, setData] = useState<any>(null);
  const [counts, setCounts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const load = () => api.get<any>(`/admin/exams/${examId}/pool`).then((d) => {
    setData(d);
    const next: Record<string, string> = {};
    for (const row of d.types) next[row.type] = String(row.served);
    setCounts(next);
  }).catch(() => setData(null));
  useEffect(() => { load(); }, [examId]);

  if (!data) return null;
  if (data.types.length === 0) {
    return (
      <Card title="Question pool"
            subtitle="Add questions to the exam first, then choose how many each candidate is served.">
        <p className="text-sm text-ink-muted">No questions on this exam yet.</p>
      </Card>
    );
  }

  const problems = data.types.filter((r: any) => {
    const asked = Number(counts[r.type] ?? r.served);
    return !Number.isFinite(asked) || asked < 1 || asked > r.available;
  });

  const save = async () => {
    setBusy(true);
    try {
      // Only types that serve fewer than they hold are sent. Sending "serve
      // all" as an explicit number would silently become a cap the moment
      // someone adds another question.
      const payload: Record<string, number> = {};
      for (const row of data.types) {
        const asked = Number(counts[row.type] ?? row.served);
        if (asked < row.available) payload[row.type] = asked;
      }
      await api.put(`/admin/exams/${examId}/pool`, payload);
      toast.success("Question pool saved");
      load(); onChanged();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const totalServed = data.types.reduce(
    (sum: number, r: any) => sum + Number(counts[r.type] ?? r.served), 0);

  return (
    <Card title="Question pool"
          subtitle="Hold more than you serve, and every candidate gets a different paper."
          actions={<Button size="sm" onClick={save} loading={busy}
                           disabled={problems.length > 0}>Save pool</Button>}
          padded={false}>
      <div className="divide-y divide-line">
        {data.types.map((row: any) => {
          const asked = Number(counts[row.type] ?? row.served);
          const tooMany = asked > row.available;
          const tooFew = asked < 1;
          return (
            <div key={row.type} className="flex flex-wrap items-center gap-4 px-5 py-4">
              <div className="min-w-[180px] flex-1">
                <p className="text-sm font-medium text-ink">{TYPE_LABEL[row.type] ?? row.type}</p>
                <p className="mt-0.5 text-xs text-ink-muted">
                  {row.available} on this exam
                  {row.uneven_marks && (
                    <span className="ml-2 text-warn">
                      · worth {row.marks.join(" / ")} marks — candidates would sit different totals
                    </span>
                  )}
                </p>
              </div>

              <div className="flex items-center gap-2">
                <label className="text-xs text-ink-muted">Serve</label>
                <input type="number" min={1} max={row.available}
                       className={`input w-24 text-center tabular-nums ${
                         tooMany || tooFew ? "border-danger ring-2 ring-danger/25" : ""}`}
                       value={counts[row.type] ?? ""}
                       onChange={(e) => setCounts({ ...counts, [row.type]: e.target.value })} />
                <span className="text-xs text-ink-faint">of {row.available}</span>
              </div>

              <div className="w-32 text-right">
                {tooMany ? (
                  <Badge tone="red">need {asked - row.available} more</Badge>
                ) : asked < row.available ? (
                  <Badge tone="indigo">random {asked}</Badge>
                ) : (
                  <Badge tone="slate">all</Badge>
                )}
              </div>
            </div>
          );
        })}
      </div>

      <div className="border-t border-line bg-raised px-5 py-3 text-sm">
        {problems.length > 0 ? (
          <p className="text-danger">
            {problems.map((r: any) => {
              const asked = Number(counts[r.type] ?? r.served);
              return asked > r.available
                ? `Add at least ${asked - r.available} more ${TYPE_LABEL[r.type]?.toLowerCase()} question(s), or serve fewer.`
                : `Serve at least one ${TYPE_LABEL[r.type]?.toLowerCase()} question.`;
            }).join(" ")}
          </p>
        ) : (
          <p className="text-ink-muted">
            Each candidate sits <strong>{totalServed}</strong> question
            {totalServed === 1 ? "" : "s"} drawn from <strong>{data.total_available}</strong> on
            this exam.
          </p>
        )}
      </div>
    </Card>
  );
}

/** Registered candidates and how far each of them got, on the exam's own page. */
function CandidatesCard({ examId }: { examId: number }) {
  const [data, setData] = useState<any>(null);
  const nav = useNavigate();
  const confirm = useConfirm();
  const toast = useToast();

  const load = () => api.get<any>(`/admin/exams/${examId}/overview`)
    .then(setData).catch(() => setData(null));
  useEffect(() => { load(); }, [examId]);

  const removeCandidate = async (c: any) => {
    const ok = await confirm({
      title: `Remove ${c.name} from this exam?`,
      body: c.attempt_id
        ? "Their registration and their attempt, including every answer, will be deleted. Their account survives and they can register again."
        : "Their registration will be deleted. Their account survives and they can register again.",
      confirmLabel: "Remove record", danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/admin/exams/${examId}/candidates/${c.user_id}/record`);
      toast.success("Record removed");
      load();
    } catch (e: any) { toast.error(e.message); }
  };

  if (!data) return <Card title="Candidates"><Loading /></Card>;
  const s = data.summary;

  const TONE: Record<string, any> = {
    not_started: "slate", in_progress: "blue", submitted: "green",
    expired: "amber", terminated: "red",
  };
  const LABEL: Record<string, string> = {
    not_started: "Not started", in_progress: "In progress", submitted: "Submitted",
    expired: "Time up", terminated: "Terminated",
  };

  return (
    <Card title="Candidates"
          subtitle="Everyone who registered with this exam's code, and how far they got."
          actions={<Button variant="secondary" size="sm" onClick={load}>Refresh</Button>}
          padded={false}>
      <div className="grid gap-3 border-b border-line p-5 sm:grid-cols-5">
        {[
          ["Registered", s.registered, "slate"],
          ["Not started", s.not_started, "slate"],
          ["In progress", s.in_progress, "blue"],
          ["Completed", s.completed, "green"],
          ["Flagged", s.flagged, s.flagged ? "red" : "slate"],
        ].map(([label, value, tone]) => (
          <div key={label as string} className="rounded-lg bg-raised px-4 py-3">
            <p className="text-xs text-ink-muted">{label}</p>
            <p className={`mt-0.5 text-2xl font-semibold tabular-nums ${
              tone === "red" ? "text-danger" : tone === "green" ? "text-ok"
              : tone === "blue" ? "text-blue-600" : "text-ink"}`}>{value}</p>
          </div>
        ))}
      </div>

      {data.candidates.length === 0 ? (
        <div className="p-6">
          <EmptyState title="Nobody has registered yet"
                      body="Share the exam code above. Candidates register themselves with it." />
        </div>
      ) : (
        <Table head={<tr>
                 <th className="th">Candidate</th><th className="th">Candidate ID</th>
                 <th className="th">Registered</th><th className="th">Rules</th>
                 <th className="th">Status</th><th className="th">Score</th>
                 <th className="th">Flags</th><th className="th sr-only">Open</th>
               </tr>}>
          {data.candidates.map((c: any) => (
            <tr key={c.user_id}
                onClick={() => nav(`/admin/exams/${examId}/candidates/${c.user_id}`)}
                className={`cursor-pointer ${c.flagged ? "bg-danger-soft/40" : "hover:bg-hover"}`}>
              <td className="td">
                <p className="font-medium text-ink">{c.name}</p>
                <p className="text-xs text-ink-muted">{c.email}{c.phone ? ` · ${c.phone}` : ""}</p>
              </td>
              <td className="td font-mono text-xs">{c.candidate_id ?? "—"}</td>
              <td className="td text-xs text-ink-muted">{when(c.registered_at)}</td>
              <td className="td">
                {c.acknowledged ? <Badge tone="green">accepted</Badge>
                                : <span className="text-xs text-ink-faint">—</span>}
              </td>
              <td className="td"><Badge tone={TONE[c.status]}>{LABEL[c.status]}</Badge></td>
              <td className="td tabular-nums">
                {c.score != null ? `${c.score} / ${c.max_score}` : <span className="text-ink-faint">—</span>}
              </td>
              <td className="td">
                {c.violations > 0 ? <Badge tone={c.flagged ? "red" : "amber"}>{c.violations}</Badge>
                                  : <span className="text-ink-faint">0</span>}
              </td>
              <td className="td whitespace-nowrap text-right">
                {c.attempt_id && (
                  <Button variant="ghost" size="sm"
                          onClick={(e) => { e.stopPropagation(); nav(`/admin/attempts/${c.attempt_id}`); }}>
                    Paper
                  </Button>
                )}
                <Button variant="ghost" size="sm" className="text-danger"
                        onClick={(e) => { e.stopPropagation(); removeCandidate(c); }}>Remove</Button>
              </td>
            </tr>
          ))}
        </Table>
      )}
    </Card>
  );
}

function RegistrationCard({ exam, onChanged }: { exam: any; onChanged: () => void }) {
  const [code, setCode] = useState(exam.registration_code ?? "");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  const apply = async (open: boolean) => {
    if (open) {
      const ok = await confirm({
        title: "Open registration?",
        body: code.trim()
          ? `Candidates who have the code "${code.trim()}" will be able to register themselves.`
          : "Anyone with an account will be able to register for this exam. Set a code to restrict it.",
        confirmLabel: "Open registration",
      });
      if (!ok) return;
    }
    setBusy(true);
    try {
      const params = new URLSearchParams({ open: String(open) });
      params.set("code", code.trim());
      await api.post(`/admin/exams/${exam.id}/registration?${params}`);
      toast.success(open ? "Registration is open" : "Registration is closed");
      onChanged();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Card title="Registration"
          subtitle="Share the code. Candidates register themselves with it, then sign in with it."
          actions={<Badge tone={exam.registration_open ? "green" : "slate"}>
            {exam.registration_open ? "Open" : "Closed"}
          </Badge>}>
      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-lg border border-brand-200 bg-brand-50 px-4 py-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">
            Exam code — share this with candidates
          </p>
          <p className="mt-0.5 font-mono text-xl font-semibold tracking-wide text-ink">
            {exam.registration_code}
          </p>
        </div>
        <Button variant="secondary" size="sm" className="ml-auto"
                onClick={() => navigator.clipboard?.writeText(exam.registration_code ?? "")}>
          Copy code
        </Button>
      </div>

      <div className="flex flex-wrap items-end gap-4">
        <div className="min-w-[240px] flex-1">
          <label className="label">Change the code</label>
          <input className="input font-mono" value={code}
                 onChange={(e) => setCode(e.target.value)} />
          <p className="hint">
            Allocated automatically and unique across every exam. Candidates type it
            to register, and again with their email and password to sign in.
          </p>
        </div>
        <div className="flex gap-2">
          {exam.registration_open ? (
            <>
              <Button variant="secondary" loading={busy} onClick={() => apply(true)}>Save code</Button>
              <Button variant="danger" loading={busy} onClick={() => apply(false)}>Close registration</Button>
            </>
          ) : (
            <Button variant="success" loading={busy} onClick={() => apply(true)}>Open registration</Button>
          )}
        </div>
      </div>
      {exam.registration_open && (
        <p className="mt-4 rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok">
          Candidates can register at <code>/register</code> with this code. No account
          is needed first — they choose their own password while registering.
        </p>
      )}
    </Card>
  );
}

function QuestionPicker({ examId, existing, onClose, onAdded }: {
  examId: number; existing: number[]; onClose: () => void; onAdded: () => void;
}) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [tags, setTags] = useState<{ tag: string; count: number }[]>([]);
  const [picked, setPicked] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState({ search: "", tag: "", type: "", level: "" });
  const toast = useToast();

  useEffect(() => {
    api.get<any[]>("/admin/questions?limit=500").then(setRows).catch(() => setRows([]));
    api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
  }, []);

  const add = async () => {
    setBusy(true);
    try {
      for (const qid of picked) await api.post(`/admin/exams/${examId}/questions`, { question_id: qid });
      toast.success(`Added ${picked.length} question${picked.length === 1 ? "" : "s"}`);
      onAdded();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  // Filtering happens here rather than by re-querying: the whole bank is
  // already loaded, and a round trip per keystroke would make it feel slower
  // than it is.
  const available = (rows ?? []).filter((r) => !existing.includes(r.id));
  const shown = available.filter((r) => {
    if (filter.type && r.type !== filter.type) return false;
    if (filter.level && r.difficulty !== filter.level) return false;
    if (filter.tag && !(r.tags ?? []).includes(filter.tag)) return false;
    if (filter.search) {
      const needle = filter.search.toLowerCase();
      if (!r.title.toLowerCase().includes(needle) &&
          !r.code.toLowerCase().includes(needle)) return false;
    }
    return true;
  });

  const allShownPicked = shown.length > 0 && shown.every((r) => picked.includes(r.id));
  const marks = shown.filter((r) => picked.includes(r.id))
                     .reduce((sum, r) => sum + r.marks, 0);

  return (
    <Modal open onClose={onClose} wide title="Add questions from the bank"
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={add} loading={busy} disabled={!picked.length}>
                       Add {picked.length || ""} question{picked.length === 1 ? "" : "s"}</Button></>}>
      {!rows ? <Loading /> : available.length === 0 ? (
        <EmptyState title="Nothing left to add" body="Every question in the bank is already on this exam." />
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input className="input max-w-[220px]" placeholder="Search title or code"
                   value={filter.search} autoFocus
                   onChange={(e) => setFilter({ ...filter, search: e.target.value })} />
            <select className="input max-w-[170px]" value={filter.type}
                    onChange={(e) => setFilter({ ...filter, type: e.target.value })}>
              <option value="">All types</option>
              {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
            <select className="input max-w-[140px]" value={filter.level}
                    onChange={(e) => setFilter({ ...filter, level: e.target.value })}>
              <option value="">All levels</option>
              <option value="basic">Basic</option>
              <option value="medium">Medium</option>
              <option value="advanced">Advanced</option>
            </select>
            <select className="input max-w-[160px]" value={filter.tag}
                    onChange={(e) => setFilter({ ...filter, tag: e.target.value })}>
              <option value="">All tags</option>
              {tags.map((t) => <option key={t.tag} value={t.tag}>{t.tag} ({t.count})</option>)}
            </select>
            {(filter.search || filter.type || filter.level || filter.tag) && (
              <Button variant="ghost" size="sm"
                      onClick={() => setFilter({ search: "", tag: "", type: "", level: "" })}>
                Clear
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-raised px-3 py-2 text-xs">
            <label className="flex cursor-pointer items-center gap-2 text-ink">
              <input type="checkbox" className="h-3.5 w-3.5 accent-brand-600"
                     checked={allShownPicked}
                     onChange={(e) => setPicked(e.target.checked
                       ? Array.from(new Set([...picked, ...shown.map((r) => r.id)]))
                       : picked.filter((id) => !shown.some((r) => r.id === id)))} />
              Select all {shown.length} shown
            </label>
            <span className="text-ink-muted">
              {picked.length} selected{marks > 0 && ` · ${marks} marks`}
            </span>
          </div>

          {shown.length === 0 ? (
            <p className="py-8 text-center text-sm text-ink-muted">
              No questions match these filters.
            </p>
          ) : (
            <div className="max-h-[46vh] space-y-1.5 overflow-y-auto pr-1">
              {shown.map((q) => (
                <label key={q.id}
                       className="flex cursor-pointer items-center gap-3 rounded-lg border border-line px-3 py-2.5 hover:bg-hover">
                  <input type="checkbox" className="h-4 w-4 shrink-0 accent-brand-600"
                         checked={picked.includes(q.id)}
                         onChange={(e) => setPicked(e.target.checked
                           ? [...picked, q.id] : picked.filter((x) => x !== q.id))} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{q.title}</p>
                    <p className="text-xs text-ink-muted">
                      <span className="font-mono">{q.code}</span> · {q.difficulty} · {q.marks} marks
                      {(q.tags ?? []).length > 0 && ` · ${q.tags.join(", ")}`}
                    </p>
                  </div>
                  <Badge tone="slate">{TYPES.find((t) => t.value === q.type)?.label ?? q.type}</Badge>
                </label>
              ))}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function CandidatePicker({ examId, existing, onClose, onAdded }: {
  examId: number; existing: number[]; onClose: () => void; onAdded: () => void;
}) {
  const [rows, setRows] = useState<any[] | null>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const load = () => api.get<any[]>(`/admin/candidates${search ? `?search=${encodeURIComponent(search)}` : ""}`)
    .then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);

  const add = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ added: number }>(`/admin/exams/${examId}/candidates`, picked);
      toast.success(`Assigned ${r.added} candidate${r.added === 1 ? "" : "s"}`);
      onAdded();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const available = (rows ?? []).filter((r) => !existing.includes(r.id));

  return (
    <Modal open onClose={onClose} title="Assign candidates"
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={add} loading={busy} disabled={!picked.length}>
                       Assign {picked.length || ""}</Button></>}>
      <div className="mb-3 flex gap-2">
        <input className="input" placeholder="Search by name or email" value={search}
               onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()} />
        <Button variant="secondary" onClick={load}>Search</Button>
      </div>
      {!rows ? <Loading /> : available.length === 0 ? (
        <EmptyState title="No candidates to assign"
                    body="Candidates appear here once they register, or after you create them." />
      ) : (
        <div className="space-y-1.5">
          {available.map((c) => (
            <label key={c.id} className="flex cursor-pointer items-center gap-3 rounded-lg border border-line px-3 py-2.5 hover:bg-hover">
              <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={picked.includes(c.id)}
                     onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} />
              <div><p className="text-sm font-medium">{c.full_name}</p>
                   <p className="text-xs text-ink-muted">{c.email}</p></div>
            </label>
          ))}
        </div>
      )}
    </Modal>
  );
}
