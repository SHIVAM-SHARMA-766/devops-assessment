import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../lib/api";
import { ErrorState, Loading } from "../components/ui";
import { useCrumb } from "../components/Layout";
import { BLANK, QuestionEditor } from "./QuestionEditor";

/**
 * Authoring a question is a page, not a dialog.
 *
 * A question carries options, test cases, an environment and a preview; that is
 * a screen's worth of work, and doing it inside a modal meant a scrolling box
 * on top of a page you could no longer see, with no address to come back to.
 * Now it has a URL, the back button works, and a half-written question survives
 * a reload.
 */
export function QuestionPage() {
  const { questionId } = useParams();
  const nav = useNavigate();
  const isNew = !questionId;

  const [question, setQuestion] = useState<any | null>(isNew ? { ...BLANK } : null);
  const [envs, setEnvs] = useState<any[]>([]);
  const [tags, setTags] = useState<{ tag: string; count: number }[]>([]);
  const [languages, setLanguages] = useState<any[]>([]);
  const [error, setError] = useState("");

  const load = () => {
    if (isNew) return;
    api.get<any[]>(`/admin/questions?limit=500`)
      .then((rows) => {
        const found = rows.find((r) => String(r.id) === questionId);
        if (found) setQuestion(found);
        else setError("That question no longer exists.");
      })
      .catch((e) => setError(e.message));
  };

  useEffect(() => { load(); }, [questionId]);
  useEffect(() => {
    api.get<any[]>("/admin/environments").then(setEnvs).catch(() => {});
    api.get<any[]>("/admin/tags").then(setTags).catch(() => {});
    api.get<any[]>("/admin/languages").then(setLanguages).catch(() => {});
  }, []);

  useCrumb(isNew ? "New question" : question?.code);

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!question) return <Loading label="Loading the question" />;

  return (
    <QuestionEditor question={question} envs={envs} tags={tags} languages={languages}
                    onClose={() => nav("/admin/questions")}
                    onSaved={() => nav("/admin/questions")} />
  );
}
