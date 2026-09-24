import { useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { when } from "../lib/format";
import { Button, Field } from "../components/ui";
import { useToast } from "../lib/toast";
import { useAuth } from "./AuthContext";

function Shell({ title, subtitle, children, footer }: {
  title: string; subtitle: string; children: React.ReactNode; footer: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen">
      <div className="hidden w-1/2 flex-col justify-between bg-gradient-to-br from-brand-700 via-brand-600 to-brand-800 p-12 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-white/15 font-bold">A</div>
          <span className="text-lg font-semibold">Assessment Platform</span>
        </div>
        <div>
          <h1 className="text-4xl font-semibold leading-tight">
            Technical hiring,<br />measured properly.
          </h1>
          <p className="mt-4 max-w-md text-brand-100">
            Multiple choice, short answers, real Linux terminals and code that
            actually runs — scored automatically, reviewed by a human when it matters.
          </p>
          <ul className="mt-8 space-y-2 text-sm text-brand-100">
            {["Isolated Linux environment per candidate",
              "Server-authoritative exam timer",
              "Automatic evaluation with manual override"].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <span className="grid h-5 w-5 place-items-center rounded-full bg-white/20 text-xs">✓</span>{t}
              </li>
            ))}
          </ul>
        </div>
        <p className="text-xs text-brand-200">Internal use only.</p>
      </div>

      <div className="flex w-full items-center justify-center p-6 lg:w-1/2">
        <div className="w-full max-w-sm">
          <h2 className="text-2xl font-semibold">{title}</h2>
          <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
          <div className="mt-8 space-y-4">{children}</div>
          <div className="mt-6 text-center text-sm text-slate-500">{footer}</div>
        </div>
      </div>
    </div>
  );
}

export function LoginPage() {
  const { user, login } = useAuth();
  const toast = useToast();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  if (user) return <Navigate to={user.role === "admin" ? "/admin" : "/exams"} replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const u = await login(email.trim(), password);
      toast.success(`Welcome back, ${u.full_name.split(" ")[0]}`);
      nav(loc.state?.from ?? (u.role === "admin" ? "/admin" : "/exams"), { replace: true });
    } catch (err: any) {
      setError(err.message || "Could not sign in");
    } finally { setBusy(false); }
  };

  return (
    <Shell title="Sign in" subtitle="Use the candidate id and password you were given."
           footer={<>Have an exam code? <Link className="font-medium text-brand-600 hover:underline" to="/register">Register for an exam</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Candidate ID or email" hint="Either works.">
          <input className="input font-mono" required autoFocus autoComplete="username"
                 value={email} onChange={(e) => setEmail(e.target.value)} placeholder="CAND-7K3M9Q" />
        </Field>
        <Field label="Password">
          <input className="input" type="password" required autoComplete="current-password"
                 value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Sign in</Button>
      </form>
    </Shell>
  );
}

export function RegisterPage() {
  const { user } = useAuth();
  const [form, setForm] = useState({ full_name: "", email: "", phone: "", exam_code: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState<any>(null);
  const [copied, setCopied] = useState(false);

  if (user && !done) return <Navigate to="/exams" replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      // Public endpoint: no account is needed to get an account.
      setDone(await api.post<any>("/public/register", {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        phone: form.phone.trim() || null,
        exam_code: form.exam_code.trim(),
      }));
    } catch (err: any) {
      setError(err.message || "Could not register");
    } finally { setBusy(false); }
  };

  if (done) return <Credentials result={done} copied={copied} setCopied={setCopied} />;

  return (
    <Shell title="Register for your exam"
           subtitle="Enter the exam code you were sent. No account needed."
           footer={<>Already registered? <Link className="font-medium text-brand-600 hover:underline" to="/login">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Exam code" hint="Given to you by the hiring team.">
          <input className="input font-mono uppercase" required autoFocus value={form.exam_code}
                 onChange={(e) => setForm({ ...form, exam_code: e.target.value })}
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
        <Field label="Phone (optional)">
          <input className="input" value={form.phone}
                 onChange={(e) => setForm({ ...form, phone: e.target.value })} />
        </Field>
        {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
        <Button type="submit" size="lg" loading={busy} className="w-full">Register</Button>
      </form>
    </Shell>
  );
}

function Credentials({ result, copied, setCopied }: {
  result: any; copied: boolean; setCopied: (v: boolean) => void;
}) {
  const exam = result.exam;
  const creds = `Candidate ID: ${result.candidate_id}` +
                (result.password ? `\nPassword: ${result.password}` : "") +
                `\nExam: ${exam.title}`;

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-lg space-y-5">
        <div className="text-center">
          <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-emerald-100 text-2xl text-emerald-700">✓</div>
          <h1 className="mt-4 text-2xl font-semibold">You are registered</h1>
          <p className="mt-1 text-sm text-slate-500">{exam.title}</p>
        </div>

        <div className="card border-brand-200 bg-brand-50/50 p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">
            Your login details
          </p>
          <dl className="mt-3 space-y-2">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-slate-600">Candidate ID</dt>
              <dd className="font-mono text-base font-semibold text-slate-900">{result.candidate_id}</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-sm text-slate-600">Password</dt>
              <dd className="font-mono text-base font-semibold text-slate-900">
                {result.password ?? "the one you were given before"}
              </dd>
            </div>
          </dl>
          {result.password && (
            <>
              <p className="mt-3 rounded-lg bg-amber-100 px-3 py-2 text-xs text-amber-900">
                Save these now. The password is shown once and cannot be recovered.
              </p>
              <Button variant="secondary" size="sm" className="mt-3 w-full"
                      onClick={() => {
                        navigator.clipboard?.writeText(creds).then(() => {
                          setCopied(true); setTimeout(() => setCopied(false), 2500);
                        }).catch(() => {});
                      }}>
                {copied ? "Copied" : "Copy my details"}
              </Button>
            </>
          )}
          {!result.password && (
            <p className="mt-3 text-xs text-slate-600">{result.message}</p>
          )}
        </div>

        <div className="card p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Exam details</p>
          <dl className="mt-3 grid grid-cols-2 gap-y-2.5 text-sm">
            <dt className="text-slate-500">Duration</dt>
            <dd className="font-medium">{exam.duration_minutes} minutes</dd>
            <dt className="text-slate-500">Questions</dt>
            <dd className="font-medium">{exam.question_count} · {exam.total_marks} marks</dd>
            <dt className="text-slate-500">Pass mark</dt>
            <dd className="font-medium">{exam.passing_percent}%</dd>
            <dt className="text-slate-500">Opens</dt>
            <dd className="font-medium">{exam.starts_at ? when(exam.starts_at) : "As soon as it is published"}</dd>
            <dt className="text-slate-500">Closes</dt>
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
