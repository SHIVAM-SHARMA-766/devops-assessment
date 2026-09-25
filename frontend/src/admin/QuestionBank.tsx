import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { useLive } from "../lib/live";
import { Badge, Button, Card, EmptyState, ErrorState, Icon, IconButton, Loading, Row, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { BLANK, QuestionEditor, TYPES } from "./QuestionEditor";

const TYPE_TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

const LEVELS = ["basic", "medium", "advanced"] as const;

interface Usage { exams: number; live: boolean }

export function QuestionBank() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [all, setAll] = useState<any[]>([]);
  const [usage, setUsage] = useState<Record<string, Usage>>({});
  const [envs, setEnvs] = useState<any[]>([]);
  const [tags, setTags] = useState<{ tag: string; count: number }[]>([]);
  const [languages, setLanguages] = useState<{ key: string; label: string; starter: string }[]>([]);
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState({
    tag: params.get("tag") ?? "", type: "", level: "", search: "",
  });
  const [matrix, setMatrix] = useState(false);
  const [editing, setEditing] = useState<any | null>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const load = () => {
    const q = new URLSearchParams({ limit: "500" });
    if (filter.tag) q.set("tag", filter.tag);
    if (filter.type) q.set("type", filter.type);
    if (filter.level) q.set("difficulty", filter.level);
    if (filter.search) q.set("search", filter.search);
    api.get<any[]>(`/admin/questions?${q}`).then(setRows).catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [filter.tag, filter.type, filter.level]);
  useLive(load, 30000);
  useEffect(() => {
    // The unfiltered bank, once: the rail's counts and the coverage matrix have
    // to describe the whole bank, not whatever the current filter left behind.
    api.get<any[]>("/admin/questions?limit=500").then(setAll).catch(() => {});
    api.get<Record<string, Usage>>("/admin/questions/usage").then(setUsage).catch(() => {});
    api.get<any[]>("/admin/environments").then(setEnvs).catch(() => {});
    api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
    api.get<any[]>("/admin/languages").then(setLanguages).catch(() => {});
  }, []);

  // Deep link from the command palette: ?open=<id> opens that question.
  useEffect(() => {
    const openId = params.get("open");
    if (!openId || !rows) return;
    const match = rows.find((r) => String(r.id) === openId);
    if (match) { setEditing(match); setParams({}, { replace: true }); }
  }, [params, rows]);

  const refresh = () => {
    load();
    api.get<any[]>("/admin/questions?limit=500").then(setAll).catch(() => {});
    api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
    api.get<Record<string, Usage>>("/admin/questions/usage").then(setUsage).catch(() => {});
  };

  const remove = async (row: any) => {
    const used = usage[String(row.id)];
    const ok = await confirm({
      title: "Delete this question?",
      body: used?.exams
        ? `"${row.title}" is on ${used.exams} exam${used.exams === 1 ? "" : "s"}` +
          `${used.live ? ", one of them live" : ""}. Deleting removes it from ` +
          `${used.exams === 1 ? "that exam" : "those exams"} as well.`
        : `"${row.title}" is on no exam. It will be removed from the bank.`,
      confirmLabel: "Delete", danger: true,
    });
    if (!ok) return;
    try { await api.del(`/admin/questions/${row.id}`); toast.success("Question deleted"); refresh(); }
    catch (e: any) { toast.error(e.message); }
  };

  const duplicate = (row: any) =>
    setEditing({ ...row, id: undefined, code: `${row.code}-copy`, title: `${row.title} (copy)` });

  const counts = useMemo(() => {
    const byType: Record<string, number> = {};
    const byLevel: Record<string, number> = {};
    for (const r of all) {
      byType[r.type] = (byType[r.type] ?? 0) + 1;
      byLevel[r.difficulty] = (byLevel[r.difficulty] ?? 0) + 1;
    }
    return { byType, byLevel };
  }, [all]);

  if (error) return <ErrorState message={error} onRetry={load} />;

  const active = filter.tag || filter.type || filter.level || filter.search;
  const set = (patch: Partial<typeof filter>) => setFilter({ ...filter, ...patch });

  return (
    <>
      <PageHeader title="Question bank"
                  subtitle="Reusable questions, organised by tag. One bank, any number of exams."
                  actions={<>
                    <Button variant="secondary" icon="filter" onClick={() => setMatrix((v) => !v)}>
                      {matrix ? "Hide coverage" : "Coverage"}
                    </Button>
                    <Button icon="plus" onClick={() => setEditing({ ...BLANK })}>New question</Button>
                  </>} />

      {matrix && (
        <div className="mb-5">
          <Coverage rows={all} onPick={(tag, level) => { set({ tag, level }); setMatrix(false); }} />
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[210px_1fr]">
        {/* ------------------------------------------------------- the rail -- */}
        <aside className="space-y-5 lg:sticky lg:top-[72px] lg:self-start">
          <div>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Type</p>
            <div className="space-y-0.5">
              {TYPES.map((t) => (
                <FilterRow key={t.value} label={t.label} count={counts.byType[t.value] ?? 0}
                           on={filter.type === t.value}
                           onClick={() => set({ type: filter.type === t.value ? "" : t.value })}>
                  <span className={`h-1.5 w-1.5 rounded-full ${TYPE_DOT[t.value]}`} />
                </FilterRow>
              ))}
            </div>
          </div>

          <div>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Level</p>
            <div className="space-y-0.5">
              {LEVELS.map((l) => (
                <FilterRow key={l} label={l} count={counts.byLevel[l] ?? 0}
                           on={filter.level === l}
                           onClick={() => set({ level: filter.level === l ? "" : l })} />
              ))}
            </div>
          </div>

          {tags.length > 0 && (
            <div>
              <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">Tags</p>
              <div className="flex flex-wrap gap-1">
                {tags.slice(0, 40).map((t) => (
                  <button key={t.tag}
                          onClick={() => set({ tag: filter.tag === t.tag ? "" : t.tag })}
                          className={`rounded-md px-1.5 py-0.5 text-xs ring-1 ring-inset transition ${
                            filter.tag === t.tag
                              ? "bg-accent text-ink-inverse ring-accent"
                              : "bg-surface text-ink-muted ring-line hover:bg-hover hover:text-ink"}`}>
                    {t.tag} <span className="opacity-60">{t.count}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {active && (
            <Button variant="secondary" size="sm" className="w-full"
                    onClick={() => setFilter({ tag: "", type: "", level: "", search: "" })}>
              Clear filters
            </Button>
          )}
        </aside>

        {/* ------------------------------------------------------ the table -- */}
        <Card padded={false}>
          <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
            <div className="relative min-w-[200px] max-w-sm flex-1">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint">
                <Icon name="search" className="h-4 w-4" />
              </span>
              <input className="input pl-9" placeholder="Search code, title…"
                     value={filter.search}
                     onChange={(e) => set({ search: e.target.value })}
                     onKeyDown={(e) => e.key === "Enter" && load()} />
            </div>
            <Button variant="secondary" size="sm" onClick={load}>Search</Button>
            <span className="ml-auto text-xs text-ink-muted">
              {rows?.length ?? 0} of {all.length}
            </span>
          </div>

          {!rows ? <Loading /> : rows.length === 0 ? (
            <div className="p-5">
              <EmptyState icon="bank" title="No questions match"
                          body={[filter.type && TYPES.find((t) => t.value === filter.type)?.label,
                                 filter.level, filter.tag && `tag "${filter.tag}"`,
                                 filter.search && `"${filter.search}"`]
                                 .filter(Boolean).join(" · ") || "Nothing in the bank yet."}
                          action={<Button icon="plus" onClick={() => setEditing({ ...BLANK })}>
                            New question</Button>} />
            </div>
          ) : (
            <Table head={<tr>
                     <th className="th">Question</th><th className="th">Type</th>
                     <th className="th">Tags</th><th className="th">Level</th>
                     <th className="th">Marks</th><th className="th">Used in</th>
                     <th className="th sr-only">Actions</th></tr>}>
              {rows.map((r) => {
                const used = usage[String(r.id)];
                return (
                  <Row key={r.id} onClick={() => setEditing(r)}>
                    <td className="td">
                      <p className="font-medium text-ink">{r.title}</p>
                      <p className="mt-0.5 font-mono text-xs text-ink-faint">{r.code}</p>
                    </td>
                    <td className="td">
                      <Badge tone={TYPE_TONE[r.type]}>
                        {TYPES.find((t) => t.value === r.type)?.label ?? r.type}
                      </Badge>
                      {r.type === "programming" && (
                        <p className="mt-0.5 text-2xs text-ink-faint">
                          {(r.allowed_languages ?? []).length === 0
                            ? "any language" : r.allowed_languages.join(", ")}
                        </p>
                      )}
                    </td>
                    <td className="td">
                      <div className="flex flex-wrap gap-1">
                        {(r.tags ?? []).length === 0
                          ? <span className="text-xs text-ink-faint">untagged</span>
                          : r.tags.slice(0, 3).map((t: string) => (
                              <button key={t}
                                      onClick={(e) => { e.stopPropagation(); set({ tag: t }); }}
                                      className="rounded bg-sunken px-1.5 py-0.5 text-2xs text-ink-muted
                                                 transition hover:bg-hover hover:text-ink">
                                {t}
                              </button>))}
                        {(r.tags ?? []).length > 3 &&
                          <span className="text-2xs text-ink-faint">+{r.tags.length - 3}</span>}
                      </div>
                    </td>
                    <td className="td"><LevelPill level={r.difficulty} /></td>
                    <td className="td tabular-nums">{r.marks}</td>
                    <td className="td">
                      {/* A question on a live exam is one nobody should be
                          editing, so the bank says so where the edit starts. */}
                      {!used?.exams ? <span className="text-xs text-ink-faint">—</span>
                        : used.live
                          ? <Badge tone="green" dot>live</Badge>
                          : <span className="text-[13px] text-ink-muted tabular-nums">
                              {used.exams} exam{used.exams === 1 ? "" : "s"}
                            </span>}
                    </td>
                    <td className="td whitespace-nowrap text-right">
                      <IconButton icon="copy" label="Duplicate"
                                  onClick={(e) => { e.stopPropagation(); duplicate(r); }} />
                      <IconButton icon="trash" label="Delete"
                                  className="hover:bg-danger-soft hover:text-danger"
                                  onClick={(e) => { e.stopPropagation(); remove(r); }} />
                    </td>
                  </Row>
                );
              })}
            </Table>
          )}
        </Card>
      </div>

      {editing && (
        <QuestionEditor question={editing} envs={envs} tags={tags} languages={languages}
                        onClose={() => setEditing(null)}
                        onSaved={() => { setEditing(null); refresh(); }} />
      )}
    </>
  );
}

function FilterRow({ label, count, on, onClick, children }: {
  label: string; count: number; on: boolean; onClick: () => void; children?: React.ReactNode;
}) {
  return (
    <button onClick={onClick} aria-pressed={on}
            className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px]
                        capitalize transition ${on
                          ? "bg-accent-soft font-medium text-accent-text"
                          : "text-ink-muted hover:bg-hover hover:text-ink"}`}>
      {children}
      <span className="flex-1 truncate">{label}</span>
      <span className="tabular-nums text-xs text-ink-faint">{count}</span>
    </button>
  );
}

/**
 * The bank as tag against level.
 *
 * A list of questions answers "what do I have"; this answers "what am I
 * missing", which is the question someone building next month's exam is
 * actually asking. An empty cell is the finding.
 */
function Coverage({ rows, onPick }: {
  rows: any[]; onPick: (tag: string, level: string) => void;
}) {
  const grid = useMemo(() => {
    const byTag: Record<string, Record<string, number>> = {};
    for (const r of rows) {
      for (const tag of r.tags ?? []) {
        byTag[tag] ??= {};
        byTag[tag][r.difficulty] = (byTag[tag][r.difficulty] ?? 0) + 1;
      }
    }
    return Object.entries(byTag)
      .map(([tag, levels]) => ({
        tag, levels,
        total: LEVELS.reduce((sum, l) => sum + (levels[l] ?? 0), 0),
      }))
      .sort((a, b) => b.total - a.total);
  }, [rows]);

  if (grid.length === 0) return null;

  return (
    <Card title="Bank by tag × level" subtitle="Click a cell to filter. An empty cell is a gap."
          padded={false}>
      <div className="max-h-[320px] overflow-y-auto">
        <table className="w-full">
          <thead className="sticky top-0 bg-raised">
            <tr>
              <th className="th">Tag</th>
              {LEVELS.map((l) => <th key={l} className="th text-right capitalize">{l}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {grid.map((row) => (
              <tr key={row.tag}>
                <td className="td">{row.tag}</td>
                {LEVELS.map((l) => {
                  const n = row.levels[l] ?? 0;
                  return (
                    <td key={l} className="td text-right">
                      <button onClick={() => onPick(row.tag, l)}
                              className={`min-w-[2.5rem] rounded px-2 py-0.5 tabular-nums transition
                                          hover:bg-hover ${n === 0 ? "text-danger" : "text-ink"}`}>
                        {n}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

const TYPE_DOT: Record<string, string> = {
  mcq: "bg-info", msq: "bg-accent", short: "bg-ink-faint",
  practical: "bg-warn", programming: "bg-ok",
};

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
