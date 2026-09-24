import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { countdown as formatWait, when } from "../lib/format";
import { Badge, Button, Card, ErrorState, Loading } from "../components/ui";
import { useToast } from "../lib/toast";

/**
 * The gate between logging in and sitting the exam.
 *
 * The rules are shown, the candidate confirms they have read them, and only
 * then does Start appear — and only if the scheduled window has opened. The
 * acknowledgement is enforced server-side too; this page is the polite version
 * of a rule the API will apply regardless.
 */
export function Instructions() {
  const { examId } = useParams();
  const nav = useNavigate();
  const toast = useToast();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [countdown, setCountdown] = useState(0);

  const load = () => api.get<any>(`/candidate/exams/${examId}/instructions`)
    .then((d) => { setData(d); setAgreed(d.acknowledged); setCountdown(d.seconds_until_start); })
    .catch((e) => setError(e.message));
  useEffect(() => { load(); }, [examId]);

  // Tick locally for smoothness, re-read from the server periodically so a
  // tampered client clock cannot talk its way into an early start.
  useEffect(() => {
    if (!data || data.can_start) return;
    const tick = setInterval(() => setCountdown((c) => Math.max(0, c - 1)), 1000);
    const sync = setInterval(load, 20000);
    return () => { clearInterval(tick); clearInterval(sync); };
  }, [data?.can_start, examId]);

  useEffect(() => {
    if (countdown === 0 && data && !data.can_start && data.seconds_until_start > 0) load();
  }, [countdown]);

  if (error) return (
    <div className="mx-auto max-w-2xl">
      <ErrorState message={error} onRetry={load} />
      <div className="mt-4 text-center">
        <Link to="/exams"><Button variant="secondary">Back to my exams</Button></Link>
      </div>
    </div>
  );
  if (!data) return <Loading label="Loading your exam" />;

  const exam = data.exam;
  const waiting = !data.can_start && countdown > 0;

  const begin = async () => {
    setBusy(true);
    try {
      if (!data.acknowledged) await api.post(`/candidate/exams/${examId}/acknowledge`);
      const { attempt_id } = await api.post<{ attempt_id: number }>(
        `/candidate/exams/${examId}/start`);
      if (exam.require_fullscreen) {
        try { await document.documentElement.requestFullscreen(); } catch { /* may be refused */ }
      }
      nav(`/attempts/${attempt_id}`);
    } catch (e: any) {
      toast.error(e.message || "Could not start the exam");
      setBusy(false);
      load();
    }
  };

  const RULES: [string, string][] = [
    ["The timer runs on our server",
     `You have ${exam.duration_minutes} minutes from the moment you start. Refreshing, closing the tab or losing your connection does not pause it.`],
    ["Your answers save as you go",
     "Every answer is saved automatically. You can move between questions and change an answer until you submit."],
    ["Stay in the exam window",
     `Switching tab or leaving fullscreen blanks the screen and is recorded. After ${exam.violation_flag_at} such events your attempt is flagged for review.`],
    ["Practical questions give you a real machine",
     "You get a Linux terminal in the browser. It has no internet access, and your flag is unique to you — a flag copied from someone else will not score."],
    ["Coding questions run your code",
     "Run the worked examples as often as you like before submitting. Hidden tests run when you submit the exam."],
    ["You will not see a score here",
     "Submitting confirms we received your answers. The hiring team reviews every submission and will contact you."],
  ];

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <p className="text-sm text-slate-500">Welcome, {data.candidate.name}</p>
        <h1 className="mt-1 text-2xl font-semibold">{exam.title}</h1>
        {exam.description && <p className="mt-1 text-sm text-slate-600">{exam.description}</p>}
      </div>

      <Card>
        <dl className="grid gap-4 text-center sm:grid-cols-4">
          {[
            ["Duration", `${exam.duration_minutes} min`],
            ["Questions", exam.question_count],
            ["Total marks", exam.total_marks],
            ["Pass mark", `${exam.passing_percent}%`],
          ].map(([label, value]) => (
            <div key={label as string}>
              <dt className="text-xs uppercase tracking-wide text-slate-400">{label}</dt>
              <dd className="mt-1 text-xl font-semibold tabular-nums text-slate-900">{value}</dd>
            </div>
          ))}
        </dl>
        {(exam.starts_at || exam.ends_at) && (
          <p className="mt-4 border-t border-slate-200 pt-3 text-center text-sm text-slate-500">
            Window: {exam.starts_at ? when(exam.starts_at) : "open now"} → {exam.ends_at ? when(exam.ends_at) : "no fixed end"}
          </p>
        )}
      </Card>

      <Card title="Instructions and rules" subtitle="Read these before you begin.">
        <ol className="space-y-4">
          {RULES.map(([heading, detail], i) => (
            <li key={heading} className="flex gap-3">
              <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700">
                {i + 1}
              </span>
              <div>
                <p className="text-sm font-medium text-slate-900">{heading}</p>
                <p className="mt-0.5 text-sm text-slate-600">{detail}</p>
              </div>
            </li>
          ))}
        </ol>

        <label className="mt-6 flex cursor-pointer items-start gap-3 rounded-lg border border-slate-300 bg-slate-50 p-4 transition hover:bg-slate-100">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-600"
                 checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
          <span className="text-sm text-slate-800">
            I have read and understood the instructions and rules above, and I agree
            that leaving the exam window will be recorded.
          </span>
        </label>
      </Card>

      {waiting ? (
        <Card>
          <div className="text-center">
            <p className="text-sm text-slate-500">The exam opens in</p>
            <p className="mt-1 font-mono text-4xl font-semibold tabular-nums text-brand-700">
              {formatWait(countdown)}
            </p>
            <p className="mt-1 text-xs text-slate-400">
              Opens at {when(exam.starts_at)}
            </p>
            <p className="mt-2 text-sm text-slate-500">
              Keep this page open. The Start button appears automatically.
            </p>
          </div>
        </Card>
      ) : !data.can_start ? (
        <Card>
          <p className="text-center text-sm text-amber-800">
            {data.blocked_reason || "This exam is not available to start."}
          </p>
        </Card>
      ) : null}

      <div className="flex items-center justify-between gap-3">
        <Link to="/exams"><Button variant="secondary">Back</Button></Link>
        <div className="flex items-center gap-3">
          {data.active_attempt_id && <Badge tone="amber">Attempt in progress</Badge>}
          <Button size="lg" loading={busy}
                  disabled={!agreed || !data.can_start}
                  onClick={begin}>
            {data.active_attempt_id ? "Resume exam" : "Start exam"}
          </Button>
        </div>
      </div>
      {!agreed && data.can_start && (
        <p className="text-right text-xs text-slate-500">
          Tick the box above to enable the Start button.
        </p>
      )}
    </div>
  );
}
