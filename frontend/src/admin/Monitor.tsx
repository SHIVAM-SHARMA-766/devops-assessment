import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { useLive } from "../lib/live";
import { clock } from "../lib/format";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, ErrorState, Icon, Loading, ProgressBar, Table } from "../components/ui";
import { useToast } from "../lib/toast";
import { ProctorPanel } from "./ProctorPanel";
import { ProctorTalk } from "./ProctorTalk";

const STATUS: Record<string, { tone: any; label: string }> = {
  not_started: { tone: "slate", label: "Not started" },
  in_progress: { tone: "blue", label: "In progress" },
  submitted: { tone: "green", label: "Submitted" },
  expired: { tone: "amber", label: "Time up" },
  terminated: { tone: "red", label: "Terminated" },
};

// No sign of life for this long — a question visited or an answer saved —
// while there is still work left is worth a walk over: a laptop that quietly
// froze, or a candidate who is stuck and not saying so. Short enough to catch
// it, long enough that reading a hard question does not set it off.
const IDLE_SECONDS = 5 * 60;

/** Minutes, not a ticking clock: this is read at a glance, from a distance. */
function short(seconds: number | null): string {
  if (seconds == null) return "—";
  if (seconds >= 600) return `${Math.ceil(seconds / 60)} m`;
  return clock(seconds);
}

