import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useLive } from "../lib/live";
import { downloadFile } from "../lib/download";
import { percent, when } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Loading, Row, Stat, Table } from "../components/ui";
import { useToast } from "../lib/toast";

const STATUS_TONE: Record<string, any> = {
  draft: "slate", scheduled: "amber", live: "green", closed: "red",
};

export function Results() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState({ outcome: "", flagged: "" });
  const nav = useNavigate();
  const toast = useToast();

  // Fetch the whole set and filter the table in the browser. The summary cards
  // below describe the exam, not the current filter: asking the server for
  // "passed only" would leave the page computing "Not passed: 0" and an average
  // of the passers and calling it the exam average. Filtering is instant too,
  // with no refetch between outcomes.
  const load = () => api.get<any>(`/admin/exams/${examId}/results`)
    .then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, [examId]);
  useLive(load, 15000);
  useCrumb({ [examId!]: data?.exam?.title });

  const slug = (data?.exam?.title ?? `exam-${examId}`)
    .replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").slice(0, 40);

  const EXPORTS = {
    xlsx: [`/admin/exams/${examId}/export.xlsx`, `${slug}.xlsx`, "Spreadsheet exported"],
    csv: [`/admin/exams/${examId}/results.csv`, `${slug}-candidates.csv`,
          "Candidates exported"],
    full: [`/admin/exams/${examId}/export`, `${slug}-full-export.json`, "Full record exported"],
  } as const;

  const download = async (kind: keyof typeof EXPORTS) => {
    const [path, filename, done] = EXPORTS[kind];
    try { await downloadFile(path, filename); toast.success(done); }
    catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading results" />;

  const rows = data.results;
  const passed = rows.filter((r: any) => r.passed).length;
  const avg = rows.length
    ? rows.reduce((s: number, r: any) => s + r.percentage, 0) / rows.length : 0;

  // What the table shows: the filters narrow the list, never the stats above.
  const shown = rows.filter((r: any) =>
    (filter.outcome === "" || String(r.passed) === filter.outcome) &&
    (filter.flagged === "" || String(r.flagged) === filter.flagged));

  return (
    <div className="space-y-5">
      <PageHeader title={data.exam.title}
        subtitle={`Passing score ${data.exam.passing_percent}%`}
        actions={<>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/monitor`)}>Live monitor</Button>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/review`)}>
            Review queue
          </Button>
          {/* Never disabled on "no results": the candidates who did not sit the
              exam are exactly what this file is for, and they have no results
              by definition. */}
          <Button variant="secondary" size="sm" icon="download" onClick={() => download("csv")}
                  title="Every registered candidate, with their result or 'Not attempted'">
            Candidates CSV
          </Button>
          <Button variant="secondary" size="sm" onClick={() => download("full")}>JSON</Button>
          <Button icon="download" onClick={() => download("xlsx")}>Export spreadsheet</Button>
        </>} />

      <div className="grid gap-4 sm:grid-cols-4">
        <Stat label="Submissions" value={rows.length} />
        <Stat label="Passed" value={passed} tone="green" />
        <Stat label="Not passed" value={rows.length - passed} tone="red" />
        <Stat label="Average" value={percent(avg)} />
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap gap-3 border-b border-line p-4">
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
        ) : shown.length === 0 ? (
          <div className="p-6"><EmptyState title="Nothing matches this filter"
            body="No submission here fits the outcome and flag you picked. Clear a filter to see more." /></div>
        ) : (
          <Table head={<tr><th className="th">Candidate</th><th className="th">Score</th>
                          <th className="th">Percentage</th><th className="th">Outcome</th>
                          <th className="th">Time taken</th><th className="th">Flags</th>
                          <th className="th">Submitted</th><th className="th" aria-label="Review" /></tr>}>
            {shown.map((r: any) => (
              <tr key={r.attempt_id} className={r.flagged ? "bg-danger-soft/40" : "hover:bg-hover"}>
                <td className="td"><p className="font-medium text-ink">{r.candidate}</p>
                    <p className="text-xs text-ink-muted">{r.email}</p></td>
                <td className="td tabular-nums">{r.score} / {r.max_score}
                    {r.manually_reviewed && <span className="ml-1.5 text-xs text-warn">(reviewed)</span>}</td>
                <td className="td tabular-nums">{percent(r.percentage)}</td>
                <td className="td"><Badge tone={r.passed ? "green" : "red"}>{r.passed ? "Passed" : "Not passed"}</Badge></td>
                <td className="td">{r.time_taken_minutes != null ? `${r.time_taken_minutes} min` : "—"}</td>
                <td className="td">{r.violations > 0
                  ? <Badge tone={r.flagged ? "red" : "amber"}>{r.violations}</Badge>
                  : <span className="text-ink-faint">0</span>}</td>
                <td className="td text-xs text-ink-muted">{when(r.submitted_at)}</td>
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
  const [audit, setAudit] = useState<any[]>([]);
  const nav = useNavigate();

  const load = () => Promise.all([
    api.get<any[]>("/admin/exams").then(setExams).catch(() => setExams([])),
    api.get<any[]>("/admin/questions?limit=500").then(setQuestions).catch(() => {}),
    api.get<any[]>("/admin/audit?limit=12").then(setAudit).catch(() => {}),
  ]).then(() => {});
  useEffect(() => { load(); }, []);
  useLive(load, 20000);

  if (!exams) return <Loading />;

  const live = exams.filter((e) => e.status === "live");
  const scheduled = exams.filter((e) => e.status === "scheduled");
  const draft = exams.filter((e) => e.status === "draft");
  const byLevel = questions.reduce((acc: Record<string, number>, q) => {
    acc[q.difficulty] = (acc[q.difficulty] ?? 0) + 1; return acc;
  }, {});
  const byType = questions.reduce((acc: Record<string, number>, q) => {
    acc[q.type] = (acc[q.type] ?? 0) + 1; return acc;
  }, {});
  const tagCounts: Record<string, number> = {};
  for (const q of questions) for (const t of q.tags ?? []) tagCounts[t] = (tagCounts[t] ?? 0) + 1;
  const topTags = Object.entries(tagCounts).sort((a, b) => b[1] - a[1]).slice(0, 14);

  const TYPE_LABEL: Record<string, string> = {
    mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
    practical: "Practical", programming: "Programming",
  };
  const TYPE_TONE: Record<string, string> = {
    mcq: "bg-info", msq: "bg-accent", short: "bg-ink-faint",
    practical: "bg-warn", programming: "bg-ok",
  };

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Everything running right now."
                  actions={<>
                    <Button variant="secondary" icon="bank" onClick={() => nav("/admin/questions")}>
                      Question bank
                    </Button>
                    <Button icon="plus" onClick={() => nav("/admin/exams")}>New exam</Button>
                  </>} />

      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Live now" value={live.length} icon="play"
              tone={live.length ? "green" : "slate"}
              hint={live.length ? "candidates can start" : "nothing open"} />
        <Stat label="Scheduled" value={scheduled.length} icon="clock" tone="amber"
              hint={scheduled.length ? "waiting for their window" : "none upcoming"} />
        <Stat label="Drafts" value={draft.length} icon="exams"
              hint={draft.length ? "not published yet" : "none"} />
        <Stat label="Questions in bank" value={questions.length} icon="bank" tone="indigo"
              hint={Object.entries(byLevel).map(([k, v]) => `${v} ${k}`).join(" · ") || "empty"} />
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card title="Exams" subtitle="Live first, then scheduled, then drafts." padded={false}
                actions={<Button variant="ghost" size="sm" onClick={() => nav("/admin/exams")}>
                  View all
                </Button>}>
            {exams.length === 0 ? (
              <div className="p-5">
                <EmptyState icon="exams" title="No exams yet"
                            body="Create an exam, add questions from the bank, then publish it."
                            action={<Button icon="plus" onClick={() => nav("/admin/exams")}>New exam</Button>} />
              </div>
            ) : (
              <Table head={<tr>
                       <th className="th">Exam</th><th className="th">Status</th>
                       <th className="th">Code</th><th className="th">Duration</th>
                       <th className="th" aria-label="Open" /></tr>}>
                {[...live, ...scheduled, ...draft].slice(0, 8).map((e) => (
                  <Row key={e.id} onClick={() => nav(`/admin/exams/${e.id}`)}>
                    <td className="td font-medium">{e.title}</td>
                    <td className="td"><Badge tone={STATUS_TONE[e.status]} dot={e.status === "live"}>
                      {e.status}</Badge></td>
                    <td className="td font-mono text-xs td-muted">{e.registration_code ?? "—"}</td>
                    <td className="td td-muted">{e.duration_minutes} min</td>
                    <td className="td text-right">
                      {e.status === "live" && (
                        <Button variant="ghost" size="sm"
                                onClick={(ev) => { ev.stopPropagation(); nav(`/admin/exams/${e.id}/monitor`); }}>
                          Monitor
                        </Button>
                      )}
                    </td>
                  </Row>
                ))}
              </Table>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          <Card title="Bank composition" dense>
            {questions.length === 0 ? (
              <p className="text-[13px] text-ink-muted">No questions yet.</p>
            ) : (
              <>
                {/* A single stacked bar reads faster than five numbers. */}
                <div className="flex h-2 overflow-hidden rounded-full bg-sunken">
                  {Object.entries(byType).map(([type, n]) => (
                    <div key={type} className={TYPE_TONE[type] ?? "bg-ink-faint"}
                         style={{ width: `${(n / questions.length) * 100}%` }}
                         title={`${TYPE_LABEL[type] ?? type}: ${n}`} />
                  ))}
                </div>
                <ul className="mt-3 space-y-1.5">
                  {Object.entries(byType).sort((a, b) => b[1] - a[1]).map(([type, n]) => (
                    <li key={type} className="flex items-center gap-2 text-[13px]">
                      <span className={`h-2 w-2 rounded-full ${TYPE_TONE[type] ?? "bg-ink-faint"}`} />
                      <span className="text-ink-muted">{TYPE_LABEL[type] ?? type}</span>
                      <span className="ml-auto tabular-nums text-ink">{n}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Card>

          <Card title="Tags" dense>
            {topTags.length === 0 ? (
              <p className="text-[13px] text-ink-muted">Nothing tagged yet.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {topTags.map(([tag, n]) => (
                  <Link key={tag} to={`/admin/questions?tag=${encodeURIComponent(tag)}`}
                        className="rounded-md bg-sunken px-2 py-0.5 text-xs text-ink-muted
                                   ring-1 ring-inset ring-line transition hover:bg-hover hover:text-ink">
                    {tag} <span className="opacity-60">{n}</span>
                  </Link>
                ))}
              </div>
            )}
          </Card>

          <Card title="Recent activity" dense padded={false}>
            {audit.length === 0 ? (
              <p className="px-4 py-4 text-[13px] text-ink-muted">Nothing yet.</p>
            ) : (
              <ul className="divide-y divide-line">
                {audit.slice(0, 7).map((a) => (
                  <li key={a.id} className="flex items-center gap-2 px-4 py-2 text-xs">
                    <span className="truncate font-medium text-ink">{a.action}</span>
                    <span className="ml-auto shrink-0 text-ink-faint">{when(a.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

// The global candidate list is gone on purpose. A candidate only exists in the
// context of an exam they registered for, and a flat list of everyone who ever
// sat anything is a directory of people, not an operational view. Candidate
// details live on the exam page they belong to.

// The audit log's detail used to be the payload run through JSON.stringify and
// then CSS-truncated, so the one thing a reviewer comes here to read — the
// reason someone typed for an override, the minutes an attempt was extended —
// was clipped to `{"from":0,"to":2,"comm…`. Render it as labelled key/value
// pairs that wrap, so the reason is legible instead of hidden behind an
// ellipsis. A long value is capped per-field, not by cutting off the whole
// object after the first key.
function auditValue(v: any): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (typeof v === "object") return JSON.stringify(v);
  const s = String(v);
  return s.length > 240 ? s.slice(0, 240) + "…" : s;
}

function AuditDetail({ payload }: { payload: Record<string, any> | null | undefined }) {
  const entries = Object.entries(payload || {});
  if (entries.length === 0) return <span className="text-ink-faint">—</span>;
  return (
    <dl className="flex flex-col gap-0.5">
      {entries.map(([k, v]) => (
        <div key={k} className="flex gap-1.5">
          <dt className="shrink-0 text-ink-faint">{k.replace(/_/g, " ")}</dt>
          <dd className="min-w-0 break-words text-ink-muted">{auditValue(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function AuditLog() {
  const [rows, setRows] = useState<any[] | null>(null);
  const load = () => api.get<any[]>("/admin/audit").then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  useLive(load, 20000);

  return (
    <div className="space-y-5">
      <PageHeader title="Audit log" subtitle="Who did what, and when." />
      <Card padded={false}>
        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6"><EmptyState title="Nothing logged yet" /></div>
        ) : (
          <Table head={<tr><th className="th">Action</th><th className="th">Entity</th>
                          <th className="th">Actor</th><th className="th">Detail</th>
                          <th className="th">IP</th><th className="th">When</th></tr>}>
            {rows.map((r) => (
              <tr key={r.id} className="hover:bg-hover">
                <td className="td"><Badge tone={r.action.includes("failed") ? "red" : "slate"}>{r.action}</Badge></td>
                <td className="td text-xs">{r.entity}{r.entity_id ? ` #${r.entity_id}` : ""}</td>
                <td className="td text-xs">
                  {r.actor_name
                    ? <><span className="text-ink">{r.actor_name}</span>
                        {r.actor_email && <span className="block text-ink-faint">{r.actor_email}</span>}</>
                    : <span className="text-ink-faint" title="No signed-in actor, or an account since deleted">—</span>}
                </td>
                <td className="td max-w-sm align-top text-xs">
                  <AuditDetail payload={r.payload} />
                </td>
                <td className="td text-xs text-ink-muted">{r.ip ?? "—"}</td>
                <td className="td text-xs text-ink-muted">{when(r.created_at)}</td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  );
}
