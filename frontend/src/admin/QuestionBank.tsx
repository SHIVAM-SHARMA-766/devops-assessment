import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, Modal, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";

const MODULES = ["Linux", "Networking", "Git", "Scripting", "CI/CD", "Docker", "Cloud", "Security"];
const TYPES = [
  { value: "mcq", label: "Multiple choice (one answer)" },
  { value: "msq", label: "Multiple select (several answers)" },
  { value: "short", label: "Short answer" },
  { value: "practical", label: "Practical — Linux terminal" },
  { value: "programming", label: "Programming — code + tests" },
];
const TONE: Record<string, any> = {
  mcq: "blue", msq: "indigo", short: "slate", practical: "amber", programming: "green",
};

const BLANK = {
  code: "", type: "mcq", module: "Linux", difficulty: "easy", title: "", body_md: "", hint: "",
  marks: 1, negative_marks: 0, tags: [] as string[], accepted_answers: [] as string[],
  case_sensitive: false, msq_scoring: "all_or_nothing", environment_id: null as number | null,
  per_candidate_flag: true, static_answer: null as string | null,
  language: "python", starter_code: "", reference_solution: "",
  options: [{ text: "", is_correct: true }, { text: "", is_correct: false }],
  test_cases: [{ name: "Sample", stdin: "", expected_stdout: "", is_hidden: false, weight: 1 }],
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
      body: `"${row.title}" will be removed from the bank. Exams already using it lose the question.`,
      confirmLabel: "Delete", danger: true,
    });
    if (!ok) return;
    try { await api.del(`/admin/questions/${row.id}`); toast.success("Question deleted"); load(); }
    catch (e: any) { toast.error(e.message); }
  };

  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Question bank</h1>
          <p className="mt-1 text-sm text-slate-500">Reusable questions across every exam.</p>
        </div>
        <Button onClick={() => setEditing({ ...BLANK })}>New question</Button>
      </div>

      <Card padded={false}>
        <div className="flex flex-wrap gap-3 border-b border-slate-200 p-4">
          <input className="input max-w-xs" placeholder="Search titles…"
                 value={filter.search}
                 onChange={(e) => setFilter({ ...filter, search: e.target.value })}
                 onKeyDown={(e) => e.key === "Enter" && load()} />
          <select className="input max-w-[180px]" value={filter.module}
                  onChange={(e) => setFilter({ ...filter, module: e.target.value })}>
            <option value="">All modules</option>
            {MODULES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
          <select className="input max-w-[220px]" value={filter.type}
                  onChange={(e) => setFilter({ ...filter, type: e.target.value })}>
            <option value="">All types</option>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
          <Button variant="secondary" onClick={load}>Apply</Button>
        </div>

        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-6">
            <EmptyState title="No questions yet"
                        body="Create your first question to start building the bank."
                        action={<Button onClick={() => setEditing({ ...BLANK })}>New question</Button>} />
          </div>
        ) : (
          <Table head={<tr><th className="th">Code</th><th className="th">Title</th><th className="th">Type</th>
                          <th className="th">Module</th><th className="th">Difficulty</th>
                          <th className="th">Marks</th><th className="th sr-only">Actions</th></tr>}>
            {rows.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50">
                <td className="td font-mono text-xs text-slate-500">{r.code}</td>
                <td className="td font-medium text-slate-900">{r.title}</td>
                <td className="td"><Badge tone={TONE[r.type]}>{r.type}</Badge></td>
                <td className="td">{r.module}</td>
                <td className="td capitalize">{r.difficulty}</td>
                <td className="td tabular-nums">{r.marks}</td>
                <td className="td text-right">
                  <Button variant="ghost" size="sm" onClick={() => setEditing(r)}>Edit</Button>
                  <Button variant="ghost" size="sm" className="text-rose-600" onClick={() => remove(r)}>Delete</Button>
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
    </div>
  );
}

