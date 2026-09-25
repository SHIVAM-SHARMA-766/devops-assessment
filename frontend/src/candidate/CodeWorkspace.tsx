import { useEffect, useRef, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import { StreamLanguage } from "@codemirror/language";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { javascript } from "@codemirror/legacy-modes/mode/javascript";
import { java } from "@codemirror/legacy-modes/mode/clike";
import { api } from "../lib/api";
import { Badge, Button, Spinner } from "../components/ui";
import { Markdown } from "../components/Markdown";
import { useToast } from "../lib/toast";

interface LanguageOption { key: string; label: string; short?: string; starter: string }
interface SampleTest { name: string; stdin: string; expected_stdout: string }

/** Highlighting per runtime. Legacy modes for the ones without a dedicated
 *  CodeMirror 6 package — they are good enough for an editor you type into for
 *  twenty minutes, and they avoid two more dependencies. */
function highlighterFor(key: string) {
  if (key === "python") return [python()];
  if (key === "bash") return [StreamLanguage.define(shell)];
  if (key === "javascript") return [StreamLanguage.define(javascript)];
  if (key === "java") return [StreamLanguage.define(java)];
  return [];
}
interface TestResult {
  name: string; passed: boolean; hidden: boolean; timed_out: boolean;
  stdin?: string; expected?: string; actual?: string; stderr?: string;
}

/**
 * Split workspace for programming questions: the problem on the left, the
 * editor and console on the right, the way every competitive-programming site
 * lays it out. A candidate reading a spec while writing code should not have to
 * scroll between the two.
 */
export function CodeWorkspace({
  attemptId, questionId, title, body, hint, marks,
  languages, answer, onChange, sampleTests, hiddenCount,
}: {
  attemptId: number; questionId: number; title: string; body: string;
  hint?: boolean; marks: number;
  languages: LanguageOption[];
  answer: Record<string, any>;
  onChange: (payload: Record<string, any>) => void;
  sampleTests: SampleTest[]; hiddenCount: number;
}) {
  // Drafts are kept per language. Someone who tries an idea in Python, switches
  // to Java and comes back should find their Python where they left it — losing
  // it to a dropdown would be its own small disaster mid-exam.
  const language: string = answer.language || languages[0]?.key || "python";
  const drafts: Record<string, string> = answer.drafts || {};
  const value = drafts[language] ?? answer.code ??
                languages.find((l) => l.key === language)?.starter ?? "";

  const write = (code: string, key: string = language) => {
    const next = { ...drafts, [key]: code };
    onChange({ language: key, drafts: next, code: next[key] ?? "" });
  };

  const switchTo = (key: string) => {
    const next = { ...drafts };
    if (next[key] === undefined) {
      next[key] = languages.find((l) => l.key === key)?.starter ?? "";
    }
    onChange({ language: key, drafts: next, code: next[key] ?? "" });
  };

  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<TestResult[] | null>(null);
  const [message, setMessage] = useState("");
  const [tab, setTab] = useState<"tests" | "result">("tests");
  const [activeCase, setActiveCase] = useState(0);
  const [hintText, setHintText] = useState<string | null>(null);
  const [split, setSplit] = useState(44);
  const dragging = useRef(false);
  const toast = useToast();



  useEffect(() => {
    const move = (e: MouseEvent) => {
      if (!dragging.current) return;
      const pct = (e.clientX / window.innerWidth) * 100;
      setSplit(Math.min(70, Math.max(25, pct)));
    };
    const stop = () => { dragging.current = false; document.body.style.cursor = ""; };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
    return () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", stop); };
  }, []);

  const run = async () => {
    if (!value.trim()) { toast.error("Write some code first"); return; }
    setRunning(true); setResults(null); setMessage(""); setTab("result");
    try {
      const { job_id } = await api.post<{ job_id: number }>(
        `/execution/attempts/${attemptId}/run/${questionId}`, { code: value, language });
      for (let i = 0; i < 90; i++) {
        const job = await api.get<any>(`/execution/jobs/${job_id}`);
        if (job.status === "done") {
          const tests: TestResult[] = job.result?.tests ?? [];
          setResults(tests);
          const passed = job.result?.passed_count ?? 0;
          const total = job.result?.total_count ?? 0;
          if (total && passed === total) toast.success(`All ${total} example tests passed`);
          else toast.info(`${passed} of ${total} example tests passed`);
          return;
        }
        if (job.status === "failed") { setMessage(job.error || "The run failed."); return; }
        await new Promise((r) => setTimeout(r, 1000));
      }
      setMessage("The run took too long and was stopped.");
    } catch (e: any) {
      setMessage(e.message || "Could not run your code.");
    } finally { setRunning(false); }
  };

  const passedCount = results?.filter((r) => r.passed).length ?? 0;

  return (
    <div className="flex h-[calc(100vh-132px)] overflow-hidden rounded-xl border border-slate-200 bg-white">
      {/* -------------------------------------------------- problem ------ */}
      <div className="overflow-y-auto border-r border-slate-200" style={{ width: `${split}%` }}>
        <div className="p-5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
            <Badge tone="indigo">{marks} mark{marks === 1 ? "" : "s"}</Badge>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            Answer in {languages.length === 1 ? languages[0].label
              : `any of ${languages.map((l) => l.label).join(", ")}`}. Your solution
            is judged on what it prints, not on how it is written.
          </p>
          <Markdown source={body} className="mt-3" />

          {hint && (
            <div className="mt-4">
              {hintText ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3">
                  <p className="text-xs font-semibold uppercase tracking-wide text-amber-700">Hint</p>
                  <Markdown source={hintText} className="mt-1 text-amber-900" />
                </div>
              ) : (
                <Button variant="secondary" size="sm" onClick={async () => {
                  try {
                    const r = await api.post<{ hint: string }>(
                      `/candidate/attempts/${attemptId}/hint/${questionId}`);
                    setHintText(r.hint);
                  } catch { toast.error("No hint available"); }
                }}>Show hint</Button>
              )}
            </div>
          )}

          {sampleTests.length > 0 && (
            <div className="mt-6 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900">Examples</h3>
              {sampleTests.map((t, i) => (
                <div key={i} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Example {i + 1}
                  </p>
                  <dl className="space-y-1.5 font-mono text-xs">
                    <div><dt className="text-slate-500">Input</dt>
                         <dd className="whitespace-pre-wrap text-slate-800">{t.stdin.trim() || "—"}</dd></div>
                    <div><dt className="text-slate-500">Output</dt>
                         <dd className="whitespace-pre-wrap text-slate-800">{t.expected_stdout.trim() || "—"}</dd></div>
                  </dl>
                </div>
              ))}
              {hiddenCount > 0 && (
                <p className="text-xs text-slate-500">
                  Plus {hiddenCount} hidden test{hiddenCount === 1 ? "" : "s"} run when you submit the exam.
                </p>
              )}
            </div>
          )}
        </div>
      </div>

      {/* --------------------------------------------------- handle ------ */}
      <div role="separator" aria-orientation="vertical"
           onMouseDown={() => { dragging.current = true; document.body.style.cursor = "col-resize"; }}
           className="w-1.5 shrink-0 cursor-col-resize bg-slate-100 transition hover:bg-brand-400" />

      {/* ---------------------------------------------- editor + console - */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-medium text-slate-500">Language</span>
            {languages.length === 1 ? (
              <Badge tone="slate">{languages[0].label}</Badge>
            ) : (
              <div className="flex gap-1">
                {languages.map((l) => (
                  <button key={l.key} onClick={() => switchTo(l.key)}
                          aria-pressed={language === l.key}
                          className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                            language === l.key
                              ? "bg-slate-800 text-white"
                              : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
                    {l.short ?? l.label}
                    {drafts[l.key]?.trim() && language !== l.key && (
                      <span className="ml-1 text-emerald-500" title="You have code here">•</span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            {running && <span className="flex items-center gap-1.5 text-xs text-slate-500">
              <Spinner className="h-3 w-3" />running</span>}
            <Button size="sm" variant="secondary" onClick={run} loading={running}>
              Run examples
            </Button>
          </div>
        </div>

        <div className="min-h-0 flex-1 overflow-hidden">
          <CodeMirror value={value} height="100%" theme="dark"
                      extensions={highlighterFor(language)}
                      onChange={(code) => write(code)} className="h-full text-[13px]"
                      basicSetup={{ lineNumbers: true, highlightActiveLine: true,
                                    autocompletion: false }} />
        </div>

        <div className="flex h-[38%] min-h-[180px] flex-col border-t border-slate-200">
          <div className="flex items-center gap-1 border-b border-slate-200 px-3 py-1.5">
            {(["tests", "result"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)}
                      className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                        tab === t ? "bg-slate-100 text-slate-900" : "text-slate-500 hover:bg-slate-50"}`}>
                {t === "tests" ? "Test cases" : "Result"}
                {t === "result" && results && (
                  <span className={`ml-1.5 ${passedCount === results.length ? "text-emerald-600" : "text-rose-600"}`}>
                    {passedCount}/{results.length}
                  </span>
                )}
              </button>
            ))}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-3">
            {tab === "tests" && (
              sampleTests.length === 0 ? (
                <p className="text-sm text-slate-500">No example tests for this question.</p>
              ) : (
                <div>
                  <div className="mb-2 flex gap-1.5">
                    {sampleTests.map((_, i) => (
                      <button key={i} onClick={() => setActiveCase(i)}
                              className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                                activeCase === i ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-600"}`}>
                        Case {i + 1}
                      </button>
                    ))}
                  </div>
                  <dl className="space-y-2 font-mono text-xs">
                    <div><dt className="mb-0.5 text-slate-500">Input</dt>
                      <dd className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-slate-800">
                        {sampleTests[activeCase]?.stdin.trim() || "—"}</dd></div>
                    <div><dt className="mb-0.5 text-slate-500">Expected output</dt>
                      <dd className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-slate-800">
                        {sampleTests[activeCase]?.expected_stdout.trim() || "—"}</dd></div>
                  </dl>
                </div>
              )
            )}

            {tab === "result" && (
              <>
                {running && <p className="flex items-center gap-2 text-sm text-slate-500">
                  <Spinner className="h-4 w-4" />Running in an isolated container…</p>}
                {message && <p className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{message}</p>}
                {!running && !message && !results && (
                  <p className="text-sm text-slate-500">
                    Press <span className="font-medium">Run examples</span> to check your code
                    against the examples before you submit.
                  </p>
                )}
                {results && (
                  <div className="space-y-2">
                    {results.map((r, i) => (
                      <div key={i} className={`rounded-lg border px-3 py-2 text-xs ${
                        r.passed ? "border-emerald-200 bg-emerald-50" : "border-rose-200 bg-rose-50"}`}>
                        <div className="flex items-center justify-between">
                          <span className="font-medium">{r.name || `Case ${i + 1}`}</span>
                          <Badge tone={r.passed ? "green" : "red"}>
                            {r.timed_out ? "timed out" : r.passed ? "passed" : "failed"}
                          </Badge>
                        </div>
                        {!r.passed && !r.hidden && (
                          <dl className="mt-2 grid gap-2 font-mono sm:grid-cols-3">
                            <div><dt className="text-slate-500">input</dt>
                                 <dd className="whitespace-pre-wrap">{r.stdin?.trim() || "—"}</dd></div>
                            <div><dt className="text-slate-500">expected</dt>
                                 <dd className="whitespace-pre-wrap">{r.expected?.trim() || "—"}</dd></div>
                            <div><dt className="text-slate-500">yours</dt>
                                 <dd className="whitespace-pre-wrap">{r.actual?.trim() || r.stderr?.trim() || "—"}</dd></div>
                          </dl>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
