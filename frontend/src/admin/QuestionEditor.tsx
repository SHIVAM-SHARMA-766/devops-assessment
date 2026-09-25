import { useMemo, useState } from "react";
import { api } from "../lib/api";
import { Badge, Button, Card, Field } from "../components/ui";
import { PageHeader } from "../components/Layout";
import { QuestionPreview } from "./QuestionPreview";
import { Markdown } from "../components/Markdown";
import { TagInput } from "../components/TagInput";
import { useToast } from "../lib/toast";

export const TYPES = [
  { value: "mcq", label: "Multiple choice", blurb: "One correct option.",
    detail: "Auto-graded on an exact option match.", tone: "blue" as const,
    icon: "M9 12l2 2 4-4M21 12a9 9 0 11-18 0 9 9 0 0118 0z" },
  { value: "msq", label: "Multiple select", blurb: "Several correct options.",
    detail: "All-or-nothing, or partial credit.", tone: "indigo" as const,
    icon: "M9 11l3 3L22 4M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11" },
  { value: "short", label: "Short answer", blurb: "A word or a command.",
    detail: "The only type queued for human review.", tone: "slate" as const,
    icon: "M4 7h16M4 12h10M4 17h7" },
  // Authoring a lab is a bigger job than authoring a question: machines,
  // internet allow-lists, setup scripts, per-candidate secrets and grading
  // checks. Until that exists, labs are built by hand and the type is shown
  // here so the plan is visible, not so it can be half-used.
  { value: "practical", label: "Practical lab", blurb: "A real Linux terminal.",
    detail: "Built for you on request — self-service authoring is coming.",
    tone: "amber" as const, soon: true,
    icon: "M4 17l6-6-6-6M12 19h8" },
  { value: "programming", label: "Programming", blurb: "Code run against tests.",
    detail: "Python, JavaScript, Java or Bash.", tone: "green" as const,
    icon: "M16 18l6-6-6-6M8 6l-6 6 6 6" },
];

/**
 * What a lab can run on, now and later.
 *
 * Only the first is real: one throwaway Linux container per candidate, on an
 * isolated network. The rest are named because they are the plan — a Windows
 * host needs licensing, a cluster per candidate needs a cluster per candidate,
 * and an AWS sandbox needs an account to burn. None of that is free, so none
 * of it is offered yet.
 */
export const ENVIRONMENT_KINDS = [
  { name: "Linux container", available: true,
    blurb: "One throwaway container per candidate, no internet. Web terminal." },
  { name: "Docker host", available: false,
    blurb: "Ubuntu with Docker and Compose, for container tasks." },
  { name: "Multi-machine network", available: false,
    blurb: "Two to five machines on one private subnet." },
  { name: "Kubernetes cluster", available: false,
    blurb: "A control plane and workers, with kubectl." },
  { name: "Windows Server", available: false,
    blurb: "AD, IIS and PowerShell over a browser RDP session." },
  { name: "Cloud sandbox account", available: false,
    blurb: "An isolated cloud account, wiped after the exam." },
];

export const BLANK = {
  code: "", type: "", difficulty: "basic", title: "", body_md: "", hint: "",
  marks: 2, negative_marks: 0, tags: [] as string[], accepted_answers: [] as string[],
  case_sensitive: false, msq_scoring: "all_or_nothing", environment_id: null as number | null,
  per_candidate_flag: true, static_answer: null as string | null,
  allowed_languages: [] as string[], starters: {} as Record<string, string>,
  reference_solution: "",
  time_limit_seconds: 10,
  options: [{ text: "", is_correct: true }, { text: "", is_correct: false },
            { text: "", is_correct: false }, { text: "", is_correct: false }],
  test_cases: [
    { name: "Example 1", stdin: "", expected_stdout: "", is_hidden: false, weight: 1 },
    { name: "Example 2", stdin: "", expected_stdout: "", is_hidden: false, weight: 1 },
    { name: "Hidden 1", stdin: "", expected_stdout: "", is_hidden: true, weight: 1 },
  ],
};

