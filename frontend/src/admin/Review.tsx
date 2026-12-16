import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../lib/api";
import { percent, when } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, Modal, Stat } from "../components/ui";
import { useToast } from "../lib/toast";

export function AttemptReview() {
  const { attemptId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [reviewing, setReviewing] = useState<any | null>(null);
  const toast = useToast();

  const load = () => api.get<any>(`/admin/attempts/${attemptId}`).then(setData)
    .catch((e) => setError(e.message));
  useEffect(() => { load(); }, [attemptId]);
  useCrumb({ [attemptId!]: data?.attempt?.candidate?.name });

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading submission" />;

  const a = data.attempt;
  const needsReview = data.answers.filter((x: any) => x.needs_review);

  return (
    <div className="space-y-5">
      <PageHeader title={a.candidate.name}
        subtitle={`${a.candidate.email} · started ${when(a.started_at)} · submitted ${when(a.submitted_at)}${a.ip ? ` · ${a.ip}` : ""}`} />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Final score" value={`${a.final_score} / ${a.max_score}`} />
        <Stat label="Automatic score" value={a.auto_score}
              hint={a.final_score !== a.auto_score ? "manually adjusted" : undefined} />
        <Stat label="Percentage" value={percent(a.percentage)} tone={a.passed ? "green" : "red"} />
        <Stat label="Violations" value={a.violation_count} tone={a.flagged ? "red" : "slate"}
              hint={a.flagged ? "flagged for review" : undefined} />
      </div>

      {a.feedback && (
        <Card title="Candidate feedback"
              subtitle="Left after submitting. Candidates never see their score, so this is their only channel back.">
          <div className="flex items-start gap-4">
            {a.feedback.rating && (
              <div className="shrink-0 rounded-lg bg-brand-50 px-4 py-3 text-center">
                <p className="text-2xl font-semibold text-brand-700">{a.feedback.rating}</p>
                <p className="text-xs text-brand-600">of 5</p>
              </div>
            )}
            <p className="text-sm text-ink">{a.feedback.comment || "No comment left."}</p>
          </div>
        </Card>
      )}

      {needsReview.length > 0 && (
        <Card title={`Needs your review · ${needsReview.length}`}
              subtitle="Free-text answers that did not match. Everything else is graded objectively and needs no decision."
              padded={false}>
          <div className="divide-y divide-line">
            {needsReview.map((ans: any) => (
              <AnswerRow key={ans.answer_id} ans={ans} onReview={setReviewing} highlight />
            ))}
          </div>
        </Card>
      )}

      <Card title="All answers"
            subtitle="Multiple choice and code are graded automatically. Override any of them only if you have a reason."
            padded={false}>
        <div className="divide-y divide-line">
          {data.answers.map((ans: any) => (
            <AnswerRow key={ans.answer_id} ans={ans} onReview={setReviewing} />
          ))}
        </div>
      </Card>

      <Card title="Activity" subtitle="Events recorded during the attempt." padded={false}>
        {data.events.length === 0 ? (
          <p className="p-5 text-sm text-ink-muted">No events recorded.</p>
        ) : (
          <ul className="max-h-72 divide-y divide-line overflow-y-auto">
            {data.events.map((e: any, i: number) => (
              <li key={i} className="flex items-center justify-between px-5 py-2.5 text-sm">
                <Badge tone={["TAB_SWITCH", "FULLSCREEN_EXIT", "WINDOW_BLUR"].includes(e.type) ? "amber" : "slate"}>
                  {e.type}
                </Badge>
                <span className="text-xs text-ink-muted">{when(e.created_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {reviewing && (
        <ReviewDialog answer={reviewing} onClose={() => setReviewing(null)}
                      onSaved={() => { setReviewing(null); load(); toast.success("Score updated"); }} />
      )}
    </div>
  );
}

function AnswerRow({ ans, onReview, highlight }: {
  ans: any; onReview: (a: any) => void; highlight?: boolean;
}) {
  return (
    <div className={`p-5 ${highlight ? "bg-warn-soft/40" : ""}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ink-faint">Q{ans.position}</span>
            <h3 className="text-sm font-semibold text-ink">{ans.title}</h3>
            <Badge tone="slate">{ans.type}</Badge>
            {(ans.tags ?? []).slice(0, 3).map((t: string) => (
              <Badge key={t} tone="blue">{t}</Badge>))}
            {ans.is_correct ? <Badge tone="green">correct</Badge> : <Badge tone="red">incorrect</Badge>}
            {ans.needs_review && <Badge tone="amber">needs review</Badge>}
            {ans.reviews.length > 0 && <Badge tone="indigo">reviewed</Badge>}
          </div>

          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-ink-faint">Candidate answer</dt>
              <dd className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-raised px-3 py-2 font-mono text-xs text-ink">
                {ans.given || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-ink-faint">Expected</dt>
              <dd className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-ok-soft px-3 py-2 font-mono text-xs text-ok">
                {ans.expected || "—"}
              </dd>
            </div>
          </dl>

          {ans.detail?.test_results && (
            <p className="mt-2 text-xs text-ink-muted">
              Tests passed: {ans.detail.passed ?? 0} of {ans.detail.total ?? ans.detail.test_results.length}
            </p>
          )}

          {ans.reviews.map((r: any, i: number) => (
            <p key={i} className="mt-2 rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn">
              <strong>{r.reviewer ?? "Unknown"}</strong> changed {r.original_score} → {r.updated_score}
              {r.comment && <> — “{r.comment}”</>}{" "}
              <span className="text-warn">({when(r.created_at)})</span>
            </p>
          ))}
        </div>

        <div className="shrink-0 text-right">
          <p className="text-2xl font-semibold tabular-nums">
            {ans.final_score}<span className="text-base text-ink-faint"> / {ans.max_score}</span>
          </p>
          {ans.final_score !== ans.auto_score && (
            <p className="text-xs text-ink-faint">auto: {ans.auto_score}</p>
          )}
          <Button variant={highlight ? "primary" : "secondary"} size="sm" className="mt-2"
                  onClick={() => onReview(ans)}>
            {highlight ? "Review" : "Override"}
          </Button>
        </div>
      </div>
    </div>
  );
}

function ReviewDialog({ answer, onClose, onSaved }: { answer: any; onClose: () => void; onSaved: () => void }) {
  const [score, setScore] = useState(String(answer.final_score));
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async () => {
    const n = Number(score);
    if (!Number.isFinite(n) || n < 0 || n > answer.max_score) {
      setError(`Score must be between 0 and ${answer.max_score}.`); return;
    }
    if (!comment.trim()) { setError("A reason is required — this is an audit record."); return; }
    setBusy(true); setError("");
    try {
      await api.post(`/admin/answers/${answer.answer_id}/review`,
                     { updated_score: n, comment: comment.trim() });
      onSaved();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Modal open onClose={onClose} persistent title="Re-evaluate answer"
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={save} loading={busy}>Save override</Button></>}>
      <div className="space-y-4">
        <div className="rounded-lg bg-raised p-3 text-sm">
          <p className="font-medium text-ink">{answer.title}</p>
          <p className="mt-1 font-mono text-xs text-ink-muted">Answered: {answer.given}</p>
          <p className="mt-0.5 font-mono text-xs text-ok">Expected: {answer.expected}</p>
          <p className="mt-2 text-xs text-ink-muted">
            Automatic score {answer.auto_score} of {answer.max_score}
          </p>
        </div>
        <Field label={`New score (0 – ${answer.max_score})`}>
          <input className="input" type="number" min={0} max={answer.max_score} step={0.5}
                 value={score} onChange={(e) => setScore(e.target.value)} />
        </Field>
        <Field label="Reason" hint="Stored against your name, permanently.">
          <textarea className="input min-h-[80px]" value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="e.g. Spelling slip; the answer is clearly correct." />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
      </div>
    </Modal>
  );
}
