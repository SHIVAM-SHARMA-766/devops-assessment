import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { percent, timeOnly, when } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Loading, ProgressBar, Stat } from "../components/ui";
import { useToast } from "../lib/toast";

interface ExamRow {
  id: number; title: string; description: string; duration_minutes: number;
  starts_at: string | null; ends_at: string | null; status: string;
  can_start: boolean; blocked_reason: string; attempts_used: number;
  max_attempts: number; active_attempt_id: number | null; require_fullscreen: boolean;
}

export function CandidateHome() {
  const [exams, setExams] = useState<ExamRow[] | null>(null);
  const [error, setError] = useState("");
  const nav = useNavigate();

  // Browsing exams is gone: registration happens publicly, with a code, before
  // the candidate ever has a login. The dashboard shows only what is theirs.
  const load = () =>
    api.get<ExamRow[]>("/candidate/exams").then(setExams).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  // Always via the instructions page: the rules have to be acknowledged, and
  // the API refuses to start an attempt without it anyway.
  const openInstructions = (exam: ExamRow) => nav(`/exams/${exam.id}/instructions`);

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

      {exams.length === 0 ? (
        <EmptyState title="No assessments yet"
                    body="Enter the exam code you were given below to register for an assessment." />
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
                  ) : exam.attempts_used > 0 ? (
                    <Badge tone="slate">Submitted</Badge>
                  ) : (
                    <Button onClick={() => openInstructions(exam)}>
                      {exam.can_start ? "View instructions" : "View details"}
                    </Button>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      <AddByCode onAdded={load} />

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

/** A second exam is joined the same way as the first: with a code. */
function AddByCode({ onAdded }: { onAdded: () => void }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) return;
    setBusy(true);
    try {
      const exams = await api.get<any[]>("/candidate/open-exams");
      const match = exams.find(() => true);
      // The code is checked by the server; this only finds which exam it is for.
      let joined = false;
      for (const exam of exams) {
        try {
          await api.post(`/candidate/exams/${exam.id}/enrol`, { code: code.trim() });
          joined = true;
          break;
        } catch { /* wrong exam for this code, try the next */ }
      }
      if (joined) { toast.success("Registered"); setCode(""); onAdded(); }
      else toast.error("That exam code is not valid, or registration has closed");
    } catch (err: any) { toast.error(err.message); }
    finally { setBusy(false); }
  };

  return (
    <Card title="Have another exam code?"
          subtitle="Enter it here to add that assessment to your list.">
      <form onSubmit={submit} className="flex flex-wrap gap-2">
        <input className="input max-w-xs font-mono uppercase" value={code}
               onChange={(e) => setCode(e.target.value)} placeholder="DEVOPS-2026" />
        <Button type="submit" variant="secondary" loading={busy}>Add exam</Button>
      </form>
    </Card>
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
      <Card title="By question type">
        <div className="space-y-4">
          {(data.sections ?? []).map((s: any) => {
            const pct = s.max_score ? (s.score / s.max_score) * 100 : 0;
            return (
              <div key={s.module}>
                <div className="mb-1.5 flex items-center justify-between text-sm">
                  <span className="font-medium capitalize text-slate-700">{s.module}</span>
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
