import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Loading, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { BLANK, QuestionEditor, TYPES } from "./QuestionEditor";

const TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

export function QuestionBank() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [envs, setEnvs] = useState<any[]>([]);
  const [tags, setTags] = useState<{ tag: string; count: number }[]>([]);
  const [languages, setLanguages] = useState<{ key: string; label: string; starter: string }[]>([]);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState({ tag: "", type: "", search: "" });
  const [editing, setEditing] = useState<any | null>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const load = () => {
    const params = new URLSearchParams();
    if (filter.tag) params.set("tag", filter.tag);
    if (filter.type) params.set("type", filter.type);
    if (filter.search) params.set("search", filter.search);
    api.get<any[]>(`/admin/questions?${params}`).then(setRows).catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [filter.tag, filter.type]);
  useEffect(() => {
    api.get<any[]>("/admin/environments").then(setEnvs).catch(() => {});
    api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
    api.get<any[]>("/admin/languages").then(setLanguages).catch(() => {});
  }, []);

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

  if (error) return <ErrorState message={error} onRetry={load} />;

  const counts = TYPES.map((t) => ({
    ...t, count: (rows ?? []).filter((r) => r.type === t.value).length,
  }));

  return (
    <>
      <PageHeader title="Question bank"
                  subtitle="Reusable questions. One bank, any number of exams."
                  actions={<Button onClick={() => setEditing({ ...BLANK })}>New question</Button>} />

      <div className="mb-5 grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {counts.map((t) => (
          <button key={t.value} onClick={() => setFilter({ ...filter, type: filter.type === t.value ? "" : t.value })}
                  className={`card px-4 py-3 text-left transition hover:border-brand-300 ${
                    filter.type === t.value ? "border-brand-400 ring-1 ring-brand-200" : ""}`}>
            <p className="text-xs font-medium text-slate-500">{t.label}</p>
            <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{t.count}</p>
          </button>
        ))}
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap gap-3 border-b border-slate-200 p-4">
          <input className="input max-w-xs" placeholder="Search titles…" value={filter.search}
                 onChange={(e) => setFilter({ ...filter, search: e.target.value })}
                 onKeyDown={(e) => e.key === "Enter" && load()} />
          <select className="input max-w-[200px]" value={filter.type}
                  onChange={(e) => setFilter({ ...filter, type: e.target.value })}>
            <option value="">All types</option>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
          <Button variant="secondary" onClick={load}>Apply</Button>
          {(filter.tag || filter.type || filter.search) && (
            <Button variant="ghost" onClick={() => setFilter({ tag: "", type: "", search: "" })}>
              Clear
            </Button>
          )}
        </div>

        {tags.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 px-4 py-3">
            <span className="mr-1 text-xs font-medium text-slate-500">Tags</span>
            {tags.slice(0, 24).map((t) => (
              <button key={t.tag}
                      onClick={() => setFilter({ ...filter, tag: filter.tag === t.tag ? "" : t.tag })}
                      className={`rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset transition ${
                        filter.tag === t.tag
                          ? "bg-brand-600 text-white ring-brand-600"
                          : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50"}`}>
                {t.tag} <span className="opacity-60">{t.count}</span>
              </button>
            ))}
          </div>
        )}

        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6">
            <EmptyState title="No questions match"
                        body="Create a question, or clear the filters above."
                        action={<Button onClick={() => setEditing({ ...BLANK })}>New question</Button>} />
          </div>
        ) : (
          <Table head={<tr>
                   <th className="th">Question</th><th className="th">Type</th>
                   <th className="th">Tags</th><th className="th">Difficulty</th>
                   <th className="th">Marks</th><th className="th sr-only">Actions</th>
                 </tr>}>
            {rows.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="td">
                  <button onClick={() => setEditing(r)}
                          className="text-left font-medium text-slate-900 hover:text-brand-700">
                    {r.title}
                  </button>
                  <p className="mt-0.5 font-mono text-xs text-slate-400">{r.code}</p>
                </td>
                <td className="td">
                  <Badge tone={TONE[r.type]}>
                    {TYPES.find((t) => t.value === r.type)?.label ?? r.type}
                  </Badge>
                  {r.type === "programming" && (
                    <span className="ml-1.5 text-xs text-slate-500">
                      {(r.allowed_languages ?? []).length === 0
                        ? "any language"
                        : r.allowed_languages.join(", ")}
                    </span>
                  )}
                </td>
                <td className="td">
                  <div className="flex flex-wrap gap-1">
                    {(r.tags ?? []).length === 0
                      ? <span className="text-xs text-slate-300">untagged</span>
                      : r.tags.slice(0, 3).map((t: string) => (
                          <button key={t} onClick={() => setFilter({ ...filter, tag: t })}
                                  className="rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-600 hover:bg-slate-200">
                            {t}
                          </button>))}
                    {(r.tags ?? []).length > 3 &&
                      <span className="text-xs text-slate-400">+{r.tags.length - 3}</span>}
                  </div>
                </td>
                <td className="td capitalize text-slate-500">{r.difficulty}</td>
                <td className="td tabular-nums">{r.marks}</td>
                <td className="td whitespace-nowrap text-right">
                  <Button variant="ghost" size="sm" onClick={() => setEditing(r)}>Edit</Button>
                  <Button variant="ghost" size="sm" onClick={() => duplicate(r)}>Duplicate</Button>
                  <Button variant="ghost" size="sm" className="text-rose-600"
                          onClick={() => remove(r)}>Delete</Button>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </Card>

      {editing && (
        <QuestionEditor question={editing} envs={envs} tags={tags} languages={languages}
                        onClose={() => setEditing(null)}
                        onSaved={() => {
                          setEditing(null); load();
                          api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
                        }} />
      )}
    </>
  );
}
