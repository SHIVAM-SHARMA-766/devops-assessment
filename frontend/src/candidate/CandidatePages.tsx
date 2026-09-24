import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { percent, when } from "../lib/format";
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
  const [starting, setStarting] = useState<number | null>(null);
  const nav = useNavigate();
  const toast = useToast();

  const load = () => api.get<ExamRow[]>("/candidate/exams").then(setExams)
    .catch((e) => setError(e.message));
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
          Exams assigned to you. You can only start one inside its scheduled window.
        </p>
      </div>

      {exams.length === 0 ? (
        <EmptyState title="No assessments assigned yet"
                    body="Once someone assigns you an exam it will appear here. Nothing to do for now." />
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

      <Card title="Before you start">
        <ul className="space-y-2 text-sm text-slate-600">
          {[
            "The timer runs on the server. Refreshing, closing the tab or losing connection does not pause it.",
            "Your answers save automatically as you work.",
            "Leaving fullscreen or switching tabs is recorded and shown to the invigilator.",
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

export function CandidateResult() {
  const { attemptId } = useParams();
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let alive = true;
    const poll = async () => {
      try {
        const r = await api.get<any>(`/candidate/attempts/${attemptId}/result`);
        if (!alive) return;
        setResult(r);
        // Programming answers finish grading in the background.
        if (r.grading_pending) setTimeout(poll, 3000);
      } catch (e: any) { if (alive) setError(e.message); }
    };
    poll();
    return () => { alive = false; };
  }, [attemptId]);

  if (error) return (
    <div className="mx-auto max-w-2xl">
      <ErrorState message={error} />
      <div className="mt-4 text-center"><Link to="/exams"><Button variant="secondary">Back to my exams</Button></Link></div>
    </div>
  );
  if (!result) return <Loading label="Loading your result" />;

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="text-center">
        <div className={`mx-auto grid h-16 w-16 place-items-center rounded-full text-2xl
              ${result.passed ? "bg-emerald-100 text-emerald-700" : "bg-rose-100 text-rose-700"}`}>
          {result.passed ? "✓" : "—"}
        </div>
        <h1 className="mt-4 text-2xl font-semibold">Exam submitted</h1>
        <p className="mt-1 text-sm text-slate-500">
          {result.grading_pending
            ? "Some answers are still being graded; this page updates itself."
            : result.passed ? "You met the passing score." : "Thank you for completing the assessment."}
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Score" value={`${result.score} / ${result.max_score}`} />
        <Stat label="Percentage" value={percent(result.percentage)}
              tone={result.passed ? "green" : "red"} />
        <Stat label="Outcome" value={result.passed ? "Passed" : "Not passed"}
              tone={result.passed ? "green" : "red"} />
      </div>

      <Card title="By module">
        <div className="space-y-4">
          {result.sections.map((s: any) => {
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

      <div className="text-center">
        <Link to="/exams"><Button variant="secondary">Back to my exams</Button></Link>
      </div>
    </div>
  );
}
