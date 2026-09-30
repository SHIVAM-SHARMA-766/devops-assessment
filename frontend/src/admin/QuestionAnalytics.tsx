import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Card, EmptyState, ErrorState, Icon, Loading, Table } from "../components/ui";

/**
 * How questions have actually performed, and which ones to read again.
 *
 * A question everybody gets wrong is usually a broken question rather than a
 * hard one — a wrong expected answer, a second option that is also correct, an
 * ambiguity nobody saw until two hundred people read it at once. The bank has
 * no way of telling you that, and the only person who finds out is the
 * candidate who lost the mark.
 *
 * The page leads with what is worth reading rather than with a table sorted by
 * code, because the table sorted by code is the one nobody opens twice.
 */
export function QuestionAnalytics() {
  const [params, setParams] = useSearchParams();
  const examId = params.get("exam") ?? "";
  const [exams, setExams] = useState<any[]>([]);
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<any[]>("/admin/exams").then(setExams).catch(() => {});
  }, []);

  const load = () => {
    setData(null);
    api.get<any>("/admin/analytics/questions" + (examId ? `?exam_id=${examId}` : ""))
      .then((r) => { setData(r); setError(""); })
      .catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [examId]);

  if (error) return <ErrorState message={error} onRetry={load} />;

  const flagged = data ? data.questions.filter((q: any) => q.concerns.length) : [];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Question performance"
        subtitle="What candidates actually did with each question, and which ones to read again."
        actions={
          <select className="input h-9 w-auto" value={examId}
                  onChange={(e) => setParams(e.target.value ? { exam: e.target.value } : {})}>
            <option value="">Every exam</option>
            {exams.map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
          </select>
        } />

      {!data ? <Loading label="Working out how each question did" />
       : data.questions.length === 0 ? (
        <Card>
          <EmptyState icon="bank" title="Nothing has been answered yet"
            body="These numbers come from finished attempts. Run an exam and they will fill in." />
        </Card>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Card><p className="text-xs text-ink-muted">Attempts counted</p>
              <p className="text-2xl font-semibold tabular-nums text-ink">{data.attempts}</p></Card>
            <Card><p className="text-xs text-ink-muted">Questions with answers</p>
              <p className="text-2xl font-semibold tabular-nums text-ink">{data.questions.length}</p></Card>
            <Card><p className="text-xs text-ink-muted">Worth reading again</p>
              <p className={`text-2xl font-semibold tabular-nums ${
                   flagged.length ? "text-danger" : "text-ok"}`}>{flagged.length}</p></Card>
          </div>

          {flagged.length > 0 && (
            <Card title="Read these again"
                  subtitle="Not proof that a question is wrong — a reason to open it.">
              <ul className="space-y-2.5">
                {flagged.map((q: any) => (
                  <li key={q.question_id} className="flex gap-2.5">
                    <Icon name="alert" className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
                    <div className="min-w-0">
                      <a href={`/admin/questions/${q.question_id}`}
                         className="text-sm font-medium text-accent-text hover:underline">
                        {q.code} · {q.title}
                      </a>
                      <p className="text-xs text-ink-muted">{q.concerns.join(" · ")}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Every question" padded={false}
                subtitle={`Fewer than ${data.enough_data_at} answers is not enough to judge one.`}>
            <Table head={<tr>
                     <th className="th">Question</th>
                     <th className="th text-right">Served</th>
                     <th className="th text-right">Answered</th>
                     <th className="th text-right">Got it right</th>
                     <th className="th text-right" title="How much better the strong candidates did on this question than the weak ones. Near zero on a question that is not near-universal means it is not telling anybody apart.">
                       Separation
                     </th>
                     <th className="th">Notes</th></tr>}>
              {data.questions.map((q: any) => (
                <tr key={q.question_id}>
                  <td className="td">
                    <a href={`/admin/questions/${q.question_id}`}
                       className="font-medium text-ink hover:underline">{q.code}</a>
                    <p className="line-clamp-1 max-w-[26rem] text-xs text-ink-muted">{q.title}</p>
                  </td>
                  <td className="td text-right tabular-nums td-muted">{q.served}</td>
                  <td className="td text-right tabular-nums td-muted">{q.attempted}</td>
                  <td className="td text-right">
                    <span className={`tabular-nums ${
                      q.success_rate <= 0.25 ? "text-danger"
                        : q.success_rate >= 0.9 ? "text-ok" : "text-ink"}`}>
                      {Math.round(q.success_rate * 100)}%
                    </span>
                  </td>
                  <td className="td text-right tabular-nums td-muted">
                    {q.separation === null ? "—" : `${q.separation > 0 ? "+" : ""}${Math.round(q.separation * 100)}%`}
                  </td>
                  <td className="td">
                    {!q.enough_data
                      ? <Badge tone="slate">too few</Badge>
                      : q.concerns.length
                        ? <Badge tone="red">{q.concerns.length === 1 ? q.concerns[0] : "read again"}</Badge>
                        : <Badge tone="green">fine</Badge>}
                  </td>
                </tr>
              ))}
            </Table>
          </Card>
        </>
      )}
    </div>
  );
}
