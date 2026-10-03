import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { Icon } from "../components/ui";
import { Markdown } from "../components/Markdown";
import { toQuestionBody } from "./questionBody";
import { Button } from "../components/ui";
import { TryExam } from "./TryExam";

const TYPE_LABEL: Record<string, string> = {
  mcq: "Multiple choice", msq: "Multiple select", short: "Short answer",
  practical: "Practical lab", programming: "Programming",
};

/**
 * The question exactly as a candidate will be served it.
 *
 * This asks the server and renders what comes back, rather than drawing a
 * second picture from the form. It used to be the second picture, and the two
 * disagreed: a question could carry a code snippet that the preview rendered
 * and the exam never sent, so "what does this print?" reached candidates with
 * nothing to read. The preview was right about the author's intent and wrong
 * about the candidate's screen, which is the only thing a preview is for.
 *
 * So the body posted here is the same body Save posts, and the response is
 * produced by the candidate's own serializer. If something is missing from the
 * exam it is missing from this box too — which is the point.
 *
 * Nothing is interactive. An author clicking an option should not have to
 * wonder whether they just changed the answer key.
 */
export function QuestionPreview({ form }: { form: any }) {
  const [view, setView] = useState<any>(null);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const [trying, setTrying] = useState(false);
  const latest = useRef(0);

  // Exactly what Save would post, not the editor's raw state.
  const body = JSON.stringify(toQuestionBody(form));
  useEffect(() => {
    setStale(true);
    const ticket = ++latest.current;
    const timer = setTimeout(async () => {
      try {
        const r = await api.post<any>("/admin/questions/preview", JSON.parse(body));
        if (ticket === latest.current) { setView(r); setError(""); }
      } catch (e: any) {
        if (ticket === latest.current) setError(e.message);
      } finally {
        if (ticket === latest.current) setStale(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [body]);

  if (!form.type) {
    return (
      <div className="rounded-xl border border-line bg-surface px-4 py-8 text-center text-sm text-ink-faint">
        Pick a question type to see what a candidate would get.
      </div>
    );
  }
  if (!view) {
    return (
      <div className="rounded-xl border border-line bg-surface px-4 py-8 text-center text-sm text-ink-faint">
        {error || "Building the candidate's view…"}
      </div>
    );
  }

  const c = view.candidate;
  const author = view.author ?? {};
  const correct: number[] = author.correct_option_ids ?? [];
  const marks = Number(c.marks) || 0;
  const negative = Number(c.negative_marks) || 0;
  const options: { id: number; text: string }[] = c.options ?? [];
  const examples: any[] = c.sample_tests ?? [];

  // Things the author filled in that the candidate would not receive. This is
  // the class of bug the shared serializer exists to prevent; if one ever
  // reappears, it says so here instead of in an exam hall.
  const dropped: string[] = [];
  if ((form.snippet ?? "").trim() && !(c.snippet ?? "").trim()) dropped.push("the snippet");
  if ((form.hint ?? "").trim() && !c.has_hint) dropped.push("the hint");
  if ((form.options ?? []).filter((o: any) => (o.text ?? "").trim()).length > options.length)
    dropped.push("some options");
  if (form.type === "programming") {
    if ((form.input_format ?? "").trim() && !(c.input_format ?? "").trim())
      dropped.push("the input format");
    if ((form.output_format ?? "").trim() && !(c.output_format ?? "").trim())
      dropped.push("the output format");
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-ink-muted">
          What the server sends to a candidate
          {stale && <span className="ml-1.5 text-ink-faint">· updating…</span>}
        </p>
        {error && <span className="text-xs text-danger">{error}</span>}
      </div>

      {dropped.length > 0 && (
        <p role="alert" className="flex items-start gap-1.5 rounded-lg bg-danger-soft px-3 py-2 text-xs text-danger">
          <Icon name="alert" className="mt-0.5 h-3.5 w-3.5" />
          <span>A candidate would not receive {dropped.join(", ")}. This is a bug — do
                not publish a question in this state.</span>
        </p>
      )}

      <CandidateQuestion payload={c} author={author} dim={stale} />

      {/* The card says what the question looks like. It cannot say what the
          exam feels like — a clock running, a palette filling, a submit button
          you are not sure about — and that is the part an author is judging. */}
      <Button size="sm" variant="secondary" className="w-full" icon="play"
              title="Open it the way a candidate meets it — a clock running, a palette, a submit button"
              onClick={() => setTrying(true)}>
        Preview
      </Button>

      {trying && (
        <TryExam exam={{ title: form.title || "Untitled question",
                         duration_minutes: form.expected_time_minutes || 2,
                         negative_marking: true }}
                 questions={[{ ...c, position: 1, question_id: -1 }]}
                 onClose={() => setTrying(false)} />
      )}
    </div>
  );
}

/**
 * One question, rendered from the payload the candidate is actually sent.
 *
 * Shared by the three places that show a question without anybody sitting it:
 * the editor's live preview, the bank's preview panel and the whole-paper
 * preview. They used to be — or would have become — three drawings of the same
 * thing, and three drawings of the same thing is how one of them ends up wrong.
 *
 * `author` is the half a candidate never receives: which option is correct,
 * whether the options are shuffled. It is kept separate here for the same
 * reason the API keeps it separate, so that merging it into the payload has to
 * be a deliberate act.
 */
export function CandidateQuestion({ payload, author = {}, label, dim, interactive,
                                   answer, onAnswer, bare, className = "" }: {
  payload: any; author?: any; label?: string; dim?: boolean;
  // Inside the exam chrome the metadata line is already above the card, and
  // drawing it twice is the kind of thing a preview is supposed to catch.
  interactive?: boolean; bare?: boolean; className?: string;
  // Given both, the options become controls somebody can actually press. The
  // three read-only callers pass neither, so there is still one drawing of a
  // question rather than one to look at and another to answer.
  answer?: any; onAnswer?: (payload: any) => void;
}) {
  const c = payload;
  const live = !!onAnswer;
  const chosen: number[] = answer?.option_ids ?? (answer?.option_id ? [answer.option_id] : []);
  const pick = (id: number) => {
    if (!onAnswer) return;
    if (c.type === "msq") {
      onAnswer({ option_ids: chosen.includes(id)
        ? chosen.filter((x) => x !== id) : [...chosen, id] });
    } else {
      onAnswer({ option_id: chosen[0] === id ? null : id });
    }
  };
  const correct: number[] = author.correct_option_ids ?? [];
  const marks = Number(c.marks) || 0;
  const negative = Number(c.negative_marks) || 0;
  const options: { id: number; text: string }[] = c.options ?? [];
  const examples: any[] = c.sample_tests ?? [];

  return (
    <div className={`select-none rounded-xl border border-line bg-surface
                   ${interactive || live ? "" : "pointer-events-none"} ${dim ? "opacity-70" : ""} ${className}`}
       aria-label="Candidate preview">
      {!bare && (
        <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
          <span className="text-sm font-semibold text-ink">{label ?? "Q1"}</span>
          <span className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">
            {TYPE_LABEL[c.type] ?? c.type}
          </span>
          <span className="text-xs text-ink-muted">{marks} mark{marks === 1 ? "" : "s"}</span>
          {negative > 0 && (
            <span className="rounded border border-danger/30 bg-danger-soft px-1.5 py-0.5 text-xs text-danger">
              −{negative} if wrong
            </span>
          )}
          {(c.tags ?? []).slice(0, 3).map((t: string) => (
            <span key={t} className="rounded bg-sunken px-1.5 py-0.5 text-xs text-ink-muted">{t}</span>
          ))}
        </div>
      )}

      <div className="px-4 py-4">
        <h2 className="text-[17px] font-semibold leading-snug text-ink">
          {c.title || <span className="text-ink-faint">Untitled question</span>}
        </h2>
        {c.body_md
          ? <Markdown source={c.body_md} className="mt-2 text-sm" />
          : <p className="mt-2 text-sm text-ink-faint">No question text yet.</p>}

        {c.type === "programming" &&
         ((c.input_format ?? "").trim() || (c.output_format ?? "").trim() || (c.constraints ?? "").trim()) && (
          <div className="mt-3 space-y-2 rounded-lg border border-line bg-raised p-3">
            {(c.input_format ?? "").trim() && (
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">Input</p>
                <p className="whitespace-pre-wrap text-sm text-ink">{c.input_format}</p>
              </div>
            )}
            {(c.output_format ?? "").trim() && (
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">Output</p>
                <p className="whitespace-pre-wrap text-sm text-ink">{c.output_format}</p>
              </div>
            )}
            {(c.constraints ?? "").trim() && (
              <p className="text-xs text-ink-muted">{c.constraints}</p>
            )}
          </div>
        )}

        {(c.snippet ?? "").trim() && (
          <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-900 p-3 text-[13px]
                          leading-relaxed text-slate-100"><code>{c.snippet}</code></pre>
        )}

        {c.has_hint && (
          <p className="mt-3 inline-flex items-center gap-1.5 rounded-lg border border-line
                        px-2 py-1 text-xs text-ink-muted">
            Show hint <span className="text-ink-faint">· costs 0 marks</span>
          </p>
        )}

        <div className="mt-4">
          {(c.type === "mcq" || c.type === "msq") && (
            <>
              <p className="mb-2 text-xs text-ink-muted">
                {c.type === "msq"
                  ? c.msq_scoring === "partial"
                    ? "Select all that apply. Each wrong option cancels one correct option."
                    : c.msq_scoring === "partial_strict"
                      ? "Select all that apply. You get marks for each correct option, but any wrong option makes the question score 0."
                      : "Select all that apply. Marks only if you pick exactly the correct options."
                  : "Choose one answer."}
                {author.shuffle_options ? " (Option order is shuffled per candidate.)" : ""}
              </p>
              <div className="space-y-2">
                {options.length === 0 && (
                  <p className="text-sm text-ink-faint">No options written yet.</p>
                )}
                {options.map((o, n) => (
                  <div key={o.id}
                       role={live ? "button" : undefined}
                       tabIndex={live ? 0 : undefined}
                       onClick={() => pick(o.id)}
                       onKeyDown={(e) => live && (e.key === "Enter" || e.key === " ")
                         && (e.preventDefault(), pick(o.id))}
                       className={`flex items-start gap-3 rounded-lg border px-3 py-2.5 transition
                                   ${chosen.includes(o.id)
                                     ? "border-accent bg-accent-soft" : "border-line bg-surface"}
                                   ${live ? "cursor-pointer hover:bg-hover" : ""}`}>
                    <span className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center border
                                      text-[11px] tabular-nums
                                      ${c.type === "msq" ? "rounded" : "rounded-full"}
                                      ${chosen.includes(o.id)
                                        ? "border-accent bg-accent text-ink-inverse"
                                        : "border-line-strong text-ink-faint"}`}>
                      {n + 1}
                    </span>
                    <span className="text-sm text-ink">{o.text}</span>
                    {/* The key is never in the candidate's payload; it comes
                        back separately, because the author is the one
                        checking it. */}
                    {correct.includes(o.id) && (
                      <span className="ml-auto shrink-0 text-xs text-ok" title="Correct answer">
                        <Icon name="check" className="h-4 w-4" />
                      </span>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}

          {c.type === "short" && (
            <div>
              <p className="label">Your answer</p>
              <div className="flex gap-2">
                {live ? (
                  <input className="input max-w-sm" value={answer?.text ?? ""}
                         maxLength={c.max_answer_length ?? undefined}
                         placeholder={`Type your answer${
                           c.max_answer_length ? ` · up to ${c.max_answer_length} characters` : ""}`}
                         onChange={(e) => onAnswer?.({ text: e.target.value })} />
                ) : (
                  <div className="input max-w-sm text-ink-faint">
                    Type your answer{c.max_answer_length ? ` · up to ${c.max_answer_length} characters` : ""}
                  </div>
                )}
                <span className="rounded-lg bg-accent px-3 py-2 text-sm font-medium text-ink-inverse">
                  Submit answer
                </span>
              </div>
            </div>
          )}

          {c.type === "practical" && (
            <div className="space-y-3">
              {!c.has_environment && (
                <p className="text-sm text-danger">
                  No lab environment attached — the candidate gets no terminal.
                </p>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="label">Your answer (flag)</p>
                  <div className="input font-mono text-ink-faint">{c.flag_format}</div>
                </div>
                <div className="rounded-lg border border-slate-700 bg-[#0b1120] p-3 font-mono text-xs text-slate-300">
                  candidate@lab:~$ <span className="animate-pulse">▋</span>
                </div>
              </div>
            </div>
          )}

          {c.type === "programming" && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {(c.languages ?? []).map((l: any) => (
                  <span key={l.key} className="rounded-md bg-sunken px-2 py-0.5 text-xs text-ink-muted">
                    {l.label}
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
                  {c.hidden_test_count > 0 && (
                    <p className="text-xs text-ink-muted">
                      Plus {c.hidden_test_count} hidden test{c.hidden_test_count === 1 ? "" : "s"} on submit.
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
