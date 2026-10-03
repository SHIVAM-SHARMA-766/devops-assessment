import { useEffect, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { Badge, Button, ErrorState, Icon, Loading } from "../components/ui";
import { CandidateQuestion } from "./QuestionPreview";
import { TryExam } from "./TryExam";

/**
 * The whole paper, as a candidate would be served it.
 *
 * Takes the browser window rather than the screen: no admin chrome, no nav, the
 * paper and nothing else. Deliberately not the operating system's full screen —
 * an author checking a paper wants to glance at it and leave, and a page that
 * swallows the whole display to do that is a page people stop opening. The
 * candidate's own runner does take the screen, because there the point is that
 * nothing else is reachable.
 *
 * The questions come from the same draw and the same serializer a candidate
 * gets, so this is the paper rather than a description of it. Where an exam
 * draws from blueprint rows, it is one draw of many — the page says so, and
 * reshuffling shows another.
 */
export function ExamPreview() {
  const { examId } = useParams();
  const [params, setParams] = useSearchParams();
  const seed = params.get("seed") ?? "preview";
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [at, setAt] = useState(0);
  const [showKey, setShowKey] = useState(true);
  const [paged, setPaged] = useState(true);
  const [trying, setTrying] = useState(false);
  const nav = useNavigate();

  const load = () => {
    setData(null);
    api.get<any>(`/admin/exams/${examId}/preview?seed=${encodeURIComponent(seed)}`)
      .then((r) => { setData(r); setAt(0); setError(""); })
      .catch((e) => setError(e.message));
  };
  useEffect(() => { load(); }, [examId, seed]);

  const leave = () => nav(`/admin/exams/${examId}`);
  const total = data?.questions.length ?? 0;

  // The keys an author reaches for without being told: arrows to move, Escape
  // to get out.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") leave();
      if (!paged) return;
      if (e.key === "ArrowRight") setAt((n) => Math.min(total - 1, n + 1));
      if (e.key === "ArrowLeft") setAt((n) => Math.max(0, n - 1));
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [total, paged, examId]);

  if (error) return <ErrorState message={error} onRetry={load} />;

  if (trying && data) {
    return <TryExam exam={data.exam} questions={data.questions}
                    onClose={() => setTrying(false)} />;
  }

  return (
    <div className="flex h-screen flex-col bg-app">
      <header className="flex flex-wrap items-center gap-3 border-b border-line bg-surface px-4 py-2.5">
        <Button size="sm" variant="ghost" icon="back" onClick={leave}>Back to the exam</Button>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-ink">
            {data?.exam.title ?? "Loading"}
          </p>
          <p className="text-xs text-ink-muted">
            {data
              ? `${total} question${total === 1 ? "" : "s"} · ${data.marks} marks · ` +
                `${data.exam.duration_minutes} minutes`
              : ""}
          </p>
        </div>

        {data?.varies && (
          <Badge tone="amber">
            one of many — {data.held} held, {total} served
          </Badge>
        )}

        <div className="ml-auto flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-xs text-ink-muted">
            <input type="checkbox" className="h-3.5 w-3.5 accent-accent"
                   checked={showKey} onChange={(e) => setShowKey(e.target.checked)} />
            Show answers
          </label>
          <label className="flex items-center gap-1.5 text-xs text-ink-muted">
            <input type="checkbox" className="h-3.5 w-3.5 accent-accent"
                   checked={paged} onChange={(e) => setPaged(e.target.checked)} />
            One at a time
          </label>
          <Button size="sm" variant="secondary" icon="play" disabled={!data || total === 0}
                  title="The same paper with a clock running and a palette filling in"
                  onClick={() => setTrying(true)}>
            Preview
          </Button>
          {data?.varies && (
            <Button size="sm" variant="secondary" icon="refresh"
                    title="Draw the paper again, as it would be for somebody else"
                    onClick={() => {
                      const next = new URLSearchParams(params);
                      next.set("seed", Math.random().toString(36).slice(2, 8));
                      setParams(next, { replace: true });
                    }}>
              Another candidate
            </Button>
          )}
        </div>
      </header>

      {!data ? <Loading label="Drawing the paper" /> : total === 0 ? (
        <div className="grid flex-1 place-items-center p-8 text-center">
          <div>
            <Icon name="exams" className="mx-auto h-8 w-8 text-ink-faint" />
            <p className="mt-3 text-sm text-ink">This exam serves no questions.</p>
            <p className="mt-1 text-xs text-ink-muted">
              Add questions to it, or fill its blueprint rows, and a candidate will
              have something to sit.
            </p>
          </div>
        </div>
      ) : paged ? (
        <>
          <div className="flex-1 overflow-y-auto">
            <div className="mx-auto max-w-3xl p-4 sm:p-8">
              <Question q={data.questions[at]} showKey={showKey} />
            </div>
          </div>

          {/* The palette a candidate gets, so the shape of the paper — where
              the practical questions fall, how long the theory run is — is
              visible rather than something to count. */}
          <footer className="border-t border-line bg-surface px-4 py-2.5">
            <div className="mx-auto flex max-w-3xl items-center gap-3">
              <Button size="sm" variant="secondary" disabled={at === 0}
                      onClick={() => setAt(at - 1)}>Previous</Button>
              <div className="flex flex-1 flex-wrap justify-center gap-1">
                {data.questions.map((q: any, n: number) => (
                  <button key={n} onClick={() => setAt(n)}
                          title={`${q.type} · ${q.marks} marks`}
                          className={`h-7 w-7 rounded text-xs tabular-nums transition ${
                            n === at ? "bg-accent font-medium text-ink-inverse"
                                     : q.group === "practical"
                                       ? "bg-warn-soft text-warn hover:bg-hover"
                                       : "bg-sunken text-ink-muted hover:bg-hover"}`}>
                    {n + 1}
                  </button>
                ))}
              </div>
              <Button size="sm" variant="secondary" disabled={at + 1 >= total}
                      onClick={() => setAt(at + 1)}>Next</Button>
            </div>
          </footer>
        </>
      ) : (
        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-5 p-4 sm:p-8">
            {data.questions.map((q: any) => <Question key={q.position} q={q} showKey={showKey} />)}
          </div>
        </div>
      )}
    </div>
  );
}

function Question({ q, showKey }: { q: any; showKey: boolean }) {
  return (
    <div className="space-y-2">
      {q.section && (
        <p className="text-xs font-semibold uppercase tracking-wider text-ink-faint">
          {q.section}
        </p>
      )}
      <CandidateQuestion payload={q} author={showKey ? q.author : {}}
                         label={`Q${q.position}`} />
    </div>
  );
}
