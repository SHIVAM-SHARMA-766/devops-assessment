import { Icon } from "../components/ui";
import { Markdown } from "../components/Markdown";

const TYPE_LABEL: Record<string, string> = {
  mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
  practical: "Practical lab", programming: "Programming",
};

/**
 * The question as a candidate meets it, built from the form as it is typed.
 *
 * Deliberately a separate component from the exam runner rather than the runner
 * reused: the runner is wired to an attempt, and bending it to accept a
 * half-written form would make the thing candidates actually sit harder to
 * read. What has to match is the arrangement a candidate sees, and that is
 * what this mirrors.
 *
 * Nothing here is interactive. An author clicking an option should not have to
 * wonder whether they just changed the answer key.
 */
export function QuestionPreview({ form }: { form: any }) {
  const marks = Number(form.marks) || 0;
  const negative = Number(form.negative_marks) || 0;
  const options: { text: string; is_correct: boolean }[] =
    (form.options ?? []).filter((o: any) => (o.text ?? "").trim());
  const examples = (form.test_cases ?? []).filter((t: any) => !t.is_hidden);
  const hidden = (form.test_cases ?? []).filter((t: any) => t.is_hidden).length;

  return (
    <div className="pointer-events-none select-none rounded-xl border border-line bg-surface"
         aria-label="Candidate preview">
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
        <span className="text-sm font-semibold text-ink">Q1</span>
        <span className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">
          {TYPE_LABEL[form.type] ?? form.type}
        </span>
        <span className="text-xs text-ink-muted">{marks} mark{marks === 1 ? "" : "s"}</span>
        {negative > 0 && (
          <span className="rounded border border-danger/30 bg-danger-soft px-1.5 py-0.5 text-xs text-danger">
            −{negative} if wrong
          </span>
        )}
        {(form.tags ?? []).slice(0, 3).map((t: string) => (
          <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">{t}</span>
        ))}
      </div>

      <div className="px-4 py-4">
        <h2 className="text-[17px] font-semibold leading-snug text-ink">
          {form.title || <span className="text-ink-faint">Untitled question</span>}
        </h2>
        {form.body_md
          ? <Markdown source={form.body_md} className="mt-2 text-sm" />
          : <p className="mt-2 text-sm text-ink-faint">No question text yet.</p>}

        {form.snippet?.trim() && (
          <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-900 p-3 text-[13px]
                          leading-relaxed text-slate-100"><code>{form.snippet}</code></pre>
        )}

        {form.hint?.trim() && (
          <p className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-line
                        px-2 py-1 text-xs text-ink-muted">
            Show hint <span className="text-ink-faint">· costs 0 marks</span>
          </p>
        )}

        <div className="mt-4">
          {(form.type === "mcq" || form.type === "msq") && (
            <>
              <p className="mb-2 text-xs text-ink-muted">
                {form.type === "msq"
                  ? `Select all that apply · ${form.msq_scoring === "partial"
                      ? "partial credit" : "all or nothing"}`
                  : "One answer."}
              </p>
              <div className="space-y-2">
                {options.length === 0 && (
                  <p className="text-sm text-ink-faint">No options written yet.</p>
                )}
                {options.map((o, n) => (
                  <div key={n}
                       className="flex items-start gap-3 rounded-lg border border-line bg-surface px-3 py-2.5">
                    <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded border
                                     border-line-strong text-[11px] tabular-nums text-ink-faint">
                      {n + 1}
                    </span>
                    <span className="text-sm text-ink">{o.text}</span>
                    {/* The key is never on the candidate's screen; it is here
                        because the author is the one checking it. */}
                    {o.is_correct && (
                      <span className="ml-auto shrink-0 text-xs text-ok" title="Correct answer">
                        <Icon name="check" className="h-4 w-4" />
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}

          {form.type === "short" && (
            <div>
              <p className="label">Your answer</p>
              <div className="flex gap-2">
                <div className="input max-w-sm text-ink-faint">Type your answer</div>
                <span className="rounded-lg bg-accent px-3 py-2 text-sm font-medium text-ink-inverse">
                  Submit answer
                </span>
              </div>
            </div>
          )}

          {form.type === "practical" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <p className="label">Your answer (flag)</p>
                <div className="input font-mono text-ink-faint">FLAG{"{…}"}</div>
              </div>
              <div className="rounded-lg border border-slate-700 bg-[#0b1120] p-3 font-mono text-xs text-slate-300">
                candidate@lab:~$ <span className="animate-pulse">▋</span>
              </div>
            </div>
          )}

          {form.type === "programming" && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {((form.allowed_languages ?? []).length
                  ? form.allowed_languages
                  : ["python", "javascript", "java", "bash"]).map((l: string) => (
                  <span key={l} className="rounded-md bg-sunken px-2 py-0.5 text-xs capitalize text-ink-muted">
                    {l}
                  </span>
                ))}
              </div>
              <div className="rounded-lg border border-slate-700 bg-[#0b1120] p-3 font-mono text-xs text-slate-300">
                1 <span className="text-slate-500">// the candidate's editor</span>
              </div>
              {examples.length === 0 ? (
                <p className="text-sm text-danger">
                  No visible examples yet — a candidate cannot check their work.
                </p>
              ) : (
                <div className="space-y-2">
                  {examples.map((t: any, i: number) => (
                    <div key={i} className="rounded-lg border border-line bg-raised p-2.5">
                      <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
                        {t.name || `Example ${i + 1}`}
                      </p>
                      <dl className="mt-1 space-y-1 font-mono text-xs">
                        <div><dt className="text-ink-muted">in</dt>
                             <dd className="whitespace-pre-wrap text-ink">{t.stdin?.trim() || "—"}</dd></div>
                        <div><dt className="text-ink-muted">out</dt>
                             <dd className="whitespace-pre-wrap text-ink">{t.expected_stdout?.trim() || "—"}</dd></div>
                      </dl>
                    </div>
                  ))}
                  {hidden > 0 && (
                    <p className="text-xs text-ink-muted">
                      Plus {hidden} hidden test{hidden === 1 ? "" : "s"} on submit.
                    </p>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
