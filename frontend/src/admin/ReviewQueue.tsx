import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader, useCrumb } from "../components/Layout";
import { Button, Card, EmptyState, ErrorState, Field, Icon, Loading, Modal } from "../components/ui";
import { useToast } from "../lib/toast";

interface Answer {
  answer_id: number; attempt_id: number; given: string;
  candidate: string; email: string; auto_score: number; max_score: number;
}
interface Group { key: string; given: string; answers: Answer[] }

/** Identical answers are one decision, not many. */
function groupAnswers(answers: Answer[]): Group[] {
  const by = new Map<string, Group>();
  for (const a of answers) {
    const key = (a.given ?? "").trim().toLowerCase();
    const existing = by.get(key);
    if (existing) existing.answers.push(a);
    else by.set(key, { key, given: (a.given ?? "").trim(), answers: [a] });
  }
  return [...by.values()].sort((x, y) => y.answers.length - x.answers.length);
}

/**
 * One question at a time, every candidate who answered it.
 *
 * Marking twenty answers to the same question in one pass is faster and far
 * more consistent than opening twenty attempts and judging the same wording
 * from scratch each time. Identical answers collapse into one row, so a queue
 * of thirty-eight is usually three decisions.
 *
 * Names are hidden by default. Knowing whose answer this is cannot make the
 * judgement better and can easily make it worse.
 */