/** Everything that would be rejected by the API, checked before we send it. */
function problems(form: any): string[] {
  const out: string[] = [];
  if (!form.code.trim()) out.push("A code is required.");
  if (form.title.trim().length < 3) out.push("Give the question a title.");

  if (form.type === "mcq" || form.type === "msq") {
    const filled = form.options.filter((o: any) => o.text.trim());
    if (filled.length < 2) out.push("Write at least two options.");
    const correct = filled.filter((o: any) => o.is_correct);
    if (correct.length === 0) out.push("Mark which option is correct.");
    if (form.type === "mcq" && correct.length > 1)
      out.push("A multiple-choice question can only have one correct option.");
  }
  if (form.type === "short" && form.accepted_answers.length === 0)
    out.push("List at least one accepted answer.");
  if (form.type === "practical" && !form.environment_id)
    out.push("Choose the environment the candidate gets a shell in.");
  if (form.type === "practical" && !form.per_candidate_flag && !form.static_answer?.trim())
    out.push("Set a fixed answer, or switch on per-candidate flags.");
  if (form.type === "programming") {
    const cases = form.test_cases.filter((t: any) => t.expected_stdout.trim());
    if (cases.length === 0) out.push("Add at least one test case with an expected output.");
    if (!cases.some((t: any) => !t.is_hidden))
      out.push("Leave at least one test visible so candidates can check their work.");
  }
  return out;
}

