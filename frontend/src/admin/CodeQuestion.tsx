import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { Button, Field, IconButton } from "../components/ui";

/** Seconds a test may take before the multiplier for its language. */
export const TIME_LIMITS = [0.5, 1, 1.5, 2, 3, 5];
export const MEMORY_LIMITS = [64, 128, 256, 512];
export const MULTIPLIERS = [1, 1.5, 2, 3, 5];

export const COMPARE_MODES = [
  { value: "trim", label: "Ignore trailing spaces and newlines",
    blurb: "The usual choice: a missing newline is not a wrong answer." },
  { value: "exact", label: "Exact match",
    blurb: "Every byte, including spacing. For questions about formatting." },
  { value: "tokens", label: "Token by token",
    blurb: "Whitespace between values does not matter at all." },
  { value: "numeric", label: "Numbers within 1e-6",
    blurb: "For answers that are computed, where the last digit is luck." },
  { value: "checker", label: "Custom checker script",
    blurb: "When more than one output is correct, and only code can say which." },
];

const CHECKER_EXAMPLE =
  "import sys\n" +
  "inp, exp, got = (open(p).read() for p in sys.argv[1:4])\n" +
  "sys.exit(0 if exp.split() == got.split() else 1)\n";

export function limitFor(form: any, key: string): number {
  const base = (form.time_limit_ms ?? 1000) / 1000;
  const multiplier = Number(form.language_multipliers?.[key] ?? 1) || 1;
  return base * multiplier;
}

/** Whether the languages, the tests and the reference solution hang together. */
export function codeProblems(form: any, languages: { key: string }[]): string[] {
  const out: string[] = [];
  if (!(form.body_md ?? "").trim()) out.push("Write the task.");
  if (!(form.input_format ?? "").trim()) out.push("Say what arrives on stdin.");
  if (!(form.output_format ?? "").trim()) out.push("Say what the program should print.");

  const on = allowed(form, languages);
  if (on.length === 0) out.push("Allow at least one language.");

  const tests = form.test_cases ?? [];
  if (!tests.some((t: any) => !t.is_hidden))
    out.push("Leave at least one test visible as a worked example.");
  const hidden = tests.filter((t: any) => t.is_hidden);
  if (hidden.length === 0) out.push("Add at least one hidden test to score on.");
  else if (!hidden.some((t: any) => Number(t.weight) > 0))
    out.push("Hidden tests must carry some weight between them.");
  if (tests.some((t: any) => !(t.expected_stdout ?? "").trim()))
    out.push("Every test needs an expected output.");
  if (form.compare_mode === "checker" && !(form.checker_code ?? "").trim())
    out.push("Write the checker script, or choose another way to compare.");
  return out;
}

/** The languages this question allows: an empty list means every one. */
export function allowed(form: any, languages: { key: string }[]): string[] {
  const keys = languages.map((l) => l.key);
  return form.allowed_languages?.length ? form.allowed_languages.filter((k: string) => keys.includes(k))
                                        : keys;
}

type Verify = {
  status: string; passed?: number; total?: number; language?: string;
  tests?: any[]; error?: string | null;
};

/**
 * Everything a programming question needs beyond the shared basics.
 *
 * The section is arranged in the order the question gets written: what the
 * candidate must do, what they may write it in, what it will be run against,
 * and finally the author's own solution — which exists to prove the three
 * above agree with each other before anybody sits the paper.
 */
