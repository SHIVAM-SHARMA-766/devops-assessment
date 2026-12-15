import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { useLive } from "../lib/live";
import { when } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Icon, IconButton, Loading, Modal, Row, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { TYPES } from "./QuestionEditor";
import { CandidateQuestion } from "./QuestionPreview";

const TYPE_TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};
const LEVELS = ["basic", "medium", "advanced"] as const;
const PAGE = 50;

interface Filter {
  tags: string[]; tagMode: string; subject: string; type: string; level: string;
  search: string; usage: string; archived: boolean; sort: string;
}

const EMPTY: Filter = { tags: [], tagMode: "all", subject: "", type: "", level: "",
                        search: "", usage: "any", archived: false, sort: "code" };

/** The filter, read from and written to the address bar.
 *
 *  It used to live in component state, which meant opening a question and
 *  pressing back threw away whatever you had narrowed the bank down to, and a
 *  filtered view could not be sent to anybody. */
function fromParams(params: URLSearchParams): Filter {
  return {
    tags: params.getAll("tag"),
    tagMode: params.get("tagMode") === "any" ? "any" : "all",
    subject: params.get("subject") ?? "",
    type: params.get("type") ?? "",
    level: params.get("level") ?? "",
    search: params.get("q") ?? "",
    usage: params.get("usage") ?? "any",
    archived: params.get("archived") === "1",
    sort: params.get("sort") ?? "code",
  };
}

function toParams(f: Filter, page: number): URLSearchParams {
  const p = new URLSearchParams();
  f.tags.forEach((t) => p.append("tag", t));
  if (f.tagMode !== "all") p.set("tagMode", f.tagMode);
  if (f.subject) p.set("subject", f.subject);
  if (f.type) p.set("type", f.type);
  if (f.level) p.set("level", f.level);
  if (f.search.trim()) p.set("q", f.search.trim());
  if (f.usage !== "any") p.set("usage", f.usage);
  if (f.archived) p.set("archived", "1");
  if (f.sort !== "code") p.set("sort", f.sort);
  if (page) p.set("page", String(page));
  return p;
}

