import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { clock } from "../lib/format";
import { Badge, Button, Card, ErrorState, Loading, ProgressBar, Stat, Table } from "../components/ui";

const STATUS: Record<string, { tone: any; label: string }> = {
  not_started: { tone: "slate", label: "Not started" },
  in_progress: { tone: "blue", label: "In progress" },
  submitted: { tone: "green", label: "Submitted" },
  expired: { tone: "amber", label: "Time up" },
  terminated: { tone: "red", label: "Terminated" },
};

export function Monitor() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [live, setLive] = useState(true);
  const nav = useNavigate();
  const timer = useRef<number>();

  const load = async () => {
    try { setData(await api.get<any>(`/admin/exams/${examId}/monitor`)); setError(""); }
    catch (e: any) { setError(e.message); }
  };

  useEffect(() => {
    load();
    // Polling, not websockets: one cheap query every five seconds is plenty for
    // an invigilator and has far fewer ways to fail mid-exam.
    if (live) timer.current = window.setInterval(load, 5000);
    return () => window.clearInterval(timer.current);
  }, [examId, live]);

  if (error && !data) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading live monitor" />;

  const s = data.summary;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{data.exam.title}</h1>
          <p className="mt-1 flex items-center gap-2 text-sm text-slate-500">
            Live monitor
            {live && <span className="flex items-center gap-1.5 text-emerald-600">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />updating</span>}
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setLive((v) => !v)}>
            {live ? "Pause updates" : "Resume updates"}
          </Button>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/results`)}>Results</Button>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Stat label="Assigned" value={s.assigned} />
        <Stat label="In progress" value={s.in_progress} tone="blue" />
        <Stat label="Completed" value={s.completed} tone="green" />
        <Stat label="Not started" value={s.not_started} tone="slate" />
        <Stat label="Flagged" value={s.flagged} tone={s.flagged ? "red" : "slate"}
              hint={s.flagged ? "needs review" : undefined} />
      </div>

      <Card padded={false}>
        <Table head={<tr><th className="th">Candidate</th><th className="th">Status</th>
                        <th className="th w-56">Progress</th><th className="th">Time left</th>
                        <th className="th">Flags</th><th className="th">Score</th>
                        <th className="th sr-only">Review</th></tr>}>
          {data.candidates.map((c: any) => {
            const st = STATUS[c.status] ?? STATUS.not_started;
            return (
              <tr key={c.user_id} className={c.flagged ? "bg-rose-50/40" : "hover:bg-slate-50"}>
                <td className="td"><p className="font-medium text-slate-900">{c.name}</p>
                    <p className="text-xs text-slate-500">{c.email}</p></td>
                <td className="td"><Badge tone={st.tone}>{st.label}</Badge></td>
                <td className="td">
                  {c.total > 0 ? (
                    <div className="flex items-center gap-2">
                      <div className="w-28"><ProgressBar value={c.progress} tone="emerald" /></div>
                      <span className="tabular-nums text-xs text-slate-500">{c.answered}/{c.total}</span>
                    </div>
                  ) : <span className="text-xs text-slate-400">—</span>}
                </td>
                <td className="td tabular-nums">
                  {c.remaining_seconds != null
                    ? <span className={c.remaining_seconds < 300 ? "font-semibold text-rose-600" : ""}>
                        {clock(c.remaining_seconds)}</span>
                    : <span className="text-slate-400">—</span>}
                </td>
                <td className="td">
                  {c.violations > 0
                    ? <Badge tone={c.flagged ? "red" : "amber"}>{c.violations}</Badge>
                    : <span className="text-slate-300">0</span>}
                </td>
                <td className="td tabular-nums">{c.score != null ? c.score : <span className="text-slate-400">—</span>}</td>
                <td className="td text-right">
                  {c.attempt_id && (
                    <Button variant="ghost" size="sm" onClick={() => nav(`/admin/attempts/${c.attempt_id}`)}>
                      Review
                    </Button>
                  )}
                </td>
              </tr>
            );
          })}
        </Table>
      </Card>
    </div>
  );
}
