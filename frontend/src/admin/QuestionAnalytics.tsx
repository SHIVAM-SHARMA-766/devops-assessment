import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Card, EmptyState, ErrorState, Icon, Loading, Table, Tabs } from "../components/ui";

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
  const view = params.get("view") ?? "performance";
  const setView = (key: string) => {
    const next = new URLSearchParams(params);
    key === "performance" ? next.delete("view") : next.set("view", key);
    setParams(next, { replace: true });
  };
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
        title="Bank insights"
        subtitle="What candidates did with each question, what the bank covers, and what looks duplicated."
        actions={view === "performance" || view === "levels" ? (
          <select className="input h-9 w-auto" aria-label="Exam" value={examId}
                  onChange={(e) => {
                    const next = new URLSearchParams(params);
                    e.target.value ? next.set("exam", e.target.value) : next.delete("exam");
                    setParams(next, { replace: true });
                  }}>
            <option value="">Every exam</option>
            {exams.map((e) => <option key={e.id} value={e.id}>{e.title}</option>)}
          </select>
        ) : undefined} />

      <Tabs active={view} onChange={setView} tabs={[
        { key: "performance", label: "Performance" },
        { key: "coverage", label: "Coverage" },
        { key: "levels", label: "Declared vs measured" },
        { key: "duplicates", label: "Possible duplicates" },
      ]} />

      {view === "coverage" && <Coverage />}
      {view === "levels" && <Levels />}
      {view === "duplicates" && <Duplicates />}
      {view !== "performance" ? null : <>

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
      </>}
    </div>
  );
}


/** What the bank holds, subject against type and level.
 *
 *  The question an author has is "what should I write next", and the answer is
 *  whichever cell is empty. Working that out by applying filters one at a time
 *  is how it does not get worked out. */
function Coverage() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const load = () => api.get<any>("/admin/analytics/coverage")
    .then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Counting the bank" />;

  const cells: string[] = [];
  data.types.forEach((t: string) => data.levels.forEach((l: string) => cells.push(`${t}:${l}`)));
  const worst = Math.max(1, ...data.subjects.flatMap((s: any) => Object.values(s.cells) as number[]));

  return (
    <Card title="What the bank covers" padded={false}
          subtitle="Live questions only — a draft is not something a paper can draw on.">
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr>
              <th className="th sticky left-0 bg-surface">Subject</th>
              {data.types.map((t: string) => (
                <th key={t} colSpan={data.levels.length}
                    className="th border-l border-line text-center capitalize">{t}</th>
              ))}
              <th className="th text-right">Total</th>
            </tr>
            <tr>
              <th className="th sticky left-0 bg-surface" />
              {data.types.map((t: string) => data.levels.map((l: string, i: number) => (
                <th key={`${t}:${l}`}
                    className={`th text-center text-2xs font-normal capitalize
                                ${i === 0 ? "border-l border-line" : ""}`}>{l.slice(0, 3)}</th>
              )))}
              <th className="th" />
            </tr>
          </thead>
          <tbody>
            {data.subjects.map((s: any) => (
              <tr key={s.subject_id ?? "none"}>
                <td className="td sticky left-0 bg-surface font-medium text-ink">{s.subject}</td>
                {cells.map((cell, i) => {
                  const n = s.cells[cell] ?? 0;
                  return (
                    <td key={cell}
                        className={`td text-center tabular-nums
                                    ${i % data.levels.length === 0 ? "border-l border-line" : ""}`}>
                      {n === 0
                        ? <span className="text-ink-faint">·</span>
                        : <span style={{ opacity: 0.45 + 0.55 * (n / worst) }}
                                className="font-medium text-ink">{n}</span>}
                    </td>
                  );
                })}
                <td className="td text-right font-medium tabular-nums text-ink">{s.total}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="px-4 py-3 text-xs text-ink-muted">
        A dot is a gap. Whether it matters depends on whether a paper draws from
        that cell — a blueprint row asking for three advanced Docker questions
        cannot be filled from a column of dots.
      </p>
    </Card>
  );
}


/** The level an author declared, against what candidates actually did. */
function Levels() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const load = () => api.get<any>("/admin/analytics/levels")
    .then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Comparing levels" />;
  if (data.questions.length === 0) {
    return (
      <Card>
        <EmptyState icon="bank" title="Nothing has been answered enough times yet"
          body="A level can only be checked against candidates once enough of them have sat the question." />
      </Card>
    );
  }

  return (
    <Card title={`${data.disagree} of ${data.questions.length} do not match`} padded={false}
          subtitle="The level on the question, against the level its success rate implies.">
      <Table head={<tr><th className="th">Question</th><th className="th w-28">Declared</th>
                       <th className="th w-28">Measured</th>
                       <th className="th w-24 text-right">Got it right</th>
                       <th className="th w-20 text-right">Answers</th></tr>}>
        {data.questions.map((q: any) => (
          <tr key={q.question_id}>
            <td className="td">
              <a href={`/admin/questions/${q.question_id}`}
                 className="font-medium text-ink hover:underline">{q.code}</a>
              <p className="line-clamp-1 max-w-[24rem] text-xs text-ink-muted">{q.title}</p>
            </td>
            <td className="td capitalize text-ink-muted">{q.declared}</td>
            <td className="td">
              <Badge tone={q.agrees ? "green" : "amber"}>{q.measured}</Badge>
            </td>
            <td className="td text-right tabular-nums">{Math.round(q.success_rate * 100)}%</td>
            <td className="td text-right tabular-nums text-ink-muted">{q.served}</td>
          </tr>
        ))}
      </Table>
      <p className="px-4 py-3 text-xs text-ink-muted">
        A mismatch is not automatically wrong — a question can be genuinely harder
        than it looks. It is worth knowing which, because a blueprint row asking
        for basic questions is trusting this field.
      </p>
    </Card>
  );
}


/** Questions that look like other questions. */
function Duplicates() {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const load = () => api.get<any>("/admin/questions/duplicates")
    .then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Comparing the bank with itself" />;
  if (data.pairs.length === 0) {
    return (
      <Card>
        <EmptyState icon="check" title="Nothing looks duplicated"
          body={`Compared ${data.compared} questions.`} />
      </Card>
    );
  }

  return (
    <Card title={`${data.pairs.length} pair${data.pairs.length === 1 ? "" : "s"} worth a look`}
          subtitle="Compared on the words of the title and body. Exact repeats first."
          padded={false}>
      <div className="divide-y divide-line">
        {data.pairs.map((p: any, i: number) => (
          <div key={i} className="flex flex-wrap items-center gap-3 px-4 py-3">
            <Badge tone={p.identical ? "red" : "amber"}>
              {p.identical ? "same title" : `${Math.round(p.similarity * 100)}% alike`}
            </Badge>
            <div className="flex min-w-0 flex-1 flex-wrap gap-x-6 gap-y-1">
              {p.questions.map((q: any) => (
                <a key={q.id} href={`/admin/questions/${q.id}`}
                   className="min-w-0 text-[13px] hover:underline">
                  <span className="font-mono text-xs text-ink-muted">{q.code}</span>{" "}
                  <span className="text-ink">{q.title}</span>
                  {q.used && <span className="ml-1.5 text-xs text-warn">on an exam</span>}
                </a>
              ))}
            </div>
          </div>
        ))}
      </div>
      <p className="px-4 py-3 text-xs text-ink-muted">
        One of a pair that is already on an exam is the one to keep; archiving the
        other takes it out of the pickers without touching what was asked.
      </p>
    </Card>
  );
}