export function Monitor() {
  const { examId } = useParams();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [wall, setWall] = useState(false);
  // Which attempt, if any, the invigilator is rescuing right now.
  const [rescue, setRescue] = useState<
    { id: number; kind: "extend" | "reinstate"; name: string } | null>(null);
  // Whose live view is open. One at a time: two hundred streams into one
  // browser is not a thing a browser does, and the list below is what covers
  // the room.
  const [watching, setWatching] = useState<{ id: number; name: string } | null>(null);
  // Who the invigilator is talking to. Separate from the live view on purpose:
  // most of what is said during an exam is not about watching anybody.
  const [talking, setTalking] = useState<{ id: number; name: string } | null>(null);
  const nav = useNavigate();

  const load = async () => {
    try { setData(await api.get<any>(`/admin/exams/${examId}/monitor`)); setError(""); }
    catch (e: any) { setError(e.message); }
  };

  useEffect(() => { load(); }, [examId]);
  // Polling, not websockets: one cheap query every five seconds is plenty for
  // an invigilator and has far fewer ways to fail mid-exam. Pausing lives in
  // the topbar, with every other page's.
  useLive(load, 5000);

  // Escape closes the message panel, the one way out that is not a click on a
  // specific button — the backdrop used to do this and would swallow an unsent
  // message with it.
  useEffect(() => {
    if (!talking) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setTalking(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [talking]);
  useCrumb({ [examId!]: data?.exam?.title });

  /**
   * Who needs a human, and why.
   *
   * Violations are the obvious case, but they are not the only thing that goes
   * wrong in an exam hall — a laptop that dropped off the network and a
   * candidate who has not touched a question in twelve minutes are both worth
   * walking over for, and neither shows up as a flag.
   */
  const attention = useMemo(() => {
    const rows: { id: number; name: string; why: string; tone: string; attemptId?: number }[] = [];
    for (const c of data?.candidates ?? []) {
      if (c.flagged) {
        rows.push({ id: c.user_id, name: c.name, tone: "danger", attemptId: c.attempt_id,
                    why: `flagged · ${c.violations} violation${c.violations === 1 ? "" : "s"}` });
      } else if (c.violations > 0 && c.status === "in_progress") {
        rows.push({ id: c.user_id, name: c.name, tone: "warn", attemptId: c.attempt_id,
                    why: `${c.violations} violation${c.violations === 1 ? "" : "s"}` });
      } else if (c.status === "in_progress" && c.answered < c.total
                 && c.idle_seconds != null && c.idle_seconds >= IDLE_SECONDS) {
        rows.push({ id: c.user_id, name: c.name, tone: "warn", attemptId: c.attempt_id,
                    why: `no activity for ${Math.floor(c.idle_seconds / 60)} min` });
      }
    }
    return rows;
  }, [data]);

  if (error && !data) return <ErrorState message={error} onRetry={load} />;
  if (!data) return <Loading label="Loading live monitor" />;

  // There is nothing to watch on an exam that does not ask for a camera or a
  // screen, so the button does not appear on one.
  const invigilated = !!(data.exam.require_camera || data.exam.require_screen
                         || data.exam.require_mic);
  // What this exam asks of everybody, so the drawer can offer the right
  // exemptions and no others.
  const asked = [data.exam.require_camera && "camera", data.exam.require_mic && "mic",
                 data.exam.require_screen && "screen"].filter(Boolean) as string[];
  const waiting = data.candidates.filter(
    (c: any) => c.status === "in_progress" && (c.proctor_request?.length || c.unread > 0));

  const s = data.summary;
  // An exam nobody has been registered for yet. The numbers are all zero and
  // the table has no rows, which on its own reads like a page that failed to
  // load rather than one with nothing to show.
  const noCandidates = data.candidates.length === 0;
  const closes = data.candidates.reduce(
    (max: number, c: any) => Math.max(max, c.remaining_seconds ?? 0), 0);

  /* ------------------------------------------------------------- wall mode -- */
  if (wall) {
    return (
      <div className="fixed inset-0 z-[100] bg-slate-950 p-8 text-white">
        <div className="flex items-baseline justify-between">
          <p className="flex items-center gap-3 text-2xl">
            <span className="flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-base">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />LIVE
            </span>
            {data.exam.title}
          </p>
          <p className="font-mono text-5xl font-semibold tabular-nums">{short(closes)}</p>
        </div>

        <div className="mt-10 grid grid-cols-3 gap-8">
          {[["in progress", s.in_progress, "text-white"],
            ["submitted", s.completed, "text-white"],
            ["flagged", s.flagged, s.flagged ? "text-amber-400" : "text-white"]].map(([label, n, tone]) => (
            <div key={label as string}>
              <p className={`text-7xl font-semibold tabular-nums ${tone as string}`}>{n as number}</p>
              <p className="mt-1 text-xl text-slate-400">{label as string}</p>
            </div>
          ))}
        </div>

        <div className="mt-10 rounded-xl border border-slate-800 bg-slate-900 px-5 py-4">
          <p className="text-lg text-slate-300">
            {attention.length === 0
              ? "Nothing needs attention."
              // Not "Latest": this list is in no time order, so the word was a
              // claim the data could not back. Say how many need a walk over and
              // name the most serious one (a flag before a warning), which is
              // the one to deal with first.
              : `${attention.length} need${attention.length === 1 ? "s" : ""} attention`
                + ` · ${(attention.find((r) => r.tone === "danger") ?? attention[0]).name}`
                + ` · ${(attention.find((r) => r.tone === "danger") ?? attention[0]).why}`}
          </p>
        </div>

        <Button variant="secondary" className="absolute bottom-8 right-8"
                onClick={() => setWall(false)}>Leave wall mode</Button>
      </div>
    );
  }

  if (watching) {
    return <ProctorPanel attemptId={watching.id} name={watching.name} asked={asked}
                         onClose={() => setWatching(null)} />;
  }

  return (
    <div className="space-y-5">
      <PageHeader title={data.exam.title}
        subtitle={`${data.exam.duration_minutes} minutes · ${data.exam.status}`}
        actions={<>
          <Button variant="secondary" onClick={() => setWall(true)}>Wall mode</Button>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/review`)}>Review queue</Button>
          <Button variant="secondary" onClick={() => nav(`/admin/exams/${examId}/results`)}>Results</Button>
        </>} />

      {/* Somebody stuck at the permission screen cannot start and cannot be
          seen in a list of thirty names. It goes above the numbers because it
          is the only thing on this page with a clock on it. */}
      {waiting.length > 0 && (
        <div role="status"
             className="flex flex-wrap items-center gap-3 rounded-xl border border-warn
                        bg-warn-soft px-4 py-3">
          <Icon name="alert" className="h-4 w-4 shrink-0 text-warn" />
          <p className="flex-1 text-sm text-warn">
            {waiting.length === 1
              ? `${waiting[0].name} is waiting to hear from you.`
              : `${waiting.length} candidates are waiting to hear from you.`}
          </p>
          <Button size="sm" onClick={() => setTalking({ id: waiting[0].attempt_id,
                                                        name: waiting[0].name })}>
            Answer {waiting.length === 1 ? "them" : waiting[0].name.split(" ")[0]}
          </Button>
        </div>
      )}

      {/* Big enough to read from across a desk, which is where this lives for
          ninety minutes. Flagged is outlined as well as coloured. */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[["in progress", s.in_progress, false],
          ["submitted", s.completed, false],
          ["not started", s.not_started, false],
          ["flagged", s.flagged, s.flagged > 0]].map(([label, n, alarm]) => (
          <div key={label as string}
               className={`rounded-xl border px-5 py-4 ${alarm
                 ? "border-2 border-danger bg-danger-soft" : "border-line bg-surface"}`}>
            <p className={`text-4xl font-semibold tabular-nums ${alarm ? "text-danger" : "text-ink"}`}>
              {n as number}
            </p>
            <p className="mt-0.5 text-sm text-ink-muted">{label as string}</p>
          </div>
        ))}
      </div>

      {/* A side panel, not a dimmed-backdrop dialog: an invigilator typing a
          message to one candidate still needs the room in view, and a stray
          click outside must not close the panel and throw away what they were
          halfway through typing. It stays until Close or Escape. */}
      {talking && (
        <aside aria-label={`Messages with ${talking.name}`}
               className="fixed right-0 top-0 bottom-0 z-[90] flex w-full max-w-md flex-col
                          border-l border-line bg-surface shadow-2xl">
          <header className="flex items-center gap-3 border-b border-line px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold text-ink">{talking.name}</p>
              <p className="text-xs text-ink-muted">
                They see this without leaving the paper.
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setTalking(null)}>Close</Button>
          </header>
          <ProctorTalk attemptId={talking.id} name={talking.name} asked={asked}
                       onChanged={load} />
        </aside>
      )}

      <div className="grid gap-5 lg:grid-cols-[320px_1fr]">
        <Card title="Needs attention"
              subtitle={attention.length === 0 ? "Nobody, right now." : undefined}
              padded={false}>
          {noCandidates ? (
            <p className="px-5 pb-5 text-sm text-ink-muted">
              No one is registered for this exam yet.
            </p>
          ) : attention.length === 0 ? (
            <p className="px-5 pb-5 text-sm text-ink-muted">
              {s.in_progress} candidate{s.in_progress === 1 ? "" : "s"} sitting the exam with
              nothing out of the ordinary.
            </p>
          ) : (
            <ul className="divide-y divide-line">
              {attention.map((row) => (
                <li key={row.id}>
                  <button onClick={() => row.attemptId && nav(`/admin/attempts/${row.attemptId}`)}
                          className="flex w-full items-center gap-2.5 px-5 py-3 text-left transition hover:bg-hover">
                    <Icon name={row.tone === "danger" ? "flag" : "alert"}
                          className={`h-4 w-4 shrink-0 ${row.tone === "danger" ? "text-danger" : "text-warn"}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-ink">{row.name}</span>
                      <span className="block text-xs text-ink-muted">{row.why}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card padded={false}>
          {noCandidates ? (
            <div className="flex flex-col items-center gap-2 px-6 py-16 text-center">
              <Icon name="users" className="h-8 w-8 text-ink-faint" />
              <p className="text-sm font-medium text-ink">No candidates yet</p>
              <p className="max-w-sm text-sm text-ink-muted">
                As soon as someone is registered for this exam, they will appear here —
                live, as they sit it.
              </p>
            </div>
          ) : (
          <>
          <Table head={<tr><th className="th">Candidate</th><th className="th">Status</th>
                          <th className="th w-56">Progress</th><th className="th">Left</th>
                          <th className="th">Violations</th>
                          <th className="th" aria-label="Review" /></tr>}>
            {data.candidates.map((c: any) => {
              const st = STATUS[c.status] ?? STATUS.not_started;
              return (
                <tr key={c.user_id} className={c.flagged ? "bg-danger-soft/40"
                      : c.proctor_request?.length ? "bg-warn-soft/40" : "hover:bg-hover"}>
                  <td className="td"><p className="font-medium text-ink">{c.name}</p>
                      <p className="text-xs text-ink-muted">{c.email}</p>
                      {c.proctor_request?.length > 0 && (
                        <p className="mt-0.5 text-xs font-medium text-warn">
                          Cannot share their {c.proctor_request
                            .map((k: string) => k === "mic" ? "microphone" : k).join(" or ")}
                          {" "}· waiting for you
                        </p>
                      )}
                      {c.proctor_waived?.length > 0 && (
                        <p className="mt-0.5 text-xs text-ink-faint">
                          Excused: {c.proctor_waived
                            .map((k: string) => k === "mic" ? "microphone" : k).join(", ")}
                        </p>
                      )}</td>
                  <td className="td"><Badge tone={st.tone}>{st.label}</Badge></td>
                  <td className="td">
                    {c.total > 0 ? (
                      <div className="flex items-center gap-2">
                        <div className="w-28"><ProgressBar value={c.progress} tone="ok" /></div>
                        <span className="tabular-nums text-xs text-ink-muted">{c.answered}/{c.total}</span>
                      </div>
                    ) : <span className="text-xs text-ink-faint">—</span>}
                  </td>
                  <td className="td tabular-nums">
                    <span className={c.remaining_seconds != null && c.remaining_seconds < 300
                      ? "font-semibold text-danger" : "text-ink-muted"}>
                      {short(c.remaining_seconds)}
                    </span>
                  </td>
                  <td className="td">
                    {c.violations > 0
                      ? <span className="inline-flex items-center gap-1 text-[13px]">
                          <Icon name="flag" className={`h-3.5 w-3.5 ${c.flagged ? "text-danger" : "text-warn"}`} />
                          <span className="tabular-nums">{c.violations}</span>
                        </span>
                      : <span className="text-ink-faint">0</span>}
                  </td>
                  <td className="td text-right">
                    {c.attempt_id && (
                      <div className="flex justify-end gap-1">
                        {/* Only while they are sitting it: there is nothing to
                            watch before, and watching afterwards would be
                            watching a closed laptop. */}
                        {c.status === "in_progress" && (
                          <Button variant={c.proctor_request?.length || c.unread
                                    ? "secondary" : "ghost"}
                                  size="sm"
                                  title="Send them a message without interrupting the paper."
                                  onClick={() => setTalking({ id: c.attempt_id, name: c.name })}>
                            Message
                            {(c.unread > 0 || c.proctor_request?.length > 0) && (
                              <span className="ml-1 rounded-full bg-danger px-1.5 text-2xs text-ink-inverse">
                                {c.proctor_request?.length ? "!" : c.unread}
                              </span>
                            )}
                          </Button>
                        )}
                        {c.status === "in_progress" && invigilated && (
                          <Button variant="ghost" size="sm" icon="eye"
                                  title="Open a live view of their camera and screen. They are not shown that it is open."
                                  onClick={() => setWatching({ id: c.attempt_id, name: c.name })}>
                            Watch
                          </Button>
                        )}
                        {c.status === "in_progress" ? (
                          <Button variant="ghost" size="sm"
                                  onClick={() => setRescue(rescue?.id === c.attempt_id
                                    ? null : { id: c.attempt_id, kind: "extend", name: c.name })}>
                            Give time
                          </Button>
                        ) : (
                          <Button variant="ghost" size="sm"
                                  onClick={() => setRescue(rescue?.id === c.attempt_id
                                    ? null : { id: c.attempt_id, kind: "reinstate", name: c.name })}>
                            Let back in
                          </Button>
                        )}
                        <Button variant="ghost" size="sm"
                                onClick={() => nav(`/admin/attempts/${c.attempt_id}`)}>
                          View
                        </Button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </Table>
          {/* Inline, under the table, rather than a dialog: an invigilator is
              standing next to a candidate, and a modal that steals the page is
              one more thing to dismiss while somebody's clock runs. */}
          {rescue && <Rescue rescue={rescue} onDone={() => { setRescue(null); load(); }}
                             onCancel={() => setRescue(null)} />}
          </>
          )}
        </Card>
      </div>
    </div>
  );
}


/**
 * Giving a candidate their exam back.
 *
 * Two actions, one form: more minutes on an attempt still running, or reopening
 * one that closed. The reason is optional but asked for every time, because the
 * person reading the audit log in a month will not remember the room.
 */
function Rescue({ rescue, onDone, onCancel }: {
  rescue: { id: number; kind: "extend" | "reinstate"; name: string };
  onDone: () => void; onCancel: () => void;
}) {
  const [minutes, setMinutes] = useState(15);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  const extending = rescue.kind === "extend";
  const apply = async () => {
    setBusy(true); setError("");
    try {
      const params = new URLSearchParams({ minutes: String(minutes), reason });
      await api.post(`/admin/attempts/${rescue.id}/${rescue.kind}?${params}`);
      toast.success(extending
        ? `${rescue.name} has ${minutes} more minutes`
        : `${rescue.name} is back in, with ${minutes} minutes`);
      onDone();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  return (
    <div className="border-t border-line bg-raised px-5 py-4">
      <p className="text-sm font-medium text-ink">
        {extending ? `Give ${rescue.name} more time` : `Let ${rescue.name} back into the exam`}
      </p>
      <p className="mt-0.5 text-xs text-ink-muted">
        {extending
          ? "Added to what is left, not instead of it."
          : "Reopens the attempt with a fresh clock. Their violation count is cleared, "
            + "so the policy does not close it again immediately. Answers already given are kept."}
      </p>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="block text-xs text-ink-muted">
          <span className="block">Minutes</span>
          <input className="input mt-1 w-24 text-center tabular-nums" type="number"
                 min={1} max={240} value={minutes}
                 onChange={(e) => setMinutes(Number(e.target.value))} />
        </label>
        <label className="block min-w-[240px] flex-1 text-xs text-ink-muted">
          <span className="block">Reason <span className="text-ink-faint">— kept in the audit log</span></span>
          <input className="input mt-1" value={reason} placeholder="laptop restarted"
                 onChange={(e) => setReason(e.target.value)} />
        </label>
        <Button onClick={apply} loading={busy} disabled={minutes < 1}>
          {extending ? `Add ${minutes} min` : `Reinstate with ${minutes} min`}
        </Button>
        <Button variant="secondary" onClick={onCancel}>Cancel</Button>
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
    </div>
  );
}