export function ReviewQueue() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [decisions, setDecisions] = useState<Record<string, "accept" | "reject">>({});
  const [applying, setApplying] = useState<any | null>(null);
  const [blind, setBlind] = useState(true);
  const [cursor, setCursor] = useState(0);
  const nav = useNavigate();

  const load = () => api.get<any>(`/admin/exams/${examId}/review-queue`)
    .then((d) => { setData(d); setDecisions({}); })
    .catch((e) => setError(e.message));
  useEffect(() => { load(); }, [examId]);
  useCrumb({ [examId!]: data?.exam?.title });

  const questions = useMemo(() => (data?.questions ?? []).map((q: any) => ({
    ...q, groups: groupAnswers(q.answers),
  })), [data]);

  // One flat list of every group on the page, so J/K walks the whole queue
  // rather than stopping at the end of a question.
  const flat: { q: any; g: Group }[] = useMemo(
    () => questions.flatMap((q: any) => q.groups.map((g: Group) => ({ q, g }))), [questions]);

  const decide = (qid: number, key: string, value: "accept" | "reject") =>
    setDecisions((d) => {
      const id = `${qid}:${key}`;
      return d[id] === value ? omit(d, id) : { ...d, [id]: value };
    });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      if (applying) return;
      if (e.key === "j") setCursor((c) => Math.min(flat.length - 1, c + 1));
      else if (e.key === "k") setCursor((c) => Math.max(0, c - 1));
      else if (e.key === "a" || e.key === "r") {
        const here = flat[cursor];
        if (here) decide(here.q.question_id, here.g.key, e.key === "a" ? "accept" : "reject");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [flat, cursor, applying]);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading the review queue" />;

  const pending = Object.entries(decisions);
  const accepting = pending.filter(([, v]) => v === "accept");
  const rejecting = pending.filter(([, v]) => v === "reject");

  const answersFor = (only: "accept" | "reject") =>
    questions.flatMap((q: any) => q.groups
      .filter((g: Group) => decisions[`${q.question_id}:${g.key}`] === only)
      .flatMap((g: Group) => g.answers.map((a) => a.answer_id)));

  // Accept awards full marks, and the queue shows several questions at once —
  // each worth a different number. So accepted answers are bucketed by their
  // own question's max_score; one bulk call per distinct score, never a single
  // score borrowed from whichever question happened to be first.
  const acceptGroups = (): { score: number; ids: number[] }[] => {
    const byScore = new Map<number, number[]>();
    for (const q of questions) {
      for (const g of q.groups as Group[]) {
        if (decisions[`${q.question_id}:${g.key}`] !== "accept") continue;
        const ids = byScore.get(q.max_score) ?? [];
        for (const a of g.answers) ids.push(a.answer_id);
        byScore.set(q.max_score, ids);
      }
    }
    return [...byScore.entries()].map(([score, ids]) => ({ score, ids }));
  };

  return (
    <>
      <PageHeader
        title="Review queue"
        subtitle={`${data.exam.title} · ${data.pending} free-text answer${data.pending === 1 ? "" : "s"} awaiting a decision`}
        actions={<>
          <Button variant="secondary" icon="eye" onClick={() => setBlind((v) => !v)}>
            {blind ? "Show names" : "Hide names"}
          </Button>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/results`)}>Results</Button>
          <Button variant="secondary" onClick={load}>Refresh</Button>
        </>} />

      {questions.length === 0 ? (
        <EmptyState title="Nothing to review"
                    body="Multiple choice, multi-select and programming answers are graded objectively and never queue. Only free-text answers that did not match appear here."
                    action={<Button onClick={() => nav(`/admin/exams/${examId}/results`)}>Go to results</Button>} />
      ) : (
        <div className="space-y-5 pb-24">
          {questions.map((q: any) => (
            <Card key={q.question_id} padded={false} title={q.title}
                  subtitle={`${q.answers.length} answer${q.answers.length === 1 ? "" : "s"} · ` +
                            `${q.groups.length} distinct · ${q.max_score} marks`}>
              <div className="border-b border-line bg-ok-soft/40 px-5 py-2.5">
                <p className="text-xs font-semibold uppercase tracking-wide text-ok">Accepted answers</p>
                <p className="mt-0.5 font-mono text-sm text-ok">{q.accepted.join("   ·   ") || "—"}</p>
              </div>

              <table className="w-full">
                <thead>
                  <tr>
                    <th className="th">Answer <span className="font-normal normal-case text-ink-faint">
                      (identical answers grouped)</span></th>
                    <th className="th w-20 text-right">Count</th>
                    <th className="th w-40">Decision</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {q.groups.map((g: Group) => {
                    const id = `${q.question_id}:${g.key}`;
                    const here = flat[cursor];
                    const focused = here && here.q.question_id === q.question_id && here.g.key === g.key;
                    const choice = decisions[id];
                    return (
                      <tr key={g.key} className={focused ? "bg-hover" : undefined}>
                        <td className="td">
                          <p className="font-mono text-sm text-ink">{g.given || "—"}</p>
                          {!blind && (
                            <p className="mt-0.5 text-xs text-ink-muted">
                              {g.answers.map((a) => a.candidate).join(", ")}
                            </p>
                          )}
                        </td>
                        <td className="td text-right tabular-nums text-ink-muted">{g.answers.length}</td>
                        <td className="td">
                          <div className="flex gap-1">
                            <button onClick={() => decide(q.question_id, g.key, "accept")}
                                    aria-pressed={choice === "accept"}
                                    className={`flex items-center gap-1 rounded-md px-2 py-1 text-xs transition
                                                ${choice === "accept"
                                                  ? "bg-ok text-ink-inverse"
                                                  : "text-ink-muted hover:bg-hover hover:text-ok"}`}>
                              <Icon name="check" className="h-3.5 w-3.5" />Accept
                            </button>
                            <button onClick={() => decide(q.question_id, g.key, "reject")}
                                    aria-pressed={choice === "reject"}
                                    className={`flex items-center gap-1 rounded-md px-2 py-1 text-xs transition
                                                ${choice === "reject"
                                                  ? "bg-danger text-ink-inverse"
                                                  : "text-ink-muted hover:bg-hover hover:text-danger"}`}>
                              <Icon name="close" className="h-3.5 w-3.5" />Reject
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          ))}

          <p className="text-xs text-ink-faint">
            Keys: <span className="kbd">A</span> accept · <span className="kbd">R</span> reject ·{" "}
            <span className="kbd">J</span>/<span className="kbd">K</span> move
          </p>
        </div>
      )}

      {/* The decision bar only exists once there is a decision to apply. */}
      {pending.length > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 px-4 py-3
                        backdrop-blur lg:pl-[252px]">
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-3">
            <p className="text-sm text-ink">
              {accepting.length > 0 && <span className="text-ok">{countOf(questions, decisions, "accept")} to accept</span>}
              {accepting.length > 0 && rejecting.length > 0 && " · "}
              {rejecting.length > 0 && <span className="text-danger">{countOf(questions, decisions, "reject")} to reject</span>}
            </p>
            <div className="ml-auto flex gap-2">
              <Button variant="ghost" size="sm" onClick={() => setDecisions({})}>Clear</Button>
              <Button size="sm" onClick={() => setApplying({
                accept: acceptGroups(), reject: answersFor("reject"),
              })}>
                Apply {countOf(questions, decisions, "accept") + countOf(questions, decisions, "reject")} decisions
              </Button>
            </div>
          </div>
        </div>
      )}

      {applying && (
        <ApplyDialog batch={applying} onClose={() => setApplying(null)}
                     onDone={() => { setApplying(null); load(); }} />
      )}
    </>
  );
}

function omit<T extends object>(obj: T, key: string): T {
  const { [key as keyof T]: _drop, ...rest } = obj;
  return rest as T;
}

function countOf(questions: any[], decisions: Record<string, string>, only: string): number {
  return questions.reduce((sum, q) => sum + q.groups
    .filter((g: Group) => decisions[`${q.question_id}:${g.key}`] === only)
    .reduce((n: number, g: Group) => n + g.answers.length, 0), 0);
}

function ApplyDialog({ batch, onClose, onDone }: {
  batch: { accept: { score: number; ids: number[] }[]; reject: number[] };
  onClose: () => void; onDone: () => void;
}) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const acceptCount = batch.accept.reduce((n, g) => n + g.ids.length, 0);
  const total = acceptCount + batch.reject.length;

  const apply = async () => {
    if (!comment.trim()) { setError("A reason is required — this is an audit record."); return; }
    setBusy(true); setError("");
    const calls = [
      ...batch.accept.map((g) => ({ ids: g.ids, score: g.score })),
      { ids: batch.reject, score: 0 },
    ].filter((c) => c.ids.length);

    let updated = 0, skipped = 0, started = false;
    try {
      for (const { ids, score } of calls) {
        const params = new URLSearchParams({
          updated_score: String(score), comment: comment.trim(),
        });
        started = true;
        const r = await api.post<{ updated: number; skipped_over_max?: number }>(
          `/admin/answers/bulk-review?${params}`, ids);
        updated += r.updated;
        skipped += r.skipped_over_max ?? 0;
      }
      // Skips should never happen from here — accepts award a question's own
      // maximum — but if the server ever refuses one for exceeding it, say so
      // rather than quietly reporting a smaller number than was asked for.
      toast.success(`Updated ${updated} answer${updated === 1 ? "" : "s"}`
                    + (skipped ? `; ${skipped} skipped for exceeding the question maximum` : ""));
      onDone();
    } catch (e: any) {
      // A bulk apply is several calls (accepts bucketed by their question's
      // marks, plus the rejects), and each call appends to the audit trail. If
      // one fails partway we cannot tell whether the server committed it, so
      // re-sending on a retry could double-write. Rather than keep these
      // decisions for a retry, re-read the queue from the server: anything that
      // did apply now has a review and drops out, and only what is genuinely
      // still unmarked comes back to be decided again.
      if (started) {
        toast.error("Something went wrong partway through. Reloading the queue — "
                    + "anything that saved has dropped out; decide the rest again.");
        onDone();
      } else {
        setError(e.message || "Could not apply the decisions");
        setBusy(false);
      }
    }
  };

  return (
    <Modal open onClose={onClose} persistent title={`Apply ${total} decision${total === 1 ? "" : "s"}`}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                     <Button onClick={apply} loading={busy}>Apply</Button></>}>
      <div className="space-y-4">
        <ul className="space-y-1 text-sm">
          {acceptCount > 0 && (
            <li className="flex items-center gap-2 text-ok">
              <Icon name="check" className="h-4 w-4" />
              {acceptCount} answer{acceptCount === 1 ? "" : "s"} to full marks
            </li>
          )}
          {batch.reject.length > 0 && (
            <li className="flex items-center gap-2 text-danger">
              <Icon name="close" className="h-4 w-4" />
              {batch.reject.length} answer{batch.reject.length === 1 ? "" : "s"} to zero
            </li>
          )}
        </ul>
        <Field label="Reason" hint="Recorded against your name on every answer you change.">
          <textarea className="input min-h-[80px]" value={comment} autoFocus
                    onChange={(e) => setComment(e.target.value)}
                    placeholder="e.g. Spelling slip; the intent is unambiguous." />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
      </div>
    </Modal>
  );
}
