import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { percent, timeOnly, when } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, Modal, ProgressBar, Stat } from "../components/ui";
import { useToast } from "../lib/toast";

interface ExamRow {
  id: number; title: string; description: string; duration_minutes: number;
  starts_at: string | null; ends_at: string | null; status: string;
  can_start: boolean; blocked_reason: string; attempts_used: number;
  max_attempts: number; active_attempt_id: number | null; require_fullscreen: boolean;
}

interface OpenExam {
  id: number; title: string; description: string; duration_minutes: number;
  starts_at: string | null; ends_at: string | null; question_count: number;
  total_marks: number; passing_percent: number; requires_code: boolean;
}

export function CandidateHome() {
  const [exams, setExams] = useState<ExamRow[] | null>(null);
  const [open, setOpen] = useState<OpenExam[]>([]);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState<number | null>(null);
  const [enrolling, setEnrolling] = useState<OpenExam | null>(null);
  const nav = useNavigate();
  const toast = useToast();

  const load = () => {
    api.get<ExamRow[]>("/candidate/exams").then(setExams).catch((e) => setError(e.message));
    api.get<OpenExam[]>("/candidate/open-exams").then(setOpen).catch(() => setOpen([]));
  };
  useEffect(() => { load(); }, []);

  const start = async (exam: ExamRow) => {
    setStarting(exam.id);
    try {
      const { attempt_id } = await api.post<{ attempt_id: number }>(`/candidate/exams/${exam.id}/start`);
      if (exam.require_fullscreen) {
        try { await document.documentElement.requestFullscreen(); } catch { /* user may refuse */ }
      }
      nav(`/attempts/${attempt_id}`);
    } catch (e: any) {
      toast.error(e.message || "Could not start the exam");
      setStarting(null);
      load();
    }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!exams) return <Loading label="Loading your exams" />;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Your assessments</h1>
        <p className="mt-1 text-sm text-slate-500">
          Assessments you have registered for or been assigned. You can only start
          one inside its scheduled window.
        </p>
      </div>

      {open.length > 0 && (
        <Card title="Open for registration"
              subtitle="Register for an assessment to add it to your list.">
          <div className="space-y-3">
            {open.map((e) => (
              <div key={e.id}
                   className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-brand-200 bg-brand-50/50 px-4 py-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="font-medium text-slate-900">{e.title}</p>
                    {e.requires_code && <Badge tone="amber">Code required</Badge>}
                  </div>
                  {e.description && <p className="mt-0.5 text-sm text-slate-600">{e.description}</p>}
                  <p className="mt-1 text-xs text-slate-500">
                    {e.question_count} question{e.question_count === 1 ? "" : "s"} ·{" "}
                    {e.total_marks} mark{e.total_marks === 1 ? "" : "s"} ·{" "}
                    {e.duration_minutes} minutes · pass at {e.passing_percent}%
                    {e.starts_at && ` · opens ${when(e.starts_at)}`}
                  </p>
                </div>
                <Button size="sm" onClick={() => setEnrolling(e)}>Register</Button>
              </div>
            ))}
          </div>
        </Card>
      )}

      {exams.length === 0 ? (
        <EmptyState title="No assessments yet"
                    body={open.length > 0
                      ? "Register for one of the assessments above to get started."
                      : "Once an assessment is opened for registration, or assigned to you, it appears here."} />
      ) : (
        <div className="grid gap-4">
          {exams.map((exam) => (
            <Card key={exam.id}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold">{exam.title}</h2>
                    {exam.active_attempt_id && <Badge tone="amber">In progress</Badge>}
                    {exam.attempts_used >= exam.max_attempts && !exam.active_attempt_id &&
                      <Badge tone="slate">Completed</Badge>}
                  </div>
                  {exam.description && <p className="mt-1 text-sm text-slate-600">{exam.description}</p>}
                  <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-500">
                    <div><dt className="inline font-medium text-slate-600">Duration: </dt>
                         <dd className="inline">{exam.duration_minutes} minutes</dd></div>
                    {exam.starts_at && <div><dt className="inline font-medium text-slate-600">Opens: </dt>
                         <dd className="inline">{when(exam.starts_at)}</dd></div>}
                    {exam.ends_at && <div><dt className="inline font-medium text-slate-600">Closes: </dt>
                         <dd className="inline">{when(exam.ends_at)}</dd></div>}
                    <div><dt className="inline font-medium text-slate-600">Attempts: </dt>
                         <dd className="inline">{exam.attempts_used} of {exam.max_attempts}</dd></div>
                  </dl>
                  {!exam.can_start && exam.blocked_reason && (
                    <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
                      {exam.blocked_reason}
                    </p>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  {exam.active_attempt_id ? (
                    <Button onClick={() => nav(`/attempts/${exam.active_attempt_id}`)}>Resume exam</Button>
                  ) : exam.attempts_used > 0 && !exam.can_start ? (
                    <Link to={`/attempts/${exam.active_attempt_id ?? ""}/result`}>
                      <Button variant="secondary">View result</Button>
                    </Link>
                  ) : (
                    <Button disabled={!exam.can_start} loading={starting === exam.id}
                            onClick={() => start(exam)}>Start exam</Button>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {enrolling && (
        <EnrolDialog exam={enrolling} onClose={() => setEnrolling(null)}
                     onDone={() => { setEnrolling(null); load(); }} />
      )}

      <Card title="Before you start">
        <ul className="space-y-2 text-sm text-slate-600">
          {[
            "The timer runs on the server. Refreshing, closing the tab or losing connection does not pause it.",
            "Your answers save automatically as you work.",
            "Switching tabs or leaving fullscreen blanks the exam and is recorded. The clock keeps running.",
            "Practical questions give you a real Linux machine in the browser. It has no internet access.",
            "Your practical flag is unique to you — a flag from another candidate will not score.",
          ].map((line) => (
            <li key={line} className="flex gap-2">
              <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />{line}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function EnrolDialog({ exam, onClose, onDone }: {
  exam: OpenExam; onClose: () => void; onDone: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  const submit = async () => {
    setBusy(true); setError("");
    try {
      await api.post(`/candidate/exams/${exam.id}/enrol`, { code: code.trim() || null });
      toast.success(`Registered for ${exam.title}`);
      onDone();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Modal open onClose={onClose} title={`Register for ${exam.title}`}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={submit} loading={busy}>Confirm registration</Button></>}>
      <div className="space-y-4">
        <div className="rounded-lg bg-slate-50 p-4 text-sm">
          <dl className="grid grid-cols-2 gap-y-2">
            <dt className="text-slate-500">Questions</dt><dd className="font-medium">{exam.question_count}</dd>
            <dt className="text-slate-500">Total marks</dt><dd className="font-medium">{exam.total_marks}</dd>
            <dt className="text-slate-500">Duration</dt><dd className="font-medium">{exam.duration_minutes} minutes</dd>
            <dt className="text-slate-500">Pass mark</dt><dd className="font-medium">{exam.passing_percent}%</dd>
            {exam.starts_at && (<><dt className="text-slate-500">Opens</dt>
              <dd className="font-medium">{when(exam.starts_at)}</dd></>)}
            {exam.ends_at && (<><dt className="text-slate-500">Closes</dt>
              <dd className="font-medium">{when(exam.ends_at)}</dd></>)}
          </dl>
        </div>

        {exam.requires_code && (
          <Field label="Registration code" hint="Given to you by the hiring team.">
            <input className="input font-mono" autoFocus value={code}
                   onChange={(e) => setCode(e.target.value)}
                   onKeyDown={(e) => e.key === "Enter" && submit()} placeholder="e.g. DEVOPS-2026" />
          </Field>
        )}

        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <p className="text-xs text-slate-500">
          Registering does not start the exam. You start it yourself, inside its window.
        </p>
      </div>
    </Modal>
  );
}

export function CandidateResult() {
  const { attemptId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const r = await api.get<any>(`/candidate/attempts/${attemptId}/result`);
        if (!alive) return;
        setData(r);
        // Only a results-published exam has anything left to wait for.
        if (r.results_visible && r.grading_pending) setTimeout(poll, 3000);
      } catch (e: any) { if (alive) setError(e.message); }
    };
    poll();
    return () => { alive = false; };
  }, [attemptId]);

  if (error) return (
    <div className="mx-auto max-w-2xl">
      <ErrorState message={error} />
      <div className="mt-4 text-center">
        <Link to="/exams"><Button variant="secondary">Back to my exams</Button></Link>
      </div>
    </div>
  );
  if (!data) return <Loading label="Confirming your submission" />;

  const expired = data.status === "expired";

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="text-center">
        <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-emerald-100 text-3xl text-emerald-700">
          ✓
        </div>
        <h1 className="mt-4 text-2xl font-semibold">
          {expired ? "Time is up — your exam was submitted" : "Your exam has been submitted"}
        </h1>
        <p className="mt-2 text-sm text-slate-500">
          {data.exam_title}
        </p>
      </div>

      <Card>
        <dl className="grid gap-4 sm:grid-cols-3 text-center">
          <div>
            <dt className="text-sm text-slate-500">Questions answered</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">
              {data.answered}<span className="text-base text-slate-400"> / {data.total}</span>
            </dd>
          </div>
          <div>
            <dt className="text-sm text-slate-500">Time taken</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums">{data.time_taken_minutes} min</dd>
          </div>
          <div>
            <dt className="text-sm text-slate-500">Submitted</dt>
            <dd className="mt-1 text-2xl font-semibold">{timeOnly(data.submitted_at)}</dd>
          </div>
        </dl>
      </Card>

      {data.results_visible ? (
        <ResultBreakdown data={data} />
      ) : (
        <Card title="What happens next">
          <ul className="space-y-2 text-sm text-slate-600">
            {[
              "Your answers have been recorded. Nothing further is needed from you.",
              "Scores are not shown here — the hiring team reviews every submission before results are shared.",
              "You will hear from the team by email about the next step.",
            ].map((line) => (
              <li key={line} className="flex gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />{line}
              </li>
            ))}
          </ul>
        </Card>
      )}

      <FeedbackCard attemptId={Number(attemptId)} already={data.feedback_given} />

      <div className="text-center">
        <Link to="/exams"><Button variant="secondary">Back to my exams</Button></Link>
      </div>
    </div>
  );
}

function ResultBreakdown({ data }: { data: any }) {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Score" value={`${data.score} / ${data.max_score}`} />
        <Stat label="Percentage" value={percent(data.percentage)} tone={data.passed ? "green" : "red"} />
        <Stat label="Outcome" value={data.passed ? "Passed" : "Not passed"}
              tone={data.passed ? "green" : "red"} />
      </div>
      <Card title="By module">
        <div className="space-y-4">
          {(data.sections ?? []).map((s: any) => {
            const pct = s.max_score ? (s.score / s.max_score) * 100 : 0;
            return (
              <div key={s.module}>
                <div className="mb-1.5 flex items-center justify-between text-sm">
                  <span className="font-medium text-slate-700">{s.module}</span>
                  <span className="tabular-nums text-slate-500">{s.score} / {s.max_score}</span>
                </div>
                <ProgressBar value={pct} tone={pct >= 50 ? "emerald" : "amber"} />
              </div>
            );
          })}
        </div>
      </Card>
    </>
  );
}

function FeedbackCard({ attemptId, already }: { attemptId: number; already: boolean }) {
  const [rating, setRating] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [sent, setSent] = useState(already);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  if (sent) {
    return (
      <Card>
        <p className="text-center text-sm text-slate-600">
          Thank you for your feedback.
        </p>
      </Card>
    );
  }

  const send = async () => {
    setBusy(true);
    try {
      await api.post(`/candidate/attempts/${attemptId}/feedback`,
                     { rating, comment: comment.trim() });
      setSent(true);
      toast.success("Thank you — your feedback was sent");
    } catch (e: any) { toast.error(e.message || "Could not send feedback"); }
    finally { setBusy(false); }
  };

  return (
    <Card title="How was the assessment?"
          subtitle="Optional, and it has no bearing on your evaluation.">
      <div className="space-y-4">
        <div>
          <p className="label">Overall experience</p>
          <div className="flex gap-2">
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} onClick={() => setRating(n)}
                      aria-label={`${n} out of 5`}
                      className={`h-10 w-10 rounded-lg border text-sm font-medium transition ${
                        rating === n
                          ? "border-brand-500 bg-brand-600 text-white"
                          : "border-slate-300 bg-white text-slate-600 hover:bg-slate-50"}`}>
                {n}
              </button>
            ))}
          </div>
          <p className="hint">1 = poor, 5 = excellent</p>
        </div>
        <div>
          <label className="label">Anything you want to tell us?</label>
          <textarea className="input min-h-[80px]" value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="Unclear wording, a question that did not work, anything at all." />
        </div>
        <Button onClick={send} loading={busy} disabled={!rating && !comment.trim()}>
          Send feedback
        </Button>
      </div>
    </Card>
  );
}
