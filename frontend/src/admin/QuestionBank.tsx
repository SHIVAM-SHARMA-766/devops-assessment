import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { PageHeader } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Loading, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { BLANK, MODULES, QuestionEditor, TYPES } from "./QuestionEditor";

const TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

export function QuestionBank() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [envs, setEnvs] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState({ module: "", type: "", search: "" });
  const [editing, setEditing] = useState<any | null>(null);
  const toast = useToast();
  const confirm = useConfirm();

  const load = () => {
    const params = new URLSearchParams();
    if (filter.module) params.set("module", filter.module);
    if (filter.type) params.set("type", filter.type);
    if (filter.search) params.set("search", filter.search);
    api.get<any[]>(`/admin/questions?${params}`).then(setRows).catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [filter.module, filter.type]);
  useEffect(() => { api.get<any[]>("/admin/environments").then(setEnvs).catch(() => {}); }, []);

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
          <select className="input max-w-[180px]" value={filter.module}
                  onChange={(e) => setFilter({ ...filter, module: e.target.value })}>
            <option value="">All modules</option>
            {MODULES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          <select className="input max-w-[200px]" value={filter.type}
                  onChange={(e) => setFilter({ ...filter, type: e.target.value })}>
            <option value="">All types</option>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
          <Button variant="secondary" onClick={load}>Apply</Button>
          {(filter.module || filter.type || filter.search) && (
            <Button variant="ghost" onClick={() => { setFilter({ module: "", type: "", search: "" }); }}>
              Clear
            </Button>
          )}
        </div>

        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6">
            <EmptyState title="No questions match"
                        body="Create a question, or clear the filters above."
                        action={<Button onClick={() => setEditing({ ...BLANK })}>New question</Button>} />
          </div>
        ) : (
          <Table head={<tr>
                   <th className="th">Question</th><th className="th">Type</th>
                   <th className="th">Module</th><th className="th">Difficulty</th>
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
                  {r.type === "programming" && r.language && (
                    <span className="ml-1.5 text-xs text-slate-500">{r.language}</span>
                  )}
                </td>
                <td className="td">{r.module}</td>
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
        <QuestionEditor question={editing} envs={envs}
                        onClose={() => setEditing(null)}
                        onSaved={() => { setEditing(null); load(); }} />
      )}
    </>
  );
}
