import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { Badge, Button, Card, Icon, IconButton, Loading, Spinner, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { TagInput } from "../components/TagInput";

const TYPES = [
  { value: "mcq", label: "Multiple choice", part: "theory" },
  { value: "msq", label: "Multiple select", part: "theory" },
  { value: "short", label: "Short answer", part: "theory" },
  { value: "practical", label: "Linux lab", part: "practical" },
  { value: "programming", label: "Programming", part: "practical" },
];

const LEVELS = [
  { value: "", label: "Any level" },
  { value: "basic", label: "Basic" },
  { value: "medium", label: "Medium" },
  { value: "advanced", label: "Advanced" },
];

interface Row {
  id?: number; tags: string[]; type: string; level: string | null;
  pick_count: number; serve_count: number; marks: number;
  part?: string; picked?: number; match_count?: number;
  fresh_match_count?: number; problems?: string[]; questions?: any[];
}

const blank = (type: string): Row => ({
  tags: [], type, level: "basic", pick_count: 4, serve_count: 2,
  marks: type === "practical" || type === "programming" ? 10 : 2,
});

/**
 * The paper as a blueprint.
 *
 * Each row says what to look for and how much of it every candidate gets:
 * "two basic Linux multiple-choice questions, worth two each, drawn from a
 * shortlist of eight". Picking questions one at a time built a list; this
 * builds a paper, and the same blueprint can be filled from a different corner
 * of the bank next month.
 */
export function ExamRows({ examId, onChanged }: { examId: number; onChanged: () => void }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [shape, setShape] = useState<any>(null);
  const [loose, setLoose] = useState<any[]>([]);
  const [fresh, setFresh] = useState({ exams: 0, skip_retaker_seen: true,
                                       held_back: 0, bank_size: 0 });
  const [active, setActive] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    const d = await api.get<any>(`/admin/exams/${examId}/rows`);
    setRows(d.rows);
    setShape(d.shape);
    setLoose(d.loose ?? []);
    setFresh(d.freshness);
    setDirty(false);
    setActive((a) => (a && d.rows.some((r: Row) => r.id === a) ? a : d.rows[0]?.id ?? null));
  }, [examId]);

  useEffect(() => { load(); }, [load]);

  const save = async (next: Row[], freshness = fresh) => {
    setBusy(true);
    try {
      const d = await api.put<any>(`/admin/exams/${examId}/rows`, {
        rows: next.map((r) => ({
          id: r.id, tags: r.tags, type: r.type, level: r.level || null,
          pick_count: r.pick_count, serve_count: r.serve_count, marks: r.marks,
        })),
        freshness_exams: freshness.exams,
        skip_retaker_seen: freshness.skip_retaker_seen,
      });
      setRows(d.rows); setShape(d.shape); setLoose(d.loose ?? []); setFresh(d.freshness); setDirty(false);
      onChanged();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const autofillAll = async () => {
    setBusy(true);
    try {
      const d = await api.post<any>(`/admin/exams/${examId}/rows/autofill`);
      setRows(d.rows); setShape(d.shape); setLoose(d.loose ?? []); setFresh(d.freshness);
      toast.success(d.added ? `Picked ${d.added} question${d.added === 1 ? "" : "s"}`
                            : "Every row was already full");
      onChanged();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const swapStale = async () => {
    setBusy(true);
    try {
      const d = await api.post<any>(`/admin/exams/${examId}/rows/swap-stale`);
      setRows(d.rows); setShape(d.shape); setLoose(d.loose ?? []); setFresh(d.freshness);
      toast.success(`Swapped ${d.swapped} out`);
      onChanged();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const stale = useMemo(
    () => (rows ?? []).reduce((n, r) => n + (r.questions ?? []).filter((q) => q.stale).length, 0),
    [rows]);

  if (!rows) return <Loading label="Loading the blueprint" />;

  const set = (i: number, patch: Partial<Row>) => {
    setRows(rows.map((r, x) => (x === i ? { ...r, ...patch } : r)));
    setDirty(true);
  };
  const addRow = (type: string) => { setRows([...rows, blank(type)]); setDirty(true); };
  const drop = async (i: number) => {
    // Removing a row takes its shortlist with it — the backend deletes those
    // links when the blueprint is saved. A row showing "4 / 4 picked" is four
    // questions an admin chose by hand; losing them to a stray X with no word
    // of warning, then a reflex Save, is the kind of thing you notice only when
    // a candidate gets a thinner paper than you built. Ask first when a row
    // actually holds picks; an empty or brand-new row goes quietly.
    const r = rows[i];
    const picked = r.picked ?? 0;
    if (r.id != null && picked > 0) {
      const ok = await confirm({
        title: "Remove this row?",
        body: `The ${picked} question${picked === 1 ? "" : "s"} shortlisted for it will come `
            + "off the exam when you save the blueprint.",
        confirmLabel: "Remove row",
        danger: true,
      });
      if (!ok) return;
    }
    setRows(rows.filter((_, x) => x !== i));
    setDirty(true);
  };

  const parts = [
    { key: "theory", label: "Theory", blurb: "Multiple choice · Multiple select · Short answer" },
    { key: "practical", label: "Practical", blurb: "Linux lab · Programming" },
  ];
  const partOf = (r: Row) => TYPES.find((t) => t.value === r.type)?.part ?? "theory";

  return (
    <div className="grid items-start gap-5 2xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="min-w-0 space-y-5">
        {/* --------------------------------------------------- what it adds up to -- */}
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-xl border border-line
                        bg-surface px-5 py-3">
          <span className="text-[13px] text-ink-muted">Each candidate gets</span>
          <span className="text-lg font-semibold tabular-nums text-ink">
            {shape?.question_count ?? 0} <span className="text-[13px] font-normal text-ink-muted">questions</span>
          </span>
          <span className="text-lg font-semibold tabular-nums text-ink">
            {shape?.marks ?? 0} <span className="text-[13px] font-normal text-ink-muted">marks</span>
          </span>
          {Object.entries(shape?.parts ?? {}).map(([part, v]: any) => (
            <span key={part} className="text-[13px] text-ink-muted">
              {part === "theory" ? "Theory" : "Practical"} {v.questions} · {v.marks} marks
            </span>
          ))}
          <div className="ml-auto flex items-center gap-2">
            {dirty && (
              <Button size="sm" onClick={() => save(rows)} loading={busy}>Save blueprint</Button>
            )}
            <Button variant={dirty ? "secondary" : "primary"} size="sm"
                    onClick={autofillAll} loading={busy} disabled={dirty}>
              Auto-fill all rows
            </Button>
          </div>
        </div>

        {/* --------------------------------------------------------- keep it fresh -- */}
        <Card title="Keep it fresh"
              subtitle="Held-back questions are skipped by auto-fill and hidden from shortlists.">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
            <label className="flex items-center gap-2 text-sm text-ink">
              Skip questions used in the last
              <select className="input w-32" value={fresh.exams}
                      onChange={(e) => {
                        const next = { ...fresh, exams: Number(e.target.value) };
                        setFresh(next); save(rows, next);
                      }}>
                <option value={0}>no exams</option>
                {[1, 2, 3, 5, 10].map((n) => (
                  <option key={n} value={n}>{n} exam{n === 1 ? "" : "s"}</option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" className="h-4 w-4 accent-accent"
                     checked={fresh.skip_retaker_seen}
                     onChange={(e) => {
                       const next = { ...fresh, skip_retaker_seen: e.target.checked };
                       setFresh(next); save(rows, next);
                     }} />
              Also skip anything a registered retaker has already seen
            </label>
            <span className="ml-auto text-[13px] text-ink-muted tabular-nums">
              {fresh.held_back} of {fresh.bank_size} held back
            </span>
          </div>

          {stale > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border border-warn/30
                            bg-warn-soft px-3 py-2.5">
              <p className="flex-1 text-sm text-warn">
                {stale} picked question{stale === 1 ? " was" : "s were"} used recently or seen by a retaker.
              </p>
              <Button variant="secondary" size="sm" onClick={swapStale} loading={busy}>
                Swap them out
              </Button>
            </div>
          )}
        </Card>

        {/* ----------------------------------------------------------------- rows -- */}
        {parts.map((part) => {
          const mine = rows.map((r, i) => ({ r, i })).filter(({ r }) => partOf(r) === part.key);
          const served = mine.reduce((n, { r }) => n + r.serve_count, 0);
          const marks = mine.reduce((n, { r }) => n + r.serve_count * r.marks, 0);
          return (
            <Card key={part.key} title={part.label} subtitle={part.blurb} padded={false}
                  actions={<span className="text-[13px] text-ink-muted tabular-nums">
                    {served} question{served === 1 ? "" : "s"} · {marks} marks
                  </span>}>
              {mine.length === 0 ? (
                <p className="px-5 pb-4 text-sm text-ink-muted">No {part.label.toLowerCase()} on this exam.</p>
              ) : (
                <div className="overflow-x-auto">
                  {/* A fixed-width table in a column that can lose 380px to the
                      picker. Without a floor the tags column was squeezed to
                      nothing and every word wrapped onto its own line; with one,
                      the wrapper scrolls instead of collapsing. */}
                  <table className="w-full min-w-[860px] table-fixed">
                  <colgroup>
                    <col className="w-10" /><col />
                    <col className="w-[176px]" /><col className="w-[128px]" />
                    <col className="w-[68px]" /><col className="w-[68px]" /><col className="w-[68px]" />
                    <col className="w-[92px]" /><col className="w-9" />
                  </colgroup>
                  <thead>
                    <tr>
                      <th className="th">Row</th>
                      <th className="th">Tags <span className="font-normal normal-case text-ink-faint">
                        (must have all)</span></th>
                      <th className="th">Type</th>
                      <th className="th">Level</th>
                      <th className="th text-center">Pick</th>
                      <th className="th text-center">Serve</th>
                      <th className="th text-center">Marks</th>
                      <th className="th">Picked</th>
                      <th className="th" aria-label="Remove" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {mine.map(({ r, i }, n) => {
                      const label = `${part.key === "theory" ? "T" : "P"}${n + 1}`;
                      const on = r.id != null && r.id === active;
                      const full = (r.picked ?? 0) >= r.pick_count;
                      return (
                        <tr key={r.id ?? `new-${i}`}
                            onClick={() => r.id && setActive(r.id)}
                            className={`cursor-pointer align-top ${on ? "bg-accent-soft/40" : "hover:bg-hover"}`}>
                          <td className="td text-[13px] font-medium text-accent-text">{label}</td>
                          <td className="td">
                            <TagInput value={r.tags} onChange={(tags) => set(i, { tags })} />
                            <p className="mt-1 text-xs text-ink-muted">
                              {r.serve_count < r.pick_count
                                ? `Each candidate gets ${r.serve_count} of these ${r.pick_count} at random · ${r.serve_count * r.marks} marks`
                                : `Everyone gets all ${r.pick_count} · ${r.pick_count * r.marks} marks`}
                            </p>
                            {(r.problems ?? []).map((p) => (
                              <p key={p} className="mt-1 text-xs text-warn">{p}</p>
                            ))}
                          </td>
                          <td className="td">
                            <select className="input" value={r.type}
                                    onClick={(e) => e.stopPropagation()}
                                    onChange={(e) => set(i, { type: e.target.value })}>
                              {TYPES.map((t) => (
                                <option key={t.value} value={t.value}>{t.label}</option>
                              ))}
                            </select>
                          </td>
                          <td className="td">
                            <select className="input" value={r.level ?? ""}
                                    onClick={(e) => e.stopPropagation()}
                                    onChange={(e) => set(i, { level: e.target.value || null })}>
                              {LEVELS.map((l) => (
                                <option key={l.value} value={l.value}>{l.label}</option>
                              ))}
                            </select>
                          </td>
                          <td className="td">
                            <input type="number" min={1} className="input w-full px-1 text-center tabular-nums"
                                   value={r.pick_count} onClick={(e) => e.stopPropagation()}
                                   onChange={(e) => set(i, { pick_count: Number(e.target.value) })} />
                          </td>
                          <td className="td">
                            <input type="number" min={1} max={r.pick_count}
                                   className={`input w-full px-1 text-center tabular-nums ${
                                     r.serve_count > r.pick_count ? "border-danger ring-2 ring-danger/25" : ""}`}
                                   value={r.serve_count} onClick={(e) => e.stopPropagation()}
                                   onChange={(e) => set(i, { serve_count: Number(e.target.value) })} />
                          </td>
                          <td className="td">
                            <input type="number" min={0.5} step={0.5}
                                   className="input w-full px-1 text-center tabular-nums"
                                   value={r.marks} onClick={(e) => e.stopPropagation()}
                                   onChange={(e) => set(i, { marks: Number(e.target.value) })} />
                          </td>
                          <td className="td">
                            {r.id == null ? (
                              <span className="text-xs text-ink-faint">save first</span>
                            ) : (
                              <>
                                <span className={`block text-[13px] tabular-nums ${full ? "text-ok" : "text-warn"}`}>
                                  {r.picked} / {r.pick_count}
                                </span>
                                <span className="block text-xs text-ink-faint tabular-nums">
                                  {r.match_count} match
                                </span>
                                <div className="mt-1 h-0.5 w-full rounded bg-sunken">
                                  <div className={`h-full rounded ${full ? "bg-ok" : "bg-warn"}`}
                                       style={{ width: `${Math.min(100, ((r.picked ?? 0) / Math.max(1, r.pick_count)) * 100)}%` }} />
                                </div>
                              </>
                            )}
                          </td>
                          <td className="td text-right">
                            <IconButton icon="close" label="Remove row"
                                        onClick={(e) => { e.stopPropagation(); drop(i); }} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                </div>
              )}
              <div className="border-t border-line px-5 py-2.5">
                <Button variant="ghost" size="sm" icon="plus"
                        onClick={() => addRow(part.key === "theory" ? "mcq" : "programming")}>
                  Add {part.label.toLowerCase()} row
                </Button>
              </div>
            </Card>
          );
        })}

        {loose.length > 0 && (
          <Card title="Not in a row"
                subtitle="Added directly rather than by a blueprint. Every candidate gets all of these."
                padded={false}>
            <ul className="divide-y divide-line">
              {loose.map((q) => (
                <li key={q.link_id} className="flex items-center gap-3 px-5 py-2.5">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[13px] text-ink">{q.title}</span>
                    <span className="block text-xs text-ink-faint">
                      <span className="font-mono">{q.code}</span> · {q.type} · {q.level}
                    </span>
                  </span>
                  <span className="shrink-0 text-xs tabular-nums text-ink-muted">{q.marks}</span>
                  <IconButton icon="trash" label="Remove from exam"
                              className="hover:bg-danger-soft hover:text-danger"
                              onClick={async () => {
                                await api.del(`/admin/exams/${examId}/questions/${q.link_id}`);
                                load(); onChanged();
                              }} />
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>

      {/* The picker only takes a column of its own where there is room for one.
          Sharing the width with a nine-column table squeezed the tags to nothing
          on anything narrower, so below 2xl it sits under the table at full
          width instead. */}
      <aside className="relative min-w-0 2xl:sticky 2xl:top-[72px]">
        {active == null ? (
          <Card title="Pick questions for a row">
            <p className="text-sm text-ink-muted">
              Save the blueprint, then choose a row to shortlist questions for it.
            </p>
          </Card>
        ) : (
          <>
            <button type="button" onClick={() => setActive(null)} aria-label="Close the picker"
                    className="absolute right-2 top-2 z-10 grid h-7 w-7 place-items-center rounded-lg
                               text-ink-faint hover:bg-hover hover:text-ink">✕</button>
            <RowPicker examId={examId} row={rows.find((r) => r.id === active)!}
                       onChanged={load} />
          </>
        )}
      </aside>
    </div>
  );
}

/** The shortlist for one row: what is in it, and what could be. */
function RowPicker({ examId, row, onChanged }: {
  examId: number; row: Row; onChanged: () => void;
}) {
  const [search, setSearch] = useState("");
  const [data, setData] = useState<any>(null);
  const [showHeld, setShowHeld] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const load = useCallback(() => {
    const q = new URLSearchParams();
    if (search.trim()) q.set("search", search.trim());
    if (showHeld) q.set("include_held", "true");
    api.get<any>(`/admin/exams/${examId}/rows/${row.id}/matches?${q}`)
      .then(setData).catch(() => setData(null));
  }, [examId, row.id, search, showHeld]);

  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

  const act = async (fn: () => Promise<unknown>, message?: string) => {
    setBusy(true);
    try { await fn(); if (message) toast.success(message); onChanged(); load(); }
    catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const full = (row.picked ?? 0) >= row.pick_count;

  return (
    <Card padded={false}
          title="Pick questions for this row"
          subtitle={`${row.picked} of ${row.pick_count} picked · serves ${row.serve_count}`}>
      <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-5 pb-3">
        {(row.tags ?? []).map((t) => (
          <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">{t}</span>
        ))}
        <span className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">
          {TYPES.find((t) => t.value === row.type)?.label}
        </span>
        <span className="rounded bg-sunken px-1.5 py-0.5 text-xs capitalize text-ink-muted">
          {row.level ?? "any level"}
        </span>
        <Button size="xs" className="ml-auto" disabled={full || busy}
                onClick={() => act(
                  () => api.post(`/admin/exams/${examId}/rows/${row.id}/autofill`),
                  "Row filled")}>
          {full ? "Row full" : `Auto-fill ${row.pick_count - (row.picked ?? 0)}`}
        </Button>
      </div>

      {(row.questions ?? []).length > 0 && (
        <ul className="divide-y divide-line border-b border-line">
          {(row.questions ?? []).map((q: any) => (
            <li key={q.question_id} className="flex items-start gap-2 px-5 py-2.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] text-ink">{q.title}</p>
                <p className="mt-0.5 flex items-center gap-1.5 text-xs text-ink-faint">
                  <span className="font-mono">{q.code}</span>
                  <span className="capitalize">{q.level}</span>
                  {q.stale && <Badge tone="amber">used recently</Badge>}
                </p>
              </div>
              <span className="shrink-0 text-xs tabular-nums text-ink-muted">{q.marks}</span>
              <IconButton icon="close" label="Remove from row" disabled={busy}
                          onClick={() => act(() => api.del(
                            `/admin/exams/${examId}/rows/${row.id}/questions/${q.question_id}`))} />
            </li>
          ))}
        </ul>
      )}

      <div className="px-5 py-3">
        <input className="input" placeholder="Search by title, code or tag"
               value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      {!data ? <div className="px-5 pb-4"><Spinner className="h-4 w-4 text-ink-muted" /></div> : (
        <>
          <div className="flex items-center justify-between border-y border-line bg-raised px-5 py-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-ink-faint">
              Matches
            </span>
            <span className="text-xs text-ink-muted tabular-nums">
              showing {data.matches.length} of {data.total}
            </span>
          </div>

          {data.held_back > 0 && (
            <p className="flex items-center gap-2 border-b border-line px-5 py-2 text-xs text-ink-muted">
              {data.held_back} more match but are held back.
              <button onClick={() => setShowHeld(!showHeld)}
                      className="text-accent-text underline underline-offset-2">
                {showHeld ? "Hide them" : "Show them"}
              </button>
            </p>
          )}

          {full && data.matches.length > 0 && (
            <p className="border-b border-line bg-raised px-5 py-2 text-xs text-ink-muted">
              This row already has its {row.pick_count}. Raise <strong className="font-medium">Pick</strong>{" "}
              to shortlist more, or remove one above.
            </p>
          )}

          <ul className="max-h-[46vh] divide-y divide-line overflow-y-auto">
            {data.matches.length === 0 && (
              <li className="px-5 py-4 text-sm text-ink-muted">
                {full
                  ? "This row is full. Raise Pick to shortlist more."
                  : data.held_back > 0
                    ? "Everything that matches is held back as recently used."
                    : "Nothing in the bank matches these tags at this level."}
              </li>
            )}
            {/* The whole row adds the question. It used to be a 16px square
                with a plus in it, and everything else — the title, the code,
                the tags, all the surface a person actually aims at — did
                nothing at all, so picking questions felt broken rather than
                fiddly. */}
            {data.matches.map((m: any) => (
              <li key={m.id}>
                <button disabled={full || busy} type="button"
                        title={full ? "This row is full" : `Add ${m.code} to this row`}
                        onClick={() => act(() => api.post(
                          `/admin/exams/${examId}/rows/${row.id}/questions/${m.id}`))}
                        className="group flex w-full items-start gap-2.5 px-5 py-2.5 text-left
                                   transition hover:bg-accent-soft disabled:cursor-not-allowed
                                   disabled:opacity-40 disabled:hover:bg-transparent">
                  <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded border
                                   border-line-strong text-ink-faint transition
                                   group-hover:border-accent group-hover:bg-accent
                                   group-hover:text-ink-inverse">
                    <Icon name="plus" className="h-3 w-3" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] text-ink">{m.title}</span>
                    <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-faint">
                      <span className="font-mono">{m.code}</span>
                      <span className="capitalize">{m.level}</span>
                      {(m.tags ?? []).slice(0, 3).map((t: string) => <span key={t}>· {t}</span>)}
                      <span className={m.used ? "text-ink-muted" : "text-ok"}>
                        {m.used ? `used ${m.used}×` : "never used"}
                      </span>
                      {m.held_back && <Badge tone="amber">held back</Badge>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
