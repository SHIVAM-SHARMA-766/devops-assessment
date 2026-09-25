import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Icon, IconButton, Loading, Row, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { BLANK, QuestionEditor, TYPES } from "./QuestionEditor";

const TYPE_TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

export function QuestionBank() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [envs, setEnvs] = useState<any[]>([]);
  const [tags, setTags] = useState<{ tag: string; count: number }[]>([]);
  const [languages, setLanguages] = useState<{ key: string; label: string; starter: string }[]>([]);
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState({
    tag: params.get("tag") ?? "", type: "", level: "", search: "",
  });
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
  useEffect(() => {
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

  const remove = async (row: any) => {
    const ok = await confirm({
      title: "Delete this question?",
      body: `"${row.title}" will be removed from the bank, and from any exam using it.`,
      confirmLabel: "Delete", danger: true,
    });
    if (!ok) return;
    try { await api.del(`/admin/questions/${row.id}`); toast.success("Question deleted"); load(); }
    catch (e: any) { toast.error(e.message); }
  };

  const duplicate = (row: any) =>
    setEditing({ ...row, id: undefined, code: `${row.code}-copy`, title: `${row.title} (copy)` });

  const refreshTags = () => api.get<any[]>("/admin/tags").then(setTags).catch(() => {});

  if (error) return <ErrorState message={error} onRetry={load} />;

  const active = filter.tag || filter.type || filter.level || filter.search;
  const counts = TYPES.map((t) => ({
    ...t, count: (rows ?? []).filter((r) => r.type === t.value).length,
  }));

  return (
    <>
      <PageHeader title="Question bank"
                  subtitle="Reusable questions, organised by tag. One bank, any number of exams."
                  actions={<Button icon="plus" onClick={() => setEditing({ ...BLANK })}>
                    New question</Button>} />

      {/* Type chips double as filters, so the summary is not dead weight. */}
      <div className="mb-4 flex flex-wrap gap-2">
        {counts.map((t) => (
          <button key={t.value}
                  onClick={() => setFilter({ ...filter, type: filter.type === t.value ? "" : t.value })}
                  className={`flex items-center gap-2 rounded-lg border px-3 py-1.5 text-[13px]
                              transition ${filter.type === t.value
                                ? "border-accent bg-accent-soft text-accent-text"
                                : "border-line bg-surface text-ink-muted hover:bg-hover"}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${TYPE_DOT[t.value]}`} />
            {t.label}
            <span className="tabular-nums font-medium">{t.count}</span>
          </button>
        ))}
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
          <div className="relative min-w-[200px] flex-1 max-w-xs">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint">
              <Icon name="search" className="h-4 w-4" />
            </span>
            <input className="input pl-9" placeholder="Search title or code"
                   value={filter.search}
                   onChange={(e) => setFilter({ ...filter, search: e.target.value })}
                   onKeyDown={(e) => e.key === "Enter" && load()} />
          </div>
          <select className="input max-w-[150px]" value={filter.level}
                  onChange={(e) => setFilter({ ...filter, level: e.target.value })}>
            <option value="">All levels</option>
            <option value="basic">Basic</option>
            <option value="medium">Medium</option>
            <option value="advanced">Advanced</option>
          </select>
          <Button variant="secondary" size="sm" onClick={load}>Apply</Button>
          {active && (
            <Button variant="ghost" size="sm"
                    onClick={() => setFilter({ tag: "", type: "", level: "", search: "" })}>
              Clear
            </Button>
          )}
          <span className="ml-auto text-xs text-ink-muted">
            {rows?.length ?? 0} question{rows?.length === 1 ? "" : "s"}
          </span>
        </div>

        {tags.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-line px-3 py-2.5">
            <span className="mr-1 text-2xs font-semibold uppercase tracking-wider text-ink-faint">
              Tags
            </span>
            {tags.slice(0, 26).map((t) => (
              <button key={t.tag}
                      onClick={() => setFilter({ ...filter, tag: filter.tag === t.tag ? "" : t.tag })}
                      className={`rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset transition ${
                        filter.tag === t.tag
                          ? "bg-accent text-ink-inverse ring-accent"
                          : "bg-surface text-ink-muted ring-line hover:bg-hover hover:text-ink"}`}>
                {t.tag} <span className="opacity-60">{t.count}</span>
              </button>
            ))}
          </div>
        )}

        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-5">
            <EmptyState icon="bank" title="No questions match"
                        body="Create a question, or clear the filters above."
                        action={<Button icon="plus" onClick={() => setEditing({ ...BLANK })}>
                          New question</Button>} />
          </div>
        ) : (
          <Table head={<tr>
                   <th className="th">Question</th><th className="th">Type</th>
                   <th className="th">Tags</th><th className="th">Level</th>
                   <th className="th">Marks</th><th className="th sr-only">Actions</th></tr>}>
            {rows.map((r) => (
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
                                  onClick={(e) => { e.stopPropagation(); setFilter({ ...filter, tag: t }); }}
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
        )}
      </Card>

      {editing && (
        <QuestionEditor question={editing} envs={envs} tags={tags} languages={languages}
                        onClose={() => setEditing(null)}
                        onSaved={() => { setEditing(null); load(); refreshTags(); }} />
      )}
    </>
  );
}

const TYPE_DOT: Record<string, string> = {
  mcq: "bg-info", msq: "bg-accent", short: "bg-ink-faint",
  practical: "bg-warn", programming: "bg-ok",
};

/** Level as a graded pill: three of these in a column read as a scale. */
function LevelPill({ level }: { level: string }) {
  const tone: Record<string, any> = { basic: "green", medium: "amber", advanced: "red" };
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
