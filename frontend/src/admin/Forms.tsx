import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { PageHeader, useCrumb } from "../components/Layout";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Icon, IconButton, Loading, Row, Table, useConfirm } from "../components/ui";
import { useToast } from "../lib/toast";
import { useUnsavedGuard } from "../lib/unsaved";
import { useLive } from "../lib/live";
import { when } from "../lib/format";
import { FormFields } from "../components/FormFields";

export const FIELD_TYPES = [
  { value: "text", label: "Short text", blurb: "A name, a roll number." },
  { value: "textarea", label: "Long text", blurb: "An address, a note." },
  { value: "email", label: "Email", blurb: "A second address." },
  { value: "phone", label: "Phone", blurb: "A number to call." },
  { value: "number", label: "Number", blurb: "A percentage, a count." },
  { value: "date", label: "Date", blurb: "Date of birth." },
  { value: "select", label: "Choice", blurb: "One of a fixed list." },
  { value: "checkbox", label: "Tick box", blurb: "A consent, an agreement." },
  { value: "file", label: "Document", blurb: "CV, marksheet, ID. PDF or image." },
];

const BLANK_FIELD = { key: "", label: "", help_text: "", type: "text",
                      required: false, options: [] as string[] };

/* ------------------------------------------------------------------ list -- */
export function FormList() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const nav = useNavigate();

  const load = () => api.get<any[]>("/admin/forms").then(setRows).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  useLive(load, 30000);

  if (error) return <ErrorState message={error} onRetry={load} />;

  return (
    <>
      <PageHeader title="Registration forms"
                  subtitle="What an exam asks for beyond a name and an email. Attach one to an exam, or none."
                  actions={<Button icon="plus" onClick={() => nav("/admin/forms/new")}>New form</Button>} />
      <Card padded={false}>
        {!rows ? <Loading /> : rows.length === 0 ? (
          <div className="p-5">
            <EmptyState icon="exams" title="No forms yet"
                        body="An exam with no form asks only for a name, an email and a phone number. A campus drive usually wants more."
                        action={<Button icon="plus" onClick={() => nav("/admin/forms/new")}>New form</Button>} />
          </div>
        ) : (
          <Table head={<tr><th className="th">Form</th><th className="th">Fields</th>
                          <th className="th">Documents</th><th className="th">Created</th></tr>}>
            {rows.map((f) => (
              <Row key={f.id} onClick={() => nav(`/admin/forms/${f.id}`)}>
                <td className="td">
                  <p className="font-medium text-ink">{f.name}</p>
                  {f.description && <p className="mt-0.5 text-xs text-ink-muted">{f.description}</p>}
                </td>
                <td className="td tabular-nums">{f.fields.length}</td>
                <td className="td">
                  {f.fields.some((x: any) => x.type === "file")
                    ? <Badge tone="indigo">asks for files</Badge>
                    : <span className="text-xs text-ink-faint">—</span>}
                </td>
                <td className="td td-muted">{when(f.created_at)}</td>
              </Row>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

/* --------------------------------------------------------------- builder -- */
export function FormBuilder() {
  const { formId } = useParams();
  const isNew = !formId;
  const nav = useNavigate();
  const toast = useToast();
  const confirm = useConfirm();

  const [form, setForm] = useState<any>(
    isNew ? { name: "", description: "", is_active: true, fields: [{ ...BLANK_FIELD }] } : null);
  const [usage, setUsage] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    if (isNew) return;
    api.get<any>(`/admin/forms/${formId}`).then(setForm).catch((e) => setError(e.message));
    api.get<any>(`/admin/forms/${formId}/usage`).then(setUsage).catch(() => {});
  }, [formId]);

  useCrumb({ [formId ?? ""]: form?.name });
  useUnsavedGuard(dirty);

  if (error && !form) return <ErrorState message={error} />;
  if (!form) return <Loading label="Loading the form" />;

  const set = (patch: any) => { setDirty(true); setForm((f: any) => ({ ...f, ...patch })); };
  const setField = (i: number, patch: any) =>
    set({ fields: form.fields.map((f: any, x: number) => (x === i ? { ...f, ...patch } : f)) });
  const move = (i: number, by: number) => {
    const next = [...form.fields];
    const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    set({ fields: next });
  };

  const save = async () => {
    setBusy(true); setError("");
    try {
      const body = { ...form, fields: form.fields.map(({ id, position, ...f }: any) => f) };
      const saved = isNew
        ? await api.post<any>("/admin/forms", body)
        : await api.put<any>(`/admin/forms/${formId}`, body);
      toast.success(isNew ? "Form created" : "Form saved");
      setDirty(false);
      nav(`/admin/forms/${saved.id}`);
      setForm(saved);
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  const leave = async () => {
    if (dirty && !(await confirm({
      title: "Discard this form?",
      body: "You have changes that haven't been saved yet. Leaving this page loses them.",
      confirmLabel: "Discard", danger: true,
    }))) return;
    nav("/admin/forms");
  };

  const remove = async () => {
    const ok = await confirm({
      title: `Delete "${form.name}"?`,
      body: usage?.submissions
        ? `${usage.submissions} candidate(s) have filled this form. Their answers stay on their registration, but the form itself goes.`
        : "No exam uses this form.",
      confirmLabel: "Delete form", danger: true,
    });
    if (!ok) return;
    try { await api.del(`/admin/forms/${formId}`); toast.success("Form deleted"); nav("/admin/forms"); }
    catch (e: any) { toast.error(e.message); }
  };

  return (
    <>
      <PageHeader title={isNew ? "New registration form" : form.name}
                  subtitle={usage?.exams?.length
                    ? `Used by ${usage.exams.map((e: any) => e.title).join(", ")}`
                    : "Not attached to any exam yet."}
                  actions={<>
                    {!isNew && <IconButton icon="trash" label="Delete form" onClick={remove}
                                           className="hover:bg-danger-soft hover:text-danger" />}
                    <Button variant="secondary" onClick={leave}>Cancel</Button>
                    <Button onClick={save} loading={busy}>{isNew ? "Create form" : "Save form"}</Button>
                  </>} />

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
        <div className="space-y-5">
          {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}

          <Card title="About this form">
            <Field label="Name" hint="Only admins see this.">
              <input className="input" value={form.name}
                     onChange={(e) => set({ name: e.target.value })}
                     placeholder="Campus drive 2026" />
            </Field>
            <Field label="Description" hint="Shown to the candidate above the questions.">
              <textarea className="input min-h-[70px]" value={form.description}
                        onChange={(e) => set({ description: e.target.value })}
                        placeholder="We need these details before the interview." />
            </Field>
          </Card>

          <Card title="Questions"
                subtitle="Asked at registration. A required question blocks registration until it is answered."
                padded={false}
                actions={<Button size="sm" icon="plus"
                                 onClick={() => set({ fields: [...form.fields, { ...BLANK_FIELD }] })}>
                           Add question</Button>}>
            <div className="divide-y divide-line">
              {form.fields.map((field: any, i: number) => (
                <div key={i} className="space-y-3 p-4">
                  <div className="flex items-start gap-2">
                    <div className="flex flex-col pt-1">
                      <button onClick={() => move(i, -1)} disabled={i === 0}
                              aria-label="Move up"
                              className="text-ink-faint hover:text-ink disabled:opacity-30">
                        <Icon name="chevron" className="h-3.5 w-3.5 -rotate-90" />
                      </button>
                      <button onClick={() => move(i, 1)} disabled={i === form.fields.length - 1}
                              aria-label="Move down"
                              className="text-ink-faint hover:text-ink disabled:opacity-30">
                        <Icon name="chevron" className="h-3.5 w-3.5 rotate-90" />
                      </button>
                    </div>

                    <div className="grid flex-1 gap-3 sm:grid-cols-[1fr_180px]">
                      <Field label={`Question ${i + 1}`}>
                        <input className="input" value={field.label}
                               onChange={(e) => setField(i, { label: e.target.value })}
                               placeholder="Roll number" />
                      </Field>
                      <Field label="Type">
                        <select className="input" value={field.type}
                                onChange={(e) => setField(i, { type: e.target.value })}>
                          {FIELD_TYPES.map((t) => (
                            <option key={t.value} value={t.value}>{t.label}</option>
                          ))}
                        </select>
                      </Field>
                    </div>

                    <IconButton icon="trash" label="Remove question"
                                className="mt-6 hover:bg-danger-soft hover:text-danger"
                                onClick={() => set({ fields: form.fields.filter((_: any, x: number) => x !== i) })} />
                  </div>

                  <div className="ml-6 grid gap-3 sm:grid-cols-2">
                    <Field label="Help text (optional)">
                      <input className="input" value={field.help_text}
                             onChange={(e) => setField(i, { help_text: e.target.value })}
                             placeholder="As printed on your ID card." />
                    </Field>
                    <label className="flex items-center gap-2 pt-7 text-sm text-ink">
                      <input type="checkbox" className="h-4 w-4 accent-accent" checked={field.required}
                             onChange={(e) => setField(i, { required: e.target.checked })} />
                      Required
                    </label>
                  </div>

                  {field.type === "select" && (
                    <div className="ml-6">
                      <Field label="Options" hint="One per line. At least two.">
                        <textarea className="input min-h-[80px]"
                                  value={(field.options ?? []).join("\n")}
                                  onChange={(e) => setField(i, { options: e.target.value.split("\n") })}
                                  placeholder={"2025\n2026\n2027"} />
                      </Field>
                    </div>
                  )}

                  {field.type === "file" && (
                    <p className="ml-6 text-xs text-ink-muted">
                      PDF, PNG, JPEG or WebP, up to 8 MB. The file is stored away from the
                      application and only an admin can open it.
                    </p>
                  )}
                </div>
              ))}
            </div>
          </Card>
        </div>

        {/* The candidate's side of the same form, so it is written once and
            checked in the place it will actually be read. */}
        <aside className="xl:sticky xl:top-[72px]">
          <Card title="As the candidate sees it" subtitle="Live, and in their layout." padded={false}>
            <div className="bg-app p-4">
              <div className="pointer-events-none select-none rounded-xl border border-line bg-surface p-4">
                {form.description && (
                  <p className="mb-3 text-sm text-ink-muted">{form.description}</p>
                )}
                <FormFields fields={form.fields.filter((f: any) => f.label.trim())}
                            values={{}} onChange={() => {}} preview />
                {form.fields.every((f: any) => !f.label.trim()) && (
                  <p className="text-sm text-ink-faint">Nothing to ask yet.</p>
                )}
              </div>
            </div>
          </Card>
        </aside>
      </div>
    </>
  );
}