export function QuestionEditor({ question, envs, tags = [], languages = [], onClose, onSaved }: {
  question: any; envs: any[]; tags?: { tag: string; count: number }[];
  languages?: { key: string; label: string; starter: string }[];
  onClose: () => void; onSaved: () => void;
}) {
  const isNew = !question?.id;
  const [form, setForm] = useState<any>(() => ({
    ...BLANK, ...question,
    type: question?.type ?? "",
    tags: question?.tags ?? [],
    hint: question?.hint ?? "",
    options: question?.options?.length
      ? question.options.map((o: any) => ({ text: o.text, is_correct: o.is_correct }))
      : BLANK.options,
    test_cases: question?.test_cases?.length ? question.test_cases : BLANK.test_cases,
    accepted_answers: question?.accepted_answers ?? [],
    allowed_languages: question?.allowed_languages ?? [],
    starters: question?.starters ?? {},
  }));
  const [starterFor, setStarterFor] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  const set = (patch: any) => setForm((f: any) => ({ ...f, ...patch }));
  const issues = useMemo(() => (form.type ? problems(form) : []), [form]);
  const chosen = TYPES.find((t) => t.value === form.type);

  const pickType = (value: string) => {
    // Sensible defaults per type, so a new question is usable immediately.
    const defaults: Record<string, any> = {
      mcq: { marks: 2, negative_marks: 0.5 },
      msq: { marks: 3, msq_scoring: "partial", negative_marks: 0 },
      short: { marks: 2, negative_marks: 0 },
      practical: { marks: 10, negative_marks: 0, environment_id: envs[0]?.id ?? null },
      programming: { marks: 10, negative_marks: 0, time_limit_seconds: 10 },
    };
    set({ type: value, ...defaults[value] });
  };

  const save = async () => {
    if (issues.length) { setError(issues[0]); return; }
    setBusy(true); setError("");
    const body = { ...form };
    body.options = ["mcq", "msq"].includes(body.type)
      ? body.options.filter((o: any) => o.text.trim()) : [];
    body.test_cases = body.type === "programming"
      ? body.test_cases.filter((t: any) => t.expected_stdout.trim()) : [];
    if (body.type !== "short") body.accepted_answers = [];
    if (body.type !== "practical") body.environment_id = null;
    if (body.type !== "programming") { body.allowed_languages = []; body.starters = {}; }
    if (!body.hint?.trim()) body.hint = null;

    try {
      if (isNew) await api.post("/admin/questions", body);
      else await api.put(`/admin/questions/${question.id}`, body);
      toast.success(isNew ? "Question created" : "Question updated");
      onSaved();
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  // ------------------------------------------------------- type chooser ---
  if (!form.type) {
    return (
      <>
        <PageHeader title="What kind of question?"
                    subtitle="The type decides how the question is graded, so it is chosen first and only the fields that type needs are shown afterwards."
                    actions={<Button variant="secondary" onClick={onClose}>Cancel</Button>} />
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {TYPES.map((t) => {
            const soon = (t as any).soon;
            return (
              <button key={t.value} disabled={soon}
                      onClick={() => !soon && pickType(t.value)}
                      title={soon ? "Ask for a lab to be built for this exam" : undefined}
                      className={`group flex items-start gap-3 rounded-xl border p-4 text-left transition
                                  ${soon
                                    ? "cursor-not-allowed border-dashed border-line bg-raised opacity-70"
                                    : "border-line hover:border-brand-400 hover:bg-brand-50/40"}`}>
                <span className={`mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-lg
                                  ${soon ? "bg-sunken text-ink-faint"
                                         : "bg-sunken text-ink-muted group-hover:bg-brand-100 group-hover:text-brand-700"}`}>
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.7}
                       strokeLinecap="round" strokeLinejoin="round" className="h-5 w-5">
                    <path d={t.icon} />
                  </svg>
                </span>
                <span className="min-w-0">
                  <span className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-ink">{t.label}</span>
                    {soon && (
                      <span className="rounded bg-warn-soft px-1.5 py-0.5 text-2xs font-medium text-warn">
                        Coming soon
                      </span>
                    )}
                  </span>
                  <span className="block text-sm text-ink-muted">{t.blurb}</span>
                  <span className="mt-1 block text-xs text-ink-faint">{t.detail}</span>
                </span>
              </button>
            );
          })}
        </div>
      </>
    );
  }

  const setOption = (i: number, patch: any) =>
    set({ options: form.options.map((o: any, x: number) => x === i ? { ...o, ...patch } : o) });
  const setCase = (i: number, patch: any) =>
    set({ test_cases: form.test_cases.map((t: any, x: number) => x === i ? { ...t, ...patch } : t) });

  return (
    <>
      <PageHeader
        title={isNew ? `New ${chosen?.label.toLowerCase()} question` : form.title || form.code}
        subtitle={isNew ? undefined : form.code}
        meta={<Badge tone={chosen?.tone ?? "slate"}>{chosen?.label}</Badge>}
        actions={<>
          {isNew && <Button variant="ghost" onClick={() => set({ type: "" })}>← Change type</Button>}
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={busy} disabled={issues.length > 0}>
            {isNew ? "Create question" : "Save changes"}
          </Button>
        </>} />

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_420px]">
      <div className="space-y-6">
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}

        {/* ------------------------------------------------- basics ------ */}
        <Section title="Basics">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Question code" hint="Unique, e.g. lin-mcq-01">
              <input className="input font-mono" value={form.code}
                     onChange={(e) => set({ code: e.target.value })} />
            </Field>
            <Field label="Level" >
              <select className="input" value={form.difficulty}
                      onChange={(e) => set({ difficulty: e.target.value })}>
                <option value="basic">Basic</option>
                <option value="medium">Medium</option>
                <option value="advanced">Advanced</option>
              </select>
            </Field>
          </div>
          <Field label="Tags"
                 hint="How the bank is organised and filtered. Pick from what is already in use where you can.">
            <TagInput value={form.tags} onChange={(t) => set({ tags: t })} suggestions={tags} />
          </Field>
          <Field label="Title" hint="What the candidate sees on the question card.">
            <input className="input" value={form.title}
                   onChange={(e) => set({ title: e.target.value })}
                   placeholder="Current working directory" />
          </Field>
        </Section>

        {/* -------------------------------------------------- content ---- */}
        <Section title="Question text">
          <textarea className="input min-h-[170px] font-mono text-[13px]" value={form.body_md}
                    onChange={(e) => set({ body_md: e.target.value })}
                    placeholder={"Set the scene, then ask the question.\n\n" +
                                 "**bold**  `inline code`  # heading  - bullet\n\n" +
                                 "```\n$ ls -l /srv\n```"} />
          <Field label="Hint (optional)"
                 hint="Hidden until the candidate asks. The request is recorded against their attempt.">
            <input className="input" value={form.hint}
                   onChange={(e) => set({ hint: e.target.value })} />
          </Field>
        </Section>

        {/* ---------------------------------------------- type specific -- */}
        {(form.type === "mcq" || form.type === "msq") && (
          <Section title="Options"
                   aside={<span className="text-xs text-ink-muted">
                     {form.type === "mcq" ? "Tick the one correct option"
                                          : "Tick every correct option"}
                   </span>}>
            {form.type === "msq" && (
              <Field label="Scoring">
                <select className="input max-w-xs" value={form.msq_scoring}
                        onChange={(e) => set({ msq_scoring: e.target.value })}>
                  <option value="all_or_nothing">All or nothing</option>
                  <option value="partial">Partial credit (wrong picks cancel right ones)</option>
                </select>
              </Field>
            )}
            <div className="space-y-2">
              {form.options.map((o: any, i: number) => (
                <div key={i} className="flex items-center gap-3">
                  <input type={form.type === "mcq" ? "radio" : "checkbox"}
                         name="correct-option" checked={o.is_correct}
                         className="h-4 w-4 shrink-0 accent-brand-600"
                         onChange={() => form.type === "mcq"
                           ? set({ options: form.options.map((x: any, k: number) =>
                               ({ ...x, is_correct: k === i })) })
                           : setOption(i, { is_correct: !o.is_correct })} />
                  <input className="input" placeholder={`Option ${i + 1}`} value={o.text}
                         onChange={(e) => setOption(i, { text: e.target.value })} />
                  <button type="button" aria-label="Remove option"
                          className="shrink-0 rounded p-1.5 text-ink-faint hover:bg-danger-soft hover:text-danger"
                          onClick={() => set({ options: form.options.filter((_: any, k: number) => k !== i) })}>✕</button>
                </div>
              ))}
            </div>
            <Button variant="secondary" size="sm"
                    onClick={() => set({ options: [...form.options, { text: "", is_correct: false }] })}>
              Add option
            </Button>
            <p className="hint">Blank options are dropped. Option order is shuffled per candidate.</p>
          </Section>
        )}

        {form.type === "short" && (
          <Section title="Accepted answers">
            <Field label="One per line"
                   hint="Whitespace is collapsed and case ignored unless you say otherwise. Add every reasonable phrasing.">
              <textarea className="input min-h-[100px] font-mono text-[13px]"
                        value={form.accepted_answers.join("\n")}
                        onChange={(e) => set({ accepted_answers:
                          e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) })}
                        placeholder={"git checkout -b\ngit switch -c"} />
            </Field>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" className="h-4 w-4 accent-brand-600" checked={form.case_sensitive}
                     onChange={(e) => set({ case_sensitive: e.target.checked })} />
              Case sensitive
            </label>
            <p className="rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800">
              Short answers are the only type sent for human review. Anything that does not
              match exactly lands in the review queue for a person to judge.
            </p>
          </Section>
        )}

        {form.type === "practical" && (
          <Section title="Lab environment">
            {/* The machine kinds a lab will eventually be able to ask for.
                Listed, not offered: each one is a different runtime to build
                and pay for, and naming them is how the plan stays visible
                instead of living in someone's head. */}
            <div>
              <p className="label">Machine</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {ENVIRONMENT_KINDS.map((kind) => (
                  <div key={kind.name}
                       className={`rounded-lg border p-3 ${kind.available
                         ? "border-line bg-surface" : "border-dashed border-line bg-raised opacity-70"}`}>
                    <p className="flex items-center gap-2 text-sm font-medium text-ink">
                      {kind.name}
                      {!kind.available && (
                        <span className="rounded bg-warn-soft px-1.5 py-0.5 text-2xs font-medium text-warn">
                          Coming soon
                        </span>
                      )}
                    </p>
                    <p className="mt-0.5 text-xs text-ink-muted">{kind.blurb}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Environment" hint="The image the candidate gets a shell in.">
                <select className="input" value={form.environment_id ?? ""}
                        onChange={(e) => set({ environment_id: e.target.value ? Number(e.target.value) : null })}>
                  <option value="">Choose an environment…</option>
                  {envs.map((en) => <option key={en.id} value={en.id}>{en.name} — {en.image}</option>)}
                </select>
              </Field>
              <Field label="Answer">
                <label className="flex items-center gap-2 pt-2 text-sm">
                  <input type="checkbox" className="h-4 w-4 accent-brand-600"
                         checked={form.per_candidate_flag}
                         onChange={(e) => set({ per_candidate_flag: e.target.checked })} />
                  Unique flag per candidate
                </label>
                {!form.per_candidate_flag && (
                  <input className="input mt-2 font-mono" placeholder="Fixed expected answer"
                         value={form.static_answer ?? ""}
                         onChange={(e) => set({ static_answer: e.target.value })} />
                )}
                <p className="hint">
                  A unique flag makes a shared answer worthless and identifies who leaked it.
                </p>
              </Field>
            </div>
            <p className="rounded-lg bg-warn-soft px-3 py-2 text-xs text-warn">
              The environment's setup script plants <code>$EXAM_FLAG</code>. Build the image and
              make sure the worker host can see it before using this question in a live exam.
            </p>
          </Section>
        )}

        {form.type === "programming" && (
          <Section title="Code and tests">
            <Field label="Languages a candidate may answer in"
                   hint="Tests compare what the program prints, so the same question works in any of them. Leave all ticked unless the question is genuinely about one language.">
              <div className="flex flex-wrap gap-2">
                {languages.map((l) => {
                  const all = form.allowed_languages.length === 0;
                  const on = all || form.allowed_languages.includes(l.key);
                  return (
                    <button key={l.key} type="button"
                            onClick={() => {
                              // An empty list means "all", so the first click
                              // has to materialise the full set before removing.
                              const current = all ? languages.map((x) => x.key)
                                                  : [...form.allowed_languages];
                              const next = current.includes(l.key)
                                ? current.filter((k) => k !== l.key)
                                : [...current, l.key];
                              set({ allowed_languages:
                                next.length === languages.length ? [] : next });
                            }}
                            className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition ${
                              on ? "border-brand-400 bg-brand-50 text-brand-700"
                                 : "border-line-strong bg-surface text-ink-muted hover:bg-hover"}`}>
                      {on ? "✓ " : ""}{l.label}
                    </button>
                  );
                })}
              </div>
              {form.allowed_languages.length === 0 && (
                <p className="mt-2 text-xs text-ok">
                  Every language, including any added to the platform later.
                </p>
              )}
              {form.allowed_languages.length > 0 &&
               form.allowed_languages.length < languages.length && (
                <p className="mt-2 text-xs text-warn">
                  Candidates who do not know {form.allowed_languages.length === 1
                    ? "this language" : "one of these"} cannot answer this question.
                </p>
              )}
            </Field>

            <Field label="Time limit per test (seconds)"
                   hint="Compiled languages get extra time for compilation automatically.">
              <input className="input max-w-[160px]" type="number" min={1} max={60}
                     value={form.time_limit_seconds ?? 10}
                     onChange={(e) => set({ time_limit_seconds: Number(e.target.value) })} />
            </Field>

            <div className="rounded-lg border border-line p-3">
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <p className="text-sm font-medium text-ink">Starter code</p>
                <span className="text-xs text-ink-muted">
                  optional — each language already has a sensible default
                </span>
              </div>
              <div className="mb-2 flex flex-wrap gap-1">
                {languages
                  .filter((l) => form.allowed_languages.length === 0 ||
                                 form.allowed_languages.includes(l.key))
                  .map((l) => (
                    <button key={l.key} type="button"
                            onClick={() => setStarterFor(starterFor === l.key ? "" : l.key)}
                            className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                              starterFor === l.key ? "bg-accent text-ink-inverse"
                                                   : "bg-sunken text-ink-muted"}`}>
                      {l.label}
                      {form.starters[l.key]?.trim() && <span className="ml-1 text-ok">•</span>}
                    </button>
                  ))}
              </div>
              {starterFor && (
                <textarea className="input min-h-[120px] font-mono text-[13px]"
                          placeholder={languages.find((l) => l.key === starterFor)?.starter}
                          value={form.starters[starterFor] ?? ""}
                          onChange={(e) => set({
                            starters: { ...form.starters, [starterFor]: e.target.value } })} />
              )}
            </div>

            <div>
              <div className="mb-2 flex items-center justify-between">
                <p className="text-sm font-medium text-ink">Test cases</p>
                <Button variant="secondary" size="sm"
                        onClick={() => set({ test_cases: [...form.test_cases, {
                          name: `Hidden ${form.test_cases.length}`, stdin: "",
                          expected_stdout: "", is_hidden: true, weight: 1 }] })}>
                  Add test
                </Button>
              </div>
              <div className="space-y-3">
                {form.test_cases.map((t: any, i: number) => (
                  <div key={i} className={`rounded-lg border p-3 ${
                    t.is_hidden ? "border-line bg-raised" : "border-ok/30 bg-ok-soft/40"}`}>
                    <div className="mb-2 flex flex-wrap items-center gap-3">
                      <input className="input max-w-[170px]" placeholder="Name" value={t.name}
                             onChange={(e) => setCase(i, { name: e.target.value })} />
                      <label className="flex items-center gap-1.5 text-xs text-ink-muted">
                        <input type="checkbox" className="h-3.5 w-3.5 accent-brand-600"
                               checked={!t.is_hidden}
                               onChange={(e) => setCase(i, { is_hidden: !e.target.checked })} />
                        Visible to candidate
                      </label>
                      <button type="button" aria-label="Remove test"
                              className="ml-auto rounded p-1 text-ink-faint hover:bg-danger-soft hover:text-danger"
                              onClick={() => set({ test_cases: form.test_cases.filter((_: any, k: number) => k !== i) })}>✕</button>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-2">
                      <textarea className="input font-mono text-xs" placeholder="Input (stdin)"
                                value={t.stdin} onChange={(e) => setCase(i, { stdin: e.target.value })} />
                      <textarea className="input font-mono text-xs" placeholder="Expected output"
                                value={t.expected_stdout}
                                onChange={(e) => setCase(i, { expected_stdout: e.target.value })} />
                    </div>
                  </div>
                ))}
              </div>
              <p className="hint">
                Visible tests appear as worked examples the candidate can run themselves.
                Hidden tests only run when the exam is submitted. Trailing whitespace is ignored
                when comparing output.
              </p>
            </div>
          </Section>
        )}

        {/* -------------------------------------------------- scoring ---- */}
        <Section title="Scoring">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Marks">
              <input className="input" type="number" min={0.5} step={0.5} value={form.marks}
                     onChange={(e) => set({ marks: Number(e.target.value) })} />
            </Field>
            <Field label="Negative marks" hint="0 for no penalty.">
              <input className="input" type="number" min={0} step={0.25} value={form.negative_marks}
                     onChange={(e) => set({ negative_marks: Number(e.target.value) })} />
            </Field>
            <Field label="Time limit" hint="Seconds, programming only.">
              <input className="input" type="number" min={1} max={60} disabled={form.type !== "programming"}
                     value={form.time_limit_seconds ?? 10}
                     onChange={(e) => set({ time_limit_seconds: Number(e.target.value) })} />
            </Field>
          </div>
        </Section>

        {issues.length > 0 && (
          <div className="rounded-lg border border-warn/30 bg-warn-soft p-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-warn">
              Before you can save
            </p>
            <ul className="mt-1.5 space-y-1 text-sm text-warn">
              {issues.map((p) => <li key={p}>• {p}</li>)}
            </ul>
          </div>
        )}

        <div className="sticky bottom-0 -mx-1 flex items-center justify-end gap-2 border-t
                        border-line bg-app/90 px-1 py-3 backdrop-blur">
          {issues.length > 0 && (
            <p className="mr-auto text-xs text-warn">{issues[0]}</p>
          )}
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button onClick={save} loading={busy} disabled={issues.length > 0}>
            {isNew ? "Create question" : "Save changes"}
          </Button>
        </div>
      </div>

      {/* The question as the candidate meets it, updating as it is written.
          Authoring a question and seeing it are otherwise separate acts, and
          the gap is where "which of the follwing" survives to exam day. */}
      <aside className="xl:sticky xl:top-[72px]">
        <Card title="As the candidate sees it"
              subtitle="Live, and in their layout." padded={false}>
          <div className="bg-app p-4">
            <QuestionPreview form={form} />
          </div>
        </Card>
      </aside>
      </div>
    </>
  );
}

function Section({ title, aside, children }: {
  title: string; aside?: React.ReactNode; children: React.ReactNode;
}) {
  return (
    <section>
      <div className="mb-3 flex items-center justify-between border-b border-line pb-2">
        <h4 className="text-sm font-semibold text-ink">{title}</h4>
        {aside}
      </div>
      <div className="space-y-4">{children}</div>
    </section>
  );
}
