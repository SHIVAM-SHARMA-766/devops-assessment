import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { Badge, Button, Card, Field, IconButton, useConfirm } from "../components/ui";
import { PageHeader } from "../components/Layout";
import { QuestionPreview } from "./QuestionPreview";
import { toQuestionBody } from "./questionBody";
import { Markdown } from "../components/Markdown";
import { TagInput } from "../components/TagInput";
import { CodeQuestion, allowed, codeProblems } from "./CodeQuestion";
import { useToast } from "../lib/toast";
import { useUnsavedGuard } from "../lib/unsaved";

export const TYPES = [
  { value: "mcq", label: "Multiple choice", short: "MCQ", blurb: "One correct option.",
    detail: "Auto-graded on an exact option match.", tone: "blue" as const,
    icon: "M9 12l2 2 4-4M21 12a9 9 0 11-18 0 9 9 0 0118 0z" },
  { value: "msq", label: "Multiple select", short: "MSQ", blurb: "Several correct options.",
    detail: "All-or-nothing, or partial credit.", tone: "indigo" as const,
    icon: "M9 11l3 3L22 4M21 12v7a2 2 0 01-2 2H5a2 2 0 01-2-2V5a2 2 0 012-2h11" },
  { value: "short", label: "Short answer", short: "Short", blurb: "A word or a command.",
    detail: "The only type queued for human review.", tone: "slate" as const,
    icon: "M4 7h16M4 12h10M4 17h7" },
  // Authoring a lab is a bigger job than authoring a question: machines,
  // internet allow-lists, setup scripts, per-candidate secrets and grading
  // checks. Until that exists, labs are built by hand and the type is shown
  // here so the plan is visible, not so it can be half-used.
  { value: "practical", label: "Practical lab", short: "Lab", blurb: "A real Linux terminal.",
    detail: "Built for you on request — self-service authoring is coming.",
    tone: "amber" as const, soon: true,
    icon: "M4 17l6-6-6-6M12 19h8" },
  { value: "programming", label: "Programming", short: "Code", blurb: "Code run against tests.",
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

export type AnswerKind = "text" | "regex" | "number";
export interface AcceptedAnswer { value: string; kind: AnswerKind; tolerance?: number }

export const BLANK = {
  code: "", type: "", difficulty: "basic", title: "", body_md: "", hint: "",
  marks: 2, negative_marks: 0, negative_percent: null as number | null,
  expected_time_minutes: null as number | null,
  explanation: "", snippet: "",
  tags: [] as string[],
  subject_id: null as number | null,
  accepted_answers: [] as (AcceptedAnswer | string)[],
  case_sensitive: false, ignore_trailing_slash: false,
  max_answer_length: null as number | null, review_unmatched: true,
  msq_scoring: "all_or_nothing", shuffle_options: true, pin_last_option: false,
  environment_id: null as number | null,
  per_candidate_flag: true, static_answer: null as string | null,
  allowed_languages: [] as string[], starters: {} as Record<string, string>,
  reference_solution: "",
  time_limit_seconds: 10,
  is_draft: false, collapse_whitespace: true,
  input_format: "", output_format: "", constraints: "",
  time_limit_ms: 1000, memory_mb: 256,
  language_multipliers: {} as Record<string, number>,
  compare_mode: "trim", checker_code: "", partial_scoring: true,
  reference_language: "python",
  options: [{ text: "", is_correct: true }, { text: "", is_correct: false },
            { text: "", is_correct: false }, { text: "", is_correct: false }],
  test_cases: [
    { name: "Example 1", stdin: "", expected_stdout: "", is_hidden: false, weight: 1 },
    { name: "Example 2", stdin: "", expected_stdout: "", is_hidden: false, weight: 1 },
    { name: "Hidden 1", stdin: "", expected_stdout: "", is_hidden: true, weight: 1 },
  ],
};

/**
 * What the rules actually pay out.
 *
 * Marking rules compose in ways that are easy to get wrong when writing them —
 * "partial, but any wrong tick zeroes it" reads fine and surprises people. The
 * table says what each case is worth before the question ever reaches anyone.
 */
function scoreTable(form: any, penalty: number): { label: string; score: number }[] {
  const marks = Number(form.marks) || 0;
  const correct = (form.options ?? []).filter((o: any) => o.is_correct && o.text.trim()).length || 1;

  if (form.type === "mcq") {
    return [
      { label: "Picks the correct option", score: marks },
      { label: "Picks any wrong option", score: -penalty },
      { label: "Leaves it blank", score: 0 },
    ];
  }
  if (form.type === "msq") {
    const each = Math.round((marks / correct) * 100) / 100;
    if (form.msq_scoring === "all_or_nothing") {
      return [
        { label: "Picks exactly the correct options", score: marks },
        { label: "Anything else", score: -penalty },
        { label: "Leaves it blank", score: 0 },
      ];
    }
    const strict = form.msq_scoring === "partial_strict";
    return [
      { label: "Picks exactly the correct options", score: marks },
      { label: `Picks 1 of the ${correct} correct, nothing wrong`, score: each },
      { label: "Picks all correct plus one wrong", score: strict ? 0 : Math.max(0, marks - each) },
      { label: "Ticks every option", score: 0 },
      { label: "Leaves it blank", score: 0 },
    ];
  }
  if (form.type === "short") {
    return [
      { label: "Matches an accepted answer", score: marks },
      { label: form.review_unmatched ? "Anything else, until a reviewer decides" : "Anything else",
        score: -penalty },
      { label: "Leaves it blank", score: 0 },
    ];
  }
  if (form.type === "programming") {
    return [
      { label: "Passes every hidden test", score: marks },
      { label: "Passes half of them by weight", score: Math.round((marks / 2) * 100) / 100 },
      { label: "Passes none, or does not compile", score: 0 },
    ];
  }
  return [
    { label: "Submits the right flag", score: marks },
    { label: "Submits anything else", score: -penalty },
    { label: "Leaves it blank", score: 0 },
  ];
}

/** The most options a type can carry, and the fewest worth asking. */
export const OPTION_LIMITS: Record<string, { min: number; max: number }> = {
  mcq: { min: 3, max: 6 }, msq: { min: 3, max: 8 },
};

const normalised = (text: string) => text.trim().toLowerCase().replace(/\s+/g, " ");

/** What is wrong with the options, in the order an author would fix it. */
export function optionProblems(form: any): string[] {
  const limits = OPTION_LIMITS[form.type];
  if (!limits) return [];
  const opts = form.options ?? [];
  const out: string[] = [];

  if (opts.length < limits.min) out.push(`Add at least ${limits.min} options.`);
  if (opts.length > limits.max) out.push(`At most ${limits.max} options.`);

  const empty = opts.filter((o: any) => !o.text.trim()).length;
  if (empty) out.push(`${empty} option${empty > 1 ? "s are" : " is"} empty.`);

  const seen = new Set<string>();
  const duplicated = opts.some((o: any) => {
    const key = normalised(o.text);
    if (!key) return false;
    if (seen.has(key)) return true;
    seen.add(key);
    return false;
  });
  if (duplicated) out.push("Two options have the same text.");

  const filled = opts.filter((o: any) => o.text.trim());
  const correct = filled.filter((o: any) => o.is_correct);
  if (correct.length === 0)
    out.push(form.type === "mcq" ? "Mark the correct option."
                                 : "Tick at least one correct option.");
  if (form.type === "mcq" && correct.length > 1)
    out.push("A multiple-choice question can only have one correct option.");
  if (form.type === "msq" && correct.length === filled.length && filled.length > 0)
    out.push("At least one option must be wrong.");
  return out;
}

/** What is wrong with the accepted answers. */
export function answerProblems(form: any): string[] {
  const out: string[] = [];
  const filled = (form.accepted_answers ?? []).filter((a: any) =>
    (typeof a === "string" ? a : a.value).trim());
  if (filled.length === 0) out.push("List at least one accepted answer.");
  for (const a of filled) {
    if (typeof a === "string") continue;
    if (a.kind === "regex") {
      try { new RegExp(a.value); }
      catch { out.push(`"${a.value}" is not a usable pattern.`); }
    }
    if (a.kind === "number" && Number.isNaN(Number(a.value)))
      out.push(`"${a.value}" is not a number.`);
  }
  return out;
}

type Check = { label: string; href: string; state: "ok" | "warn" | "todo"; note: string };

/**
 * The sections of this question and what each one still needs.
 *
 * An author should be able to tell, without scrolling, whether the question is
 * finished and what is stopping it. The same rules as problems() — this one
 * says where the trouble is, that one says whether to allow the save.
 */
export function checklistFor(form: any, languages: { key: string }[]): Check[] {
  const tags = (form.tags ?? []).length;
  const basicsOk = form.title.trim().length > 5 && tags > 0;
  const out: Check[] = [{
    label: "Basics", href: "#sec-basics", state: basicsOk ? "ok" : "todo",
    note: basicsOk ? `${tags} tag${tags > 1 ? "s" : ""} · ${form.marks} marks`
                   : "Title and at least one tag",
  }];

  if (form.type === "programming") {
    const problems = codeProblems(form, languages);
    const say = (prefix: string) => problems.find((p) => p.startsWith(prefix));
    const tests = form.test_cases ?? [];
    const hidden = tests.filter((t: any) => t.is_hidden);
    const weights = hidden.reduce((a: number, t: any) => a + (Number(t.weight) || 0), 0);
    const statement = !say("Write the task") && !say("Say what");
    const langs = allowed(form, languages).length;

    out.push(
      { label: "Problem statement", href: "#sec-statement",
        state: statement ? "ok" : "todo",
        note: statement ? "Task, input, output" : "Task, input and output format" },
      { label: "Languages and limits", href: "#sec-langs",
        state: langs ? "ok" : "todo",
        note: langs ? `${langs} allowed · ${(form.time_limit_ms ?? 1000) / 1000} s base`
                    : "Allow at least one" },
      { label: "Output check", href: "#sec-compare",
        state: form.compare_mode === "checker" && !(form.checker_code ?? "").trim()
          ? "warn" : "ok",
        note: form.compare_mode === "checker" && !(form.checker_code ?? "").trim()
          ? "Write the checker script" : "How output is compared" },
      { label: "Test cases", href: "#sec-tests",
        state: !tests.length ? "todo"
          : (hidden.length && weights === 100 && tests.some((t: any) => !t.is_hidden)
             && !tests.some((t: any) => !(t.expected_stdout ?? "").trim())) ? "ok" : "warn",
        note: !tests.length ? "Add some tests"
          : !tests.some((t: any) => !t.is_hidden) ? "Add at least one sample"
          : !hidden.length ? "Add a hidden test to score on"
          : tests.some((t: any) => !(t.expected_stdout ?? "").trim()) ? "A test has no expected output"
          : weights !== 100 ? `Hidden weights add to ${weights}%`
          : `${tests.length - hidden.length} sample · ${hidden.length} hidden` },
      { label: "Reference solution", href: "#sec-ref",
        state: (form.reference_solution ?? "").trim() ? "ok" : "todo",
        note: (form.reference_solution ?? "").trim()
          ? "Run it against all the tests" : "Write one and run it" },
    );
    return out;
  }

  const bodyOk = (form.body_md ?? "").trim().length > 10;
  out.push({ label: "Question", href: "#sec-question", state: bodyOk ? "ok" : "todo",
             note: bodyOk ? ((form.snippet ?? "").trim() ? "Text and snippet" : "Text")
                          : "Write the question" });

  if (form.type === "mcq" || form.type === "msq") {
    const trouble = optionProblems(form);
    const correct = (form.options ?? []).filter((o: any) => o.is_correct && o.text.trim()).length;
    out.push({
      label: "Options", href: "#sec-options", state: trouble.length ? "warn" : "ok",
      note: trouble[0] ?? `${form.options.length} options · ${correct} correct`,
    });
  }
  if (form.type === "short") {
    const trouble = answerProblems(form);
    const count = (form.accepted_answers ?? []).filter((a: any) =>
      (typeof a === "string" ? a : a.value).trim()).length;
    out.push({
      label: "Accepted answers", href: "#sec-answers", state: trouble.length ? "warn" : "ok",
      note: trouble[0] ?? `${count} accepted`,
    });
  }
  if (form.type === "practical") {
    out.push({
      label: "Lab environment", href: "#sec-lab",
      state: form.environment_id ? "ok" : "todo",
      note: form.environment_id ? "Environment chosen" : "Choose an environment",
    });
  }

  const penalty = Math.round((form.marks * (form.negative_percent ?? 0)) / 100 * 100) / 100;
  out.push({
    label: "Scoring", href: "#sec-scoring", state: "ok",
    note: penalty ? `Wrong answer −${penalty}` : "No negative marking",
  });
  return out;
}

/** Everything that would be rejected by the API, checked before we send it. */
/**
 * Things that are not wrong but are usually a mistake.
 *
 * Kept apart from problems(): none of these stop a question being saved, and a
 * checklist that refuses to go green over a full stop is a checklist people
 * learn to ignore. They are the tells of a question written in a hurry, and
 * they all read as sloppiness on exam day — which candidates notice, and which
 * costs the paper its authority.
 */
/** Wrap what is selected, or drop the markers where the cursor is. */
function wrapSelection(el: HTMLTextAreaElement | null, before: string, after: string,
                       onChange: (value: string) => void) {
  if (!el) return;
  const { selectionStart: from, selectionEnd: to, value } = el;
  const picked = value.slice(from, to);
  const next = value.slice(0, from) + before + picked + after + value.slice(to);
  onChange(next);
  // Put the caret where somebody would carry on typing: inside the markers
  // when nothing was selected, after them when something was.
  requestAnimationFrame(() => {
    el.focus();
    const at = picked ? from + before.length + picked.length + after.length
                      : from + before.length;
    el.setSelectionRange(at, at);
  });
}


export function advice(form: any): string[] {
  const out: string[] = [];
  const options = (form.options ?? []).filter((o: any) => (o.text ?? "").trim());
  const texts = options.map((o: any) => o.text.trim());

  if (new Set(texts.map((t: string) => t.toLowerCase())).size !== texts.length)
    out.push("Two options say the same thing.");

  // The longest option being the right one is the oldest tell in multiple
  // choice, and candidates who cannot answer the question still spot it.
  if (texts.length > 2) {
    const longest = texts.reduce((a: string, b: string) => (b.length > a.length ? b : a));
    const correct = options.find((o: any) => o.is_correct);
    if (correct && correct.text.trim() === longest &&
        longest.length > 1.6 * (texts.reduce((a: number, t: string) => a + t.length, 0) / texts.length))
      out.push("The correct option is much longer than the others — a guessable giveaway.");
  }

  // Capitalisation that is consistent within a question looks deliberate;
  // half and half looks like three authors.
  const capitals = texts.filter((t: string) => /^[A-Z]/.test(t)).length;
  if (texts.length > 1 && capitals !== 0 && capitals !== texts.length)
    out.push("Some options start with a capital and some do not.");

  const lastIsNone = /^(none|all) of (the above|these)/i.test(texts[texts.length - 1] ?? "");
  if (lastIsNone && form.shuffle_options && !form.pin_last_option)
    out.push('"None of the above" moves when the options are shuffled — pin it last.');

  const body = (form.body_md ?? "").trim();
  if (body && !/[?:.]$/.test(body) && !/```/.test(body))
    out.push("The question text does not end in a question mark or a full stop.");
  if (/ {2,}/.test(form.title ?? "") || (form.title ?? "") !== (form.title ?? "").trim())
    out.push("The title has stray spacing.");
  if (body.length > 0 && body.length < 15 && form.type !== "practical")
    out.push("The question text is very short — a candidate may not know what is being asked.");

  if ((form.tags ?? []).length === 1 && !form.subject_id)
    out.push("One tag and no subject: this will be hard to find again.");

  return out;
}


function problems(form: any, languages: { key: string }[] = []): string[] {
  const out: string[] = [];
  if (form.title.trim().length < 3) out.push("Give the question a title.");
  if ((form.tags ?? []).length === 0) out.push("Add at least one tag.");

  if (form.type === "mcq" || form.type === "msq") out.push(...optionProblems(form));
  if (form.type === "short") out.push(...answerProblems(form));
  if (form.type === "practical" && !form.environment_id)
    out.push("Choose the environment the candidate gets a shell in.");
  if (form.type === "practical" && !form.per_candidate_flag && !form.static_answer?.trim())
    out.push("Set a fixed answer, or switch on per-candidate flags.");
  if (form.type === "programming") out.push(...codeProblems(form, languages));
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
  const [busy, setBusy] = useState(false);
  // The id a draft got when it was first saved, so a new question can be run
  // and re-saved without leaving the page.
  const [savedId, setSavedId] = useState<number | undefined>(question?.id);
  const [error, setError] = useState("");
  // True once the author has touched anything the save would persist, back to
  // false the moment a save succeeds — it drives both the close confirm and the
  // browser's own "leave?" prompt.
  const [dirty, setDirty] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  // The server owns the numbering, so the placeholder shows the prefix and
  // leaves the count as hashes rather than guessing a number that may be taken.
  const [prefixes, setPrefixes] = useState<{ prefixes: Record<string, string>;
                                            types: Record<string, string> }>(
    { prefixes: {}, types: {} });
  const [subjects, setSubjects] = useState<any[]>([]);
  const [similar, setSimilar] = useState<any[]>([]);
  // Reset to a blank form of the same shape, so a sitting spent writing twenty
  // questions is twenty questions rather than twenty round trips.
  const [written, setWritten] = useState(0);
  useEffect(() => {
    api.get<any[]>("/admin/subjects").then(setSubjects).catch(() => {});
  }, []);
  useEffect(() => {
    api.get<any>("/admin/questions/code-prefixes")
      .then((r) => setPrefixes({ prefixes: r.prefixes || {}, types: r.types || {} }))
      .catch(() => {});
  }, []);
  // What the question is, then what it is about: MCQ-LNX-0007. The server owns
  // the numbering, so the hashes stay hashes rather than a guess at what is free.
  const autoCode = useMemo(() => {
    const kind = prefixes.types[form.type] ?? form.type.slice(0, 3).toUpperCase();
    const first = (form.tags || []).map((t: string) => t.trim().toLowerCase()).find(Boolean);
    if (!first) return `${kind}-####`;
    const letters = first.replace(/[^a-z0-9]/g, "").toUpperCase();
    return `${kind}-${prefixes.prefixes[first] || letters.slice(0, 4)}-####`;
  }, [form.tags, form.type, prefixes]);

  const set = (patch: any) => { setDirty(true); setForm((f: any) => ({ ...f, ...patch })); };
  useUnsavedGuard(dirty);
  // Up to the parent (which navigates away), but not over unsaved work without
  // a word — Cancel, the header back-arrow and the footer button all route here.
  const leave = async () => {
    if (dirty && !(await confirm({
      title: "Discard this question?",
      body: "You have changes that haven't been saved yet. Leaving this page loses them.",
      confirmLabel: "Discard", danger: true,
    }))) return;
    onClose();
  };
  const titleRef = useRef<HTMLInputElement | null>(null);
  const bodyRef = useRef<HTMLTextAreaElement | null>(null);
  const issues = useMemo(() => (form.type ? problems(form, languages) : []), [form, languages]);
  // Frozen because a live exam (or one still being sat) is built on it. The
  // server refuses the save either way; this is so the author sees it before
  // they spend ten minutes on an edit that cannot land.
  const locked = !isNew && !!question?.in_use;

  // Accepted answers are stored either as bare strings, which is what every
  // question written before patterns held, or as {value, kind}.
  const answers: AcceptedAnswer[] =
    (form.accepted_answers ?? []).map((a: any) =>
      typeof a === "string" ? { value: a, kind: "text" as const } : a);
  const setAnswer = (i: number, patch: Partial<AcceptedAnswer>) =>
    set({ accepted_answers: answers.map((a, x) => (x === i ? { ...a, ...patch } : a)) });

  const penalty = Math.round((form.marks * (form.negative_percent ?? 0)) / 100 * 100) / 100;
  // What one correct tick is worth, which is what makes the partial rules
  // readable: "+1.5 each" rather than "partial credit".
  const perCorrect = useMemo(() => {
    const correct = (form.options ?? []).filter((o: any) => o.is_correct && o.text.trim()).length;
    return Math.round((form.marks / Math.max(1, correct)) * 100) / 100;
  }, [form.options, form.marks]);
  const outcomes = useMemo(() => scoreTable(form, penalty), [form, penalty]);
  const checklist = useMemo(() => (form.type ? checklistFor(form, languages) : []),
                            [form, languages]);
  const warnings = useMemo(() => (form.type ? advice(form) : []), [form]);

  // What the bank already holds that looks like this. Asked while the question
  // is being written rather than reported afterwards: the point is that the
  // duplicate is never created.
  useEffect(() => {
    const title = (form.title ?? "").trim();
    if (title.length < 8) { setSimilar([]); return; }
    const timer = setTimeout(() => {
      const q = new URLSearchParams({ title, body_md: (form.body_md ?? "").slice(0, 2000) });
      if (form.type) q.set("type", form.type);
      if (question?.id) q.set("exclude", String(question.id));
      api.get<any>(`/admin/questions/similar?${q}`)
        .then((r) => setSimilar(r.matches)).catch(() => {});
    }, 500);
    return () => clearTimeout(timer);
  }, [form.title, form.body_md, form.type, question?.id]);

  // A subject decides what its questions are usually worth. Applied only when
  // the subject changes on a question nobody has saved yet, so it is a starting
  // point rather than something that overwrites a deliberate number.
  const lastSubject = useRef<number | null | undefined>(undefined);
  useEffect(() => {
    const picked = subjects.find((s: any) => s.id === form.subject_id);
    const changed = lastSubject.current !== undefined &&
                    lastSubject.current !== form.subject_id;
    lastSubject.current = form.subject_id ?? null;
    if (!changed || !picked || savedId) return;
    set({ marks: picked.default_marks,
          negative_percent: picked.default_negative_percent ?? form.negative_percent });
  }, [form.subject_id, subjects]);
  const done = checklist.filter((c) => c.state === "ok").length;
  const ready = checklist.length > 0 && done === checklist.length && issues.length === 0;
  const chosen = TYPES.find((t) => t.value === form.type);

  // Ctrl+S to save, Ctrl+Enter to save and start the next one. An author
  // filling a bank in one sitting should not have to find a button each time.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      // A frozen question has its Save buttons disabled; the shortcuts have to
      // honour the same guard, or they slip past it to a server that refuses.
      if (locked) return;
      if (e.key === "s") { e.preventDefault(); save(issues.length > 0); }
      // "Save and write another" is a new-question flow — the button only
      // renders when isNew. On a saved question it would blank the editor while
      // the URL still points at it, and the next save would overwrite that one.
      if (e.key === "Enter" && isNew && issues.length === 0) {
        e.preventDefault(); save(false, true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const pickType = (value: string) => {
    // Sensible defaults per type, so a new question is usable immediately.
    const defaults: Record<string, any> = {
      mcq: { marks: 2, negative_percent: 25, expected_time_minutes: 1 },
      msq: { marks: 3, msq_scoring: "partial_strict", negative_percent: 0,
             expected_time_minutes: 2 },
      // One empty answer to type into: a section whose only control is
      // "Add answer" reads as a dead end.
      short: { marks: 2, negative_percent: 0, expected_time_minutes: 2,
               accepted_answers: [{ value: "", kind: "text" }] },
      practical: { marks: 10, negative_marks: 0, environment_id: envs[0]?.id ?? null },
      programming: { marks: 10, negative_percent: 0, time_limit_seconds: 10,
                     expected_time_minutes: 20 },
    };
    set({ type: value, ...defaults[value] });
  };

  const save = async (asDraft = false, andAnother = false) => {
    // A draft is saved as it stands: half a question is exactly what a draft is
    // for, and the checklist already says what is still missing.
    if (!asDraft && issues.length) { setError(issues[0]); return; }
    setBusy(true); setError("");
    // The same shaping the preview sends, so what was checked is what is saved.
    const body = toQuestionBody(form, asDraft);

    try {
      const saved = isNew
        ? await api.post<any>("/admin/questions", body)
        : await api.put<any>(`/admin/questions/${question.id}`, body);
      // Saved is saved: the guard stands down until the next edit.
      setDirty(false);
      // Keep editing rather than leaving: a draft is saved to come back to, and
      // the reference solution can only be run against a question that exists.
      if (asDraft) {
        setForm((f: any) => ({ ...f, code: saved.code, is_draft: true }));
        setSavedId(saved.id);
        toast.success(`Draft saved as ${saved.code}`);
      } else if (andAnother) {
        // The next question is almost always the same shape as this one: same
        // type, same subject, same tags, same marks. Writing seventy-two of
        // them meant seventy-two trips back through the bank.
        setWritten((n) => n + 1);
        setSavedId(undefined);
        setSimilar([]);
        setForm((f: any) => ({
          ...BLANK,
          type: f.type, subject_id: f.subject_id, tags: f.tags,
          difficulty: f.difficulty, marks: f.marks,
          negative_percent: f.negative_percent, negative_marks: f.negative_marks,
          expected_time_minutes: f.expected_time_minutes,
          environment_id: f.environment_id,
          allowed_languages: f.allowed_languages, starters: f.starters,
          time_limit_seconds: f.time_limit_seconds,
          accepted_answers: f.type === "short" ? [{ value: "", kind: "text" }] : [],
        }));
        toast.success(`${saved.code} added — next one`);
        window.scrollTo({ top: 0 });
        setTimeout(() => titleRef.current?.focus(), 50);
      } else {
        toast.success(isNew ? "Question added to the bank" : "Question updated");
        onSaved();
      }
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); }
  };

  // ------------------------------------------------------- type chooser ---
  if (!form.type) {
    return (
      <>
        <PageHeader title="What kind of question?"
                    subtitle="The type decides how the question is graded, so it is chosen first and only the fields that type needs are shown afterwards."
                    actions={<Button variant="secondary" onClick={leave}>Cancel</Button>} />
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
  const move = (i: number, by: number) => {
    const next = [...form.options];
    const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    set({ options: next });
  };
  const setCase = (i: number, patch: any) =>
    set({ test_cases: form.test_cases.map((t: any, x: number) => x === i ? { ...t, ...patch } : t) });

  return (
    <>
      <PageHeader
        title={isNew && !savedId ? `New ${chosen?.label.toLowerCase()} question`
                                 : form.title || form.code}
        subtitle={form.code || chosen?.detail}
        meta={<>
          <Badge tone={chosen?.tone ?? "slate"}>{chosen?.label}</Badge>
          {form.is_draft && <Badge tone="amber">Draft</Badge>}
        </>}
        actions={<>
          {isNew && !savedId &&
            <Button variant="ghost" onClick={() => set({ type: "" })}>← Change type</Button>}
          <Button variant="secondary" onClick={leave}>Cancel</Button>
          <Button variant="secondary" onClick={() => save(true)} loading={busy} disabled={locked}>
            Save draft
          </Button>
          <Button onClick={() => save(false)} loading={busy} disabled={locked || issues.length > 0}>
            {isNew && !savedId ? "Add to bank" : "Save changes"}
          </Button>
        </>} />

      <div className="grid items-start gap-6 xl:grid-cols-[190px_minmax(0,1fr)_380px]">
      {/* What is finished and what is not, without scrolling for it. */}
      <aside className="hidden xl:sticky xl:top-[72px] xl:block">
        <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
          This question
        </p>
        <nav className="space-y-0.5">
          {checklist.map((item) => (
            <a key={item.label} href={item.href}
               className="flex items-start gap-2 rounded-lg px-2 py-1.5 hover:bg-hover">
              <span className={`mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full border
                                text-[10px] font-bold ${
                item.state === "ok" ? "border-ok bg-ok text-ink-inverse"
                  : item.state === "warn" ? "border-warn bg-warn-soft text-warn"
                  : "border-line-strong bg-surface text-transparent"}`}>
                {item.state === "ok" ? "✓" : item.state === "warn" ? "!" : "·"}
              </span>
              <span className="min-w-0">
                <span className="block text-[13px] font-medium text-ink">{item.label}</span>
                <span className={`block text-xs ${
                  item.state === "warn" ? "text-warn" : "text-ink-muted"}`}>{item.note}</span>
              </span>
            </a>
          ))}
        </nav>
        <p className="mt-3 border-t border-line pt-3 text-xs text-ink-muted">
          {ready ? "Ready to add to the bank."
                 : `${checklist.length - done} of ${checklist.length} sections need attention before this can go into the bank.`}
        </p>
      </aside>

      <div className="space-y-6">
        {locked && (
          <p role="status" className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn">
            This question is in a live exam, or one candidates are still sitting. It is frozen so an
            edit can't reach anyone mid-exam. Stop the exam — move it out of Live and let anyone still
            sitting finish — then edit it and set it Live again.
          </p>
        )}
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}

        {/* ------------------------------------------------- basics ------ */}
        <Section title="Basics" id="sec-basics">
          {/* The title leads. It used to sit fifth, under a code field that is
              generated on save and that the hint tells you not to fill in —
              the first thing an author met was the one thing they had no
              reason to touch. */}
          <Field label="Title" hint="What the candidate sees on the question card.">
            <input className="input" value={form.title} ref={titleRef}
                   onChange={(e) => set({ title: e.target.value })}
                   placeholder="Current working directory" />
          </Field>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Level" >
              <select className="input" value={form.difficulty}
                      onChange={(e) => set({ difficulty: e.target.value })}>
                <option value="basic">Basic</option>
                <option value="medium">Medium</option>
                <option value="advanced">Advanced</option>
              </select>
            </Field>
          </div>
          <Field label="Subject"
                 hint="Which body of knowledge this belongs to. It names the question's code.">
            <select className="input" value={form.subject_id ?? ""}
                    onChange={(e) => set({ subject_id: e.target.value ? Number(e.target.value) : null })}>
              <option value="">Not filed yet</option>
              {subjects.map((s: any) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </Field>
          <Field label="Tags"
                 hint="Exam rows find this question by these tags. The subject says which bank it is in; tags say what it covers.">
            <TagInput value={form.tags} onChange={(t) => set({ tags: t })} suggestions={tags} />
          </Field>

          <details className="rounded-lg border border-line bg-raised px-3 py-2">
            <summary className="cursor-pointer text-[13px] text-ink-muted">
              Question code
              <span className="ml-1.5 font-mono text-xs text-ink-faint">
                {form.code || autoCode}
              </span>
            </summary>
            <div className="pt-3">
              <Field label="Code"
                     hint={form.code ? "Used in shortlists and search. Renaming it is allowed."
                                     : "Assigned on save, from the type and the subject."}>
                <input className="input font-mono" value={form.code}
                       placeholder={autoCode}
                       onChange={(e) => set({ code: e.target.value })} />
              </Field>
            </div>
          </details>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Default marks"
                   hint="An exam row can override this for its own paper.">
              <input className="input" type="number" min={0.5} step={0.5} value={form.marks}
                     onChange={(e) => set({ marks: Number(e.target.value) })} />
            </Field>
            <Field label="Expected time (min)"
                   hint="Used to check the paper fits the clock.">
              <input className="input" type="number" min={0} max={240}
                     value={form.expected_time_minutes ?? ""}
                     onChange={(e) => set({ expected_time_minutes:
                       e.target.value === "" ? null : Number(e.target.value) })} />
            </Field>
          </div>
        </Section>

        {/* -------------------------------------------------- content ---- */}
        <Section title="Question text" id="sec-question">
          {/* The placeholder taught the syntax and then vanished at the first
              keystroke. The buttons do the wrapping, and the picture lives
              here rather than as a sentence below the box. */}
          <div className="flex flex-wrap items-center gap-1 rounded-t-lg border border-b-0
                          border-line bg-raised px-2 py-1.5">
            {[["Bold", "**", "**", "B"], ["Code", "`", "`", "</>"],
              ["Heading", "## ", "", "H"], ["Bullet", "- ", "", "•"]].map(
              ([label, before, after, glyph]) => (
              <button key={label} type="button" title={label} aria-label={label}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => wrapSelection(bodyRef.current, before, after,
                                                   (v) => set({ body_md: v }))}
                      className="h-7 min-w-7 rounded px-1.5 text-xs font-medium text-ink-muted
                                 transition hover:bg-hover hover:text-ink">
                {glyph}
              </button>
            ))}
            <span className="mx-1 h-4 w-px bg-line" />
            <ImageInsert onInsert={(markdown) =>
              set({ body_md: `${form.body_md ?? ""}${(form.body_md ?? "").endsWith("\n") ? "" : "\n\n"}${markdown}\n` })} />
          </div>
          <textarea ref={bodyRef}
                    className="input min-h-[170px] rounded-t-none font-mono text-[13px]"
                    value={form.body_md}
                    onChange={(e) => set({ body_md: e.target.value })}
                    placeholder={"Set the scene, then ask the question.\n\n" +
                                 "```\n$ ls -l /srv\n```"} />

          {/* Three optional fields sat between the question and its options,
              so the answer — the part that decides whether the question works
              — started a screen and a half down. Open when any of them is
              filled, so an edit never hides what is there. */}
          <details className="rounded-lg border border-line bg-raised px-3 py-2"
                   open={!!(form.snippet?.trim() || form.explanation?.trim() || form.hint?.trim())}>
            <summary className="cursor-pointer text-[13px] text-ink-muted">
              Snippet, explanation and hint
              <span className="ml-1.5 text-xs text-ink-faint">
                {[form.snippet?.trim() && "snippet",
                  form.explanation?.trim() && "explanation",
                  form.hint?.trim() && "hint"].filter(Boolean).join(" · ") || "none yet"}
              </span>
            </summary>
            <div className="space-y-4 pt-3">
              <Field label="Code or output snippet"
                     hint="A config file, some command output, the code the question is about.">
                <textarea className="input min-h-[90px] bg-slate-900 font-mono text-[13px] text-slate-100"
                          value={form.snippet ?? ""}
                          onChange={(e) => set({ snippet: e.target.value })}
                          placeholder="e.g. a config file, command output or code the question refers to" />
              </Field>

              <Field label="Explanation"
                     hint="Reviewers always see this. Candidates only if the exam reveals correct answers.">
                <textarea className="input min-h-[70px]" value={form.explanation ?? ""}
                          onChange={(e) => set({ explanation: e.target.value })} />
              </Field>

              <Field label="Hint"
                     hint="Hidden until the candidate asks. The request is recorded against their attempt.">
                <input className="input" value={form.hint}
                       onChange={(e) => set({ hint: e.target.value })} />
              </Field>
            </div>
          </details>
        </Section>

        {/* ---------------------------------------------- type specific -- */}
        {(form.type === "mcq" || form.type === "msq") && (
          <Section title="Options" id="sec-options"
                   aside={<span className="text-xs text-ink-muted">
                     {form.type === "mcq"
                       ? "Click the circle next to the one correct answer."
                       : "Tick every correct option. Candidates are not told how many are correct."}
                   </span>}>
            {form.type === "msq" && (
              <Field label="How partial answers score">
                <div className="grid gap-2 sm:grid-cols-3">
                  {[
                    { id: "partial_strict", name: "Partial, any wrong scores 0",
                      desc: `+${perCorrect} for each correct option. One wrong tick and the question scores 0.` },
                    { id: "partial", name: "Partial, wrong cancels right",
                      desc: `+${perCorrect} per correct, −${perCorrect} per wrong. Never below 0.` },
                    { id: "all_or_nothing", name: "All or nothing",
                      desc: `${form.marks} marks only for exactly the correct set.` },
                  ].map((rule) => (
                    <button key={rule.id} type="button"
                            onClick={() => set({ msq_scoring: rule.id })}
                            className={`rounded-lg border p-3 text-left transition ${
                              form.msq_scoring === rule.id
                                ? "border-accent bg-accent-soft" : "border-line hover:bg-hover"}`}>
                      <span className="block text-sm font-medium text-ink">{rule.name}</span>
                      <span className="block text-xs text-ink-muted">{rule.desc}</span>
                    </button>
                  ))}
                </div>
              </Field>
            )}
            <div className="space-y-2">
              {form.options.map((o: any, i: number) => (
                <div key={i} className="flex items-center gap-2">
                  <input type={form.type === "mcq" ? "radio" : "checkbox"}
                         name="correct-option" checked={o.is_correct}
                         className="h-4 w-4 shrink-0 accent-accent"
                         onChange={() => form.type === "mcq"
                           ? set({ options: form.options.map((x: any, k: number) =>
                               ({ ...x, is_correct: k === i })) })
                           : setOption(i, { is_correct: !o.is_correct })} />
                  <span className="w-4 shrink-0 text-center text-xs text-ink-faint">
                    {String.fromCharCode(65 + i)}
                  </span>
                  <input className="input" placeholder={`Option ${i + 1}`} value={o.text}
                         onChange={(e) => setOption(i, { text: e.target.value })} />
                  {o.is_correct && <span className="shrink-0 text-xs text-ok">Correct</span>}
                  {form.pin_last_option && i === form.options.length - 1 && !o.is_correct && (
                    <span className="shrink-0 text-xs text-ink-faint">Stays last</span>
                  )}
                  <div className="flex shrink-0">
                    <button type="button" aria-label="Move up" disabled={i === 0}
                            className="rounded p-1 text-ink-faint hover:text-ink disabled:opacity-30"
                            onClick={() => move(i, -1)}>↑</button>
                    <button type="button" aria-label="Move down"
                            disabled={i === form.options.length - 1}
                            className="rounded p-1 text-ink-faint hover:text-ink disabled:opacity-30"
                            onClick={() => move(i, 1)}>↓</button>
                  </div>
                  <button type="button" aria-label="Remove option"
                          className="shrink-0 rounded p-1.5 text-ink-faint hover:bg-danger-soft hover:text-danger"
                          onClick={() => set({ options: form.options.filter((_: any, k: number) => k !== i) })}>✕</button>
                </div>
              ))}
            </div>
            <Button variant="secondary" size="sm"
                    disabled={form.options.length >= (OPTION_LIMITS[form.type]?.max ?? 8)}
                    onClick={() => set({ options: [...form.options, { text: "", is_correct: false }] })}>
              Add option
            </Button>
            <div className="space-y-2 border-t border-line pt-3">
              <label className="flex items-start gap-2.5 text-sm text-ink">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
                       checked={form.shuffle_options}
                       onChange={(e) => set({ shuffle_options: e.target.checked })} />
                <span>
                  Shuffle options for each candidate
                  <span className="block text-xs text-ink-muted">
                    Letters are assigned after shuffling, so don't write "both A and C" in an option.
                  </span>
                </span>
              </label>
              <label className="flex items-start gap-2.5 text-sm text-ink">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-accent"
                       checked={form.pin_last_option} disabled={!form.shuffle_options}
                       onChange={(e) => set({ pin_last_option: e.target.checked })} />
                <span>
                  Keep the last option in place
                  <span className="block text-xs text-ink-muted">
                    For options like "None of the above" that only make sense at the end.
                  </span>
                </span>
              </label>
            </div>
            <p className="hint">
              Blank options are dropped. Between {OPTION_LIMITS[form.type]?.min} and{" "}
              {OPTION_LIMITS[form.type]?.max} options, no two the same.
            </p>
          </Section>
        )}

        {form.type === "short" && (
          <Section title="Accepted answers" id="sec-answers">
            <p className="text-xs text-ink-muted">
              Any match gets full marks. A pattern must match the whole answer, not part of it,
              and a number is compared as a number, so 1,024 and 1024.0 are the same answer.
            </p>
            <div className="space-y-2">
              {answers.map((entry, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="pt-2.5 text-xs tabular-nums text-ink-faint">{i + 1}</span>
                  <input className="input flex-1 font-mono text-[13px]" value={entry.value}
                         placeholder={entry.kind === "number" ? "6" : "/etc/network/interfaces"}
                         onChange={(e) => setAnswer(i, { value: e.target.value })} />
                  <select className="input w-40" value={entry.kind}
                          onChange={(e) => setAnswer(i, { kind: e.target.value as AnswerKind })}>
                    <option value="text">Text</option>
                    <option value="regex">Pattern (regex)</option>
                    <option value="number">Number</option>
                  </select>
                  {entry.kind === "number" && (
                    <label className="flex items-center gap-1 pt-1.5 text-sm text-ink-muted">
                      ±
                      <input className="input w-20 text-center" type="number" min={0} step="any"
                             value={entry.tolerance ?? 0}
                             onChange={(e) => setAnswer(i, { tolerance: Number(e.target.value) })} />
                    </label>
                  )}
                  <IconButton icon="close" label="Remove answer"
                              onClick={() => set({ accepted_answers:
                                answers.filter((_, x) => x !== i) })} />
                </div>
              ))}
              <Button variant="ghost" size="sm" icon="plus"
                      onClick={() => set({ accepted_answers:
                        [...answers, { value: "", kind: "text" }] })}>
                Add answer
              </Button>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line pt-3">
              <span className="text-xs font-medium uppercase tracking-wide text-ink-faint">
                Before comparing
              </span>
              <label className="flex items-center gap-2 text-sm text-ink">
                <input type="checkbox" className="h-4 w-4 accent-accent"
                       checked={!form.case_sensitive}
                       onChange={(e) => set({ case_sensitive: !e.target.checked })} />
                Ignore upper/lower case
              </label>
              <label className="flex items-center gap-2 text-sm text-ink">
                <input type="checkbox" className="h-4 w-4 accent-accent"
                       checked={form.collapse_whitespace}
                       onChange={(e) => set({ collapse_whitespace: e.target.checked })} />
                Ignore extra spaces
              </label>
              <label className="flex items-center gap-2 text-sm text-ink">
                <input type="checkbox" className="h-4 w-4 accent-accent"
                       checked={form.ignore_trailing_slash}
                       onChange={(e) => set({ ignore_trailing_slash: e.target.checked })} />
                Ignore a trailing slash
              </label>
              <label className="flex items-center gap-2 text-sm text-ink">
                Max length
                <input className="input w-20 text-center" type="number" min={1}
                       value={form.max_answer_length ?? ""} placeholder="—"
                       onChange={(e) => set({ max_answer_length:
                         e.target.value === "" ? null : Number(e.target.value) })} />
              </label>
            </div>

            <Field label="When nothing matches">
              <div className="grid gap-2 sm:grid-cols-2">
                {[
                  { on: true, title: "Send to human review",
                    blurb: "Scores 0 until a reviewer accepts or rejects it. Safer for free text." },
                  { on: false, title: "Mark wrong",
                    blurb: "Scores 0 straight away. Use when the list covers every valid form." },
                ].map((choice) => (
                  <button key={String(choice.on)} type="button"
                          onClick={() => set({ review_unmatched: choice.on })}
                          className={`rounded-lg border p-3 text-left transition ${
                            form.review_unmatched === choice.on
                              ? "border-accent bg-accent-soft" : "border-line hover:bg-hover"}`}>
                    <span className="block text-sm font-medium text-ink">{choice.title}</span>
                    <span className="block text-xs text-ink-muted">{choice.blurb}</span>
                  </button>
                ))}
              </div>
            </Field>

            <AnswerTester form={form} />
          </Section>
        )}

        {form.type === "practical" && (
          <Section title="Lab environment" id="sec-lab">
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
          <CodeQuestion form={form} set={set} languages={languages}
                        questionId={savedId} saved={!!savedId} />
        )}

        {/* -------------------------------------------------- scoring ---- */}
        <Section title="Scoring" id="sec-scoring"
                 aside={<span className="text-xs text-ink-muted">
                   Worth {form.marks} marks. Candidates see the rule on the question.
                 </span>}>
          {form.type !== "programming" && (
            <Field label="Negative marking for a wrong answer"
                   hint={penalty ? `= −${penalty} marks for a wrong answer. Blank scores 0.`
                                 : "Wrong and blank both score 0. Guessing costs nothing."}>
              <div className="flex flex-wrap gap-2">
                {[{ v: 0, l: "None" }, { v: 25, l: "25% of marks" },
                  { v: 33, l: "One third of marks" }, { v: 50, l: "50% of marks" },
                  { v: 100, l: "The full marks" }].map((choice) => (
                  <button key={choice.v} type="button"
                          onClick={() => set({ negative_percent: choice.v })}
                          className={`rounded-lg border px-3 py-1.5 text-sm font-medium transition ${
                            (form.negative_percent ?? 0) === choice.v
                              ? "border-accent bg-accent-soft text-ink"
                              : "border-line-strong bg-surface text-ink-muted hover:bg-hover"}`}>
                    {choice.l}
                  </button>
                ))}
              </div>
            </Field>
          )}

          {/* What the rules add up to, spelled out. An author should not have
              to work out what ticking three of four gets you. */}
          <div className="overflow-hidden rounded-lg border border-line">
            <table className="w-full text-sm">
              <thead><tr className="bg-raised">
                <th className="th">If the candidate…</th>
                <th className="th text-right">Scores</th>
              </tr></thead>
              <tbody className="divide-y divide-line">
                {outcomes.map((o) => (
                  <tr key={o.label}>
                    <td className="td text-ink-muted">{o.label}</td>
                    <td className={`td text-right tabular-nums ${
                      o.score > 0 ? "text-ok" : o.score < 0 ? "text-danger" : "text-ink"}`}>
                      {o.score > 0 ? "+" : ""}{o.score}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>

        <div className="sticky bottom-0 -mx-1 flex items-center justify-end gap-2 border-t
                        border-line bg-app/90 px-1 py-3 backdrop-blur">
          {issues.length > 0 && (
            <p className="mr-auto text-xs text-warn">{issues[0]}</p>
          )}
          <Button variant="secondary" onClick={leave}>Cancel</Button>
          <Button variant="secondary" onClick={() => save(true)} loading={busy} disabled={locked}>Save draft</Button>
          {isNew && (
            <Button variant="secondary" onClick={() => save(false, true)} loading={busy}
                    disabled={issues.length > 0}
                    title="Save this one and start another with the same type, subject and tags (Ctrl+Enter)">
              Save and write another
            </Button>
          )}
          <Button onClick={() => save(false)} loading={busy} disabled={locked || issues.length > 0}>
            {isNew && !savedId ? "Add to bank" : "Save changes"}
          </Button>
        </div>
      </div>

      {/* The question as the candidate meets it, updating as it is written.
          Authoring a question and seeing it are otherwise separate acts, and
          the gap is where "which of the follwing" survives to exam day. */}
      <aside className="space-y-4 xl:sticky xl:top-[72px]">
        <Card title="As the candidate sees it"
              subtitle="Live, and in their layout." padded={false}>
          <div className="bg-app p-4">
            <QuestionPreview form={form} />
          </div>
        </Card>

        {similar.length > 0 && (
          <div role="status"
               className="rounded-xl border border-warn/30 bg-warn-soft p-3 text-sm">
            <p className="font-medium text-warn">
              The bank already holds {similar.length === 1 ? "a question" : "questions"} like this
            </p>
            <ul className="mt-1.5 space-y-1">
              {similar.map((m) => (
                <li key={m.id} className="truncate">
                  <a href={`/admin/questions/${m.id}`} target="_blank" rel="noreferrer"
                     className="text-accent-text hover:underline">
                    <span className="font-mono text-xs">{m.code}</span> {m.title}
                  </a>
                  <span className="ml-1.5 text-xs text-ink-muted">
                    {Math.round(m.similarity * 100)}%
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-1.5 text-xs text-ink-muted">
              Writing it anyway is fine — two of the same on one paper is not.
            </p>
          </div>
        )}

        {warnings.length > 0 && (
          <div className="rounded-xl border border-line bg-raised p-3">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">
              Worth a look · nothing here stops you saving
            </p>
            <ul className="mt-1.5 space-y-1 text-[13px] text-ink-muted">
              {warnings.map((w) => <li key={w}>• {w}</li>)}
            </ul>
          </div>
        )}
      </aside>
      </div>
    </>
  );
}

function Section({ title, aside, children, id }: {
  title: string; aside?: React.ReactNode; children: React.ReactNode; id?: string;
}) {
  return (
    <section id={id}>
      <div className="mb-3 flex items-center justify-between border-b border-line pb-2">
        <h4 className="text-sm font-semibold text-ink">{title}</h4>
        {aside}
      </div>
      <div className="space-y-4">{children}</div>
    </section>
  );
}


/**
 * Try an answer against the rules as written.
 *
 * Patterns are the reason this exists: a regex that looks right and matches
 * nothing is invisible until someone's exam is already over. This runs the
 * same comparison the grader will.
 */
function AnswerTester({ form }: { form: any }) {
  const [attempt, setAttempt] = useState("");

  const entries: AcceptedAnswer[] =
    (form.accepted_answers ?? []).map((a: any) =>
      typeof a === "string" ? { value: a, kind: "text" } : a);

  const normalise = (text: string) => {
    let out = (text ?? "").trim();
    if (form.collapse_whitespace !== false) out = out.replace(/\s+/g, " ");
    if (form.ignore_trailing_slash && out.length > 1) out = out.replace(/\/+$/, "");
    return form.case_sensitive ? out : out.toLowerCase();
  };

  const compared = normalise(attempt);
  const tooLong = form.max_answer_length && attempt.trim().length > form.max_answer_length;

  let matched: number | null = null;
  if (!tooLong && compared) {
    entries.forEach((entry, i) => {
      if (matched !== null || !entry.value) return;
      if (entry.kind === "regex") {
        try {
          if (new RegExp(`^(?:${entry.value})$`, form.case_sensitive ? "" : "i").test(compared)) {
            matched = i;
          }
        } catch { /* a broken pattern matches nothing, and says so on save */ }
      } else if (entry.kind === "number") {
        const got = Number(compared.replace(/,/g, ""));
        const want = Number(entry.value);
        if (compared !== "" && !Number.isNaN(got) && !Number.isNaN(want) &&
            Math.abs(got - want) <= Number((entry as any).tolerance ?? 0)) {
          matched = i;
        }
      } else if (compared === normalise(entry.value)) {
        matched = i;
      }
    });
  }

  return (
    <Field label="Try an answer" hint="Runs the same comparison the grader will.">
      <input className="input font-mono text-[13px]" value={attempt}
             onChange={(e) => setAttempt(e.target.value)}
             placeholder="Type what a candidate might write" />
      {attempt.trim() && (
        <div className={`mt-2 rounded-lg px-3 py-2 text-sm ${
          matched !== null ? "bg-ok-soft text-ok" : "bg-warn-soft text-warn"}`}>
          {tooLong ? (
            <>Rejected: longer than {form.max_answer_length} characters.</>
          ) : matched !== null ? (
            <>Accepted: matches answer {matched + 1}. Full {form.marks} marks, no review needed.</>
          ) : form.review_unmatched ? (
            <>No match. Scores 0 and goes to the review queue for a person to judge.</>
          ) : (
            <>No match. Marked wrong straight away.</>
          )}
          <span className="mt-1 block font-mono text-xs opacity-80">Compared as: {compared || "—"}</span>
        </div>
      )}
    </Field>
  );
}


/**
 * A picture, into the question text.
 *
 * Half a DevOps question is a screenshot — command output, a diagram, a broken
 * config — and until now it had to be described in words. The markdown it
 * writes refers to the image by id on this installation, which is the only
 * shape the renderer accepts: a question cannot send a candidate's browser
 * anywhere, which matters in a hall that is not supposed to have a route out.
 */
function ImageInsert({ onInsert }: { onInsert: (markdown: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement | null>(null);

  const upload = async (file: File) => {
    setBusy(true); setError("");
    try {
      const body = new FormData();
      body.append("file", file);
      // The name is a poor description but a better one than nothing, and it
      // is what a candidate reads if the file ever goes missing.
      body.append("alt", file.name.replace(/\.[a-z]+$/i, "").replace(/[-_]+/g, " "));
      const made = await api.upload<any>("/admin/questions/images", body);
      onInsert(made.markdown);
    } catch (e: any) { setError(e.message); }
    finally { setBusy(false); if (input.current) input.current.value = ""; }
  };

  return (
    <>
      <button type="button" disabled={busy} onClick={() => input.current?.click()}
              title="Add a picture — PNG, JPEG or WebP, shown to the candidate in the question"
              className="h-7 rounded px-2 text-xs font-medium text-ink-muted transition
                         hover:bg-hover hover:text-ink disabled:opacity-50">
        {busy ? "Uploading…" : "Picture"}
      </button>
      <input ref={input} type="file" className="hidden"
             accept="image/png,image/jpeg,image/webp"
             onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      {error && <p className="w-full text-xs text-danger">{error}</p>}
    </>
  );
}
