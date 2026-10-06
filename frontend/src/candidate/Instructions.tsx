import { Fragment, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { countdown as formatWait, when } from "../lib/format";
import { Badge, Button, Card, ErrorState, Icon, Loading } from "../components/ui";
import { useToast } from "../lib/toast";

const TYPE_LABEL: Record<string, string> = {
  mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
  practical: "Practical lab", programming: "Programming",
};

/**
 * Roughly how long each type takes, for the "you have enough time" sum.
 *
 * Deliberately generous and deliberately approximate: the point is to stop
 * someone spending forty minutes on the first five questions, not to predict
 * anybody's pace.
 */
const MINUTES: Record<string, number> = {
  mcq: 1, msq: 2, short: 2, practical: 20, programming: 20,
};

/**
 * The gate between logging in and sitting the exam.
 *
 * The rules are shown, the candidate confirms they have read them, and only
 * then does Start appear — and only if the scheduled window has opened. The
 * acknowledgement is enforced server-side too; this page is the polite version
 * of a rule the API will apply regardless.
 */
/** "your camera and microphone", from what this exam actually asks for.
 *
 *  The same wording as the gate and the strip inside the exam, deliberately: a
 *  candidate should not have to work out whether three pages are describing the
 *  same thing. */
function parts_of(exam: any): number {
  return [exam.require_camera, exam.require_mic, exam.require_screen]
    .filter(Boolean).length;
}

function watched(exam: any): string {
  const parts = [exam.require_camera && "camera", exam.require_mic && "microphone",
                 exam.require_screen && "screen"].filter(Boolean) as string[];
  if (parts.length === 0) return "";
  const list = parts.length === 1 ? parts[0]
    : parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1];
  return `your ${list}`;
}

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
  const breakdown: any[] = exam.breakdown ?? [];
  const parts = [
    { key: "theory", label: "Part 1 · Theory", rows: breakdown.filter((b) => b.group === "theory") },
    { key: "practical", label: "Part 2 · Practical", rows: breakdown.filter((b) => b.group === "practical") },
  ].filter((p) => p.rows.length > 0);
  const estimate = breakdown.reduce((sum, b) => sum + b.count * (MINUTES[b.type] ?? 2), 0);
  const marksLabel = exam.marks_high && exam.marks_high !== exam.total_marks
    ? `${exam.total_marks}–${exam.marks_high}` : exam.total_marks;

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

  const ALLOWED = [
    "Scratch paper and a pen",
    "The terminal's own man pages",
    "Anything already installed on your lab machine",
  ];
  const NOT_ALLOWED = [
    "Leaving full screen or switching tab",
    "Another person, phone or second screen",
    "Searching the web for answers",
    ...(exam.require_camera || exam.require_screen || exam.require_mic
      ? [`Turning off ${watched(exam)} once you have started`] : []),
  ];

  return (
    <div className="mx-auto max-w-5xl">
      <div className="mb-6">
        <p className="text-sm text-ink-muted">
          {data.candidate.name}
          {data.candidate.candidate_id && (
            <span className="ml-2 font-mono text-xs text-ink-faint">{data.candidate.candidate_id}</span>
          )}
        </p>
        <h1 className="mt-1 text-2xl font-semibold text-ink">{exam.title}</h1>
        {exam.description && <p className="mt-1 text-sm text-ink-muted">{exam.description}</p>}
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
        {/* ------------------------------------------------------ the rules -- */}
        <div className="space-y-5">
          <Card title="How this exam works" padded={false}>
            <div className="px-5 py-4">
              {/* Named parts up front: the exam is not one undifferentiated run
                  of questions, and the second half costs far more time per
                  question than the first. */}
              <p className="text-sm text-ink-muted">
                {parts.map((p) => p.label).join(" → ")}
              </p>

              <table className="mt-3 w-full text-sm">
                <tbody>
                  {parts.map((part) => (
                    <Fragment key={part.key}>
                      <tr>
                        <td colSpan={3} className="pb-1 pt-3 text-[11px] font-semibold uppercase
                                                   tracking-wider text-ink-faint">
                          {part.label}
                        </td>
                      </tr>
                      {part.rows.map((row) => (
                        <tr key={row.type} className="border-t border-line">
                          <td className="py-1.5 text-ink">{TYPE_LABEL[row.type] ?? row.type}</td>
                          <td className="py-1.5 text-right tabular-nums text-ink-muted">{row.count}</td>
                          <td className="w-24 py-1.5 text-right tabular-nums text-ink-faint">
                            ~{row.count * (MINUTES[row.type] ?? 2)} min
                          </td>
                        </tr>
                      ))}
                    </Fragment>
                  ))}
                  <tr className="border-t-2 border-line-strong">
                    <td className="py-2 font-medium text-ink">
                      {exam.question_count} questions · {marksLabel} marks
                    </td>
                    <td />
                    <td className="py-2 text-right tabular-nums text-ink-muted">~{estimate} min</td>
                  </tr>
                </tbody>
              </table>

              {exam.held_count > exam.question_count && (
                <p className="mt-2 text-xs text-ink-faint">
                  Drawn from {exam.held_count} questions, so no two candidates sit the same paper.
                </p>
              )}
            </div>
          </Card>

          {(exam.require_camera || exam.require_screen || exam.require_mic) && (
            <Card title="This exam is invigilated">
              <p className="text-sm text-ink-muted">
                It needs {watched(exam)} for as long as you are sitting it, and
                you will be asked for {parts_of(exam) === 1 ? "it" : "them"} before
                the first question. An invigilator can open a live view while you
                work, and can send you a message or ask to talk.
              </p>
              <p className="mt-2 text-sm text-ink">
                <strong className="font-medium">Nothing is recorded.</strong> No
                video, no sound and no picture of your screen is saved anywhere —
                it is watched live or not at all. It stops when you submit, and
                you can message the invigilator at any point during the exam.
              </p>
              {exam.require_screen && (
                <p className="mt-2 text-sm text-ink-muted">
                  You will share a whole screen, not a single window, and every
                  display you have. If that is not something you can agree to on
                  this machine, say so before you start rather than after.
                </p>
              )}
            </Card>
          )}

          <Card title="Your time and your answers">
            <p className="text-sm text-ink-muted">
              The timer runs on our server. You have {exam.duration_minutes} minutes from the
              moment you start; refreshing, closing the tab or losing your connection does not
              pause it.
            </p>
            <p className="mt-2 text-sm text-ink-muted">
              Every answer saves as you go. You can move between questions and change an
              answer until you submit.
            </p>
            <p className="mt-2 text-sm text-ink-muted">
              {exam.negative_marking
                ? "Some questions carry negative marks, and those say so. Leaving one blank costs nothing, so a question you cannot answer is better left alone than guessed."
                : "Nothing is deducted for a wrong answer, so there is no reason to leave a question blank."}
            </p>
          </Card>

          <Card title="Allowed / not allowed" padded={false}>
            <div className="grid gap-x-8 gap-y-2 px-5 py-4 sm:grid-cols-2">
              <ul className="space-y-1.5">
                {ALLOWED.map((t) => (
                  <li key={t} className="flex items-start gap-2 text-sm text-ink">
                    <Icon name="check" className="mt-0.5 h-4 w-4 shrink-0 text-ok" />{t}
                  </li>
                ))}
              </ul>
              <ul className="space-y-1.5">
                {NOT_ALLOWED.map((t) => (
                  <li key={t} className="flex items-start gap-2 text-sm text-ink">
                    <Icon name="close" className="mt-0.5 h-4 w-4 shrink-0 text-danger" />{t}
                  </li>
                ))}
              </ul>
            </div>
          </Card>

          <Card title="If you leave the exam window">
            <p className="text-sm text-ink-muted">
              Leaving the exam blanks the screen and the clock keeps running. Switching tab, losing focus or
              leaving full screen is recorded each time.
              {" "}{exam.violation_flag_at} times flags your attempt for review
              {exam.violation_autosubmit_at > 0
                ? `, and ${exam.violation_autosubmit_at} submits it automatically.`
                : "."}
            </p>
            <p className="mt-2 text-sm text-ink-muted">
              Your answers save as you go, so nothing is lost when this happens — but the
              time is.
            </p>
          </Card>

          <Card title="What happens after you submit">
            <p className="text-sm text-ink-muted">
              You will not see a score here. Submitting confirms we received your answers.
              A person reviews every written answer, and the hiring team will contact you.
            </p>
          </Card>
        </div>

        {/* -------------------------------------------------- the start rail -- */}
        <aside className="lg:sticky lg:top-[72px] lg:self-start">
          <Card>
            <p className="text-xs font-semibold uppercase tracking-wider text-ink-faint">Time</p>
            <p className="mt-1 text-3xl font-semibold tabular-nums text-ink">
              {exam.duration_minutes} min
            </p>
            {exam.ends_at && (
              <p className="mt-1 text-xs text-ink-muted">Window closes {when(exam.ends_at)}</p>
            )}

            {waiting ? (
              <div className="mt-4 border-t border-line pt-4 text-center">
                <p className="text-xs text-ink-muted">Your exam opens in</p>
                <p className="mt-1 font-mono text-3xl font-semibold tabular-nums text-ink">
                  {formatWait(countdown)}
                </p>
                <p className="mt-1 text-xs text-ink-faint">Opens at {when(exam.starts_at)}</p>
                <p className="mt-2 text-xs text-ink-muted">
                  Keep this page open. Start appears by itself.
                </p>
              </div>
            ) : !data.can_start ? (
              <p className="mt-4 border-t border-line pt-4 text-sm text-warn">
                {data.blocked_reason || "This exam is not available to start."}
              </p>
            ) : null}

            <label className="mt-4 flex cursor-pointer items-start gap-2.5 border-t border-line pt-4">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
                     checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
              <span className="text-[13px] text-ink">I've read the rules</span>
            </label>

            {data.active_attempt_id && <Badge tone="amber">Attempt in progress</Badge>}

            <Button size="lg" className="mt-3 w-full" loading={busy}
                    disabled={!agreed || !data.can_start} onClick={begin}>
              {data.active_attempt_id ? "Resume exam" : "Start exam"}
            </Button>

            <p className="mt-2 text-center text-xs text-ink-faint">
              {!agreed
                // Said as a reason rather than left as a dead button, and read
                // out to a screen reader for the same purpose.
                ? "Tick the acknowledgement to start"
                : exam.require_fullscreen ? "Starts full screen" : " "}
            </p>
            <span aria-live="polite" className="sr-only">
              {!agreed ? "Tick the acknowledgement to start" : "Ready to start"}
            </span>
          </Card>

          <div className="mt-3 text-center">
            <Link to="/exams" className="text-xs text-ink-muted underline underline-offset-2">
              Back to my exams
            </Link>
          </div>
        </aside>
      </div>
    </div>
  );
}
