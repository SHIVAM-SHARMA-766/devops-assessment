import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { when } from "../lib/format";
import { Button, Field, IconButton } from "../components/ui";
import { useToast } from "../lib/toast";
import { useAuth } from "./AuthContext";
import { FormFields, type FormFieldDef } from "../components/FormFields";

function Shell({ title, subtitle, children, footer }: {
  title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen bg-app">
      <div className="hidden w-1/2 flex-col justify-between bg-gradient-to-br from-indigo-700 via-indigo-600 to-indigo-800 p-12 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-white/15 font-bold">A</div>
          <span className="text-lg font-semibold">Assessment Platform</span>
        </div>
        <div>
          <h1 className="text-4xl font-semibold leading-tight">
            Technical hiring,<br />measured properly.
          </h1>
          <p className="mt-4 max-w-md text-indigo-100">
            Multiple choice, short answers, real Linux terminals and code that
            actually runs — scored automatically, reviewed by a human when it matters.
          </p>
          <ul className="mt-8 space-y-2 text-sm text-indigo-100">
            {["Isolated Linux environment per candidate",
              "Server-authoritative exam timer",
              "Automatic evaluation with manual override"].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <span className="grid h-5 w-5 place-items-center rounded-full bg-white/20 text-xs">✓</span>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-indigo-200">Internal use only.</p>
      </div>

      {/* A landmark, so a screen reader can jump straight to the form instead of
          walking the marketing panel beside it every time. */}
      <main className="relative flex w-full items-center justify-center p-6 lg:w-1/2">
        <div className="w-full max-w-[25rem]">
          <h2 className="text-2xl font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>
          <div className="mt-8 space-y-4">{children}</div>
          <div className="mt-6 text-center text-sm text-ink-muted">{footer}</div>
        </div>
      </main>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const [mode, setMode] = useState<"candidate" | "admin">("candidate");
  const [form, setForm] = useState({ email: "", password: "", exam_code: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (user) {
    // A candidate signs in for one exam, so send them straight at it rather
    // than to a list with a single row on it.
    if (user.role === "admin") return <Navigate to="/admin" replace />;
    return <Navigate to={user.exam_id ? `/exams/${user.exam_id}/instructions` : "/exams"} replace />;
  }

  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const u = await login(form.email.trim(), form.password,
                            mode === "candidate" ? form.exam_code.trim() : undefined);
      toast.success(`Welcome, ${u.full_name.split(" ")[0]}`);
      if (u.role === "admin") nav("/admin", { replace: true });
      else nav(u.exam_id ? `/exams/${u.exam_id}/instructions` : "/exams", { replace: true });
    } catch (err: any) {
      setError(err.message || "Could not sign in");
    } finally { setBusy(false); }
  };

  return (
    <Shell title="Sign in"
           subtitle={mode === "candidate"
             ? "Use the email, exam code and password from your registration."
             : "Administrator access."}
           footer={<>Have an exam code?{" "}
             <Link className="font-medium text-accent-text hover:underline" to="/register">
               Register here
             </Link></>}>
      <div className="mb-5 flex rounded-lg bg-sunken p-1">
        {(["candidate", "admin"] as const).map((m) => (
          <button key={m} type="button" onClick={() => { setMode(m); setError(""); }}
                  className={`flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition ${
                    mode === m ? "bg-accent-soft text-accent-text shadow-sm" : "text-ink-muted hover:text-ink"}`}>
            {m === "candidate" ? "Candidate" : "Administrator"}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="space-y-4">
        {mode === "candidate" && (
          <Field label="Exam code" hint="The code you registered with.">
            <input className="input font-mono uppercase" required autoFocus
                   value={form.exam_code}
                   onChange={(e) => set({ exam_code: e.target.value.toUpperCase() })}
                   placeholder="EX-4K7P-9WQZ" />
          </Field>
        )}
        <Field label={mode === "candidate" ? "Email or candidate ID" : "Email"}>
          <input className="input" required autoComplete="username"
                 autoFocus={mode === "admin"}
                 value={form.email} onChange={(e) => set({ email: e.target.value })}
                 placeholder={mode === "candidate" ? "you@example.com" : "admin@company.com"} />
        </Field>
        <Field label="Password">
          <input className="input" type="password" required autoComplete="current-password"
                 value={form.password} onChange={(e) => set({ password: e.target.value })}
                 placeholder="••••••••" />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Sign in</Button>
      </form>
    </Shell>
  );
}

export function RegisterPage() {
  const { user } = useAuth();
  const [form, setForm] = useState({
    full_name: "", email: "", phone: "", exam_code: "", password: "", confirm: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<any>(null);
  const [copied, setCopied] = useState(false);
  // The exam may ask for more than a name. Fetched as soon as the code looks
  // complete, so the extra questions appear while they are still typing rather
  // than after a failed submit.
  const [extra, setExtra] = useState<{ name: string; description: string;
                                       fields: FormFieldDef[] } | null>(null);
  const [answers, setAnswers] = useState<Record<string, any>>({});

  const code = form.exam_code.trim();
  useEffect(() => {
    if (code.length < 4) { setExtra(null); return; }
    let cancelled = false;
    const timer = setTimeout(() => {
      api.get<any>(`/public/exams/${encodeURIComponent(code)}/form`)
        .then((r) => { if (!cancelled) setExtra(r.form); })
        .catch(() => { if (!cancelled) setExtra(null); });
    }, 400);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [code]);

  if (user && !done) return <Navigate to="/exams" replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    // The same rule the server applies, said here so a candidate is not made to
    // wait for a round trip to be told their number is missing a digit.
    const digits = form.phone.replace(/\D/g, "");
    if (digits.length < 8 || digits.length > 15) {
      setError("Enter a phone number we can reach you on"); return;
    }
    if (form.password.length < 8) { setError("Choose a password of at least 8 characters"); return; }
    if (form.password !== form.confirm) { setError("The two passwords do not match"); return; }
    setBusy(true); setError("");
    try {
      // Public endpoint: no account is needed to get an account.
      setDone(await api.post<any>("/public/register", {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim(),
        exam_code: form.exam_code.trim(),
        password: form.password,
        form_values: answers,
      }));
    } catch (err: any) {
      setError(err.message || "Could not register");
    } finally { setBusy(false); }
  };

  if (done) return <Credentials result={done} copied={copied} setCopied={setCopied} />;

  return (
    <Shell title="Register for your exam"
           subtitle="Enter the exam code you were sent. No account needed."
           footer={<>Already registered? <Link className="font-medium text-accent-text hover:underline" to="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Exam code" hint="Given to you by the hiring team.">
          <input className="input font-mono uppercase" required autoFocus value={form.exam_code}
                 onChange={(e) => setForm({ ...form, exam_code: e.target.value.toUpperCase() })}
                 placeholder="DEVOPS-2026" />
        </Field>
        <Field label="Full name">
          <input className="input" required value={form.full_name}
                 onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                 placeholder="Asha Verma" />
        </Field>
        <Field label="Email" hint="Where we will contact you about the result.">
          <input className="input" type="email" required value={form.email}
                 onChange={(e) => setForm({ ...form, email: e.target.value })}
                 placeholder="you@example.com" />
        </Field>
        <Field label="Phone number"
               hint="How the interview panel reaches you. Spaces, dashes and +91 are all fine.">
          <input className="input" type="tel" inputMode="tel" required
                 autoComplete="tel" value={form.phone}
                 onChange={(e) => setForm({ ...form, phone: e.target.value })}
                 placeholder="98765 43210" />
        </Field>

        {extra && extra.fields.length > 0 && (
          <div className="rounded-xl border border-line bg-raised p-4">
            <p className="text-sm font-semibold text-ink">{extra.name}</p>
            {extra.description && (
              <p className="mt-0.5 text-[13px] text-ink-muted">{extra.description}</p>
            )}
            <div className="mt-4">
              <FormFields fields={extra.fields} values={answers} examCode={code}
                          onChange={(key, value) =>
                            setAnswers((a) => ({ ...a, [key]: value }))} />
            </div>
          </div>
        )}
        <Field label="Choose a password" hint="At least 8 characters. You will need it to sign in.">
          <input className="input" type="password" required autoComplete="new-password"
                 value={form.password}
                 onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        <Field label="Confirm password">
          <input className="input" type="password" required autoComplete="new-password"
                 value={form.confirm}
                 onChange={(e) => setForm({ ...form, confirm: e.target.value })} />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-sm text-danger">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Register</Button>
      </form>
    </Shell>
  );
}

function Credentials({ result, copied, setCopied }: {
  result: any; copied: boolean; setCopied: (v: boolean) => void;
}) {
  const exam = result.exam;
  const creds = `Exam: ${exam.title}\nExam code: ${result.exam_code}` +
                `\nEmail: ${result.email}\nCandidate ID: ${result.candidate_id}`;

  return (
    <div className="flex min-h-screen items-center justify-center bg-app p-6">
      <div className="w-full max-w-lg space-y-5">
        <div className="text-center">
          <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-ok-soft text-2xl text-ok">✓</div>
          <h1 className="mt-4 text-2xl font-semibold">You are registered</h1>
          <p className="mt-1 text-sm text-ink-muted">{exam.title}</p>
        </div>

        <div className="card border-brand-200 bg-brand-50/50 p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">
            What you need to sign in
          </p>
          <dl className="mt-3 space-y-2">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-ink-muted">Exam code</dt>
              <dd className="font-mono text-base font-semibold text-ink">{result.exam_code}</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-ink-muted">Email</dt>
              <dd className="font-mono text-sm font-semibold text-ink">{result.email}</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-ink-muted">Password</dt>
              <dd className="text-sm text-ink-muted">the one you just chose</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-ink-muted">Candidate ID</dt>
              <dd className="font-mono text-sm font-semibold text-ink">{result.candidate_id}</dd>
            </div>
          </dl>
          <Button variant="secondary" size="sm" className="mt-3 w-full"
                  onClick={() => {
                    navigator.clipboard?.writeText(creds).then(() => {
                      setCopied(true); setTimeout(() => setCopied(false), 2500);
                    }).catch(() => {});
                  }}>
            {copied ? "Copied" : "Copy my details"}
          </Button>
          <p className="mt-3 text-xs text-ink-muted">{result.message}</p>
        </div>

        <div className="card p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">Exam details</p>
          <dl className="mt-3 grid grid-cols-2 gap-y-2.5 text-sm">
            <dt className="text-ink-muted">Duration</dt>
            <dd className="font-medium">{exam.duration_minutes} minutes</dd>
            <dt className="text-ink-muted">Questions</dt>
            <dd className="font-medium">{exam.question_count} · {exam.total_marks} marks</dd>
            <dt className="text-ink-muted">Pass mark</dt>
            <dd className="font-medium">{exam.passing_percent}%</dd>
            <dt className="text-ink-muted">Opens</dt>
            <dd className="font-medium">{exam.starts_at ? when(exam.starts_at) : "As soon as it is published"}</dd>
            <dt className="text-ink-muted">Closes</dt>
            <dd className="font-medium">{exam.ends_at ? when(exam.ends_at) : "No fixed end"}</dd>
          </dl>
        </div>

        <Link to="/login" className="block">
          <Button size="lg" className="w-full">Sign in now</Button>
        </Link>
      </div>
    </div>
  );
}