export function CodeQuestion({ form, set, languages, questionId, saved }: {
  form: any; set: (patch: any) => void;
  languages: { key: string; label: string; starter: string }[];
  questionId?: number; saved: boolean;
}) {
  const [starterFor, setStarterFor] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const [verify, setVerify] = useState<Verify | null>(null);
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const poll = useRef<number>();

  useEffect(() => () => window.clearTimeout(poll.current), []);

  const on = allowed(form, languages);
  const tests = form.test_cases ?? [];
  const samples = tests.filter((t: any) => !t.is_hidden);
  const hidden = tests.filter((t: any) => t.is_hidden);
  const weightSum = hidden.reduce((a: number, t: any) => a + (Number(t.weight) || 0), 0);

  const setCase = (i: number, patch: any) =>
    set({ test_cases: tests.map((t: any, x: number) => (x === i ? { ...t, ...patch } : t)) });

  const toggleLanguage = (key: string) => {
    const next = on.includes(key) ? on.filter((k: string) => k !== key) : [...on, key];
    // An empty list means "every language, including ones added later", so the
    // full set is stored as empty rather than as today's names.
    const stored = next.length === languages.length ? [] : next;
    // Keep the reference solution's language inside the allowed set. The picker
    // only lists allowed languages, so dropping the one the reference is written
    // in would leave the select showing a different language than it holds, and
    // the reference would still be verified — and the question saved — against a
    // language no candidate is allowed to use. An empty `next` means every
    // language is allowed again, so the reference is fine either way.
    const effective = next.length ? next : languages.map((l) => l.key);
    const patch: any = { allowed_languages: stored };
    if (form.reference_language && !effective.includes(form.reference_language))
      patch.reference_language = effective[0] ?? "";
    set(patch);
  };

  const setMultiplier = (key: string, value: number) => {
    const next = { ...(form.language_multipliers ?? {}) };
    if (value === 1) delete next[key]; else next[key] = value;
    set({ language_multipliers: next });
  };

  // Results are keyed by the test's name, because that is all the worker sends
  // back and a saved question's ids are not what this form is holding.
  const resultFor = (test: any) =>
    (verify?.tests ?? []).find((r: any) => r.name === test.name);

  const run = async () => {
    setRunError(""); setRunning(true); setVerify(null);
    try {
      const { job_id } = await api.post<{ job_id: number }>(
        `/admin/questions/${questionId}/verify`);
      const tick = async () => {
        const state = await api.get<Verify>(`/admin/questions/verify/${job_id}`);
        if (state.status === "done" || state.status === "failed") {
          setVerify(state); setRunning(false);
          return;
        }
        poll.current = window.setTimeout(tick, 900);
      };
      poll.current = window.setTimeout(tick, 900);
    } catch (e: any) {
      setRunError(e.message); setRunning(false);
    }
  };

  const fillOutputs = () => {
    let filled = 0;
    set({
      test_cases: tests.map((t: any) => {
        const r = resultFor(t);
        if (!(t.expected_stdout ?? "").trim() && r?.actual?.trim()) {
          filled += 1;
          return { ...t, expected_stdout: r.actual.trim() };
        }
        return t;
      }),
    });
    if (!filled) setRunError("Every test with a result already has an expected output.");
  };

  const allPass = verify?.status === "done" && verify.passed === verify.total;
  const detail = selected !== null ? tests[selected] : null;
  const detailResult = detail ? resultFor(detail) : null;

  return (
    <div className="space-y-6">
      {/* ------------------------------------------------ statement ------ */}
      <section id="sec-statement">
        <SectionHead title="Problem statement"
                     note="Markdown. The visible tests are shown under it as worked examples." />
        <Field label="Task" hint="What to do, not how. The title above is only for the bank.">
          <textarea className="input min-h-[140px] font-mono text-[13px]" value={form.body_md}
                    onChange={(e) => set({ body_md: e.target.value })}
                    placeholder="You are given lines from an access log. Print how many distinct IP addresses appear." />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Input format" hint="What arrives on stdin, line by line.">
            <textarea className="input min-h-[80px] font-mono text-[13px]"
                      value={form.input_format ?? ""}
                      onChange={(e) => set({ input_format: e.target.value })}
                      placeholder={"First line: N\nNext N lines: IP METHOD PATH STATUS"} />
          </Field>
          <Field label="Output format" hint="Exactly what the program should print.">
            <textarea className="input min-h-[80px] font-mono text-[13px]"
                      value={form.output_format ?? ""}
                      onChange={(e) => set({ output_format: e.target.value })}
                      placeholder="A single integer: the number of distinct IP addresses." />
          </Field>
        </div>
        <Field label="Constraints (optional)"
               hint="The sizes that decide whether a naive solution is good enough.">
          <input className="input font-mono text-[13px]" value={form.constraints ?? ""}
                 onChange={(e) => set({ constraints: e.target.value })}
                 placeholder="1 ≤ N ≤ 100,000 · each line ≤ 200 characters" />
        </Field>
      </section>

      {/* ------------------------------------------------ languages ------ */}
      <section id="sec-langs">
        <SectionHead title="Languages and limits"
                     note="A slower runtime gets a multiplier, so the limit stays about the solution." />
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Base time limit" hint="Per test, for a 1× language.">
            <select className="input" value={(form.time_limit_ms ?? 1000) / 1000}
                    onChange={(e) => set({ time_limit_ms: Number(e.target.value) * 1000 })}>
              {TIME_LIMITS.map((s) => <option key={s} value={s}>{s} s</option>)}
            </select>
          </Field>
          <Field label="Memory limit" hint="Per run, for every language.">
            <select className="input" value={form.memory_mb ?? 256}
                    onChange={(e) => set({ memory_mb: Number(e.target.value) })}>
              {MEMORY_LIMITS.map((m) => <option key={m} value={m}>{m} MB</option>)}
            </select>
          </Field>
          <Field label="Marking" hint="How the passed tests turn into marks.">
            <select className="input" value={form.partial_scoring ? "partial" : "all"}
                    onChange={(e) => set({ partial_scoring: e.target.value === "partial" })}>
              <option value="partial">Partial: by weight of passed tests</option>
              <option value="all">All or nothing</option>
            </select>
          </Field>
        </div>

        <div className="mt-4 overflow-hidden rounded-lg border border-line">
          <table className="w-full text-sm">
            <thead><tr className="bg-raised">
              <th className="th">Language</th>
              <th className="th w-[120px]">Multiplier</th>
              <th className="th w-[90px] text-right">Time limit</th>
              <th className="th w-[100px] text-right">Starter</th>
            </tr></thead>
            <tbody className="divide-y divide-line">
              {languages.map((l) => {
                const enabled = on.includes(l.key);
                const hasStarter = !!form.starters?.[l.key]?.trim();
                return (
                  <tr key={l.key} className={enabled ? "" : "opacity-55"}>
                    <td className="td">
                      <label className="flex items-center gap-2">
                        <input type="checkbox" className="h-4 w-4 accent-accent" checked={enabled}
                               onChange={() => toggleLanguage(l.key)} />
                        <span className="font-medium text-ink">{l.label}</span>
                      </label>
                    </td>
                    <td className="td">
                      <select className="input h-8 py-0 text-[13px]" disabled={!enabled}
                              value={Number(form.language_multipliers?.[l.key] ?? 1)}
                              onChange={(e) => setMultiplier(l.key, Number(e.target.value))}>
                        {MULTIPLIERS.map((m) => <option key={m} value={m}>{m}×</option>)}
                      </select>
                    </td>
                    <td className="td text-right tabular-nums text-ink-muted">
                      {enabled ? `${limitFor(form, l.key).toFixed(1)} s` : "—"}
                    </td>
                    <td className="td text-right text-xs text-ink-muted">
                      {!enabled ? "—" : hasStarter ? "Custom" : "Default"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {form.allowed_languages?.length === 0 ? (
          <p className="mt-2 text-xs text-ok">
            Every language, including any added to the platform later. Tests compare what the
            program prints, so the same question works in any of them.
          </p>
        ) : (
          <p className="mt-2 text-xs text-warn">
            Candidates who do not know {on.length === 1 ? "this language" : "one of these"}{" "}
            cannot answer this question.
          </p>
        )}

        <div className="mt-4 rounded-lg border border-line p-3">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <p className="text-sm font-medium text-ink">Starter code</p>
            <span className="text-xs text-ink-muted">
              optional — each language already has a sensible default
            </span>
          </div>
          <div className="mb-2 flex flex-wrap gap-1">
            {languages.filter((l) => on.includes(l.key)).map((l) => (
              <button key={l.key} type="button"
                      onClick={() => setStarterFor(starterFor === l.key ? "" : l.key)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                        starterFor === l.key ? "bg-accent text-ink-inverse"
                                             : "bg-sunken text-ink-muted"}`}>
                {l.label}
                {form.starters?.[l.key]?.trim() && <span className="ml-1 text-ok">•</span>}
              </button>
            ))}
          </div>
          {starterFor && (
            <textarea className="input min-h-[120px] font-mono text-[13px]"
                      placeholder={languages.find((l) => l.key === starterFor)?.starter}
                      value={form.starters?.[starterFor] ?? ""}
                      onChange={(e) => set({
                        starters: { ...(form.starters ?? {}), [starterFor]: e.target.value } })} />
          )}
        </div>
      </section>

      {/* ---------------------------------------------- output check ----- */}
      <section id="sec-compare">
        <SectionHead title="Output check" note="How a run's output is compared with the expected one." />
        <div className="grid gap-2 sm:grid-cols-2">
          {COMPARE_MODES.map((mode) => (
            <button key={mode.value} type="button"
                    onClick={() => set({ compare_mode: mode.value })}
                    className={`rounded-lg border p-3 text-left transition ${
                      form.compare_mode === mode.value
                        ? "border-accent bg-accent-soft" : "border-line hover:bg-hover"}`}>
              <span className="block text-sm font-medium text-ink">{mode.label}</span>
              <span className="block text-xs text-ink-muted">{mode.blurb}</span>
            </button>
          ))}
        </div>
        {form.compare_mode === "checker" && (
          <Field label="Checker (Python)"
                 hint="Gets the input, expected and candidate output paths. Exit 0 means correct. It runs in the same sandbox as candidate code.">
            <textarea className="input mt-2 min-h-[130px] font-mono text-[13px]"
                      value={form.checker_code ?? ""} placeholder={CHECKER_EXAMPLE}
                      onChange={(e) => set({ checker_code: e.target.value })} />
          </Field>
        )}
      </section>

      {/* ---------------------------------------------------- tests ------ */}
      <section id="sec-tests">
        <SectionHead
          title="Test cases"
          note={`${samples.length} sample · ${hidden.length} hidden · hidden weights ${weightSum}%`} />
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm"
                  onClick={() => {
                    set({ test_cases: [...tests, {
                      name: `Hidden ${hidden.length + 1}`, stdin: "", expected_stdout: "",
                      is_hidden: true, weight: 0 }] });
                    setSelected(tests.length);
                  }}>
            Add test
          </Button>
          <Button variant="ghost" size="sm" disabled={!verify?.tests?.length}
                  onClick={fillOutputs}>
            Fill empty outputs from the last run
          </Button>
          {weightSum !== 100 && hidden.length > 0 && (
            <span className="text-xs text-warn">
              Hidden weights add to {weightSum}%. They are shares, so 100 is the readable total.
            </span>
          )}
        </div>

        <div className="overflow-hidden rounded-lg border border-line">
          <table className="w-full text-sm">
            <thead><tr className="bg-raised">
              <th className="th w-[52px]">#</th>
              <th className="th">Name</th>
              <th className="th w-[110px]">Visibility</th>
              <th className="th w-[80px] text-right">Weight</th>
              <th className="th">Input</th>
              <th className="th w-[150px]">Last run</th>
              <th className="th w-[44px]" />
            </tr></thead>
            <tbody className="divide-y divide-line">
              {tests.map((t: any, i: number) => {
                const r = resultFor(t);
                return (
                  <tr key={i}
                      onClick={() => setSelected(selected === i ? null : i)}
                      className={`cursor-pointer ${selected === i ? "bg-accent-soft" : "hover:bg-hover"}`}>
                    <td className="td font-mono text-xs text-ink-faint">
                      t{String(i + 1).padStart(2, "0")}
                    </td>
                    <td className="td text-ink">{t.name || "Untitled"}</td>
                    <td className="td">
                      <span className={`rounded px-1.5 py-0.5 text-2xs font-medium ${
                        t.is_hidden ? "bg-sunken text-ink-muted" : "bg-ok-soft text-ok"}`}>
                        {t.is_hidden ? "Hidden" : "Sample"}
                      </span>
                    </td>
                    <td className="td text-right tabular-nums text-ink-muted">
                      {t.is_hidden ? `${Number(t.weight) || 0}%` : "—"}
                    </td>
                    <td className="td truncate font-mono text-xs text-ink-muted">
                      {(t.stdin || "").split("\n").slice(0, 2).join(" ⏎ ") || "(empty)"}
                    </td>
                    <td className={`td text-xs ${!r ? "text-ink-faint"
                                   : r.passed ? "text-ok" : "text-danger"}`}>
                      {!r ? "Not run"
                        : r.passed ? `Pass · ${r.duration_ms} ms`
                        : r.timed_out ? "Too slow" : "Wrong expected output"}
                    </td>
                    <td className="td">
                      <IconButton icon="close" label="Remove test"
                                  onClick={(e: any) => {
                                    e.stopPropagation();
                                    set({ test_cases: tests.filter((_: any, k: number) => k !== i) });
                                    setSelected(null);
                                  }} />
                    </td>
                  </tr>
                );
              })}
              {tests.length === 0 && (
                <tr><td className="td text-ink-muted" colSpan={7}>No tests yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>

        {detail && selected !== null && (
          <div className="mt-3 rounded-lg border border-line bg-raised p-3">
            <div className="mb-3 grid gap-3 sm:grid-cols-3">
              <Field label="Name">
                <input className="input" value={detail.name}
                       onChange={(e) => setCase(selected, { name: e.target.value })} />
              </Field>
              <Field label="Visibility">
                <select className="input" value={detail.is_hidden ? "hidden" : "sample"}
                        onChange={(e) => setCase(selected, {
                          is_hidden: e.target.value === "hidden",
                          weight: e.target.value === "hidden" ? (Number(detail.weight) || 10) : 0 })}>
                  <option value="sample">Sample (shown in the statement)</option>
                  <option value="hidden">Hidden (used for scoring)</option>
                </select>
              </Field>
              <Field label="Weight %" hint={detail.is_hidden ? undefined : "Samples do not score."}>
                <input className="input" type="number" min={0} max={100}
                       disabled={!detail.is_hidden} value={Number(detail.weight) || 0}
                       onChange={(e) => setCase(selected, { weight: Number(e.target.value) })} />
              </Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Input (stdin)">
                <textarea className="input min-h-[110px] font-mono text-xs" value={detail.stdin}
                          onChange={(e) => setCase(selected, { stdin: e.target.value })} />
              </Field>
              <Field label="Expected output (stdout)">
                <textarea className="input min-h-[110px] font-mono text-xs"
                          value={detail.expected_stdout}
                          onChange={(e) => setCase(selected, { expected_stdout: e.target.value })} />
              </Field>
            </div>
            {detailResult && !detailResult.passed && (
              <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
                <span>
                  {detailResult.timed_out
                    ? `The reference took longer than the limit for ${verify?.language}.`
                    : `Expected ${JSON.stringify(detail.expected_stdout.trim())}, the reference prints ${JSON.stringify((detailResult.actual ?? "").trim())}. One of them is wrong.`}
                </span>
                {!detailResult.timed_out && detailResult.actual?.trim() && (
                  <Button variant="ghost" size="sm"
                          onClick={() => setCase(selected, {
                            expected_stdout: detailResult.actual.trim() })}>
                    Use the reference output
                  </Button>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      {/* ------------------------------------------------ reference ------ */}
      <section id="sec-ref">
        <SectionHead title="Reference solution"
                     note="A known-good solution. Run it before the question goes into the bank." />
        <div className="grid gap-4 sm:grid-cols-[200px_minmax(0,1fr)] sm:items-end">
          <Field label="Written in">
            <select className="input" value={form.reference_language ?? on[0] ?? ""}
                    onChange={(e) => set({ reference_language: e.target.value })}>
              {languages.filter((l) => on.includes(l.key)).map((l) => (
                <option key={l.key} value={l.key}>{l.label}</option>
              ))}
            </select>
          </Field>
          <p className="text-xs text-ink-muted">
            Limit for this language:{" "}
            {limitFor(form, form.reference_language ?? on[0] ?? "").toFixed(1)} s
          </p>
        </div>
        <textarea className="input mt-3 min-h-[160px] font-mono text-[13px]"
                  value={form.reference_solution ?? ""}
                  onChange={(e) => set({ reference_solution: e.target.value })}
                  placeholder="The solution you would accept full marks for." />

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button variant="secondary" size="sm" loading={running}
                  disabled={!saved || !questionId || !(form.reference_solution ?? "").trim()}
                  onClick={run}>
            {verify ? "Run again" : "Run against all tests"}
          </Button>
          {!saved && (
            <span className="text-xs text-ink-muted">
              Save the question first — the tests run against the saved copy.
            </span>
          )}
          {runError && <span className="text-xs text-warn">{runError}</span>}
        </div>

        {verify && (
          <div className={`mt-3 rounded-lg border p-3 ${
            verify.status === "failed" ? "border-danger/30 bg-danger-soft"
              : allPass ? "border-ok/30 bg-ok-soft" : "border-warn/30 bg-warn-soft"}`}>
            <p className={`text-sm font-medium ${
              verify.status === "failed" ? "text-danger" : allPass ? "text-ok" : "text-warn"}`}>
              {verify.status === "failed" ? `The run failed: ${verify.error}`
                : allPass ? `All ${verify.total} tests pass`
                : `${verify.passed} of ${verify.total} pass`}
            </p>
            {verify.status !== "failed" && (
              <ul className="mt-1.5 space-y-1 text-sm text-ink-muted">
                {(verify.tests ?? []).filter((r: any) => !r.passed).map((r: any) => (
                  <li key={r.name}>
                    • {r.name}: {r.timed_out ? "took longer than the limit"
                      : `expected ${JSON.stringify((r.expected ?? "").trim())}, printed ${JSON.stringify((r.actual ?? "").trim())}`}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function SectionHead({ title, note }: { title: string; note?: string }) {
  return (
    <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
      <h4 className="text-sm font-semibold text-ink">{title}</h4>
      {note && <span className="text-xs text-ink-muted">{note}</span>}
    </div>
  );
}