export function QuestionBank() {
  const [params, setParams] = useSearchParams();
  const filter = useMemo(() => fromParams(params), [params]);
  const page = Number(params.get("page") ?? 0);

  const [data, setData] = useState<any>(null);
  const [facets, setFacets] = useState<any>(null);
  const [error, setError] = useState("");
  const [tagSearch, setTagSearch] = useState("");
  // The search box is typed into; the address bar and the request follow a
  // moment later. Without that, every keystroke was a round trip.
  const [typed, setTyped] = useState(filter.search);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [subjects, setSubjects] = useState<any[]>([]);
  const [managing, setManaging] = useState(false);
  const previewing = params.get("preview");
  const [renaming, setRenaming] = useState<string | null>(null);
  const nav = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();

  const apply = useCallback((patch: Partial<Filter>, keepPage = false) => {
    const next = { ...filter, ...patch };
    setParams(toParams(next, keepPage ? page : 0), { replace: true });
  }, [filter, page, setParams]);

  const goto = (n: number) => setParams(toParams(filter, n), { replace: true });

  // Typing settles before anything is asked of the server.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    if (typed === filter.search) return;
    const timer = setTimeout(() => apply({ search: typed }), 300);
    return () => clearTimeout(timer);
  }, [typed, filter.search, apply]);

  const load = useCallback(() => {
    const q = new URLSearchParams();
    filter.tags.forEach((t) => q.append("tags", t));
    q.set("tag_mode", filter.tagMode);
    if (filter.subject === "none") q.set("unsorted", "true");
    else if (filter.subject) q.set("subject_id", filter.subject);
    if (filter.type) q.set("type", filter.type);
    if (filter.level) q.set("difficulty", filter.level);
    if (filter.search.trim()) q.set("search", filter.search.trim());
    if (filter.usage !== "any") q.set("usage", filter.usage);
    if (filter.archived) q.set("archived", "true");
    q.set("sort", filter.sort);
    q.set("offset", String(page * PAGE));
    q.set("limit", String(PAGE));
    api.get<any>(`/admin/questions/browse?${q}`).then(setData).catch((e) => setError(e.message));
  }, [filter, page]);

  useEffect(() => { load(); }, [load]);
  useLive(load, 30000);

  const refreshFacets = useCallback(() => {
    api.get<any>("/admin/questions/facets").then(setFacets).catch(() => {});
    api.get<any[]>("/admin/subjects").then(setSubjects).catch(() => {});
  }, []);
  useEffect(() => { refreshFacets(); }, [refreshFacets]);

  // Deep link: ?open=<id> goes straight to that question (shareable URL).
  useEffect(() => {
    const openId = params.get("open");
    if (!openId) return;
    nav(`/admin/questions/${openId}`);
  }, [params, nav]);

  const toggleTag = (tag: string) =>
    apply({ tags: filter.tags.includes(tag)
      ? filter.tags.filter((t) => t !== tag)
      : [...filter.tags, tag] });

  // Moving through a bank with the hands already on the keyboard. The list is
  // the thing somebody spends an afternoon in; reaching for the mouse for each
  // of five hundred rows is the cost nobody counts.
  const rows: any[] = data?.items ?? [];
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = document.activeElement as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT")) return;
      if (e.metaKey || e.ctrlKey || e.altKey || !rows.length) return;

      const here = rows.findIndex((r) => String(r.id) === previewing);
      const move = (to: number) => {
        const row = rows[Math.max(0, Math.min(rows.length - 1, to))];
        if (!row) return;
        const next = new URLSearchParams(params);
        next.set("preview", String(row.id));
        setParams(next, { replace: true });
      };
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); move(here < 0 ? 0 : here + 1); }
      if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); move(here < 0 ? 0 : here - 1); }
      if (e.key === "e" && here >= 0) { e.preventDefault(); nav(`/admin/questions/${rows[here].id}`); }
      if (e.key === "Escape" && previewing) {
        const next = new URLSearchParams(params);
        next.delete("preview");
        setParams(next, { replace: true });
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [rows, previewing, params, setParams, nav]);

  const toggleRow = (id: number) => setPicked((s) => {
    const next = new Set(s);
    next.has(id) ? next.delete(id) : next.add(id);
    return next;
  });

  const bulk = async (body: any, said: string) => {
    try {
      const r = await api.post<any>("/admin/questions/bulk",
                                    { ...body, question_ids: [...picked] });
      toast.success(`${said} ${r.changed} question${r.changed === 1 ? "" : "s"}`);
      setPicked(new Set());
      load(); refreshFacets();
    } catch (e: any) { toast.error(e.message); }
  };

  const remove = async (row: any) => {
    const ok = await confirm({
      title: "Delete this question?",
      body: row.used
        ? `"${row.title}" is on ${row.used} exam${row.used === 1 ? "" : "s"}. ` +
          "Deleting removes it from them as well — archive it instead to keep the record."
        : `"${row.title}" is on no exam. It will be removed from the bank.`,
      confirmLabel: "Delete", danger: true,
    });
    if (!ok) return;
    try {
      await api.del(`/admin/questions/${row.id}`);
      toast.success("Question deleted");
      load(); refreshFacets();
    } catch (e: any) { toast.error(e.message); }
  };

  const setArchived = async (row: any, archived: boolean) => {
    try {
      await api.post("/admin/questions/bulk", {
        question_ids: [row.id], action: archived ? "archive" : "restore" });
      toast.success(archived ? "Archived — it stays on the exams it is already on"
                             : "Back in the bank");
      load(); refreshFacets();
    } catch (e: any) { toast.error(e.message); }
  };

  const duplicate = async (row: any) => {
    try {
      const source = await api.get<any>(`/admin/questions/${row.id}`);
      const made = await api.post<any>("/admin/questions", {
        ...source, id: undefined, code: "",
        title: `${source.title} (copy)`,
      });
      toast.success("Question duplicated");
      nav(`/admin/questions/${made.id}`);
    } catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;

  const active = filter.tags.length > 0 || filter.type || filter.level || filter.subject ||
                 filter.search || filter.usage !== "any" || filter.archived;
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  // A column of dashes is not a column: it only earns its width once
  // something is filed.
  const anyFiled = (facets?.subjects ?? []).some((s: any) => s.count > 0);
  const shownTags = (facets?.tags ?? []).filter((t: any) =>
    !tagSearch.trim() || t.tag.includes(tagSearch.trim().toLowerCase()));

  return (
    <>
      <PageHeader title="Question bank"
                  subtitle={facets
                    ? `${facets.total} questions · ${facets.subjects?.length ?? 0} ` +
                      `subject${facets.subjects?.length === 1 ? "" : "s"} · ${facets.tags.length} tags` +
                      (facets.unsorted ? ` · ${facets.unsorted} unfiled` : "") +
                      (facets.archived ? ` · ${facets.archived} archived` : "")
                    : "Reusable questions, by subject and tag."}
                  actions={<>
                    <Button variant="secondary" icon="chart"
                            title="How each question has performed, what the bank covers, and what looks duplicated"
                            onClick={() => nav("/admin/questions/analytics")}>
                      Insights
                    </Button>
                    <Button icon="plus" onClick={() => nav("/admin/questions/new")}>
                      New question</Button>
                  </>} />

      <div className={`grid gap-5 ${previewing
            ? "lg:grid-cols-[220px_minmax(0,1fr)] 2xl:grid-cols-[220px_minmax(0,1fr)_minmax(0,26rem)]"
            : "lg:grid-cols-[220px_minmax(0,1fr)]"}`}>
        {/* ------------------------------------------------------- the rail -- */}
        <aside className="space-y-5 lg:sticky lg:top-[72px] lg:self-start">
          {/* Subject first: it is the one choice that says which bank you are
              looking at, and everything below narrows within it. */}
          <div>
            <p className="mb-2 flex items-baseline justify-between text-[11px] font-semibold
                          uppercase tracking-wider text-ink-faint">
              Subjects
              <button onClick={() => setManaging(true)}
                      className="normal-case tracking-normal text-accent-text">manage</button>
            </p>
            <div className="space-y-0.5">
              <FilterRow label="Every subject" count={facets?.total}
                         on={!filter.subject} onClick={() => apply({ subject: "" })} />
              {(facets?.subjects ?? []).map((s: any) => (
                <FilterRow key={s.id} label={s.name} count={s.count}
                           on={filter.subject === String(s.id)}
                           onClick={() => apply({ subject: String(s.id) })} />
              ))}
              {(facets?.unsorted ?? 0) > 0 && (
                <FilterRow label="Not filed yet" count={facets.unsorted}
                           on={filter.subject === "none"}
                           onClick={() => apply({ subject: "none" })} />
              )}
            </div>
          </div>

          <div>
            <p className="mb-2 flex items-baseline justify-between text-[11px] font-semibold
                          uppercase tracking-wider text-ink-faint">
              Tags
              {filter.tags.length > 0 && (
                <button onClick={() => apply({ tags: [] })}
                        className="normal-case tracking-normal text-accent-text">clear</button>
              )}
            </p>
            {/* Narrowing was the only thing the rail could do. "A Linux or a
                networking question" is a real thing to want and could not be
                asked for at all. */}
            <div className="mb-2 flex rounded-lg bg-sunken p-0.5 text-xs">
              {[["all", "all of these"], ["any", "any of these"]].map(([mode, label]) => (
                <button key={mode} onClick={() => apply({ tagMode: mode })}
                        className={`flex-1 rounded-md px-2 py-1 transition ${
                          filter.tagMode === mode
                            ? "bg-surface font-medium text-ink shadow-sm" : "text-ink-muted"}`}>
                  {label}
                </button>
              ))}
            </div>
            <input className="input mb-2 h-8 text-[13px]" placeholder="Find a tag"
                   value={tagSearch} onChange={(e) => setTagSearch(e.target.value)} />
            <div className="max-h-[48vh] space-y-0.5 overflow-y-auto">
              {shownTags.slice(0, 80).map((t: any) => (
                <div key={t.tag} className="group/tag relative">
                  <FilterRow label={t.tag} count={t.count}
                             on={filter.tags.includes(t.tag)}
                             onClick={() => toggleTag(t.tag)} />
                  <button title={`Rename or merge "${t.tag}"`}
                          onClick={(e) => { e.stopPropagation(); setRenaming(t.tag); }}
                          className="absolute right-1 top-1/2 hidden -translate-y-1/2 rounded px-1
                                     text-ink-faint hover:text-ink group-hover/tag:block">
                    <Icon name="code" className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          <label className="flex items-center gap-2 text-[13px] text-ink">
            <input type="checkbox" className="h-4 w-4 accent-accent" checked={filter.archived}
                   onChange={(e) => apply({ archived: e.target.checked })} />
            Show archived
          </label>

          {active && (
            <Button variant="secondary" size="sm" className="w-full"
                    onClick={() => setParams(new URLSearchParams(), { replace: true })}>
              Clear filters
            </Button>
          )}
        </aside>

        {/* ------------------------------------------------------ the table -- */}
        <Card padded={false} className="min-w-0 overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <div className="relative min-w-[220px] max-w-sm flex-1">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint">
                <Icon name="search" className="h-4 w-4" />
              </span>
              <input className="input pl-9" placeholder="Search title or code"
                     aria-label="Search the bank"
                     value={typed} onChange={(e) => setTyped(e.target.value)} />
            </div>
            <select className="input max-w-[150px]" aria-label="Type" value={filter.type}
                    onChange={(e) => apply({ type: e.target.value })}>
              <option value="">Any type</option>
              {TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}{facets?.types?.[t.value] ? ` (${facets.types[t.value]})` : ""}
                </option>
              ))}
            </select>
            <select className="input max-w-[140px]" aria-label="Level" value={filter.level}
                    onChange={(e) => apply({ level: e.target.value })}>
              <option value="">Any level</option>
              {LEVELS.map((l) => (
                <option key={l} value={l}>
                  {l[0].toUpperCase() + l.slice(1)}
                  {facets?.levels?.[l] ? ` (${facets.levels[l]})` : ""}
                </option>
              ))}
            </select>
            <select className="input max-w-[150px]" aria-label="Usage" value={filter.usage}
                    onChange={(e) => apply({ usage: e.target.value })}>
              <option value="any">Any usage</option>
              <option value="never">Never used</option>
              <option value="used">Used before</option>
            </select>
            <select className="input max-w-[150px]" aria-label="Sort" value={filter.sort}
                    onChange={(e) => apply({ sort: e.target.value })}>
              <option value="code">By code</option>
              <option value="newest">Newest first</option>
              <option value="least_used">Least used</option>
              <option value="most_used">Most used</option>
            </select>
          </div>

          {/* Appears only when something is selected, so the toolbar above is
              not permanently carrying actions for a case that is usually off. */}
          {picked.size > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-3 py-2">
              <span className="text-sm font-medium text-ink">
                {picked.size} selected
              </span>
              <select className="input h-8 max-w-[190px] text-[13px]" value=""
                      aria-label="File the selected questions under a subject"
                      onChange={(e) => {
                        if (!e.target.value) return;
                        bulk({ action: "assign_subject",
                               subject_id: e.target.value === "none" ? null : Number(e.target.value) },
                             "Filed");
                      }}>
                <option value="">File under…</option>
                {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                <option value="none">Nothing</option>
              </select>
              <Button size="sm" variant="secondary" onClick={async () => {
                const tag = window.prompt("Add which tag to the selected questions?");
                if (tag?.trim()) bulk({ action: "add_tags", tags: [tag.trim()] }, "Tagged");
              }}>Add tag</Button>
              {filter.archived ? (
                <Button size="sm" variant="secondary"
                        onClick={() => bulk({ action: "restore" }, "Restored")}>Restore</Button>
              ) : (
                <Button size="sm" variant="secondary"
                        title="Takes them out of the pickers. They stay on the exams they are already on."
                        onClick={() => bulk({ action: "archive" }, "Archived")}>Archive</Button>
              )}
              <Button size="sm" variant="ghost" className="ml-auto"
                      onClick={() => setPicked(new Set())}>Clear selection</Button>
            </div>
          )}

          {!data ? <Loading /> : data.items.length === 0 ? (
            <div className="p-5">
              <EmptyState icon="bank" title="No questions match"
                          body={[filter.type && TYPES.find((t) => t.value === filter.type)?.label,
                                 filter.level,
                                 filter.tags.length ? filter.tags.join(filter.tagMode === "any" ? " or " : " + ") : "",
                                 filter.usage !== "any" ? filter.usage.replace("_", " ") : "",
                                 filter.search && `"${filter.search}"`]
                                 .filter(Boolean).join(" · ") || "Nothing in the bank yet."}
                          action={<Button icon="plus" onClick={() => nav("/admin/questions/new")}>
                            New question</Button>} />
            </div>
          ) : (
            <>
              <Table head={<tr>
                       <th className="th w-8">
                         <input type="checkbox" className="h-4 w-4 accent-accent"
                                aria-label="Select every question on this page"
                                checked={data.items.every((r: any) => picked.has(r.id))}
                                onChange={(e) => setPicked(e.target.checked
                                  ? new Set(data.items.map((r: any) => r.id))
                                  : new Set())} />
                       </th>
                       <th className="th w-[7.5rem]">Code</th>
                       <th className="th min-w-[16rem]">Question</th>
                       {anyFiled && <th className="th w-28">Subject</th>}
                       <th className="th w-16">Type</th>
                       {!previewing && <th className="th w-40">Tags</th>}
                       <th className="th w-28">Level</th>
                       {!previewing && <th className="th w-24">Used</th>}
                       <th className="th" aria-label="Actions" /></tr>}>
                {data.items.map((r: any) => (
                  <Row key={r.id}
                       className={previewing === String(r.id) ? "bg-accent-soft" : ""}
                       onClick={() => {
                         const next = new URLSearchParams(params);
                         next.set("preview", String(r.id));
                         setParams(next, { replace: true });
                       }}>
                    <td className="td" onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" className="h-4 w-4 accent-accent"
                             aria-label={`Select ${r.code}`}
                             checked={picked.has(r.id)} onChange={() => toggleRow(r.id)} />
                    </td>
                    <td className="td whitespace-nowrap font-mono text-[11px] text-ink-muted">
                      {r.code}
                    </td>
                    <td className="td">
                      <span className="font-medium text-ink">{r.title}</span>
                      {!r.is_active && <Badge tone="slate">archived</Badge>}
                      {r.is_draft && <Badge tone="amber">draft</Badge>}
                    </td>
                    {anyFiled && (
                      <td className="td truncate text-[13px]">
                        {r.subject ?? <span className="text-ink-faint">—</span>}
                      </td>
                    )}
                    {/* The full name wraps onto two lines in every row, and a
                        list is read by scanning it. The long one is a tooltip. */}
                    <td className="td">
                      <span title={TYPES.find((t) => t.value === r.type)?.label ?? r.type}>
                        <Badge tone={TYPE_TONE[r.type]}>
                          {TYPES.find((t) => t.value === r.type)?.short ?? r.type}
                        </Badge>
                      </span>
                    </td>
                    {!previewing && (
                      <td className="td">
                        <div className="flex gap-1 overflow-hidden whitespace-nowrap">
                          {(r.tags ?? []).length === 0
                            ? <span className="text-xs text-ink-faint">untagged</span>
                            : r.tags.slice(0, 2).map((t: string) => (
                                <button key={t}
                                        onClick={(e) => { e.stopPropagation(); toggleTag(t); }}
                                        className="rounded bg-sunken px-1.5 py-0.5 text-2xs text-ink-muted
                                                   transition hover:bg-hover hover:text-ink">
                                  {t}
                                </button>))}
                          {(r.tags ?? []).length > 2 &&
                            <span className="self-center text-2xs text-ink-faint"
                                  title={r.tags.slice(2).join(", ")}>+{r.tags.length - 2}</span>}
                        </div>
                      </td>
                    )}
                    <td className="td whitespace-nowrap">
                      <LevelPill level={r.level} />
                      <span className="text-2xs text-ink-faint"> · {r.marks}m</span>
                    </td>
                    {!previewing && (
                      <td className="td whitespace-nowrap text-[13px]">
                        {r.used
                          ? <span className="tabular-nums text-ink" title={when(r.last_used)}>
                              {r.used} exam{r.used === 1 ? "" : "s"}
                            </span>
                          : <span className="text-ok">Never used</span>}
                      </td>
                    )}
                    <td className="td">
                      <div className="flex justify-end gap-0.5">
                        <IconButton icon={r.is_active ? "lock" : "refresh"}
                                    label={r.is_active ? "Archive" : "Restore"}
                                    onClick={(e) => { e.stopPropagation(); setArchived(r, r.is_active); }} />
                        <IconButton icon="copy" label="Duplicate"
                                    onClick={(e) => { e.stopPropagation(); duplicate(r); }} />
                        <IconButton icon="trash" label="Delete"
                                    className="hover:bg-danger-soft hover:text-danger"
                                    onClick={(e) => { e.stopPropagation(); remove(r); }} />
                      </div>
                    </td>
                  </Row>
                ))}
              </Table>

              <div className="flex items-center justify-between border-t border-line px-4 py-3">
                <p className="text-xs text-ink-muted">
                  {total} question{total === 1 ? "" : "s"}
                  {pages > 1 && ` · page ${page + 1} of ${pages}`}
                </p>
                {pages > 1 && (
                  <div className="flex gap-2">
                    <Button size="sm" variant="secondary" disabled={page === 0}
                            onClick={() => goto(page - 1)}>Previous</Button>
                    <Button size="sm" variant="secondary" disabled={page + 1 >= pages}
                            onClick={() => goto(page + 1)}>Next</Button>
                  </div>
                )}
              </div>
            </>
          )}
        </Card>

        {previewing && (
          <QuestionPanel id={previewing}
                         rows={rows}
                         onPick={(id) => {
                           const next = new URLSearchParams(params);
                           next.set("preview", String(id));
                           setParams(next, { replace: true });
                         }}
                         onClose={() => {
                           const next = new URLSearchParams(params);
                           next.delete("preview");
                           setParams(next, { replace: true });
                         }}
                         onChanged={() => { load(); refreshFacets(); }} />
        )}
      </div>

      <SubjectManager open={managing} onClose={() => { setManaging(false); refreshFacets(); }}
                      subjects={subjects} />
      <TagRename tag={renaming} onClose={(changed) => {
        setRenaming(null);
        if (changed) { load(); refreshFacets(); }
      }} />
    </>
  );
}

