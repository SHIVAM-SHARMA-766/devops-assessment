import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { useLive } from "../lib/live";
import { when } from "../lib/format";
import { Badge, Button, Card, EmptyState, ErrorState, Icon, IconButton, Loading, Row, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { TYPES } from "./QuestionEditor";

const TYPE_TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};
const TYPE_DOT: Record<string, string> = {
  mcq: "bg-info", msq: "bg-accent", short: "bg-ink-faint",
  practical: "bg-warn", programming: "bg-ok",
};
const LEVELS = ["basic", "medium", "advanced"] as const;
const PAGE = 50;

interface Filter {
  tags: string[]; type: string; level: string; search: string;
  usage: string; archived: boolean; sort: string;
}

const EMPTY: Filter = { tags: [], type: "", level: "", search: "",
                        usage: "any", archived: false, sort: "code" };

export function QuestionBank() {
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState<Filter>({
    ...EMPTY, tags: params.get("tag") ? [params.get("tag")!] : [] });
  const [page, setPage] = useState(0);
  const [data, setData] = useState<any>(null);
  const [facets, setFacets] = useState<any>(null);
  const [error, setError] = useState("");
  const [tagSearch, setTagSearch] = useState("");
  const nav = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(() => {
    const q = new URLSearchParams();
    filter.tags.forEach((t) => q.append("tags", t));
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
  }, []);
  useEffect(() => { refreshFacets(); }, [refreshFacets]);

  // Deep link from the command palette: ?open=<id> goes to that question.
  useEffect(() => {
    const openId = params.get("open");
    if (!openId) return;
    setParams({}, { replace: true });
    nav(`/admin/questions/${openId}`);
  }, [params, nav, setParams]);

  const set = (patch: Partial<Filter>) => { setFilter({ ...filter, ...patch }); setPage(0); };
  const toggleTag = (tag: string) =>
    set({ tags: filter.tags.includes(tag)
      ? filter.tags.filter((t) => t !== tag)
      : [...filter.tags, tag] });

  const remove = async (row: any) => {
    const ok = await confirm({
      title: "Delete this question?",
      body: row.used
        ? `"${row.title}" is on ${row.used} exam${row.used === 1 ? "" : "s"}. ` +
          "Deleting removes it from them as well."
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

  const duplicate = async (row: any) => {
    try {
      const full = await api.get<any[]>(`/admin/questions?search=${encodeURIComponent(row.title)}`);
      const source = full.find((q) => q.id === row.id);
      if (!source) throw new Error("Could not read that question");
      const made = await api.post<any>("/admin/questions", {
        ...source, id: undefined, code: `${source.code}-copy`,
        title: `${source.title} (copy)`,
      });
      toast.success("Question duplicated");
      nav(`/admin/questions/${made.id}`);
    } catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;

  const active = filter.tags.length > 0 || filter.type || filter.level ||
                 filter.search || filter.usage !== "any" || filter.archived;
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));
  const shownTags = (facets?.tags ?? []).filter((t: any) =>
    !tagSearch.trim() || t.tag.includes(tagSearch.trim().toLowerCase()));

  return (
    <>
      <PageHeader title="Question bank"
                  subtitle={facets
                    ? `${facets.total} questions · ${facets.tags.length} tags` +
                      (facets.archived ? ` · ${facets.archived} archived` : "")
                    : "Reusable questions, organised by tag."}
                  actions={<>
                    <Button variant="secondary" icon="chart"
                            title="How each question has performed, and which are worth reading again"
                            onClick={() => nav("/admin/questions/analytics")}>
                      Performance
                    </Button>
                    <Button icon="plus" onClick={() => nav("/admin/questions/new")}>
                      New question</Button>
                  </>} />

      <div className="grid gap-5 lg:grid-cols-[210px_1fr]">
        {/* ------------------------------------------------------- the rail -- */}
        <aside className="space-y-4 lg:sticky lg:top-[72px] lg:self-start">
          <div>
            <p className="mb-2 flex items-baseline justify-between text-[11px] font-semibold
                          uppercase tracking-wider text-ink-faint">
              Tags
              {filter.tags.length > 0 && (
                <button onClick={() => set({ tags: [] })}
                        className="normal-case tracking-normal text-accent-text">clear</button>
              )}
            </p>
            {/* Several tags narrow rather than widen: a question must carry
                all of them, which is what picking two is for. */}
            <p className="mb-1.5 text-xs text-ink-muted">
              Pick several to narrow: questions must have all of them.
            </p>
            <input className="input mb-2 h-8 text-[13px]" placeholder="Find a tag"
                   value={tagSearch} onChange={(e) => setTagSearch(e.target.value)} />
            <div className="max-h-[60vh] space-y-0.5 overflow-y-auto">
              {shownTags.slice(0, 60).map((t: any) => (
                <FilterRow key={t.tag} label={t.tag} count={t.count}
                           on={filter.tags.includes(t.tag)}
                           onClick={() => toggleTag(t.tag)} />
              ))}
            </div>
          </div>

          <label className="flex items-center gap-2 text-[13px] text-ink">
            <input type="checkbox" className="h-4 w-4 accent-accent" checked={filter.archived}
                   onChange={(e) => set({ archived: e.target.checked })} />
            Show archived
          </label>

          {active && (
            <Button variant="secondary" size="sm" className="w-full"
                    onClick={() => { setFilter(EMPTY); setPage(0); }}>
              Clear filters
            </Button>
          )}
        </aside>

        {/* ------------------------------------------------------ the table -- */}
        <Card padded={false}>
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <div className="relative min-w-[220px] max-w-sm flex-1">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint">
                <Icon name="search" className="h-4 w-4" />
              </span>
              <input className="input pl-9" placeholder="Search title or code"
                     value={filter.search}
                     onChange={(e) => set({ search: e.target.value })} />
            </div>
            <select className="input max-w-[150px]" value={filter.type}
                    onChange={(e) => set({ type: e.target.value })}>
              <option value="">Any type</option>
              {TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}{facets?.types?.[t.value] ? ` (${facets.types[t.value]})` : ""}
                </option>
              ))}
            </select>
            <select className="input max-w-[140px]" value={filter.level}
                    onChange={(e) => set({ level: e.target.value })}>
              <option value="">Any level</option>
              {LEVELS.map((l) => (
                <option key={l} value={l}>
                  {l[0].toUpperCase() + l.slice(1)}{facets?.levels?.[l] ? ` (${facets.levels[l]})` : ""}
                </option>
              ))}
            </select>
            <select className="input max-w-[140px]" value={filter.usage}
                    onChange={(e) => set({ usage: e.target.value })}>
              <option value="any">Any usage</option>
              <option value="never">Never used</option>
              <option value="used">Used before</option>
            </select>
            <select className="input max-w-[150px]" value={filter.sort}
                    onChange={(e) => set({ sort: e.target.value })}>
              <option value="code">Sort: code</option>
              <option value="newest">Sort: newest</option>
              <option value="least_used">Sort: least used</option>
              <option value="most_used">Sort: most used</option>
            </select>
            <span className="ml-auto text-xs text-ink-muted tabular-nums">
              {total === 0 ? "nothing" :
                `${page * PAGE + 1}–${Math.min(total, (page + 1) * PAGE)} of ${total}`}
            </span>
          </div>

          {filter.tags.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-3 py-2">
              <span className="text-xs text-ink-faint">Must have</span>
              {filter.tags.map((t) => (
                <button key={t} onClick={() => toggleTag(t)}
                        className="flex items-center gap-1 rounded-md bg-accent px-2 py-0.5
                                   text-xs text-ink-inverse">
                  {t} <Icon name="close" className="h-3 w-3" />
                </button>
              ))}
            </div>
          )}

          {!data ? <Loading /> : data.items.length === 0 ? (
            <div className="p-5">
              <EmptyState icon="bank" title="No questions match"
                          body={[filter.type && TYPES.find((t) => t.value === filter.type)?.label,
                                 filter.level,
                                 filter.tags.length ? filter.tags.join(" + ") : "",
                                 filter.usage !== "any" ? filter.usage.replace("_", " ") : "",
                                 filter.search && `"${filter.search}"`]
                                 .filter(Boolean).join(" · ") || "Nothing in the bank yet."}
                          action={<Button icon="plus" onClick={() => nav("/admin/questions/new")}>
                            New question</Button>} />
            </div>
          ) : (
            <>
              <Table head={<tr>
                       <th className="th w-28">Code</th><th className="th">Question</th>
                       <th className="th w-40">Type</th><th className="th w-32">Tags</th>
                       <th className="th w-24">Level</th><th className="th w-16">Marks</th>
                       <th className="th w-16 text-right">Used</th>
                       <th className="th w-28">Last used</th>
                       <th className="th sr-only">Actions</th></tr>}>
                {data.items.map((r: any) => (
                  <Row key={r.id} onClick={() => nav(`/admin/questions/${r.id}`)}>
                    <td className="td font-mono text-xs text-ink-muted">{r.code}</td>
                    <td className="td">
                      <span className="font-medium text-ink">{r.title}</span>
                      {!r.is_active && <Badge tone="slate">archived</Badge>}
                      {r.is_draft && <Badge tone="amber">draft</Badge>}
                    </td>
                    <td className="td">
                      <Badge tone={TYPE_TONE[r.type]}>
                        {TYPES.find((t) => t.value === r.type)?.label ?? r.type}
                      </Badge>
                    </td>
                    <td className="td">
                      <div className="flex flex-wrap gap-1">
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
                          <span className="text-2xs text-ink-faint">+{r.tags.length - 2}</span>}
                      </div>
                    </td>
                    <td className="td"><LevelPill level={r.level} /></td>
                    <td className="td tabular-nums">{r.marks}</td>
                    <td className="td text-right tabular-nums">
                      {r.used || <span className="text-ink-faint">—</span>}
                    </td>
                    <td className="td text-xs text-ink-muted">
                      {r.last_used ? when(r.last_used) : <span className="text-ok">Never</span>}
                    </td>
                    <td className="td whitespace-nowrap text-right">
                      <IconButton icon="copy" label="Duplicate"
                                  onClick={(e) => { e.stopPropagation(); duplicate(r); }} />
                      <IconButton icon="trash" label="Delete"
                                  className="hover:bg-danger-soft hover:text-danger"
                                  onClick={(e) => { e.stopPropagation(); remove(r); }} />
                    </td>
                  </Row>
                ))}
              </Table>

              {pages > 1 && (
                <div className="flex items-center justify-between border-t border-line px-4 py-2.5">
                  <Button variant="secondary" size="sm" disabled={page === 0}
                          onClick={() => setPage(page - 1)}>Previous</Button>
                  <span className="text-xs text-ink-muted tabular-nums">
                    Page {page + 1} of {pages}
                  </span>
                  <Button variant="secondary" size="sm" disabled={page + 1 >= pages}
                          onClick={() => setPage(page + 1)}>Next</Button>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </>
  );
}

function FilterRow({ label, count, on, onClick, children }: {
  label: string; count?: number; on: boolean; onClick: () => void; children?: React.ReactNode;
}) {
  return (
    <button onClick={onClick} aria-pressed={on}
            className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px]
                        transition ${on
                          ? "bg-accent-soft font-medium text-accent-text"
                          : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
      {children}
      <span className="flex-1 truncate">{label}</span>
      {count !== undefined && (
        <span className="tabular-nums text-xs text-ink-faint">{count}</span>
      )}
    </button>
  );
}

/** Level as a graded pill: three of these in a column read as a scale. */
function LevelPill({ level }: { level: string }) {
  const filled: Record<string, number> = { basic: 1, medium: 2, advanced: 3 };
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="flex gap-0.5" aria-hidden>
        {[1, 2, 3].map((n) => (
          <span key={n} className={`h-3 w-1 rounded-sm ${
            n <= (filled[level] ?? 0)
              ? level === "basic" ? "bg-ok" : level === "medium" ? "bg-warn" : "bg-danger"
              : "bg-sunken"}`} />
        ))}
      </span>
      <span className="text-[13px] capitalize text-ink-muted">{level}</span>
    </span>
  );
}
