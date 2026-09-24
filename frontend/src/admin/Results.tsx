import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { percent, when } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Loading, Stat, Table } from "../components/ui";
import { useToast } from "../lib/toast";

export function Results() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState({ outcome: "", flagged: "" });
  const nav = useNavigate();
  const toast = useToast();

  const load = () => {
    const params = new URLSearchParams();
    if (filter.outcome) params.set("passed", filter.outcome);
    if (filter.flagged) params.set("flagged", filter.flagged);
    api.get<any>(`/admin/exams/${examId}/results?${params}`).then(setData).catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [examId, filter.outcome, filter.flagged]);

  const download = async () => {
    try {
      const res = await api.raw(`/admin/exams/${examId}/results.csv`);
      if (!res.ok) throw new Error("Export failed");
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url; a.download = `exam-${examId}-results.csv`; a.click();
      URL.revokeObjectURL(url);
      toast.success("Results exported");
    } catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading results" />;

  const rows = data.results;
  const passed = rows.filter((r: any) => r.passed).length;
  const avg = rows.length
    ? rows.reduce((s: number, r: any) => s + r.percentage, 0) / rows.length : 0;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{data.exam.title}</h1>
          <p className="mt-1 text-sm text-slate-500">
            Results · passing score {data.exam.passing_percent}%
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/monitor`)}>Live monitor</Button>
          <Button onClick={download} disabled={!rows.length}>Export CSV</Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Submissions" value={rows.length} />
        <Stat label="Passed" value={passed} tone="green" />
        <Stat label="Not passed" value={rows.length - passed} tone="red" />
        <Stat label="Average" value={percent(avg)} />
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap gap-3 border-b border-slate-200 p-4">
          <select className="input max-w-[180px]" value={filter.outcome}
                  onChange={(e) => setFilter({ ...filter, outcome: e.target.value })}>
            <option value="">All outcomes</option>
            <option value="true">Passed only</option>
            <option value="false">Not passed only</option>
          </select>
          <select className="input max-w-[180px]" value={filter.flagged}
                  onChange={(e) => setFilter({ ...filter, flagged: e.target.value })}>
            <option value="">All candidates</option>
            <option value="true">Flagged only</option>
            <option value="false">Not flagged</option>
          </select>
        </div>

        {rows.length === 0 ? (
          <div className="p-6"><EmptyState title="No submissions yet"
            body="Results appear here as candidates submit or their time runs out." /></div>
        ) : (
          <Table head={<tr><th className="th">Candidate</th><th className="th">Score</th>
                          <th className="th">Percentage</th><th className="th">Outcome</th>
                          <th className="th">Time taken</th><th className="th">Flags</th>
                          <th className="th">Submitted</th><th className="th sr-only">Review</th></tr>}>
            {rows.map((r: any) => (
              <tr key={r.attempt_id} className={r.flagged ? "bg-rose-50/40" : "hover:bg-slate-50"}>
                <td className="td"><p className="font-medium text-slate-900">{r.candidate}</p>
                    <p className="text-xs text-slate-500">{r.email}</p></td>
                <td className="td tabular-nums">{r.score} / {r.max_score}
                    {r.manually_reviewed && <span className="ml-1.5 text-xs text-amber-600">(reviewed)</span>}</td>
                <td className="td tabular-nums">{percent(r.percentage)}</td>
                <td className="td"><Badge tone={r.passed ? "green" : "red"}>{r.passed ? "Passed" : "Not passed"}</Badge></td>
                <td className="td">{r.time_taken_minutes != null ? `${r.time_taken_minutes} min` : "—"}</td>
                <td className="td">{r.violations > 0
                  ? <Badge tone={r.flagged ? "red" : "amber"}>{r.violations}</Badge>
                  : <span className="text-slate-300">0</span>}</td>
                <td className="td text-xs text-slate-500">{when(r.submitted_at)}</td>
                <td className="td text-right">
                  <Button variant="ghost" size="sm" onClick={() => nav(`/admin/attempts/${r.attempt_id}`)}>Review</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

export function AdminDashboard() {
  const [exams, setExams] = useState<any[] | null>(null);
  const [questions, setQuestions] = useState<any[]>([]);
  const [candidates, setCandidates] = useState<any[]>([]);
  const nav = useNavigate();

  useEffect(() => {
    api.get<any[]>("/admin/exams").then(setExams).catch(() => setExams([]));
    api.get<any[]>("/admin/questions").then(setQuestions).catch(() => {});
    api.get<any[]>("/admin/candidates").then(setCandidates).catch(() => {});
  }, []);

  if (!exams) return <Loading />;
  const live = exams.filter((e) => e.status === "live");

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <p className="mt-1 text-sm text-slate-500">Everything running right now.</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Exams" value={exams.length} />
        <Stat label="Live now" value={live.length} tone={live.length ? "green" : "slate"} />
        <Stat label="Questions in bank" value={questions.length} />
        <Stat label="Candidates" value={candidates.length} />
      </div>

      <Card title="Live exams" subtitle="Open the monitor to watch candidates in real time." padded={false}>
        {live.length === 0 ? (
          <div className="p-6"><EmptyState title="Nothing live right now"
            body="Publish an exam to make it available to assigned candidates."
            action={<Button onClick={() => nav("/admin/exams")}>Go to exams</Button>} /></div>
        ) : (
          <Table head={<tr><th className="th">Exam</th><th className="th">Duration</th>
                          <th className="th">Window</th><th className="th sr-only">Open</th></tr>}>
            {live.map((e) => (
              <tr key={e.id} className="hover:bg-slate-50">
                <td className="td font-medium">{e.title}</td>
                <td className="td">{e.duration_minutes} min</td>
                <td className="td text-xs">{e.starts_at ? `${when(e.starts_at)} → ${when(e.ends_at)}` : "Always open"}</td>
                <td className="td text-right">
                  <Button size="sm" onClick={() => nav(`/admin/exams/${e.id}/monitor`)}>Monitor</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Quick actions">
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => nav("/admin/questions")}>Question bank</Button>
            <Button variant="secondary" onClick={() => nav("/admin/exams")}>Exams</Button>
            <Button variant="secondary" onClick={() => nav("/admin/candidates")}>Candidates</Button>
            <Button variant="secondary" onClick={() => nav("/admin/audit")}>Audit log</Button>
          </div>
        </Card>
        <Card title="Question bank by module">
          {questions.length === 0 ? (
            <p className="text-sm text-slate-500">No questions yet.</p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {Object.entries(
                questions.reduce((acc: Record<string, number>, q) => {
                  acc[q.module] = (acc[q.module] ?? 0) + 1; return acc;
                }, {})
              ).map(([module, count]) => (
                <Badge key={module} tone="indigo">{module}: {count as number}</Badge>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

export function Candidates() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [search, setSearch] = useState("");
  const toast = useToast();

  const load = () => api.get<any[]>(`/admin/candidates${search ? `?search=${encodeURIComponent(search)}` : ""}`)
    .then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);

  const toggle = async (c: any) => {
    try {
      await api.post(`/admin/candidates/${c.id}/active?active=${!c.is_active}`);
      toast.success(c.is_active ? "Candidate disabled" : "Candidate enabled");
      load();
    } catch (e: any) { toast.error(e.message); }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Candidates</h1>
        <p className="mt-1 text-sm text-slate-500">Everyone who has registered or been created.</p>
      </div>
      <Card padded={false}>
        <div className="flex gap-2 border-b border-slate-200 p-4">
          <input className="input max-w-sm" placeholder="Search name or email" value={search}
                 onChange={(e) => setSearch(e.target.value)} onKeyDown={(e) => e.key === "Enter" && load()} />
          <Button variant="secondary" onClick={load}>Search</Button>
        </div>
        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6"><EmptyState title="No candidates"
            body="Candidates appear here as soon as they register." /></div>
        ) : (
          <Table head={<tr><th className="th">Name</th><th className="th">Email</th>
                          <th className="th">Status</th><th className="th">Registered</th>
                          <th className="th sr-only">Actions</th></tr>}>
            {rows.map((c) => (
              <tr key={c.id} className="hover:bg-slate-50">
                <td className="td font-medium">{c.full_name}</td>
                <td className="td text-slate-500">{c.email}</td>
                <td className="td"><Badge tone={c.is_active ? "green" : "slate"}>
                  {c.is_active ? "Active" : "Disabled"}</Badge></td>
                <td className="td text-xs text-slate-500">{when(c.created_at)}</td>
                <td className="td text-right">
                  <Button variant="ghost" size="sm" onClick={() => toggle(c)}>
                    {c.is_active ? "Disable" : "Enable"}
                  </Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}

export function AuditLog() {
  const [rows, setRows] = useState<any[] | null>(null);
  useEffect(() => { api.get<any[]>("/admin/audit").then(setRows).catch(() => setRows([])); }, []);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Audit log</h1>
        <p className="mt-1 text-sm text-slate-500">Who did what, and when.</p>
      </div>
      <Card padded={false}>
        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6"><EmptyState title="Nothing logged yet" /></div>
        ) : (
          <Table head={<tr><th className="th">Action</th><th className="th">Entity</th>
                          <th className="th">Actor</th><th className="th">Detail</th>
                          <th className="th">IP</th><th className="th">When</th></tr>}>
            {rows.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="td"><Badge tone={r.action.includes("failed") ? "red" : "slate"}>{r.action}</Badge></td>
                <td className="td text-xs">{r.entity}{r.entity_id ? ` #${r.entity_id}` : ""}</td>
                <td className="td text-xs">{r.actor_id ?? "—"}</td>
                <td className="td max-w-xs truncate font-mono text-xs text-slate-500">
                  {Object.keys(r.payload || {}).length ? JSON.stringify(r.payload) : "—"}
                </td>
                <td className="td text-xs text-slate-500">{r.ip ?? "—"}</td>
                <td className="td text-xs text-slate-500">{when(r.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