/** Create, rename and retire subjects. A small table rather than a page of its
 *  own: it is opened to add one and closed again. */
function SubjectManager({ open, onClose, subjects }: {
  open: boolean; onClose: () => void; subjects: any[];
}) {
  const [rows, setRows] = useState<any[]>(subjects);
  const [name, setName] = useState("");
  const [prefix, setPrefix] = useState("");
  const [marks, setMarks] = useState(2);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  useEffect(() => { if (open) setRows(subjects); }, [open, subjects]);
  const reload = () => api.get<any[]>("/admin/subjects").then(setRows).catch(() => {});

  const add = async () => {
    if (!name.trim()) return;
    setBusy(true);
    try {
      await api.post("/admin/subjects", { name: name.trim(), prefix: prefix.trim(),
                                         default_marks: marks });
      setName(""); setPrefix("");
      reload();
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  const remove = async (row: any) => {
    if (row.questions) {
      toast.error(`${row.questions} questions are filed under ${row.name}. Move them first.`);
      return;
    }
    if (!await confirm({ title: `Delete ${row.name}?`,
                         body: "Nothing is filed under it.", confirmLabel: "Delete", danger: true }))
      return;
    try { await api.del(`/admin/subjects/${row.id}`); reload(); }
    catch (e: any) { toast.error(e.message); }
  };

  return (
    <Modal open={open} onClose={onClose} persistent title="Subjects"
           subtitle="The level above tags: which body of knowledge a question belongs to."
           footer={<Button onClick={onClose}>Done</Button>}>
      <div className="space-y-4">
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-[180px] flex-1">
            <Field label="New subject">
              <input className="input" value={name} placeholder="DevOps, Java, Aptitude…"
                     onChange={(e) => setName(e.target.value)}
                     onKeyDown={(e) => e.key === "Enter" && add()} />
            </Field>
          </div>
          <div className="w-24">
            <Field label="Code" hint="Leads the question code.">
              <input className="input uppercase" value={prefix} placeholder="auto" maxLength={8}
                     onChange={(e) => setPrefix(e.target.value)} />
            </Field>
          </div>
          <div className="w-24">
            <Field label="Marks" hint="What a new one starts at.">
              <input className="input text-center tabular-nums" type="number" min={0.5} step={0.5}
                     value={marks} onChange={(e) => setMarks(Number(e.target.value))} />
            </Field>
          </div>
          <Button onClick={add} loading={busy} disabled={!name.trim()}>Add</Button>
        </div>

        {rows.length === 0 ? (
          <p className="text-sm text-ink-muted">
            None yet. Until there are, every question sits under “Not filed yet”.
          </p>
        ) : (
          <Table head={<tr><th className="th">Subject</th><th className="th w-20">Code</th>
                           <th className="th w-20 text-right">Marks</th>
                           <th className="th w-24 text-right">Questions</th>
                           <th className="th" aria-label="Actions" /></tr>}>
            {rows.map((s) => (
              <tr key={s.id}>
                <td className="td font-medium text-ink">{s.name}</td>
                <td className="td font-mono text-xs text-ink-muted">{s.prefix}</td>
                <td className="td text-right tabular-nums text-ink-muted">{s.default_marks}</td>
                <td className="td text-right tabular-nums">{s.questions}</td>
                <td className="td text-right">
                  <IconButton icon="trash" label={`Delete ${s.name}`}
                              className="hover:bg-danger-soft hover:text-danger"
                              onClick={() => remove(s)} />
                </td>
              </tr>
            ))}
          </Table>
        )}
        <p className="text-xs text-ink-muted">
          A subject's code is fixed once it is created: question codes carry it, and
          they are read aloud and written down.
        </p>
      </div>
    </Modal>
  );
}

/** Rename a tag everywhere, or merge it into another by renaming onto it. */
function TagRename({ tag, onClose }: { tag: string | null; onClose: (changed: boolean) => void }) {
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  useEffect(() => { setNext(tag ?? ""); }, [tag]);

  const go = async () => {
    if (!tag || !next.trim() || next.trim() === tag) return;
    setBusy(true);
    try {
      const r = await api.post<any>("/admin/tags/rename", { old: tag, new: next.trim() });
      toast.success(r.merged_into_existing
        ? `Merged into ${r.to} across ${r.renamed} questions`
        : `Renamed on ${r.renamed} question${r.renamed === 1 ? "" : "s"}`);
      onClose(true);
    } catch (e: any) { toast.error(e.message); }
    finally { setBusy(false); }
  };

  return (
    <Modal open={!!tag} onClose={() => onClose(false)} persistent title={`Rename "${tag}"`}
           subtitle="Renaming onto a tag that already exists merges the two."
           footer={<>
             <Button variant="secondary" onClick={() => onClose(false)}>Cancel</Button>
             <Button onClick={go} loading={busy} disabled={!next.trim() || next.trim() === tag}>
               Rename everywhere
             </Button>
           </>}>
      <Field label="New name"
             hint="A vocabulary with no rename splits on the first typo: cicd and ci-cd become two halves of a subject.">
        <input className="input" value={next} autoFocus
               onChange={(e) => setNext(e.target.value)}
               onKeyDown={(e) => e.key === "Enter" && go()} />
      </Field>
    </Modal>
  );
}

function FilterRow({ label, count, on, onClick }: {
  label: string; count?: number; on: boolean; onClick: () => void;
}) {
  return (
    <button onClick={onClick}
            className={`flex w-full items-center justify-between rounded-md px-2 py-1 text-left
                        text-[13px] transition ${on ? "bg-accent-soft font-medium text-accent-text"
                                                   : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
      <span className="truncate">{label}</span>
      {count !== undefined && <span className="ml-2 shrink-0 tabular-nums text-xs opacity-70">{count}</span>}
    </button>
  );
}

function LevelPill({ level }: { level: string }) {
  const tone = level === "advanced" ? "text-danger" : level === "medium" ? "text-warn" : "text-ok";
  return <span className={`text-xs capitalize ${tone}`}>{level}</span>;
}


/**
 * One question, beside the list rather than instead of it.
 *
 * Opening a question used to mean leaving the bank: a page away, and on the way
 * back the list was at the top again. Checking twenty questions against each
 * other is the ordinary thing an author does and it was the expensive one.
 *
 * It renders what the server would send a candidate, through the same component
 * the editor's preview uses, so the thing being checked here is the thing that
 * goes out. On a narrower screen there is no third column to be a column in, so
 * it covers the list instead.
 */
function QuestionPanel({ id, rows, onPick, onClose, onChanged }: {
  id: string; rows: any[]; onPick: (id: number) => void;
  onClose: () => void; onChanged: () => void;
}) {
  const [data, setData] = useState<any>(null);
  const [admin, setAdmin] = useState<any>(null);
  const [error, setError] = useState("");
  const nav = useNavigate();
  const toast = useToast();
  const at = rows.findIndex((r) => String(r.id) === id);

  useEffect(() => {
    setData(null); setError("");
    Promise.all([
      api.get<any>(`/admin/questions/${id}/candidate-view`),
      api.get<any>(`/admin/questions/${id}`),
    ]).then(([view, full]) => { setData(view); setAdmin(full); })
      .catch((e) => setError(e.message));
  }, [id]);

  // Escape closes it, because it is the thing in front of you.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const archive = async () => {
    try {
      await api.post("/admin/questions/bulk", {
        question_ids: [Number(id)], action: admin?.is_active ? "archive" : "restore" });
      toast.success(admin?.is_active ? "Archived" : "Back in the bank");
      onChanged(); onClose();
    } catch (e: any) { toast.error(e.message); }
  };

  return (
    <aside className="fixed inset-y-0 right-0 z-30 w-full max-w-md overflow-y-auto border-l
                      border-line bg-app p-4 shadow-pop
                      2xl:static 2xl:z-auto 2xl:max-w-none 2xl:overflow-visible 2xl:border-0
                      2xl:bg-transparent 2xl:p-0 2xl:shadow-none"
           aria-label="Question preview">
      <div className="2xl:sticky 2xl:top-[72px] space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-mono text-xs text-ink-muted">{admin?.code ?? "…"}</p>
            <p className="text-[13px] text-ink-muted">
              {data?.candidate ? "What a candidate is sent" : "Loading"}
              {at >= 0 && ` · ${at + 1} of ${rows.length}`}
            </p>
          </div>
          <div className="flex shrink-0 items-center">
            {/* Reading twenty questions meant closing this and finding the
                next row twenty times. */}
            <IconButton icon="back" label="Previous question" disabled={at <= 0}
                        onClick={() => rows[at - 1] && onPick(rows[at - 1].id)} />
            <IconButton icon="chevron" label="Next question"
                        disabled={at < 0 || at + 1 >= rows.length}
                        onClick={() => rows[at + 1] && onPick(rows[at + 1].id)} />
            <IconButton icon="close" label="Close the preview" onClick={onClose} />
          </div>
        </div>

        {error ? <ErrorState message={error} />
         : !data ? <Loading label="Reading the question" />
         : <>
            <CandidateQuestion payload={data.candidate} author={data.author} />

            <Card title="What the candidate does not get">
              <dl className="space-y-2 text-[13px]">
                {(data.author.accepted_answers ?? []).length > 0 && (
                  <div>
                    <dt className="text-xs text-ink-faint">Accepted answers</dt>
                    <dd className="text-ink">
                      {data.author.accepted_answers.map((a: any) =>
                        typeof a === "string" ? a : a.value).join(" · ")}
                    </dd>
                  </div>
                )}
                {data.author.hint && (
                  <div><dt className="text-xs text-ink-faint">Hint</dt>
                       <dd className="text-ink">{data.author.hint}</dd></div>
                )}
                {data.author.explanation && (
                  <div><dt className="text-xs text-ink-faint">Explanation</dt>
                       <dd className="text-ink">{data.author.explanation}</dd></div>
                )}
                {(data.author.hidden_tests ?? []).length > 0 && (
                  <div><dt className="text-xs text-ink-faint">Hidden tests</dt>
                       <dd className="text-ink">{data.author.hidden_tests.length} on submit</dd></div>
                )}
                {!data.author.hint && !data.author.explanation &&
                 (data.author.accepted_answers ?? []).length === 0 &&
                 (data.author.hidden_tests ?? []).length === 0 && (
                  <p className="text-ink-muted">Nothing beyond what is above.</p>
                )}
              </dl>
            </Card>

            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => nav(`/admin/questions/${id}`)}>Edit</Button>
              <Button size="sm" variant="secondary" onClick={archive}>
                {admin?.is_active ? "Archive" : "Restore"}
              </Button>
            </div>
          </>}
      </div>
    </aside>
  );
}
