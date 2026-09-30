/**
 * The form, turned into the body the API is sent.
 *
 * One function, used by Save and by the preview alike. The editor's state is
 * not the question: blank options are dropped, fields belonging to other types
 * are cleared, and a short answer's accepted answers are given their shape. Do
 * that in the save path only, and the preview is looking at something the
 * server never sees — which is how a preview ends up right about the author's
 * intent and wrong about the candidate's screen.
 */
export function toQuestionBody(form: any, asDraft = false) {
  const body = { ...form, is_draft: asDraft };
  body.options = ["mcq", "msq"].includes(body.type)
    ? (body.options ?? []).filter((o: any) => (o.text ?? "").trim()) : [];
  body.test_cases = body.type === "programming"
    ? (body.test_cases ?? []).filter((t: any) => (t.expected_stdout ?? "").trim()) : [];
  body.accepted_answers = body.type === "short"
    ? (body.accepted_answers ?? [])
        .map((a: any) => (typeof a === "string" ? { value: a, kind: "text" } : a))
        .filter((a: any) => (a.value ?? "").trim())
    : [];
  if (body.type !== "practical") body.environment_id = null;
  if (body.type !== "programming") {
    body.allowed_languages = []; body.starters = {};
    body.language_multipliers = {}; body.checker_code = null;
  }
  if (body.compare_mode !== "checker") body.checker_code = null;
  if (!body.hint?.trim()) body.hint = null;
  return body;
}
