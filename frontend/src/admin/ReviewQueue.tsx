import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, Modal } from "../components/ui";
import { useToast } from "../lib/toast";

/**
 * One question at a time, every candidate who answered it.
 *
 * Marking twenty answers to the same question in one pass is faster and far
 * more consistent than opening twenty attempts and judging the same wording
 * from scratch each time.
 */
export function ReviewQueue() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<Record<number, number[]>>({});
  const [bulk, setBulk] = useState<{ question: any; ids: number[] } | null>(null);
  const nav = useNavigate();

  const load = () => api.get<any>(`/admin/exams/${examId}/review-queue`)
    .then((d) => { setData(d); setPicked({}); })
    .catch((e) => setError(e.message));
  useEffect(() => { load(); }, [examId]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading the review queue" />;

  const toggle = (qid: number, aid: number) => setPicked((p) => {
    const current = p[qid] ?? [];
    return { ...p, [qid]: current.includes(aid)
      ? current.filter((x) => x !== aid) : [...current, aid] };
  });

  return (
    <>
      <PageHeader
        title="Review queue"
        subtitle={`${data.exam.title} · ${data.pending} free-text answer${data.pending === 1 ? "" : "s"} awaiting a decision`}
        actions={<>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/results`)}>Results</Button>
          <Button variant="secondary" onClick={load}>Refresh</Button>
        </>} />

      {data.questions.length === 0 ? (
        <EmptyState title="Nothing to review"
                    body="Multiple choice, multi-select and programming answers are graded objectively and never queue. Only free-text answers that did not match appear here."
                    action={<Button onClick={() => nav(`/admin/exams/${examId}/results`)}>Go to results</Button>} />
      ) : (
        <div className="space-y-5">
          {data.questions.map((q: any) => {
            const selected = picked[q.question_id] ?? [];
            return (
              <Card key={q.question_id} padded={false}
                    title={q.title}
                    subtitle={`${q.answers.length} answer${q.answers.length === 1 ? "" : "s"} to judge · ${q.max_score} marks`}
                    actions={
                      <Button size="sm" disabled={selected.length === 0}
                              onClick={() => setBulk({ question: q, ids: selected })}>
                        Mark {selected.length || ""} selected
                      </Button>
                    }>
                <div className="border-b border-slate-200 bg-emerald-50/50 px-5 py-3">
                  <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
                    Accepted answers
                  </p>
                  <p className="mt-1 font-mono text-sm text-emerald-900">
                    {q.accepted.join("   ·   ") || "—"}
                  </p>
                </div>

                <div className="flex items-center gap-3 border-b border-slate-100 px-5 py-2">
                  <label className="flex items-center gap-2 text-xs text-slate-600">
                    <input type="checkbox" className="h-3.5 w-3.5 accent-brand-600"
                           checked={selected.length === q.answers.length && q.answers.length > 0}
                           onChange={(e) => setPicked((p) => ({
                             ...p,
                             [q.question_id]: e.target.checked
                               ? q.answers.map((x: any) => x.answer_id) : [],
                           }))} />
                    Select all
                  </label>
                  <span className="text-xs text-slate-400">
                    Tick the answers that deserve the same decision, then apply it once.
                  </span>
                </div>

                <ul className="divide-y divide-slate-100">
                  {q.answers.map((ans: any) => (
                    <li key={ans.answer_id} className="flex items-center gap-3 px-5 py-3">
                      <input type="checkbox" className="h-4 w-4 shrink-0 accent-brand-600"
                             checked={selected.includes(ans.answer_id)}
                             onChange={() => toggle(q.question_id, ans.answer_id)} />
                      <div className="min-w-0 flex-1">
                        <p className="font-mono text-sm text-slate-900">{ans.given || "—"}</p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {ans.candidate} · {ans.email}
                        </p>
                      </div>
                      <Badge tone="red">{ans.auto_score} / {ans.max_score}</Badge>
                      <Button variant="ghost" size="sm"
                              onClick={() => nav(`/admin/attempts/${ans.attempt_id}`)}>
                        Open attempt
                      </Button>
                    </li>
                  ))}
                </ul>
              </Card>
            );
          })}
        </div>
      )}

      {bulk && (
        <BulkDialog question={bulk.question} ids={bulk.ids}
                    onClose={() => setBulk(null)}
                    onDone={() => { setBulk(null); load(); }} />
      )}
    </>
  );
}

function BulkDialog({ question, ids, onClose, onDone }: {
  question: any; ids: number[]; onClose: () => void; onDone: () => void;
}) {
  const [score, setScore] = useState(String(question.max_score));
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  const apply = async () => {
    if (!comment.trim()) { setError("A reason is required — this is an audit record."); return; }
    setBusy(true); setError("");
    try {
      const params = new URLSearchParams({
        updated_score: String(Number(score)), comment: comment.trim(),
      });
      const r = await api.post<{ updated: number }>(`/admin/answers/bulk-review?${params}`, ids);
      toast.success(`Updated ${r.updated} answer${r.updated === 1 ? "" : "s"}`);
      onDone();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Modal open onClose={onClose} title={`Mark ${ids.length} answer${ids.length === 1 ? "" : "s"}`}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={apply} loading={busy}>Apply to all {ids.length}</Button></>}>
      <div className="space-y-4">
        <div className="rounded-lg bg-slate-50 p-3 text-sm">
          <p className="font-medium text-slate-800">{question.title}</p>
          <p className="mt-1 font-mono text-xs text-emerald-700">
            Accepted: {question.accepted.join(" · ")}
          </p>
        </div>
        <Field label={`Score to give each (0 – ${question.max_score})`}>
          <input className="input" type="number" min={0} max={question.max_score} step={0.5}
                 value={score} onChange={(e) => setScore(e.target.value)} />
        </Field>
        <Field label="Reason" hint="Recorded against your name on every answer you change.">
          <textarea className="input min-h-[80px]" value={comment}
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="e.g. Spelling slip; the intent is unambiguous." />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
      </div>
    </Modal>
  );
}