function QuestionEditor({ question, envs, onClose, onSaved }: {
  question: any; envs: any[]; onClose: () => void; onSaved: () => void;
}) {
  const [form, setForm] = useState<any>(() => ({
    ...BLANK, ...question,
    tags: question.tags ?? [],
    options: question.options?.length ? question.options.map((o: any) => ({ text: o.text, is_correct: o.is_correct })) : BLANK.options,
    test_cases: question.test_cases?.length ? question.test_cases : BLANK.test_cases,
    accepted_answers: question.accepted_answers ?? [],
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const isNew = !question.id;
  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));

  const save = async () => {
    setBusy(true); setError("");
    const body = { ...form };
    if (!["mcq", "msq"].includes(body.type)) body.options = [];
    if (body.type !== "programming") body.test_cases = [];
    if (body.type !== "short") body.accepted_answers = [];
    if (body.type !== "practical") body.environment_id = null;
    try {
      if (isNew) await api.post("/admin/questions", body);
      else await api.put(`/admin/questions/${question.id}`, body);
      toast.success(isNew ? "Question created" : "Question updated");
      onSaved();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  const setOption = (i: number, patch: any) =>
    set({ options: form.options.map((o: any, idx: number) => idx === i ? { ...o, ...patch } : o) });
  const pickCorrect = (i: number) =>
    set({ options: form.options.map((o: any, idx: number) => ({ ...o, is_correct: idx === i })) });

  return (
    <Modal open onClose={onClose} wide title={isNew ? "New question" : `Edit ${form.code}`}
           footer={<>
             <Button variant="secondary" onClick={onClose}>Cancel</Button>
             <Button onClick={save} loading={busy}>{isNew ? "Create question" : "Save changes"}</Button>
           </>}>
      <div className="space-y-5">
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Code" hint="Unique identifier, e.g. lin-mcq-01">
            <input className="input font-mono" value={form.code} onChange={(e) => set({ code: e.target.value })} />
          </Field>
          <Field label="Type">
            <select className="input" value={form.type} onChange={(e) => set({ type: e.target.value })}>
              {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </select>
          </Field>
        </div>

        <Field label="Title"><input className="input" value={form.title}
               onChange={(e) => set({ title: e.target.value })} placeholder="Short, readable question name" /></Field>

        <Field label="Question text"
               hint="Markdown: **bold**, `code`, ``` fenced blocks ```, - lists, 1. numbered, # headings.">
          <textarea className="input min-h-[150px] font-mono text-[13px]" value={form.body_md}
                    onChange={(e) => set({ body_md: e.target.value })}
                    placeholder={"Describe the task in full.\n\nUse a fenced block for commands:\n\n```\nfind / -name '*.conf'\n```"} />
        </Field>

        <Field label="Hint (optional)"
               hint="Hidden until the candidate asks for it, and the request is recorded against their attempt.">
          <textarea className="input min-h-[60px]" value={form.hint ?? ""}
                    onChange={(e) => set({ hint: e.target.value })} />
        </Field>

        <div className="grid gap-4 sm:grid-cols-4">
          <Field label="Module">
            <select className="input" value={form.module} onChange={(e) => set({ module: e.target.value })}>
              {MODULES.map((m) => <option key={m}>{m}</option>)}
            </select>
          </Field>
          <Field label="Difficulty">
            <select className="input" value={form.difficulty} onChange={(e) => set({ difficulty: e.target.value })}>
              <option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
            </select>
          </Field>
          <Field label="Marks">
            <input className="input" type="number" min={0.5} step={0.5} value={form.marks}
                   onChange={(e) => set({ marks: Number(e.target.value) })} />
          </Field>
          <Field label="Negative marks">
            <input className="input" type="number" min={0} step={0.25} value={form.negative_marks}
                   onChange={(e) => set({ negative_marks: Number(e.target.value) })} />
          </Field>
        </div>

        {(form.type === "mcq" || form.type === "msq") && (
          <div className="rounded-lg border border-slate-200 p-4">
            <div className="mb-3 flex items-center justify-between">
              <h4 className="text-sm font-semibold">Options</h4>
              <Button variant="secondary" size="sm"
                      onClick={() => set({ options: [...form.options, { text: "", is_correct: false }] })}>
                Add option
              </Button>
            </div>
            {form.type === "msq" && (
              <Field label="Scoring">
                <select className="input max-w-xs" value={form.msq_scoring}
                        onChange={(e) => set({ msq_scoring: e.target.value })}>
                  <option value="all_or_nothing">All or nothing</option>
                  <option value="partial">Partial credit</option>
                </select>
              </Field>
            )}
            <div className="mt-3 space-y-2">
              {form.options.map((o: any, i: number) => (
                <div key={i} className="flex items-center gap-3">
                  <input type={form.type === "mcq" ? "radio" : "checkbox"} name="correct"
                         checked={o.is_correct} className="h-4 w-4 accent-brand-600"
                         onChange={() => form.type === "mcq" ? pickCorrect(i) : setOption(i, { is_correct: !o.is_correct })} />
                  <input className="input" placeholder={`Option ${i + 1}`} value={o.text}
                         onChange={(e) => setOption(i, { text: e.target.value })} />
                  <Button variant="ghost" size="sm" className="text-rose-600"
                          onClick={() => set({ options: form.options.filter((_: any, x: number) => x !== i) })}>✕</Button>
                </div>
              ))}
            </div>
            <p className="hint">Tick the correct option{form.type === "msq" ? "s" : ""}. Options are shuffled per candidate.</p>
          </div>
        )}

        {form.type === "short" && (
          <Field label="Accepted answers" hint="One per line. Whitespace and case are normalised.">
            <textarea className="input min-h-[90px] font-mono"
                      value={(form.accepted_answers ?? []).join("\n")}
                      onChange={(e) => set({ accepted_answers: e.target.value.split("\n").filter(Boolean) })} />
          </Field>
        )}

        {form.type === "practical" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Environment" hint="The container image the candidate gets a shell in.">
              <select className="input" value={form.environment_id ?? ""}
                      onChange={(e) => set({ environment_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">Select an environment…</option>
                {envs.map((en) => <option key={en.id} value={en.id}>{en.name} ({en.image})</option>)}
              </select>
            </Field>
            <Field label="Answer" hint="Per-candidate flags make a shared answer worthless.">
              <label className="flex items-center gap-2 pt-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={form.per_candidate_flag}
                       onChange={(e) => set({ per_candidate_flag: e.target.checked })} />
                Unique flag per candidate
              </label>
              {!form.per_candidate_flag && (
                <input className="input mt-2 font-mono" placeholder="Fixed expected answer"
                       value={form.static_answer ?? ""} onChange={(e) => set({ static_answer: e.target.value })} />
              )}
            </Field>
          </div>
        )}

        {form.type === "programming" && (
          <div className="space-y-4 rounded-lg border border-slate-200 p-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Language">
                <select className="input" value={form.language} onChange={(e) => set({ language: e.target.value })}>
                  <option value="python">Python</option><option value="bash">Bash</option>
                </select>
              </Field>
              <Field label="Time limit (seconds)" hint="Per test case.">
                <input className="input" type="number" min={1} max={60}
                       value={form.time_limit_seconds ?? 10}
                       onChange={(e) => set({ time_limit_seconds: Number(e.target.value) })} />
              </Field>
            </div>
            <Field label="Starter code">
              <textarea className="input min-h-[80px] font-mono text-xs" value={form.starter_code ?? ""}
                        onChange={(e) => set({ starter_code: e.target.value })} />
            </Field>
            <div>
              <div className="mb-2 flex items-center justify-between">
                <h4 className="text-sm font-semibold">Test cases</h4>
                <Button variant="secondary" size="sm"
                        onClick={() => set({ test_cases: [...form.test_cases,
                          { name: `Test ${form.test_cases.length + 1}`, stdin: "", expected_stdout: "", is_hidden: true, weight: 1 }] })}>
                  Add test
                </Button>
              </div>
              <div className="space-y-3">
                {form.test_cases.map((t: any, i: number) => (
                  <div key={i} className="rounded-lg border border-slate-200 p-3">
                    <div className="mb-2 flex items-center gap-3">
                      <input className="input max-w-[160px]" placeholder="Name" value={t.name}
                             onChange={(e) => set({ test_cases: form.test_cases.map((x: any, k: number) => k === i ? { ...x, name: e.target.value } : x) })} />
                      <label className="flex items-center gap-1.5 text-xs text-slate-600">
                        <input type="checkbox" className="h-3.5 w-3.5 accent-brand-600" checked={t.is_hidden}
                               onChange={(e) => set({ test_cases: form.test_cases.map((x: any, k: number) => k === i ? { ...x, is_hidden: e.target.checked } : x) })} />
                        Hidden
                      </label>
                      <Button variant="ghost" size="sm" className="ml-auto text-rose-600"
                              onClick={() => set({ test_cases: form.test_cases.filter((_: any, k: number) => k !== i) })}>✕</Button>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <textarea className="input font-mono text-xs" placeholder="stdin" value={t.stdin}
                                onChange={(e) => set({ test_cases: form.test_cases.map((x: any, k: number) => k === i ? { ...x, stdin: e.target.value } : x) })} />
                      <textarea className="input font-mono text-xs" placeholder="expected stdout" value={t.expected_stdout}
                                onChange={(e) => set({ test_cases: form.test_cases.map((x: any, k: number) => k === i ? { ...x, expected_stdout: e.target.value } : x) })} />
                    </div>
                  </div>
                ))}
              </div>
              <p className="hint">Visible tests are shown to the candidate when they press Run. Hidden tests only run on submit.</p>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
