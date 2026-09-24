import { useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import { StreamLanguage } from "@codemirror/language";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { api } from "../lib/api";
import { Badge, Button, Spinner } from "../components/ui";
import { useToast } from "../lib/toast";

interface TestResult {
  name: string; passed: boolean; hidden: boolean; timed_out: boolean;
  stdin?: string; expected?: string; actual?: string; stderr?: string;
}

export function CodeRunner({ attemptId, questionId, language, value, onChange, sampleTests, hiddenCount }: {
  attemptId: number; questionId: number; language: string;
  value: string; onChange: (code: string) => void;
  sampleTests: { name: string; stdin: string; expected_stdout: string }[];
  hiddenCount: number;
}) {
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<TestResult[] | null>(null);
  const [message, setMessage] = useState("");
  const toast = useToast();

  const extensions = language === "bash"
    ? [StreamLanguage.define(shell)]
    : [python()];

  const run = async () => {
    if (!value.trim()) { toast.error("Write some code first"); return; }
    setRunning(true); setResults(null); setMessage("");
    try {
      const { job_id } = await api.post<{ job_id: number }>(
        `/execution/attempts/${attemptId}/run/${questionId}`, { code: value, language });

      for (let i = 0; i < 90; i++) {
        const job = await api.get<any>(`/execution/jobs/${job_id}`);
        if (job.status === "done") {
          setResults(job.result?.tests ?? []);
          const passed = job.result?.passed_count ?? 0;
          const total = job.result?.total_count ?? 0;
          if (passed === total && total > 0) toast.success(`All ${total} sample tests passed`);
          else toast.info(`${passed} of ${total} sample tests passed`);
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

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Badge tone="indigo">{language}</Badge>
          <span className="text-xs text-slate-500">
            {sampleTests.length} sample test{sampleTests.length === 1 ? "" : "s"}
            {hiddenCount > 0 && ` · ${hiddenCount} hidden test${hiddenCount === 1 ? "" : "s"} on submit`}
          </span>
        </div>
        <Button onClick={run} loading={running} size="sm">Run sample tests</Button>
      </div>

      <div className="overflow-hidden rounded-lg border border-slate-300">
        <CodeMirror value={value} height="340px" theme="dark" extensions={extensions}
                    onChange={onChange} basicSetup={{ lineNumbers: true, highlightActiveLine: true }} />
      </div>

      {running && (
        <div className="flex items-center gap-2 rounded-lg bg-slate-100 px-4 py-3 text-sm text-slate-600">
          <Spinner className="h-4 w-4" /> Running your code in an isolated container…
        </div>
      )}

      {message && <p className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-700">{message}</p>}

      {results && (
        <div className="space-y-2">
          {results.length === 0 && <p className="text-sm text-slate-500">No sample tests for this question.</p>}
          {results.map((r, i) => (
            <div key={i} className={`rounded-lg border px-4 py-3 text-sm
                 ${r.passed ? "border-emerald-200 bg-emerald-50" : "border-rose-200 bg-rose-50"}`}>
              <div className="flex items-center justify-between">
                <span className="font-medium">{r.name || `Test ${i + 1}`}</span>
                <Badge tone={r.passed ? "green" : "red"}>
                  {r.timed_out ? "timed out" : r.passed ? "passed" : "failed"}
                </Badge>
              </div>
              {!r.passed && !r.hidden && (
                <dl className="mt-2 grid gap-2 font-mono text-xs sm:grid-cols-3">
                  <div><dt className="text-slate-500">input</dt><dd className="whitespace-pre-wrap">{r.stdin || "—"}</dd></div>
                  <div><dt className="text-slate-500">expected</dt><dd className="whitespace-pre-wrap">{r.expected || "—"}</dd></div>
                  <div><dt className="text-slate-500">your output</dt><dd className="whitespace-pre-wrap">{r.actual || r.stderr || "—"}</dd></div>
                </dl>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
